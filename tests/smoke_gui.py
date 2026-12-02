"""Abre e encerra a GUI do pacote instalado com Qt offscreen e sem modelo."""
import sys
from pathlib import Path
from runpy import run_path
from unittest.mock import patch

from PySide6.QtCore import QTimer
from interfaces.entrypoint import installed
from interfaces.gui import main_window


def smoke(source=None):
    snapshots = []

    class Window(main_window.MainWindow):
        def __init__(self, controller, theme):
            super().__init__(controller, theme)
            controller.done.connect(self.check)
            QTimer.singleShot(7000, self.close)

        def check(self, kind, value):
            if kind == "snapshot":
                snapshots.append(value)
            QTimer.singleShot(0, self.close)

    args = ["--temporary", "--gui"]
    if source:
        args.extend(("--mode", "installed"))
    with patch.object(main_window, "MainWindow", Window), patch.object(sys, "argv", [source or "assistente", *args]):
        try:
            result = run_path(source, run_name="__main__") if source else installed()
        except SystemExit as exc:
            result = exc.code
        if result != 0 or len(snapshots) != 1 or snapshots[0]["model"] is not None:
            raise SystemExit("A GUI não abriu e encerrou no estado esperado.")
    print("GUI abriu e encerrou sem modelo.")


if __name__ == "__main__":
    smoke(str(Path(sys.argv[1]).resolve()) if len(sys.argv) > 1 else None)
