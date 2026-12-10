from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from xiaoyu_gis.ui.splash_screen import SplashScreen
from xiaoyu_gis.ui.styles import APP_STYLE


class DatabaseInitializer(QThread):
    completed = Signal(object, object, str)

    def run(self) -> None:
        try:
            from xiaoyu_gis.database import Database

            database = Database()
            database.initialize()
            from xiaoyu_gis.ui.main_window import MainWindow

            self.completed.emit(database, MainWindow, "")
        except Exception as exc:
            self.completed.emit(None, None, str(exc))


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("小鱼智能")
    app.setOrganizationName("小鱼智能")
    icon_path = Path(__file__).resolve().parent / "resources" / "xiaoyu_gis_icon.ico"
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))
    app.setStyleSheet(APP_STYLE)
    splash = SplashScreen()
    splash.show()
    initializer = DatabaseInitializer()
    window_holder: dict[str, object] = {}
    startup_cancelled = False

    def cancel_startup() -> None:
        nonlocal startup_cancelled
        startup_cancelled = True
        initializer.requestInterruption()
        app.quit()

    def finish_initialization(database, window_type, error: str) -> None:
        if startup_cancelled:
            return
        if error:
            splash.close()
            QMessageBox.critical(None, "启动失败", f"应用启动时遇到问题：\n{error}")
            app.exit(1)
            return
        try:
            window = window_type(database)
            window_holder["main"] = window
            window.show()
            splash.finish_startup(window)
        except Exception as exc:
            splash.close()
            QMessageBox.critical(None, "启动失败", f"应用启动时遇到问题：\n{exc}")
            app.exit(1)

    splash.startup_cancelled.connect(cancel_startup)
    initializer.completed.connect(finish_initialization)
    initializer.start()
    result = app.exec()
    if initializer.isRunning():
        initializer.wait()
    return result


if __name__ == "__main__":
    raise SystemExit(main())
