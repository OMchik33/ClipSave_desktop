from __future__ import annotations

import sys

from clipsave_desktop.gui import run_app


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        # Exercise the bundled Qt libraries, platform plugin and main window.
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication
        from clipsave_desktop.gui import MainWindow

        app = QApplication([])
        class StartupTestWindow(MainWindow):
            def _check_tools_on_start(self) -> None:
                pass

        window = StartupTestWindow()
        window.show()
        if sys.platform == "win32":
            if app.platformName() != "windows" or not window.winId():
                raise RuntimeError("Не удалось создать окно Windows.")
        QTimer.singleShot(300, app.quit)
        raise SystemExit(app.exec())
    raise SystemExit(run_app())

