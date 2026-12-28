# Copyright (c) 2026 Aretro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Décompression et ouverture de l'outil officiel d'andr36oid hors du
thread Qt principal (§5 Threads) : `andr36oid_flasher.prepare_and_launch`."""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal

from r36s_studio import andr36oid_flasher


class FlasherToolLaunchRunner(QThread):
    error = Signal(str, str)  # code, détail
    launched = Signal(str)  # dossier de l'outil

    def __init__(self, zip_path: str, parent=None, popen=None):
        super().__init__(parent)
        self._zip_path = zip_path
        self._popen = popen

    def run(self) -> None:
        try:
            folder = andr36oid_flasher.prepare_and_launch(self._zip_path, popen=self._popen)
        except andr36oid_flasher.FlasherToolError as exc:
            self.error.emit("FLASHER_TOOL_FAILED", str(exc))
            return
        except Exception as exc:  # filet -- jamais d'exception qui traverse le thread
            self.error.emit("FLASHER_TOOL_FAILED", str(exc))
            return
        self.launched.emit(str(folder))
