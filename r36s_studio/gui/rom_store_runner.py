# Copyright (c) 2026 Aretro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Thread Qt de l'outil « Installer R36S ROM STORE » (`rom_store.py`) :
le téléchargement de l'installateur (réseau) ne tourne jamais dans le
thread principal (§5 Threads). La copie sur la carte, elle, passe ensuite
par le job `copy_games` habituel (`PartitionJobRunner`)."""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal

from r36s_studio import rom_store


class RomStorePrepareRunner(QThread):
    finished_prepare = Signal(bool, str, str)  # ok, dossier préparé, détail d'erreur

    def run(self) -> None:
        try:
            root = rom_store.prepare()
        except rom_store.RomStoreChecksumMismatch as exc:
            self.finished_prepare.emit(False, "", f"CHECKSUM : {exc}")
            return
        except Exception as exc:  # réseau, disque : jamais de plantage, message dans le journal
            self.finished_prepare.emit(False, "", f"{type(exc).__name__} : {exc}")
            return
        self.finished_prepare.emit(True, str(root), "")
