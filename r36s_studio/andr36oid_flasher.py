# Copyright (c) 2026 Aretro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Outil officiel d'installation d'andr36oid (« andr36oid SD Flasher »,
`andr36oid/andr36oid_sdflasher`, GPL-3.0), téléchargé et ouvert par
R36S Studio (2026-12-28).

andr36oid ne s'installe plus correctement par un simple flash d'image :
depuis sa mise en page « Project Treble », c'est son outil qui partage la
carte entre Android et EASYROMS, choisit le profil d'écran de la console
(ou le `.dtb` d'origine de la console) et relit ce qu'il écrit. R36S
Studio ne refait pas ce travail : il télécharge la version portable
Windows de la dernière release GitHub, vérifie sa SHA-256 (`digest` de
GitHub, jamais de fichier non vérifié), la décompresse dans `tools_dir()`
(hors de Documents sous Windows) et l'ouvre. L'outil demande lui-même
l'élévation (UAC) et ses propres confirmations avant d'écrire : R36S
Studio n'écrit rien sur la carte dans ce parcours.

Rien n'est embarqué dans le paquet de R36S Studio (licence GPL-3.0 de
l'outil, CLAUDE.md §5 Licences) : téléchargé à la demande seulement.

Nom des fichiers relevé sur la vraie release v1.1.1 (API GitHub,
2026-12-28) : `andr36oid-sdflasher-v<version>-windows-<amd64|arm64>-portable.zip`
(`x64` dans la v1.0.4, accepté aussi),
contenant `andr36oid-sdflasher.exe`, `andr36oid-sdflasher-helper.exe`,
`opengl32.dll` et `licenses/`.

Aucune dépendance à PySide6 : se teste seul."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath
from typing import Callable, Optional

from r36s_studio.consoles_diverses.telechargement import Telechargement

REPO = "andr36oid/andr36oid_sdflasher"
RELEASES_URL = "https://github.com/andr36oid/andr36oid_sdflasher/releases"
EXE_NAME = "andr36oid-sdflasher.exe"
TOOLS_DIR_NAME = "Outils"
TOOL_DIR_NAME = "andr36oid SD Flasher"
_ZIP_SUFFIX = ".zip"


class FlasherToolError(Exception):
    """Archive de l'outil inutilisable ou outil impossible à ouvrir."""


def asset_pattern(system: Optional[str] = None, machine: Optional[str] = None) -> Optional[str]:
    """Motif du fichier à télécharger pour cet ordinateur, ou None quand
    l'outil n'est pas proposé ici en un bouton (macOS, Linux : lien vers la
    page des versions, comme avant). Version portable seulement : rien à
    installer sur Windows."""
    system = system if system is not None else platform.system()
    if system != "Windows":
        return None
    machine = (machine if machine is not None else platform.machine()).lower()
    # `amd64` depuis la v1.1 (vraie release v1.1.1 lue sur l'API GitHub le
    # 2026-12-28), `x64` dans le build.yml de la v1.0.4 : les deux acceptés.
    arch = "arm64" if machine in ("arm64", "aarch64") else "(?:amd64|x64)"
    return rf"^andr36oid-sdflasher-v\d+\.\d+\.\d+-windows-{arch}-portable\.zip$"


def telechargement(system: Optional[str] = None, machine: Optional[str] = None) -> Optional[Telechargement]:
    """Ce que le bouton télécharge : dernière release, `.zip` accepté
    (`outil_zip`), SHA-256 du `digest` GitHub exigée, aucune somme de repli.
    None quand l'outil n'est pas proposé sur cet ordinateur."""
    pattern = asset_pattern(system, machine)
    if pattern is None:
        return None
    return Telechargement(
        depot=REPO,
        motif_fichier=pattern,
        url_directe=None,
        sha256_connus=(),
        exiger_sha256=True,
        outil_zip=True,
    )


def tools_dir(documents_root: Optional[Path] = None) -> Path:
    """Dossier de l'outil. Sous Windows : `%LOCALAPPDATA%\\R36S Studio\\Outils\\
    andr36oid SD Flasher`, hors de Documents -- premier essai du 2026-12-28 :
    l'outil range ses téléchargements à côté de son exe, et dans Documents
    Windows lui a refusé deux renommages (« Accès refusé », protection
    anti-rançongiciel de l'antivirus sur Documents). Ailleurs, ou sans
    LOCALAPPDATA : `~/Documents/R36S Studio/Outils/...` comme avant.
    `documents_root` (tests) force le dossier de base."""
    if documents_root is not None:
        root = documents_root
    else:
        local = os.environ.get("LOCALAPPDATA") if platform.system() == "Windows" else None
        root = Path(local) / "R36S Studio" if local else Path.home() / "Documents" / "R36S Studio"
    return root / TOOLS_DIR_NAME / TOOL_DIR_NAME


def _safe_member_path(name: str) -> Optional[PurePosixPath]:
    """Chemin relatif sûr d'un fichier de l'archive, None pour un dossier.
    Refuse tout chemin absolu, lecteur Windows ou remontée `..`."""
    normalized = name.replace("\\", "/")
    if normalized.endswith("/"):
        return None
    path = PurePosixPath(normalized)
    if not path.parts or path.is_absolute() or ":" in path.parts[0]:
        raise FlasherToolError(f"chemin refusé dans l'archive : {name}")
    if any(part in ("", ".", "..") for part in path.parts):
        raise FlasherToolError(f"chemin refusé dans l'archive : {name}")
    return path


def extract(zip_path: Path, destination_root: Optional[Path] = None) -> Path:
    """Décompresse l'archive portable dans un dossier à son nom (ex.
    `.../andr36oid SD Flasher/andr36oid-sdflasher-v1.0.4-windows-x64-portable`)
    et renvoie le chemin de `andr36oid-sdflasher.exe`. Une version déjà
    décompressée (exe présent) est réutilisée. Décompression dans un dossier
    temporaire voisin, renommé à la fin : jamais un dossier à moitié rempli
    sous le nom définitif."""
    zip_path = Path(zip_path)
    root = destination_root if destination_root is not None else tools_dir()
    name = zip_path.name[: -len(_ZIP_SUFFIX)] if zip_path.name.lower().endswith(_ZIP_SUFFIX) else zip_path.stem
    target = root / name
    exe = target / EXE_NAME
    if exe.is_file():
        return exe
    partial = root / (name + ".incomplet")
    try:
        if partial.exists():
            shutil.rmtree(partial)
        partial.mkdir(parents=True)
        with zipfile.ZipFile(zip_path) as archive:
            members = [(info, _safe_member_path(info.filename)) for info in archive.infolist()]
            if not any(path is not None and path.as_posix() == EXE_NAME for _, path in members):
                raise FlasherToolError(f"{EXE_NAME} absent de l'archive")
            for info, path in members:
                if path is None:
                    continue
                out = partial.joinpath(*path.parts)
                out.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source, open(out, "wb") as sink:
                    shutil.copyfileobj(source, sink, 1024 * 1024)
        if target.exists():
            shutil.rmtree(target)
        partial.rename(target)
    except zipfile.BadZipFile as exc:
        raise FlasherToolError(f"archive illisible : {exc}") from exc
    finally:
        if partial.exists():
            shutil.rmtree(partial, ignore_errors=True)
    return exe


def launch(exe: Path, popen: Optional[Callable[..., object]] = None) -> None:
    """Ouvre l'outil, détaché de R36S Studio et à privilèges normaux : il
    demande lui-même l'élévation (UAC) au moment d'écrire."""
    exe = Path(exe)
    if not exe.is_file():
        raise FlasherToolError(f"{exe} introuvable")
    kwargs = {"cwd": str(exe.parent), "close_fds": True}
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    else:
        kwargs["start_new_session"] = True
    try:
        (popen or subprocess.Popen)([str(exe)], **kwargs)
    except OSError as exc:
        raise FlasherToolError(f"ouverture impossible : {exc}") from exc


def prepare_and_launch(zip_path: Path, destination_root: Optional[Path] = None, popen=None) -> Path:
    """Décompresse puis ouvre l'outil ; renvoie le dossier de l'outil."""
    exe = extract(zip_path, destination_root)
    launch(exe, popen=popen)
    return exe.parent


__all__ = [
    "EXE_NAME",
    "FlasherToolError",
    "RELEASES_URL",
    "REPO",
    "asset_pattern",
    "extract",
    "launch",
    "prepare_and_launch",
    "telechargement",
    "tools_dir",
]
