"""Entrada gráfica. A CLI só importa este módulo ao receber --gui."""
import os
import sys

from core.exceptions import AssistenteError
from environment.gui import platform_report


def launch(paths, options):
    report = platform_report(probe=True)
    if "erro" in report:
        details = (f"{name}: {value}" for name, value in report.get("tentativas", {}).items())
        raise AssistenteError("\n".join((report["erro"], *details)))
    os.environ["QT_QPA_PLATFORM"] = report["plataforma"]

    from PySide6.QtWidgets import QApplication

    from .controller import Controller
    from .main_window import MainWindow
    from .theme import theme

    app = QApplication([sys.argv[0]])
    app.setApplicationName("Assistente IA")
    controller = Controller(paths, options)
    try:
        window = MainWindow(controller, theme(app))
        window.show()
        return app.exec()
    finally:
        controller.shutdown()
        controller.thread.wait()
