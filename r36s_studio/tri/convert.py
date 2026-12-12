# Copyright (c) 2026 Arétro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""« Convertir des jeux » (docs/tri-roms.md) : `.7z` → `.zip`, et disques
PlayStation → `.chd`.

**`.7z` → `.zip`.** Un jeu dans un format que le firmware ne lit pas
s'affiche mais ne démarre pas (TreeFrogUI : `picoarch` ne décompresse que
le `.zip`, un `.7z` donne un écran noir). L'analyse s'appuie sur la table des
extensions acceptées par dossier (`tables.py`, `accepted_extensions`) : un
`.7z` est proposé à la conversion sauf si son dossier est connu du firmware
**et** l'accepte (ArkOS, ROCKNIX, EmuELEC : laissé tel quel). Dossier inconnu
ou liste inconnue (TreeFrogUI) : proposé -- un `.zip` est lu partout où un
`.7z` l'est.

Conversion d'une archive : extraction dans un dossier temporaire caché à
côté d'elle (py7zr ; un ROM pèse au plus quelques centaines de Mo, pas
besoin de flux), `.zip` (deflate) écrit dans ce même dossier, puis
**vérifié** -- CRC et taille de chaque fichier comparés à ceux annoncés par
le `.7z`, relecture complète du `.zip` -- et seulement ensuite renommé à
côté de l'original. `SevenZipFile.test()` n'est pas utilisé : il renvoie
`None` même pour une archive corrompue (constaté, py7zr 1.1.4).

**Disques PlayStation → `.chd`.** Dans un dossier `psx` (ou `ps1`, à
n'importe quel niveau du chemin) : `.cue` + ses `.bin`, `.iso`, ou archive
`.zip`/`.7z` contenant un disque (un seul `.cue`, ou un seul `.iso`) sont
convertis en `.chd` par **chdman**, l'outil de MAME, déjà installé sur
l'ordinateur et jamais embarqué (`find_chdman`). Le `.chd` est écrit dans un
dossier temporaire caché, **vérifié** (`chdman verify`), puis renommé à côté
de l'original. Un `.cue` dont une piste manque, ou cité par un `.m3u`
(multi-disques : le `.m3u` pointerait vers un fichier mis de côté), est
laissé tel quel avec la raison.

Dans les deux cas : l'original (tous les fichiers du jeu) part dans
`<dossier>/_originaux/<chemin d'origine>` (jamais supprimé, jamais écrasé),
le journal `_conversion_journal.json` permet d'annuler. Place vérifiée avant
chaque jeu."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from functools import partial
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable, List, Optional, Sequence, Tuple

import py7zr

from r36s_studio.doublons.linked_files import resolve_manifest
from r36s_studio.doublons.move import (
    InsufficientDiskSpace,
    MoveFileFailed,
    _check_disk_space,
    _check_writable,
    _move_one_file,
    _unique_destination,
)
from r36s_studio.doublons.safety import LARGE_FOLDER_FILE_THRESHOLD, is_filesystem_root, is_whole_user_folder
from r36s_studio.doublons.undo import UndoConflict, UndoResult

from .apply import MAX_CONSECUTIVE_FAILURES, ApplyResult, _read_entries, journal_path
from .filter import safe_card_volume
from .plan import (
    CONVERT_JOURNAL_FILENAME,
    ORIGINALS_DIR_NAME,
    PlannedMove,
    SortCancelled,
    SortPlan,
    SortRootRefused,
    TooManyFiles,
    _walk,
)
from .tables import load_firmware_tables

__all__ = [
    "ConversionFailed",
    "ChdmanMissing",
    "CHD_REASON",
    "PS1_FOLDER_NAMES",
    "build_convert_plan",
    "convert_7z_to_zip",
    "convert_disc_to_chd",
    "find_chdman",
    "is_chdman_file_name",
    "set_preferred_chdman",
    "apply_conversion",
    "undo_conversion",
]

# Dossiers de jeux PlayStation : `psx` relevé sur une vraie carte (EASYROMS),
# `ps1` en plus par prudence. Seul le nom sert ici à décider qu'un disque
# est proposé à la conversion -- pas une table de firmware (voir docs).
PS1_FOLDER_NAMES = frozenset({"psx", "ps1"})
# `PlannedMove.reason` d'un jeu à convertir en `.chd` (l'autre est `convert`).
CHD_REASON = "convert_chd"
_ARCHIVE_SUFFIXES = (".zip", ".7z")


class ConversionFailed(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        # "password" | "unsafe_entry" | "empty" | "corrupt" | "verify" | "io" | "zip_exists"
        # | "chd_exists" | "chdman" | "no_disc" | "missing_tracks"
        self.reason = reason


class ChdmanMissing(Exception):
    """`chdman` introuvable sur l'ordinateur : rien n'a été converti."""


class _ConversionCancelled(Exception):
    """Annulation demandée pendant que `chdman` tournait (arrêté, rien laissé)."""


def _in_ps1_folder(path: Path) -> bool:
    return any(part.lower() in PS1_FOLDER_NAMES for part in path.parts[:-1])


def build_convert_plan(
    root: str,
    firmware_id: str,
    ignored_dirs: Iterable[str] = (),
    on_progress: Optional[Callable[[int], None]] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
) -> SortPlan:
    """`moves` : jeux à convertir (`folder` = dossier d'origine, pour
    l'aperçu ; `reason` = `convert` pour un `.7z` → `.zip`, `convert_chd`
    pour un disque PlayStation) ; `left_in_place` : jeux laissés tels quels,
    avec la raison. Même refus d'office que le filtre (racine d'un disque
    sauf une carte retenue par `safety`, dossier personnel entier)."""
    card_volume = safe_card_volume(root)
    if is_filesystem_root(root) and card_volume is None:
        raise SortRootRefused(root, "filesystem_root")
    if is_whole_user_folder(root):
        raise SortRootRefused(root, "user_folder")
    table = load_firmware_tables()[firmware_id]
    folder_systems = {name.lower(): system_id for system_id, name in table.folders.items()}
    root_path = Path(root).resolve()
    plan = SortPlan(root=root_path, firmware_id=firmware_id, card_volume=card_volume)
    ignored_lower = frozenset(name.lower() for name in ignored_dirs)

    def on_file() -> None:
        plan.files_seen += 1
        if should_cancel is not None and should_cancel():
            raise SortCancelled()
        if plan.files_seen > LARGE_FOLDER_FILE_THRESHOLD:
            raise TooManyFiles(LARGE_FOLDER_FILE_THRESHOLD)
        if on_progress is not None:
            on_progress(plan.files_seen)

    files = list(_walk(root_path, ignored_lower, {}, plan, on_file))

    for path in files:
        # Un `.7z` de jeu PlayStation va vers `.chd`, jamais vers `.zip`.
        if path.suffix.lower() != ".7z" or _in_ps1_folder(path):
            continue
        system_id = folder_systems.get(path.parent.name.lower())
        accepted = table.accepted_extensions.get(system_id) if system_id is not None else None
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        move = partial(PlannedMove, [path], system_id, path.parent.relative_to(root_path).as_posix(), size_bytes=size)
        if accepted is not None and ".7z" in accepted:
            plan.left_in_place.append(move("seven_zip_read"))
        elif accepted is not None and ".zip" not in accepted:
            plan.left_in_place.append(move("zip_not_read"))
        elif path.with_suffix(".zip").exists():
            plan.left_in_place.append(move("zip_exists"))
        else:
            plan.moves.append(move("convert"))

    _plan_discs(plan, [path for path in files if _in_ps1_folder(path)], root_path, should_cancel)
    return plan


def _total_size(paths: Iterable[Path]) -> int:
    total = 0
    for path in paths:
        try:
            total += path.stat().st_size
        except OSError:
            pass
    return total


def _plan_discs(
    plan: SortPlan, files: List[Path], root_path: Path, should_cancel: Optional[Callable[[], bool]]
) -> None:
    """Disques PlayStation des dossiers `psx` : `.cue`+pistes, `.iso`,
    archives. Lecture seule."""

    def entry(members: List[Path], reason: str, detail: str = "") -> PlannedMove:
        folder = members[0].parent.relative_to(root_path).as_posix()
        return PlannedMove(members, None, folder, reason, detail, _total_size(members))

    def propose(members: List[Path]) -> None:
        if members[0].with_suffix(".chd").exists():
            plan.left_in_place.append(entry(members, "chd_exists"))
        else:
            plan.moves.append(entry(members, CHD_REASON))

    # Pistes citées par un `.m3u` (jeu en plusieurs disques) : convertir le
    # `.cue` mettrait ses fichiers de côté et casserait la liste.
    in_playlist = set()
    for path in files:
        if path.suffix.lower() == ".m3u":
            in_playlist.update(resolve_manifest(path).members)

    claimed = set()
    for cue in (path for path in files if path.suffix.lower() == ".cue"):
        if should_cancel is not None and should_cancel():
            raise SortCancelled()
        resolution = resolve_manifest(cue)
        members = [cue] + [member for member in dict.fromkeys(resolution.members) if member != cue]
        claimed.update(members)
        if resolution.missing:
            plan.left_in_place.append(entry(members, "disc_image_missing_files", ", ".join(resolution.missing)))
        elif not resolution.members:
            plan.left_in_place.append(entry([cue], "cue_empty"))
        elif any(member in in_playlist for member in members):
            plan.left_in_place.append(entry(members, "referenced_by_m3u"))
        else:
            propose(members)

    for path in files:
        if path in claimed:
            continue
        suffix = path.suffix.lower()
        if suffix == ".iso":
            propose([path])
        elif suffix == ".bin":
            plan.left_in_place.append(entry([path], "bin_without_cue"))
        elif suffix in _ARCHIVE_SUFFIXES:
            if should_cancel is not None and should_cancel():
                raise SortCancelled()
            try:
                names = [name for name, _size in _archive_members(path)]
            except ConversionFailed:
                plan.left_in_place.append(entry([path], "zip_unreadable"))
                continue
            cues = [name for name in names if name.lower().endswith(".cue")]
            isos = [name for name in names if name.lower().endswith(".iso")]
            if len(cues) > 1 or (not cues and len(isos) > 1):
                plan.left_in_place.append(entry([path], "archive_multi_disc"))
            elif len(cues) == 1 or len(isos) == 1:
                propose([path])
            else:
                plan.left_in_place.append(entry([path], "archive_no_disc"))


def _safe_member(name: str) -> bool:
    parts = PurePosixPath(name).parts
    return bool(parts) and "\\" not in name and ":" not in name and not name.startswith("/") and ".." not in parts


def _archive_members(path: Path) -> List[Tuple[str, int]]:
    """(nom, taille décompressée) des fichiers d'une archive `.zip`/`.7z`.
    Lève `ConversionFailed` (protégée, abîmée, entrée dangereuse)."""
    try:
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as archive:
                infos = [info for info in archive.infolist() if not info.is_dir()]
                if any(info.flag_bits & 0x1 for info in infos):
                    raise ConversionFailed("password")
                return [(info.filename, info.file_size) for info in infos]
        with py7zr.SevenZipFile(path) as archive:
            if archive.needs_password():
                raise ConversionFailed("password")
            infos = [info for info in archive.list() if not info.is_directory]
            if any(info.is_symlink for info in infos):
                raise ConversionFailed("unsafe_entry")
            return [(info.filename, info.uncompressed) for info in infos]
    except ConversionFailed:
        raise
    except OSError as exc:
        raise ConversionFailed("io") from exc
    except Exception as exc:  # zipfile, py7zr, lzma, zlib lèvent chacun les leurs
        raise ConversionFailed("corrupt") from exc


def _extract_archive(path: Path, destination: Path) -> None:
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            archive.extractall(destination)  # vérifie aussi le CRC de chaque fichier lu
    else:
        with py7zr.SevenZipFile(path) as archive:
            archive.extractall(path=destination)


def convert_7z_to_zip(source: Path, target: Path) -> None:
    """Écrit `target` (deflate) avec le contenu vérifié de `source`, qui
    reste en place. Lève `ConversionFailed` (rien n'est laissé derrière) ou
    `InsufficientDiskSpace` (rien n'est écrit)."""
    workdir: Optional[Path] = None
    try:
        with py7zr.SevenZipFile(source) as archive:
            if archive.needs_password():
                raise ConversionFailed("password")
            infos = [info for info in archive.list() if not info.is_directory]
            if not infos:
                raise ConversionFailed("empty")
            if any(info.is_symlink or not _safe_member(info.filename) for info in infos):
                raise ConversionFailed("unsafe_entry")
            # Extraction temporaire + `.zip` : au pire deux fois la taille.
            _check_disk_space(source.parent, 2 * sum(info.uncompressed for info in infos))
            workdir = Path(tempfile.mkdtemp(prefix=".r36s_conversion_", dir=source.parent))
            archive.extractall(path=workdir / "contenu")
        built = workdir / target.name
        with zipfile.ZipFile(built, "w", zipfile.ZIP_DEFLATED) as out:
            for info in infos:
                out.write(workdir / "contenu" / PurePosixPath(info.filename), info.filename)
        with zipfile.ZipFile(built) as check:
            written = {entry.filename: entry for entry in check.infolist()}
            for info in infos:
                entry = written.get(info.filename)
                if entry is None or entry.file_size != info.uncompressed:
                    raise ConversionFailed("verify")
                if info.crc32 is not None and entry.CRC != info.crc32:
                    raise ConversionFailed("verify")
            if check.testzip() is not None:
                raise ConversionFailed("verify")
        if target.exists():
            raise ConversionFailed("zip_exists")
        os.replace(built, target)
    except (ConversionFailed, InsufficientDiskSpace):
        raise
    except OSError as exc:
        raise ConversionFailed("io") from exc
    except Exception as exc:  # archive hors de notre contrôle : py7zr, lzma, zlib lèvent chacun les leurs
        raise ConversionFailed("corrupt") from exc
    finally:
        if workdir is not None:
            shutil.rmtree(workdir, ignore_errors=True)


# `chdman` choisi par l'utilisateur (« Choisir chdman.exe… »,
# `config.json::chdman_path`), posé par l'interface. Lu à chaque appel de
# `find_chdman`, donc aussi par le thread de conversion au moment où il tourne.
_preferred_chdman: Optional[Path] = None


def is_chdman_file_name(path) -> bool:
    return Path(path).name.lower() in {"chdman", "chdman.exe"}


def set_preferred_chdman(path: Optional[str]) -> None:
    """Chemin choisi par l'utilisateur, essayé avant tout le reste ; vide : aucun."""
    global _preferred_chdman
    _preferred_chdman = Path(path) if path else None


def find_chdman() -> Optional[Path]:
    """`chdman` (outil de MAME) déjà présent sur l'ordinateur, jamais
    embarqué (licence GPL, poids). Cherché dans : le fichier choisi par
    l'utilisateur (`set_preferred_chdman`, seulement s'il existe encore et
    s'appelle bien chdman), la variable `R36S_CHDMAN`, le `PATH`, le
    dossier de l'application (et son sous-dossier `tools`), puis les
    emplacements habituels de MAME sous Windows, ou de Homebrew sous macOS
    (une app ouverte depuis le Finder n'a pas Homebrew dans son `PATH`)."""
    exe = "chdman.exe" if os.name == "nt" else "chdman"
    candidates: List[Path] = []
    preferred = _preferred_chdman
    if preferred is not None and is_chdman_file_name(preferred):
        candidates.append(preferred)
    configured = os.environ.get("R36S_CHDMAN")
    if configured:
        candidates.append(Path(configured))
    on_path = shutil.which("chdman")
    if on_path:
        candidates.append(Path(on_path))
    for base in (Path(sys.executable).resolve().parent, Path(__file__).resolve().parents[2]):
        candidates += [base / exe, base / "tools" / exe]
    if os.name == "nt":
        for variable in ("ProgramFiles", "ProgramFiles(x86)"):
            program_files = os.environ.get(variable)
            if program_files:
                candidates.append(Path(program_files) / "MAME" / exe)
        candidates += [Path("C:/mame") / exe, Path("C:/MAME") / exe]
    if sys.platform == "darwin":
        # Formule Homebrew `rom-tools` : Apple Silicon, puis Intel.
        candidates += [Path("/opt/homebrew/bin") / exe, Path("/usr/local/bin") / exe]
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def _run_chdman(chdman: Path, args: List[str], log: Path, should_cancel: Optional[Callable[[], bool]]) -> None:
    """Lance `chdman`, sans fenêtre, et l'arrête dès qu'une annulation est
    demandée. Sortie gardée dans `log` (jamais un tampon de tube qui se
    remplit). Code de retour non nul : `ConversionFailed("chdman")`."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with open(log, "wb") as handle:
        process = subprocess.Popen(
            [str(chdman), *args],
            stdin=subprocess.DEVNULL,
            stdout=handle,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )
        try:
            while True:
                try:
                    code = process.wait(timeout=0.3)
                    break
                except subprocess.TimeoutExpired:
                    if should_cancel is not None and should_cancel():
                        raise _ConversionCancelled()
        except BaseException:
            if process.poll() is None:
                process.kill()
                process.wait()
            raise
    if code != 0:
        raise ConversionFailed("chdman")


def convert_disc_to_chd(
    sources: Sequence[Path], target: Path, should_cancel: Optional[Callable[[], bool]] = None
) -> None:
    """Écrit `target` (`.chd`) avec le contenu vérifié du disque `sources`,
    qui reste en place. `sources[0]` : le `.cue`, l'`.iso` ou l'archive
    `.zip`/`.7z` ; les autres sont les pistes `.bin` (comptées pour la place).
    Lève `ChdmanMissing`, `ConversionFailed` (rien n'est laissé derrière) ou
    `InsufficientDiskSpace` (rien n'est écrit)."""
    chdman = find_chdman()
    if chdman is None:
        raise ChdmanMissing()
    workdir: Optional[Path] = None
    try:
        main = sources[0]
        if main.suffix.lower() in _ARCHIVE_SUFFIXES:
            members = _archive_members(main)
            if any(not _safe_member(name) for name, _size in members):
                raise ConversionFailed("unsafe_entry")
            disc_name = _pick_disc([name for name, _size in members])
            if disc_name is None:
                raise ConversionFailed("no_disc")
            # Extraction temporaire + `.chd` (plus petit que le disque).
            _check_disk_space(main.parent, 2 * sum(size for _name, size in members))
            workdir = Path(tempfile.mkdtemp(prefix=".r36s_conversion_", dir=main.parent))
            _extract_archive(main, workdir / "contenu")
            disc = workdir / "contenu" / PurePosixPath(disc_name)
            if disc.suffix.lower() == ".cue":
                resolution = resolve_manifest(disc)
                if resolution.missing or not resolution.members:
                    raise ConversionFailed("missing_tracks")
        else:
            disc = main
            _check_disk_space(main.parent, _total_size(sources))
            workdir = Path(tempfile.mkdtemp(prefix=".r36s_conversion_", dir=main.parent))
        built = workdir / target.name
        _run_chdman(chdman, ["createcd", "-i", str(disc), "-o", str(built)], workdir / "createcd.log", should_cancel)
        _run_chdman(chdman, ["verify", "-i", str(built)], workdir / "verify.log", should_cancel)
        if target.exists():
            raise ConversionFailed("chd_exists")
        os.replace(built, target)
    except (ConversionFailed, InsufficientDiskSpace, ChdmanMissing, _ConversionCancelled):
        raise
    except OSError as exc:
        raise ConversionFailed("io") from exc
    except Exception as exc:
        raise ConversionFailed("corrupt") from exc
    finally:
        if workdir is not None:
            shutil.rmtree(workdir, ignore_errors=True)


def _pick_disc(names: List[str]) -> Optional[str]:
    cues = [name for name in names if name.lower().endswith(".cue")]
    isos = [name for name in names if name.lower().endswith(".iso")]
    if len(cues) == 1:
        return cues[0]
    if not cues and len(isos) == 1:
        return isos[0]
    return None


def _append_entry(
    journal: Path, source: Path, original: Path, created: Path, extras: Sequence[Tuple[Path, Path]] = ()
) -> None:
    """`extras` : les autres fichiers du même jeu (pistes `.bin` d'un `.cue`)
    mis de côté avec lui -- remis ensemble, jamais l'un sans l'autre."""
    record = {
        "source": str(source),
        "destination": str(original),
        "created": str(created),
        "created_size": created.stat().st_size,
        "converted_at": datetime.now(timezone.utc).isoformat(),
    }
    if extras:
        record["extras"] = [{"source": str(extra_source), "destination": str(extra_dest)} for extra_source, extra_dest in extras]
    with open(journal, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        handle.flush()


def _set_aside(root: Path, members: Sequence[Path]) -> List[Tuple[Path, Path]]:
    """Met chaque fichier du jeu dans `_originaux` (jamais écrasé). Un échec
    en cours remet déjà déplacés à leur place : tout ou rien."""
    done: List[Tuple[Path, Path]] = []
    try:
        for member in members:
            original = _unique_destination(root / ORIGINALS_DIR_NAME / member.relative_to(root))
            _move_one_file(member, original, None, cross_volume=False)
            done.append((member, original))
    except MoveFileFailed as exc:
        for member, original in reversed(done):
            try:
                shutil.move(str(original), str(member))
            except OSError:
                pass
        raise ConversionFailed("io") from exc
    return done


def apply_conversion(
    plan: SortPlan,
    on_progress: Optional[Callable[[int, int], None]] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
    journal_name: str = CONVERT_JOURNAL_FILENAME,
) -> ApplyResult:
    """Convertit `plan.moves` un par un (`moved_files` = jeux convertis).
    Un échec sur un jeu est consigné et la suite continue ;
    `InsufficientDiskSpace` arrête tout (les jeux déjà convertis restent
    annulables) ; `ChdmanMissing` est levé avant de toucher à quoi que ce
    soit."""
    _check_writable(plan.root)
    if any(move.reason == CHD_REASON for move in plan.moves) and find_chdman() is None:
        raise ChdmanMissing()
    journal = journal_path(str(plan.root), journal_name)
    total = len(plan.moves)
    result = ApplyResult()
    consecutive_failures = 0
    for move in plan.moves:
        if should_cancel is not None and should_cancel():
            result.cancelled = True
            return result
        gone = [member for member in move.members if not member.exists()]
        if gone:
            result.missing_sources.append(gone[0])
            continue
        source = move.members[0]
        to_chd = move.reason == CHD_REASON
        target = source.with_suffix(".chd" if to_chd else ".zip")
        if target.exists():
            result.skipped_existing.append(move)
            continue
        try:
            if to_chd:
                convert_disc_to_chd(move.members, target, should_cancel)
            else:
                convert_7z_to_zip(source, target)
            try:
                moved = _set_aside(plan.root, move.members)
            except ConversionFailed:
                # Retour à l'état de départ : jamais un `.zip`/`.chd` et son
                # original côte à côte (la console afficherait le jeu deux fois).
                try:
                    target.unlink()
                except OSError:
                    pass
                raise
        except _ConversionCancelled:
            result.cancelled = True
            return result
        except ConversionFailed as exc:
            result.failures.append((source, exc.reason))
            consecutive_failures += 1
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                result.aborted = True
                return result
            continue
        consecutive_failures = 0
        _append_entry(journal, source, moved[0][1], target, moved[1:])
        result.moved_files += 1
        if on_progress is not None:
            on_progress(result.moved_files, total)
    return result


def undo_conversion(root: str, journal_name: str = CONVERT_JOURNAL_FILENAME) -> UndoResult:
    """Remet chaque jeu à sa place (tous ses fichiers) et retire le
    `.zip`/`.chd` créé -- seulement s'il a gardé la taille notée au journal
    (sinon quelqu'un l'a remplacé : conflit, rien n'est touché). Du plus
    récent au plus ancien ; une entrée en conflit reste au journal pour un
    futur essai."""
    path = journal_path(root, journal_name)
    entries = _read_entries(path)
    result = UndoResult()
    remaining: List[dict] = []
    for entry in reversed(entries):
        source, original = Path(entry["source"]), Path(entry["destination"])
        pairs = [(source, original)] + [
            (Path(extra["source"]), Path(extra["destination"])) for extra in entry.get("extras", [])
        ]
        created = Path(entry.get("created", ""))
        conflict = None
        for pair_source, pair_original in pairs:
            if not pair_original.exists():
                conflict = "destination_missing"
            elif pair_source.exists():
                conflict = "source_occupied"
            if conflict is not None:
                break
        if conflict is None and (not created.is_file() or created.stat().st_size != entry.get("created_size")):
            conflict = "created_changed"
        if conflict is None:
            restored: List[Tuple[Path, Path]] = []
            try:
                for pair_source, pair_original in pairs:
                    pair_source.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(pair_original), str(pair_source))
                    restored.append((pair_source, pair_original))
                created.unlink()
            except OSError:
                conflict = "move_failed"
                for pair_source, pair_original in reversed(restored):  # tout ou rien
                    try:
                        shutil.move(str(pair_source), str(pair_original))
                    except OSError:
                        pass
        if conflict is not None:
            result.conflicts.append(UndoConflict(str(source), str(original), conflict))
            remaining.append(entry)
            continue
        result.restored += 1
    if remaining:
        path.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in reversed(remaining)), encoding="utf-8")
    elif entries:
        try:
            os.unlink(path)
        except OSError:
            pass
    return result
