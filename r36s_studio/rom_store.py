# Copyright (c) 2026 Aretro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""R36S ROM STORE (appli communautaire de JammesPark, GPL-3.0, BETA) :
boutique qui s'ouvre dans « Ports » sur la console et installe jeux, BIOS
et thèmes en Wi-Fi. R36S Studio ne fait que déposer son installateur
officiel (`INSTALAR_R36S_ROM_STORE.sh`) dans le dossier `ports` de
l'espace de jeux ; la console télécharge et installe le reste au premier
lancement. Tuto : `docs/tutos/r36s-rom-store.md`.

Fichier épinglé sur l'étiquette de la version, avec sa SHA-256 : jamais de
téléchargement sans empreinte (même règle que les firmwares). Pour suivre
une nouvelle version : changer VERSION, URL et SHA256 ensemble (mêmes
valeurs que `android-app/.../RomStore.kt`).

Aucune dépendance à PySide6 : la préparation se teste seule ; la copie sur
la carte réutilise le job `copy-games` existant (dossier préparé dont la
racine contient `ports/`)."""

from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from r36s_studio.partitions import archives

VERSION = "0.7.3-beta"
FILE_NAME = "INSTALAR_R36S_ROM_STORE.sh"
PROJECT_URL = "https://github.com/JammesPark/R36S-ROM-STORE"
URL = f"https://raw.githubusercontent.com/JammesPark/R36S-ROM-STORE/store-v{VERSION}/{FILE_NAME}"
SHA256 = "55ee2b80753676436bae4069326136368815893fc45163586fb3739c7aac4652"
SIZE_BYTES = 52008
PORTS_DIR = "ports"
_TIMEOUT_S = 30


class RomStoreChecksumMismatch(Exception):
    """Le fichier téléchargé n'a pas l'empreinte attendue : rien n'est gardé."""


def staging_dir(base_dir: Optional[Path] = None) -> Path:
    """Dossier préparé à copier tel quel sur l'espace de jeux (sa racine
    contient `ports/`), dans `~/Documents/R36S Studio/` (§5 Dossiers
    utilisateur), jamais dans `~/.config`."""
    base = base_dir if base_dir is not None else archives.default_archives_dir()
    return base / "R36S ROM STORE" / "a-copier-sur-la-carte"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def prepare(
    base_dir: Optional[Path] = None,
    fetch: Optional[Callable[[str], bytes]] = None,
) -> Path:
    """Télécharge l'installateur (ou garde celui déjà présent s'il a la
    bonne empreinte), le place dans `<staging>/ports/` et renvoie le dossier
    préparé. Lève `RomStoreChecksumMismatch` si l'empreinte diffère (aucun
    fichier laissé), `OSError` pour un problème réseau ou disque."""
    root = staging_dir(base_dir)
    target_dir = root / PORTS_DIR
    target = target_dir / FILE_NAME
    if target.is_file() and _sha256(target.read_bytes()) == SHA256:
        return root
    data = (fetch or _download)(URL)
    if _sha256(data) != SHA256:
        raise RomStoreChecksumMismatch(f"{FILE_NAME} : empreinte différente")
    target_dir.mkdir(parents=True, exist_ok=True)
    part = target.with_name(FILE_NAME + ".part")
    part.write_bytes(data)
    part.replace(target)
    return root


def _download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "R36S-Studio"})
    with urllib.request.urlopen(request, timeout=_TIMEOUT_S) as response:  # noqa: S310 (https fixe)
        return response.read(SIZE_BYTES * 4)
