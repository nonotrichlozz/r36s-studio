# Copyright (c) 2026 Arétro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""« Trier mes téléchargements » (docs/tri-roms.md) : décompresse les jeux
téléchargés (`.zip`/`.7z`) et les range par console, sur la carte par
exemple.

Différence essentielle avec le tri : le dossier Téléchargements contient
aussi les documents de l'utilisateur. **Seul un jeu reconnu avec certitude
est déplacé** ; tout le reste reste exactement à sa place. Parcours du
premier niveau seulement, sans les sous-dossiers.

Une archive à un seul jeu est extraite dans le dossier de sa console, puis
rangée dans `_originaux`. Une archive à plusieurs fichiers (arcade,
documents) n'est jamais touchée. L'annulation est celle de la conversion
(même journal, sous un autre nom)."""

from __future__ import annotations

import os
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Callable, List, Optional

from r36s_studio.doublons.move import (
    MoveFileFailed,
    _check_disk_space,
    _check_writable,
    _move_one_file,
    _unique_destination,
    is_cross_volume_destination,
)
from r36s_studio.doublons.safety import is_filesystem_root, is_whole_user_folder

from .apply import MAX_CONSECUTIVE_FAILURES, ApplyResult, journal_path
from .convert import ConversionFailed, _append_entry, _archive_members, _extract_archive, _safe_member, _set_aside
from .identify import HEADER_READ_SIZE, _ZIP_COMPANION_EXTENSIONS, identify_bytes, identify_file
from .plan import (
    DOWNLOADS_JOURNAL_FILENAME,
    PlannedMove,
    SortCancelled,
    SortPlan,
    SortRootRefused,
    check_destination,
)
from .tables import extension_map, load_firmware_tables

__all__ = ["build_downloads_plan", "apply_downloads", "default_downloads_folder", "EXTRACT_REASON"]

EXTRACT_REASON = "downloads_extract"
_ARCHIVES = (".zip", ".7z")


def default_downloads_folder() -> Optional[Path]:
    for name in ("Downloads", "Téléchargements"):
        folder = Path.home() / name
        if folder.is_dir():
            return folder
    return None


def _game_in_archive(path: Path):
    """(nom interne, taille) de l'unique jeu de l'archive, `None` sinon."""
    try:
        members = _archive_members(path)
    except ConversionFailed:
        return None
    games = [m for m in members if PurePosixPath(m[0]).suffix.lower() not in _ZIP_COMPANION_EXTENSIONS]
    if len(games) != 1 or not _safe_member(games[0][0]):
        return None
    return games[0]


def build_downloads_plan(
    root: str,
    firmware_id: str,
    destination: str,
    on_progress: Optional[Callable[[int], None]] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
) -> SortPlan:
    """Lecture seule. `destination` : le dossier des jeux (souvent la carte),
    obligatoire."""
    table = load_firmware_tables()[firmware_id]
    if is_filesystem_root(root):
        raise SortRootRefused(root, "filesystem_root")
    if is_whole_user_folder(root) and Path(root).resolve() != (default_downloads_folder() or Path()).resolve():
        raise SortRootRefused(root, "user_folder")
    check_destination(destination, table)
    root_path = Path(root).resolve()
    destination_path = Path(destination).resolve()
    plan = SortPlan(root=root_path, firmware_id=firmware_id, destination=destination_path)

    existing = {}
    if destination_path.is_dir():
        existing = {e.name.lower(): e.name for e in os.scandir(destination_path) if e.is_dir()}

    for path in sorted(root_path.iterdir()):
        if should_cancel is not None and should_cancel():
            raise SortCancelled()
        if path.name.startswith(".") or path.is_symlink() or not path.is_file():
            continue
        plan.files_seen += 1
        if on_progress is not None:
            on_progress(plan.files_seen)
        extension = path.suffix.lower()
        size = path.stat().st_size
        reason, detail = "", ""
        if extension in _ARCHIVES:
            game = _game_in_archive(path)
            if game is None:
                continue
            detail, size = game
            inner_extension = PurePosixPath(detail).suffix.lower()
            # Extension seule ici ; l'en-tête est contrôlé après extraction.
            entry = extension_map().get(inner_extension)
            if entry is None:
                continue
            system_id, extension, reason = entry[0], inner_extension, EXTRACT_REASON
        else:
            result = identify_file(path)
            if result.system_id is None:
                continue
            system_id, reason = result.system_id, result.reason
        folder = table.folders.get(system_id)
        if folder is None:
            continue
        accepted = table.accepted_extensions.get(system_id)
        if accepted is not None and extension not in accepted:
            continue
        found = existing.get(folder.lower())
        if found is not None and found != folder:
            plan.left_in_place.append(PlannedMove([path], system_id, "", "folder_case_conflict", folder, size))
            continue
        plan.moves.append(PlannedMove([path], system_id, folder, reason, detail, size))
    return plan


def _extract_game(move: PlannedMove, target: Path) -> None:
    """Extrait le jeu dans un dossier caché de la destination, contrôle son
    en-tête, puis le renomme : jamais de jeu à moitié écrit sur la carte."""
    source = move.members[0]
    workdir = Path(tempfile.mkdtemp(prefix=".r36s_conversion_", dir=target.parent))
    try:
        try:
            _extract_archive(source, workdir)
            extracted = workdir / PurePosixPath(move.detail)
            with open(extracted, "rb") as handle:
                header = handle.read(HEADER_READ_SIZE)
        except (OSError, zipfile.BadZipFile) as exc:
            raise ConversionFailed("io") from exc
        except Exception as exc:  # py7zr, zlib, lzma
            raise ConversionFailed("corrupt") from exc
        if identify_bytes(extracted.suffix.lower(), header).system_id != move.system_id:
            raise ConversionFailed("header_mismatch")
        os.replace(extracted, target)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def apply_downloads(
    plan: SortPlan,
    on_progress: Optional[Callable[[int, int], None]] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
    journal_name: str = DOWNLOADS_JOURNAL_FILENAME,
) -> ApplyResult:
    """`moved_files` = jeux rangés. Jamais d'écrasement."""
    _check_writable(plan.root)
    plan.destination.mkdir(parents=True, exist_ok=True)
    _check_writable(plan.destination)
    _check_disk_space(plan.destination, sum(move.size_bytes for move in plan.moves))
    cross_volume = is_cross_volume_destination(str(plan.root), str(plan.destination))
    journal = journal_path(str(plan.root), journal_name)
    result = ApplyResult()
    failures_in_a_row = 0
    for move in plan.moves:
        if should_cancel is not None and should_cancel():
            result.cancelled = True
            break
        source = move.members[0]
        if not source.exists():
            result.missing_sources.append(source)
            continue
        folder = plan.destination / move.folder
        name = PurePosixPath(move.detail).name if move.reason == EXTRACT_REASON else source.name
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if (folder / name).exists():
                result.skipped_existing.append(move)
                continue
            target = _unique_destination(folder / name)
            if move.reason == EXTRACT_REASON:
                _extract_game(move, target)
                try:
                    original = _set_aside(plan.root, [source])[0][1]
                except ConversionFailed:
                    target.unlink()
                    raise
                _append_entry(journal, source, original, target)
            else:
                # Fichier nu : l'entrée décrit un simple déplacement.
                _move_one_file(source, target, None, cross_volume=cross_volume)
                _append_entry(journal, source, target, target)
        except (ConversionFailed, MoveFileFailed, OSError) as exc:
            result.failures.append((source, getattr(exc, "reason", "io")))
            failures_in_a_row += 1
            if failures_in_a_row >= MAX_CONSECUTIVE_FAILURES:
                result.aborted = True
                break
            continue
        failures_in_a_row = 0
        result.moved_files += 1
        if on_progress is not None:
            on_progress(result.moved_files, len(plan.moves))
    return result
