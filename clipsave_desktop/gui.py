from __future__ import annotations

from dataclasses import replace
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal, Slot, Qt, QTimer, QProcess
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QTabWidget, QToolButton, QMenu, QTreeWidget, QTreeWidgetItem, QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from .app_paths import APP_NAME, YTDLP_EXE_PATH
from .downloader import FormatsExhausted, DownloadRequest, title_command, download_media
from .settings import AppSettings, load_settings, save_settings
from .ytdlp_manager import (
    check_deno_status,
    check_ffmpeg_status,
    check_status,
    download_deno,
    download_ffmpeg,
    download_ytdlp,
    find_deno_path,
    find_ffmpeg_location,
)


PROGRESS_PREFIX = "__CLIPSAVE_PROGRESS__:"


class JobWorker(QObject):
    message = Signal(str)
    failed = Signal(str)
    finished = Signal()

    def __init__(
        self,
        job: str,
        request: DownloadRequest | None = None,
    ):
        super().__init__()
        self.job = job
        self.request = request
        self.can_retry = False

    @Slot()
    def run(self) -> None:
        try:
            if self.job == "download_ytdlp":
                download_ytdlp(self.message.emit)
            elif self.job == "download_ffmpeg":
                download_ffmpeg(self.message.emit)
            elif self.job == "download_deno":
                download_deno(self.message.emit)
            elif self.job == "download":
                if not self.request:
                    raise RuntimeError("Не переданы параметры скачивания.")
                download_media(self.request, self.message.emit)
            else:
                raise RuntimeError(f"Неизвестная задача: {self.job}")
            self.finished.emit()
        except Exception as exc:
            self.can_retry = isinstance(exc, FormatsExhausted)
            details = "".join(traceback.format_exception_only(type(exc), exc)).strip()
            self.failed.emit(details)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings: AppSettings = load_settings()
        self.thread: QThread | None = None
        self.worker: JobWorker | None = None
        self.batch_active = False
        self.title_process = None
        self.titles = {}
        self.states = {}
        self.urls = []

        self.setWindowTitle(APP_NAME)
        self.resize(540, 610)
        self._build_ui()
        self._refresh_status()
        QTimer.singleShot(0, self._check_tools_on_start)

    def _build_ui(self) -> None:
        tabs = QTabWidget()
        tabs.setStyleSheet("""
            QTabBar::tab { padding: 8px 16px; font-size: 15px; border: 0; border-bottom: 3px solid transparent; }
            QTabBar::tab:selected { font-weight: bold; border-bottom: 3px solid #2878d8; }
            QLabel[heading="true"] { font-size: 19px; font-weight: bold; }
            QProgressBar {
                background: #e8eef5; border: 1px solid #8b9db2; border-radius: 5px;
                text-align: center; color: #10253a; font-weight: bold;
            }
            QProgressBar::chunk { background: #78baff; border-radius: 4px; }
            QProgressBar#conversion::chunk { background: #73d4ac; }
        """)
        self.setCentralWidget(tabs)
        main, settings = QWidget(), QWidget()
        tabs.addTab(main, "Основная")
        tabs.addTab(settings, "Настройки")
        page = QVBoxLayout(main)
        options = QVBoxLayout(settings)
        for layout in (page, options):
            layout.setContentsMargins(18, 16, 18, 16)
            layout.setSpacing(10)

        page.addWidget(self._heading("Ссылки на видео"))
        self.url_input = QPlainTextEdit()
        self.url_input.setPlaceholderText("Вставьте ссылки — по одной на строку")
        self.url_input.setMaximumHeight(85)
        page.addWidget(self.url_input)
        self.input_timer = QTimer(self)
        self.input_timer.setSingleShot(True)
        self.input_timer.setInterval(400)
        self.input_timer.timeout.connect(self._sync_urls)
        self.url_input.textChanged.connect(self.input_timer.start)
        self.queue_label = self._heading("Очередь · 0")
        page.addWidget(self.queue_label)
        self.rows = QTreeWidget()
        self.rows.setHeaderLabels(["Название", "Состояние"])
        self.rows.setRootIsDecorated(False)
        self.rows.header().setStretchLastSection(False)
        self.rows.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.rows.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        page.addWidget(self.rows, 1)
        self.download_button = QToolButton()
        self.download_button.setText("Скачать видео")
        self.download_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.download_button.setStyleSheet("QToolButton {background:#1467c5;color:white;padding:8px 20px 8px 12px;border-radius:4px;} QToolButton:disabled {background:#66788b;}")
        menu = QMenu(self.download_button)
        for mode, label in (("audio","Скачать MP3"),("thumbnail","Скачать обложку"),("subtitles","Скачать русские субтитры")):
            menu.addAction(label).triggered.connect(lambda checked=False, m=mode: self.download_clicked(m))
        self.download_button.setMenu(menu)
        self.download_button.clicked.connect(lambda: self.download_clicked("video"))
        page.addWidget(self.download_button, 0, Qt.AlignmentFlag.AlignLeft)
        page.addWidget(self._heading("Общий прогресс"))
        self.progress = QProgressBar()
        self.progress.setValue(0)
        self.progress.setFixedHeight(25)
        self.progress.setFormat("Скачивание · %p%")
        page.addWidget(self.progress)
        self.conversion = QProgressBar()
        self.conversion.setObjectName("conversion")
        self.conversion.setFixedHeight(25)
        self.conversion.setValue(0)
        self.conversion.setFormat("Перекодирование в MP4 · %p%")
        page.addWidget(self.conversion)
        self.conversion.hide()
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(145)
        self._disclosure(page, "Журнал работы", self.log)

        self.folder = QLineEdit(self.settings.download_dir)
        self.folder.setReadOnly(True)
        self._field(options, "Папка скачивания", self.folder, self.choose_download_dir)
        self.quality_combo = QComboBox()
        values = sorted({360, 480, 720, 1080, 1440, 2160, self.settings.max_height} - {0})
        for value in values:
            self.quality_combo.addItem(f"До {value}p", value)
        self.quality_combo.addItem("Без ограничения", 0)
        self.quality_combo.setCurrentIndex(self.quality_combo.findData(self.settings.max_height))
        options.addWidget(self._heading("Максимальное качество"))
        options.addWidget(self.quality_combo)
        self.quality_combo.currentIndexChanged.connect(self._save_ui_to_settings)
        self.cookies = QLineEdit(self.settings.cookies_file)
        self.cookies.setPlaceholderText("Файл не выбран")
        self.cookies.setClearButtonEnabled(True)
        self._field(options, "Файл cookies", self.cookies, self.choose_cookies)
        self.cookies.editingFinished.connect(self._save_ui_to_settings)
        self.convert = QCheckBox("Перекодировать в MP4")
        self.convert.setChecked(self.settings.convert_video_to_mp4)
        self.convert.toggled.connect(self._save_ui_to_settings)
        options.addWidget(self.convert)
        tools = QWidget()
        box = QVBoxLayout(tools)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        box.addWidget(self.status_label)
        self.tools_buttons = []
        for name, action in (("yt-dlp",self.update_ytdlp_clicked),("FFmpeg",self.download_ffmpeg_clicked),("Deno",self.download_deno_clicked)):
            btn = QPushButton(f"Проверить / скачать {name}")
            btn.clicked.connect(action)
            box.addWidget(btn)
            self.tools_buttons.append(btn)
        self._disclosure(options, "Служебные компоненты", tools)
        options.addStretch()
        self.options_page = settings

    def _heading(self, text):
        label = QLabel(text)
        label.setProperty("heading", True)
        return label

    def _field(self, layout, label, field, slot):
        layout.addWidget(self._heading(label))
        row = QHBoxLayout()
        row.addWidget(field)
        button = QPushButton("Обзор…")
        button.clicked.connect(slot)
        row.addWidget(button)
        layout.addLayout(row)

    def _disclosure(self, layout, label, widget):
        button = QToolButton()
        button.setText(label)
        button.setStyleSheet("QToolButton { border: 0; padding: 4px 0; font-size: 15px; font-weight: bold; }")
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.setArrowType(Qt.ArrowType.RightArrow)
        button.setCheckable(True)
        widget.hide()
        button.toggled.connect(widget.setVisible)
        button.toggled.connect(lambda on: button.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow))
        layout.addWidget(button)
        layout.addWidget(widget)

    def _save_ui_to_settings(self):
        self.settings.download_dir = self.folder.text()
        self.settings.max_height = self.quality_combo.currentData()
        self.settings.cookies_file = self.cookies.text().strip()
        self.settings.convert_video_to_mp4 = self.convert.isChecked()
        save_settings(self.settings)

    def choose_download_dir(self):
        folder = QFileDialog.getExistingDirectory(self, "Папка скачивания", self.folder.text())
        if folder:
            self.folder.setText(folder)
            self._save_ui_to_settings()

    def choose_cookies(self):
        path, _ = QFileDialog.getOpenFileName(self, "Файл cookies", self.cookies.text(), "Текстовые файлы (*.txt);;Все файлы (*)")
        if path:
            self.cookies.setText(path)
            self._save_ui_to_settings()

    def _refresh_status(self):
        parts = [f"{name} — {'найден' if present else 'не найден'}" for name, present in
                 (("yt-dlp", YTDLP_EXE_PATH.exists()), ("FFmpeg", find_ffmpeg_location()), ("Deno", find_deno_path()))]
        self.status_label.setText("   ".join(parts))

    def _sync_urls(self):
        urls = list(dict.fromkeys(s.strip() for s in self.url_input.toPlainText().splitlines() if s.strip()))
        self.urls = urls
        self.rows.clear()
        self.items = {}
        for url in urls:
            item = QTreeWidgetItem([self.titles.get(url) or url, self.states.get(url, "В очереди")])
            item.setToolTip(0, url)
            self.rows.addTopLevelItem(item)
            self.items[url] = item
        self.queue_label.setText(f"Очередь · {len(urls)}")
        self._next_title()

    def _next_title(self):
        if self.title_process or self.batch_active or self.thread or not YTDLP_EXE_PATH.is_file():
            return
        url = next((u for u in self.urls if u not in self.titles and u.startswith(("https://","http://"))), None)
        if not url:
            return
        self.titles[url] = ""
        try:
            cmd = title_command(url, self.cookies.text().strip())
        except Exception as exc:
            self.log.appendPlainText(str(exc))
            QTimer.singleShot(0, self._next_title)
            return
        proc = QProcess(self)
        self.title_process = proc
        self.title_url = url
        def finished(*args):
            if self.title_process is not proc:
                return
            value = bytes(proc.readAllStandardOutput()).decode("utf-8","replace").strip()
            if proc.exitCode() == 0 and value:
                self.titles[url] = value.splitlines()[-1]
                if url in self.items:
                    self.items[url].setText(0, self.titles[url])
            if not self.titles.get(url):
                self.log.appendPlainText(f"Название получить не удалось: {url}")
            self.title_process = None
            proc.deleteLater()
            self._next_title()
        proc.finished.connect(finished)
        proc.errorOccurred.connect(lambda error: finished() if error == QProcess.ProcessError.FailedToStart else None)
        timeout = QTimer(proc)
        timeout.setSingleShot(True)
        timeout.timeout.connect(proc.kill)
        timeout.start(30000)
        proc.start(cmd[0], cmd[1:])

    def _state(self, url, value):
        self.states[url] = value
        self.items[url].setText(1, value)

    def download_clicked(self, mode):
        if self.thread or self.batch_active:
            return
        self.input_timer.stop()
        self._sync_urls()
        if not self.urls or any(not u.startswith(("http://","https://")) for u in self.urls):
            QMessageBox.warning(self, "Ссылки", "Введите по одной ссылке HTTP или HTTPS на строку.")
            return
        self._save_ui_to_settings()
        if self.title_process:
            proc, self.title_process = self.title_process, None
            self.titles.pop(self.title_url, None)
            proc.kill()
            proc.waitForFinished(2000)
            proc.deleteLater()
        self.pending = [DownloadRequest(url, mode, Path(self.settings.download_dir), self.settings.max_height,
                        self.settings.cookies_file, self.settings.convert_video_to_mp4) for url in self.urls]
        self.batch_active = True
        self.retry_requests = []
        self.total = len(self.pending)
        self.completed = 0
        self.progress.setValue(0)
        for url in self.urls:
            self._state(url, "В очереди")
        self._set_busy(True)
        self._advance()

    def _advance(self):
        if not self.pending:
            retries, self.retry_requests = self.retry_requests, []
            for req in retries:
                title = self.titles.get(req.url) or req.url
                if QMessageBox.question(self, "Повторить без ограничения качества?",
                    f"{title}\n\nНе удалось скачать видео до {req.max_height}p. Повторить без ограничения качества для этого ролика?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
                    self.pending.append(replace(req, max_height=0))
                    self.total += 1
            if self.pending:
                self.progress.setValue(self.completed * 100 // self.total)
        if not self.pending:
            self.batch_active = False
            self.progress.setValue(100)
            errors = sum(self.states.get(u) == "Ошибка" for u in self.urls)
            self.progress.setFormat(f"Обработка завершена · успешно {len(self.urls)-errors} из {len(self.urls)}")
            self._set_busy(False)
            self._next_title()
            return
        req = self.pending.pop(0)
        self.conversion.hide()
        self.conversion.setValue(0)
        self.progress.setFormat(f"Скачивание · {self.completed + 1} из {self.total} · %p%")
        self._state(req.url, "Скачивание…")
        self.log.appendPlainText(self.titles.get(req.url) or req.url)
        self._start_worker(JobWorker("download", request=req))

    def _set_busy(self, busy):
        for widget in (self.download_button, self.url_input, self.options_page):
            widget.setEnabled(not busy)

    def _append_log(self, text):
        if text.startswith(PROGRESS_PREFIX):
            payload = text[len(PROGRESS_PREFIX):]
            raw, _, label = payload.partition(":")
            percent = int(raw)
            if self.batch_active and self.worker and self.worker.request:
                self._state(self.worker.request.url, f"{label} · {percent}%")
                if label == "Перекодирование MP4":
                    self.conversion.setValue(percent)
                    self.conversion.setVisible(percent < 100)
                    self.progress.setValue((self.completed * 100 + 99) // self.total)
                    return
                self.progress.setValue((self.completed * 100 + min(percent, 99)) // self.total)
                self.progress.setFormat(f"Скачивание · {self.completed + 1} из {self.total} · %p%")
            else:
                if label == "Распаковка FFmpeg":
                    self.progress.setRange(0, 0)
                    self.progress.setFormat(label)
                else:
                    self.progress.setRange(0, 100)
                    self.progress.setFormat(f"{label} · %p%")
                    self.progress.setValue(min(percent, 99))
            return
        self.log.appendPlainText(text)

    def _worker_failed(self, error):
        self.log.appendPlainText(f"Ошибка: {error}")
        if self.batch_active:
            req = self.worker.request
            self.conversion.hide()
            self._state(req.url, "Ошибка")
            self.items[req.url].setToolTip(1, error)
            if req.mode == "video" and req.max_height and self.worker.can_retry:
                self.retry_requests.append(req)
        else:
            self.progress.setRange(0, 100)
            self.progress.setValue(0)
            self.progress.setFormat("Ошибка")
            QMessageBox.warning(self, "Ошибка", error)

    def _worker_finished(self):
        if self.batch_active:
            req = self.worker.request
            self.conversion.hide()
            self._state(req.url, "Готово")
        else:
            self.progress.setRange(0, 100)
            self.progress.setValue(100)
            self.progress.setFormat("Готово · %p%")
        self.log.appendPlainText("Задача завершена.")

    def _thread_finished(self):
        job = self.worker.job
        self.thread.deleteLater()
        self.thread = None
        self.worker = None
        if self.batch_active:
            self.completed += 1
            self._advance()
        else:
            self._set_busy(False)
            self._refresh_status()
            if job.startswith("download_"):
                self._check_tools_on_start()
            self._next_title()

    def closeEvent(self, event):
        if self.thread or self.batch_active:
            QMessageBox.information(self, "ClipSave", "Дождитесь окончания текущей задачи.")
            event.ignore()
            return
        if self.title_process:
            proc, self.title_process = self.title_process, None
            self.titles.pop(self.title_url, None)
            proc.kill()
            proc.waitForFinished(2000)
        super().closeEvent(event)


    def _check_tools_on_start(self) -> None:
        if not YTDLP_EXE_PATH.exists():
            answer = QMessageBox.question(
                self,
                "yt-dlp.exe не найден",
                "Рядом с приложением нет yt-dlp.exe. Скачать его автоматически с официального GitHub-релиза?",
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._start_worker(JobWorker("download_ytdlp"))
                return
        else:
            try:
                status = check_status()
            except Exception:
                status = None

            if status and status.update_available:
                answer = QMessageBox.question(
                    self,
                    "Доступно обновление yt-dlp.exe",
                    f"Локальная версия: {status.local_version}\nНовая версия: {status.latest_version}\n\nОбновить сейчас?",
                )
                if answer == QMessageBox.StandardButton.Yes:
                    self._start_worker(JobWorker("download_ytdlp"))
                    return

        if not find_ffmpeg_location():
            answer = QMessageBox.question(
                self,
                "ffmpeg.exe не найден",
                "FFmpeg нужен для MP3 и склейки видео+аудио. Скачать его автоматически?",
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._start_worker(JobWorker("download_ffmpeg"))
                return

        if not find_deno_path():
            answer = QMessageBox.question(
                self,
                "deno.exe не найден",
                "Deno нужен yt-dlp для корректной работы с YouTube JavaScript-задачами. Скачать его автоматически?",
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._start_worker(JobWorker("download_deno"))

    def _start_worker(self, worker: JobWorker) -> None:
        if self.thread is not None:
            QMessageBox.warning(self, "Задача уже выполняется", "Дождись завершения текущей задачи.")
            return

        if not self.batch_active:
            self.progress.setRange(0, 0)
            self.progress.setFormat("Подготовка…")
        self.thread = QThread(self)
        self.worker = worker
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.message.connect(self._append_log)
        self.worker.failed.connect(self._worker_failed)
        self.worker.finished.connect(self._worker_finished)
        self.worker.failed.connect(self.worker.deleteLater)
        self.worker.finished.connect(self.worker.deleteLater)
        self.worker.failed.connect(self.thread.quit)
        self.worker.finished.connect(self.thread.quit)
        self.thread.finished.connect(self._thread_finished)
        self._set_busy(True)
        self.thread.start()

    def download_ffmpeg_clicked(self) -> None:
        status = check_ffmpeg_status()
        if status.error:
            QMessageBox.warning(self, "Не удалось проверить обновление FFmpeg", status.error)
            return

        if not status.exists:
            self._start_worker(JobWorker("download_ffmpeg"))
            return

        if status.update_available:
            answer = QMessageBox.question(
                self,
                "Обновить ffmpeg.exe?",
                f"Локальная версия: {status.local_version or 'неизвестно'}\n"
                f"Новая версия: {status.latest_version or 'неизвестно'}\n"
                f"Папка: {status.location}\n\n"
                "Скачать и заменить локальный ffmpeg.exe?",
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._start_worker(JobWorker("download_ffmpeg"))
            return

        QMessageBox.information(
            self,
            "ffmpeg.exe актуален",
            f"Текущая версия: {status.local_version or 'неизвестно'}\nПапка: {status.location}",
        )

    def download_deno_clicked(self) -> None:
        status = check_deno_status()
        if status.error:
            QMessageBox.warning(self, "Не удалось проверить обновление Deno", status.error)
            return

        if not status.exists:
            self._start_worker(JobWorker("download_deno"))
            return

        if status.update_available:
            answer = QMessageBox.question(
                self,
                "Обновить deno.exe?",
                f"Локальная версия: {status.local_version or 'неизвестно'}\n"
                f"Новая версия: {status.latest_version or 'неизвестно'}\n"
                f"Файл: {status.location}\n\n"
                "Скачать и заменить локальный deno.exe?",
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._start_worker(JobWorker("download_deno"))
            return

        QMessageBox.information(
            self,
            "deno.exe актуален",
            f"Текущая версия: {status.local_version or 'неизвестно'}\nФайл: {status.location}",
        )

    def update_ytdlp_clicked(self) -> None:
        if not YTDLP_EXE_PATH.exists():
            self._start_worker(JobWorker("download_ytdlp"))
            return

        status = check_status()
        if status.error:
            QMessageBox.warning(self, "Не удалось проверить обновление", status.error)
            return

        if status.update_available:
            answer = QMessageBox.question(
                self,
                "Обновить yt-dlp.exe?",
                f"Локальная версия: {status.local_version}\nНовая версия: {status.latest_version}\n\nОбновить?",
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._start_worker(JobWorker("download_ytdlp"))
        else:
            QMessageBox.information(
                self,
                "yt-dlp.exe актуален",
                f"Текущая версия: {status.local_version or 'неизвестно'}",
            )


def run_app() -> int:
    app = QApplication([])
    app.setApplicationName(APP_NAME)
    window = MainWindow()
    window.show()
    return app.exec()
