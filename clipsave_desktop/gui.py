from __future__ import annotations

import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal, Slot, Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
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

from .app_paths import APP_NAME, COOKIES_PATH, DENO_EXE_PATH, RULES_PATH, YTDLP_EXE_PATH
from .downloader import DownloadRequest, analyze_url, download_media
from .settings import AppSettings, load_settings, save_settings
from .ytdlp_manager import check_deno_status, check_ffmpeg_status, check_status, download_deno, download_ffmpeg, download_ytdlp, find_deno_path, find_ffmpeg_location


class JobWorker(QObject):
    message = Signal(str)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, job: str, request: DownloadRequest | None = None, url: str | None = None, use_cookies: bool = True):
        super().__init__()
        self.job = job
        self.request = request
        self.url = url
        self.use_cookies = use_cookies

    @Slot()
    def run(self) -> None:
        try:
            if self.job == "download_ytdlp":
                download_ytdlp(self.message.emit)
            elif self.job == "download_ffmpeg":
                download_ffmpeg(self.message.emit)
            elif self.job == "download_deno":
                download_deno(self.message.emit)
            elif self.job == "analyze":
                if not self.url:
                    raise RuntimeError("Не указана ссылка.")
                analyze_url(self.url, self.use_cookies, self.message.emit)
            elif self.job == "download":
                if not self.request:
                    raise RuntimeError("Не переданы параметры скачивания.")
                download_media(self.request, self.message.emit)
            else:
                raise RuntimeError(f"Неизвестная задача: {self.job}")
            self.finished.emit()
        except Exception as exc:
            details = "".join(traceback.format_exception_only(type(exc), exc)).strip()
            self.failed.emit(details)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings: AppSettings = load_settings()
        self.thread: QThread | None = None
        self.worker: JobWorker | None = None

        self.setWindowTitle(APP_NAME)
        self.resize(900, 640)
        self._build_ui()
        self._load_state_to_ui()
        self._refresh_status()
        self._check_tools_on_start()

    def _build_ui(self) -> None:
        root = QWidget(self)
        layout = QVBoxLayout(root)

        header = QLabel("ClipSave Desktop")
        header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.setStyleSheet("font-size: 22px; font-weight: 700; margin: 8px 0;")
        layout.addWidget(header)

        url_box = QGroupBox("Ссылка")
        url_layout = QGridLayout(url_box)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Вставь ссылку на видео")
        self.analyze_button = QPushButton("Анализировать")
        self.analyze_button.clicked.connect(self.analyze_clicked)
        url_layout.addWidget(self.url_input, 0, 0)
        url_layout.addWidget(self.analyze_button, 0, 1)
        layout.addWidget(url_box)

        settings_box = QGroupBox("Настройки")
        settings_layout = QGridLayout(settings_box)

        self.download_dir_input = QLineEdit()
        self.browse_button = QPushButton("Выбрать папку")
        self.browse_button.clicked.connect(self.choose_download_dir)

        self.quality_combo = QComboBox()
        self.quality_combo.addItem("Без ограничения", 0)
        self.quality_combo.addItem("720p", 720)
        self.quality_combo.addItem("1080p", 1080)
        self.quality_combo.addItem("1440p", 1440)
        self.quality_combo.addItem("2160p", 2160)

        self.cookies_checkbox = QCheckBox("Использовать cookies.txt рядом с EXE")

        settings_layout.addWidget(QLabel("Папка скачивания:"), 0, 0)
        settings_layout.addWidget(self.download_dir_input, 0, 1)
        settings_layout.addWidget(self.browse_button, 0, 2)
        settings_layout.addWidget(QLabel("Качество видео:"), 1, 0)
        settings_layout.addWidget(self.quality_combo, 1, 1)
        settings_layout.addWidget(self.cookies_checkbox, 2, 1)
        layout.addWidget(settings_box)

        actions = QHBoxLayout()
        self.video_button = QPushButton("Скачать видео")
        self.audio_button = QPushButton("Скачать MP3")
        self.thumb_button = QPushButton("Скачать обложку")
        self.ytdlp_button = QPushButton("Проверить / обновить yt-dlp.exe")
        self.ffmpeg_button = QPushButton("Скачать / переустановить ffmpeg.exe")
        self.deno_button = QPushButton("Скачать / переустановить deno.exe")
        self.video_button.clicked.connect(lambda: self.download_clicked("video"))
        self.audio_button.clicked.connect(lambda: self.download_clicked("audio"))
        self.thumb_button.clicked.connect(lambda: self.download_clicked("thumbnail"))
        self.ytdlp_button.clicked.connect(self.update_ytdlp_clicked)
        self.ffmpeg_button.clicked.connect(self.download_ffmpeg_clicked)
        self.deno_button.clicked.connect(self.download_deno_clicked)
        actions.addWidget(self.video_button)
        actions.addWidget(self.audio_button)
        actions.addWidget(self.thumb_button)
        actions.addWidget(self.ytdlp_button)
        actions.addWidget(self.ffmpeg_button)
        actions.addWidget(self.deno_button)
        layout.addLayout(actions)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("Здесь будет журнал работы...")
        layout.addWidget(self.log, stretch=1)

        self.setCentralWidget(root)

    def _load_state_to_ui(self) -> None:
        self.download_dir_input.setText(self.settings.download_dir)
        self.cookies_checkbox.setChecked(self.settings.use_cookies)
        for index in range(self.quality_combo.count()):
            if self.quality_combo.itemData(index) == self.settings.max_height:
                self.quality_combo.setCurrentIndex(index)
                break

    def _save_ui_to_settings(self) -> None:
        self.settings.download_dir = self.download_dir_input.text().strip()
        self.settings.max_height = int(self.quality_combo.currentData())
        self.settings.use_cookies = self.cookies_checkbox.isChecked()
        save_settings(self.settings)

    def _refresh_status(self) -> None:
        cookies = "найден" if COOKIES_PATH.exists() else "не найден"
        ytdlp = "найден" if YTDLP_EXE_PATH.exists() else "не найден"
        ffmpeg = "найден" if find_ffmpeg_location() else "не найден"
        deno = "найден" if find_deno_path() else "не найден"
        self.status_label.setText(
            f"yt-dlp.exe: {ytdlp} | cookies.txt: {cookies} | ffmpeg: {ffmpeg} | deno: {deno} | правила: {RULES_PATH.name}"
        )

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

    def choose_download_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Выбери папку скачивания", self.download_dir_input.text())
        if folder:
            self.download_dir_input.setText(folder)
            self._save_ui_to_settings()

    def _append_log(self, text: str) -> None:
        self.log.appendPlainText(text)

    def _set_busy(self, busy: bool) -> None:
        for widget in [
            self.analyze_button,
            self.video_button,
            self.audio_button,
            self.thumb_button,
            self.ytdlp_button,
            self.ffmpeg_button,
            self.deno_button,
            self.browse_button,
        ]:
            widget.setEnabled(not busy)
        if busy:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 1)
            self.progress.setValue(0)

    def _start_worker(self, worker: JobWorker) -> None:
        if self.thread is not None:
            QMessageBox.warning(self, "Задача уже выполняется", "Дождись завершения текущей задачи.")
            return

        self.thread = QThread(self)
        self.worker = worker
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.message.connect(self._append_log)
        self.worker.failed.connect(self._worker_failed)
        self.worker.finished.connect(self._worker_finished)
        self.worker.failed.connect(self.thread.quit)
        self.worker.finished.connect(self.thread.quit)
        self.thread.finished.connect(self._thread_finished)
        self._set_busy(True)
        self.thread.start()

    def _worker_failed(self, error: str) -> None:
        self._append_log(f"ОШИБКА: {error}")
        QMessageBox.critical(self, "Ошибка", error)

    def _worker_finished(self) -> None:
        self._append_log("Задача завершена.")

    def _thread_finished(self) -> None:
        finished_job = self.worker.job if self.worker else None
        self.thread = None
        self.worker = None
        self._set_busy(False)
        self._refresh_status()
        if finished_job in {"download_ytdlp", "download_ffmpeg", "download_deno"}:
            self._check_tools_on_start()

    def analyze_clicked(self) -> None:
        url = self.url_input.text().strip()
        if not url:
            QMessageBox.warning(self, "Нет ссылки", "Вставь ссылку на видео.")
            return
        self._save_ui_to_settings()
        self._start_worker(JobWorker("analyze", url=url, use_cookies=self.settings.use_cookies))

    def download_clicked(self, mode: str) -> None:
        url = self.url_input.text().strip()
        if not url:
            QMessageBox.warning(self, "Нет ссылки", "Вставь ссылку на видео.")
            return
        self._save_ui_to_settings()
        request = DownloadRequest(
            url=url,
            mode=mode,
            download_dir=Path(self.settings.download_dir),
            max_height=self.settings.max_height,
            use_cookies=self.settings.use_cookies,
        )
        self._start_worker(JobWorker("download", request=request))

    def download_ffmpeg_clicked(self) -> None:
        status = check_ffmpeg_status()
        if status.exists:
            answer = QMessageBox.question(
                self,
                "Переустановить ffmpeg.exe?",
                f"FFmpeg уже найден: {status.location}\n\nСкачать и заменить локальный ffmpeg.exe?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._start_worker(JobWorker("download_ffmpeg"))

    def download_deno_clicked(self) -> None:
        status = check_deno_status()
        if status.exists:
            answer = QMessageBox.question(
                self,
                "Переустановить deno.exe?",
                f"Deno уже найден: {status.location}\n\nСкачать и заменить локальный deno.exe?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._start_worker(JobWorker("download_deno"))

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
