# Copyright (c) 2026 Arétro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""« Convertir des jeux » (docs/tri-roms.md) : `.7z` → `.zip`, disques
PlayStation → `.chd` (ou, à la demande, `.chd` → `.img` + `.cue`), et jeux
3DS → `.cci` décrypté.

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

**`.chd` → `.img` + `.cue` (sens inverse, `chd_to_img=True`).** Pour les
consoles restées sur leur système d'origine (fausses R36S au menu cubegm) :
elles lisent `.img`/`.iso`/`.pbp` mais pas le `.chd`. Chaque `.chd` dont
l'en-tête dit que c'est un CD (`chd_kind`) est vérifié (`chdman verify`),
puis extrait par `chdman extractcd` en un `.cue` et un seul `.img` à côté.
Un `.chd` de disque dur (arcade), de GD-ROM (Dreamcast) ou d'un dossier
d'une autre console à CD est laissé tel quel. Dans ce mode, aucun disque
n'est proposé en `.chd` (les deux sens s'annuleraient).

**Jeux 3DS → `.cci` décrypté.** Chaque `.cia` (dans n'importe quel
dossier : l'extension n'appartient qu'à la 3DS) et chaque `.3ds` (dans un
dossier `3ds`/`n3ds`, ou ailleurs si son en-tête est celui d'une cartouche
3DS) devient un `.cci`
décrypté, le seul format qu'Azahar lit encore (les fichiers cryptés et
l'extension `.3ds` n'y sont plus pris en charge). Fait par **rom-converto**
(DevYukine, MIT), déjà présent sur l'ordinateur et jamais embarqué
(`find_rom_converto`) : `ctr decrypt` puis, pour un `.cia`, `ctr convert
--trim`. Un `.3ds` déjà décrypté est seulement recopié en `.cci`, sans
l'outil. Le résultat est **vérifié** en lisant son en-tête (NCSD, puis le
drapeau « NoCrypto » de la première partie NCCH) avant d'être renommé à côté
de l'original : un fichier encore crypté n'est jamais gardé.

Dans tous les cas : l'original (tous les fichiers du jeu) part dans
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
    "RomConvertoMissing",
    "CHD_REASON",
    "IMG_REASON",
    "chd_kind",
    "img_cue_target",
    "convert_chd_to_img",
    "CCI_REASON",
    "PS1_FOLDER_NAMES",
    "N3DS_FOLDER_NAMES",
    "cci_is_decrypted",
    "convert_3ds_to_cci",
    "find_rom_converto",
    "is_rom_converto_file_name",
    "set_preferred_rom_converto",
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

# Dossiers de jeux 3DS : `3ds` (ArkOS, ROCKNIX, Batocera) et `n3ds` (ES-DE,
# relevé sur la carte SD d'une Anbernic RG406V avec Azahar).
N3DS_FOLDER_NAMES = frozenset({"3ds", "n3ds"})
# `PlannedMove.reason` d'un jeu 3DS à décrypter en `.cci`.
CCI_REASON = "convert_cci"
_N3DS_SUFFIXES = (".cia", ".3ds")
# `PlannedMove.reason` d'un `.chd` à remettre en `.img` + `.cue` (sens inverse).
IMG_REASON = "convert_img"
_TARGET_SUFFIX = {CHD_REASON: ".chd", CCI_REASON: ".cci", IMG_REASON: ".cue"}
# Dossiers d'autres consoles à CD : un `.chd` qui s'y trouve n'est pas un jeu
# PlayStation, il n'est jamais extrait en `.img` (noms courants des firmwares
# EmulationStation et de MinUI/TreeFrogUI).
_OTHER_CD_FOLDER_NAMES = frozenset(
    {
        "segacd", "megacd", "sega_cd", "mega_cd", "scd", "md_cd",
        "pcenginecd", "pce-cd", "pcecd", "tg16cd", "tg-cd", "turbografxcd",
        "saturn", "dreamcast", "dc", "naomi", "atomiswave",
        "3do", "neocd", "neogeocd", "pcfx", "cdi", "amigacd32", "cd32", "cdtv",
        "ps2", "psp", "gamecube", "gc", "wii", "mame", "arcade", "fbneo",
    }
)


class ConversionFailed(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        # "password" | "unsafe_entry" | "empty" | "corrupt" | "verify" | "io" | "zip_exists"
        # | "chd_exists" | "chdman" | "no_disc" | "missing_tracks"
        # | "cci_exists" | "rom_converto" | "still_encrypted" | "img_exists" | "not_cd"
        self.reason = reason


class ChdmanMissing(Exception):
    """`chdman` introuvable sur l'ordinateur : rien n'a été converti."""


class RomConvertoMissing(Exception):
    """`rom-converto` introuvable alors qu'un jeu 3DS crypté (ou un `.cia`)
    doit être décrypté : rien n'a été converti."""


class _ConversionCancelled(Exception):
    """Annulation demandée pendant que `chdman` tournait (arrêté, rien laissé)."""


def _in_ps1_folder(path: Path) -> bool:
    return any(part.lower() in PS1_FOLDER_NAMES for part in path.parts[:-1])


def _in_3ds_folder(path: Path) -> bool:
    return any(part.lower() in N3DS_FOLDER_NAMES for part in path.parts[:-1])


def build_convert_plan(
    root: str,
    firmware_id: str,
    ignored_dirs: Iterable[str] = (),
    on_progress: Optional[Callable[[int], None]] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
    chd_to_img: bool = False,
) -> SortPlan:
    """`moves` : jeux à convertir (`folder` = dossier d'origine, pour
    l'aperçu ; `reason` = `convert` pour un `.7z` → `.zip`, `convert_chd`
    pour un disque PlayStation, `convert_img` pour un `.chd` à remettre en
    `.img` + `.cue` si `chd_to_img`) ; `left_in_place` : jeux laissés tels
    quels, avec la raison. Même refus d'office que le filtre (racine d'un
    disque sauf une carte retenue par `safety`, dossier personnel entier)."""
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
        if path.suffix.lower() != ".7z" or _in_ps1_folder(path) or _in_3ds_folder(path):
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

    chd_files = [path for path in files if path.suffix.lower() == ".chd"]
    if chd_to_img:
        _plan_chd_to_img(plan, chd_files, root_path, should_cancel)
    else:
        # Menu d'origine (cubegm, `filelist.csv` à côté du jeu) : il ne lit
        # jamais le `.chd`, la case n'a pas besoin d'être cochée (cas réel :
        # dossier `PS` d'une fausse R36S, « rien à convertir »).
        _plan_chd_to_img(plan, [path for path in chd_files if _in_cubegm_list(path)], root_path, should_cancel)
        for path in chd_files:
            if not _in_cubegm_list(path):
                folder = path.parent.relative_to(root_path).as_posix()
                plan.left_in_place.append(PlannedMove([path], None, folder, "chd_box_unchecked", "", _total_size([path])))
        _plan_discs(plan, [path for path in files if _in_ps1_folder(path)], root_path, should_cancel)
    _plan_3ds(plan, [path for path in files if _is_3ds_game(path)], root_path)
    return plan


_CHD_MAGIC = b"MComprHD"
# Étiquettes de métadonnées d'un `.chd` (MAME, `src/lib/util/chd.h`).
_CHD_CD_TAGS = frozenset({b"CHCD", b"CHTR", b"CHT2"})
_CHD_GD_TAGS = frozenset({b"CHGT", b"CHGD"})
_CHD_MAX_METADATA = 256


def _chd_header(path: Path) -> Optional[Tuple[int, int]]:
    """(taille logique en octets, position de la première métadonnée) d'un
    `.chd` v3 à v5 ; `None` si ce n'en est pas un (ou version sans
    métadonnées)."""
    try:
        with open(path, "rb") as handle:
            header = handle.read(64)
    except OSError:
        return None
    if len(header) < 56 or header[:8] != _CHD_MAGIC:
        return None
    version = int.from_bytes(header[12:16], "big")
    if version in (3, 4):
        return int.from_bytes(header[28:36], "big"), int.from_bytes(header[36:44], "big")
    if version == 5:
        return int.from_bytes(header[32:40], "big"), int.from_bytes(header[48:56], "big")
    return None


def chd_kind(path: Path) -> Optional[str]:
    """Nature du disque d'un `.chd`, lue dans ses métadonnées : `cd`, `gd`
    (GD-ROM Dreamcast), `hd` (disque dur, arcade), `dvd`, `other`, ou `None`
    si ce n'est pas un `.chd` lisible. Lecture seule, quelques octets."""
    header = _chd_header(path)
    if header is None:
        return None
    _logical, offset = header
    try:
        size = path.stat().st_size
        with open(path, "rb") as handle:
            for _ in range(_CHD_MAX_METADATA):
                if offset == 0 or offset + 16 > size:
                    break
                handle.seek(offset)
                entry = handle.read(16)
                if len(entry) < 16:
                    break
                tag = entry[:4]
                if tag in _CHD_CD_TAGS:
                    return "cd"
                if tag in _CHD_GD_TAGS:
                    return "gd"
                if tag == b"GDDD":
                    return "hd"
                if tag == b"DVD ":
                    return "dvd"
                offset = int.from_bytes(entry[8:16], "big")
    except OSError:
        return None
    return "other"


# Liste de jeux du menu d'origine des fausses R36S / SF3000 (cubegm) : un
# `filelist.csv` dans le dossier de chaque console (`D:\PS\filelist.csv`).
CUBEGM_LIST_NAME = "filelist.csv"


def _in_cubegm_list(path: Path) -> bool:
    return (path.parent / CUBEGM_LIST_NAME).is_file()


def img_cue_target(source: Path) -> Path:
    """Le `.cue` à écrire pour le `.chd` `source` (l'`.img` porte le même
    nom). Dans un dossier du menu d'origine, les virgules du nom sont
    retirées : une virgule couperait la ligne de `filelist.csv`
    (« Asterix (Europe) (En,Fr,De,Nl) » → « Asterix (Europe) (En Fr De Nl) »)."""
    stem = source.stem
    if _in_cubegm_list(source):
        stem = " ".join(stem.replace(",", " ").split())
    return source.with_name(stem + ".cue")


def _plan_chd_to_img(
    plan: SortPlan, files: List[Path], root_path: Path, should_cancel: Optional[Callable[[], bool]]
) -> None:
    """Sens inverse : chaque `.chd` de CD (hors dossier d'une autre console
    à CD) est proposé en `.img` + `.cue`. Lecture seule."""
    for path in files:
        if should_cancel is not None and should_cancel():
            raise SortCancelled()
        move = partial(PlannedMove, [path], None, path.parent.relative_to(root_path).as_posix(), size_bytes=_total_size([path]))
        if any(part.lower() in _OTHER_CD_FOLDER_NAMES for part in path.parts[:-1]):
            plan.left_in_place.append(move("chd_other_console"))
        elif chd_kind(path) != "cd":
            plan.left_in_place.append(move("chd_not_cd"))
        elif img_cue_target(path).exists() or img_cue_target(path).with_suffix(".img").exists():
            plan.left_in_place.append(move("img_exists"))
        else:
            plan.moves.append(move(IMG_REASON))


def _is_3ds_game(path: Path) -> bool:
    """`.cia` : toujours un jeu 3DS, quel que soit le dossier (aucune autre
    console n'utilise cette extension). `.3ds` : dans un dossier `3ds`/`n3ds`,
    ou ailleurs si son en-tête est bien celui d'une cartouche 3DS (`.3ds` est
    aussi l'extension des modèles 3D Studio)."""
    suffix = path.suffix.lower()
    if suffix == ".cia":
        return True
    if suffix == ".3ds":
        return _in_3ds_folder(path) or cci_is_decrypted(path) is not None
    return False


def _plan_3ds(plan: SortPlan, files: List[Path], root_path: Path) -> None:
    """Jeux 3DS (`_is_3ds_game`) : chaque `.cia`/`.3ds` est proposé
    en `.cci` décrypté. Les `.cci` déjà là ne sont pas touchés. Lecture seule."""
    for path in files:
        if path.suffix.lower() not in _N3DS_SUFFIXES:
            continue
        move = partial(PlannedMove, [path], None, path.parent.relative_to(root_path).as_posix(), size_bytes=_total_size([path]))
        if path.with_suffix(".cci").exists():
            plan.left_in_place.append(move("cci_exists"))
        else:
            plan.moves.append(move(CCI_REASON))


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
    """Lance `chdman` (voir `_run_tool`). Code de retour non nul :
    `ConversionFailed("chdman")`."""
    _run_tool(chdman, args, log, should_cancel, "chdman")


def _run_tool(
    tool: Path, args: List[str], log: Path, should_cancel: Optional[Callable[[], bool]], failure: str
) -> None:
    """Lance un outil externe, sans fenêtre, et l'arrête dès qu'une
    annulation est demandée. Sortie gardée dans `log` (jamais un tampon de
    tube qui se remplit). Code de retour non nul : `ConversionFailed(failure)`."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with open(log, "wb") as handle:
        process = subprocess.Popen(
            [str(tool), *args],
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
        raise ConversionFailed(failure)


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


# --- Jeux 3DS → `.cci` décrypté (rom-converto) ---------------------------

# Page des versions de rom-converto (outil libre, licence MIT) -- jamais
# embarqué : l'utilisateur le télécharge, R36S Studio le retrouve.
ROM_CONVERTO_RELEASES_URL = "https://github.com/DevYukine/rom-converto/releases/latest"
_ROM_CONVERTO_DOWNLOAD_BASE = "https://github.com/DevYukine/rom-converto/releases/latest/download/"

# `rom-converto` choisi par l'utilisateur (« Choisir rom-converto… »,
# `config.json::rom_converto_path`), posé par l'interface.
_preferred_rom_converto: Optional[Path] = None


def is_rom_converto_file_name(path) -> bool:
    """La version en ligne de commande, avec ses clés : `rom-converto(.exe)`
    ou `rom-converto-cli-<système>(.exe)`. Jamais l'appli graphique
    (`-gui-`), la bibliothèque (`-ffi-`) ni une version sans clés
    (`-keyless-`, incapable de décrypter)."""
    name = Path(path).name.lower()
    stem = name[:-4] if name.endswith(".exe") else name
    if stem == "rom-converto":
        return True
    return stem.startswith("rom-converto-cli-") and "keyless" not in stem and "." not in stem


def set_preferred_rom_converto(path: Optional[str]) -> None:
    """Chemin choisi par l'utilisateur, essayé avant tout le reste ; vide : aucun."""
    global _preferred_rom_converto
    _preferred_rom_converto = Path(path) if path else None


def rom_converto_download_url(platform_name: str = sys.platform, machine: str = "") -> str:
    """Lien direct vers le `rom-converto` en ligne de commande de la
    dernière version, pour ce système : un clic, le fichier arrive dans
    Téléchargements, où `find_rom_converto` le retrouve seul."""
    import platform as _platform

    machine = (machine or _platform.machine()).lower()
    arm = machine in {"arm64", "aarch64"}
    if platform_name == "win32":
        return _ROM_CONVERTO_DOWNLOAD_BASE + "rom-converto-cli-windows-x64.exe"
    if platform_name == "darwin":
        return _ROM_CONVERTO_DOWNLOAD_BASE + ("rom-converto-cli-macos-arm64" if arm else "rom-converto-cli-macos-x64")
    if platform_name.startswith("linux"):
        return _ROM_CONVERTO_DOWNLOAD_BASE + ("rom-converto-cli-linux-arm64" if arm else "rom-converto-cli-linux-x64")
    return ROM_CONVERTO_RELEASES_URL


def _downloads_folders() -> List[Path]:
    home = Path.home()
    return [home / "Downloads", home / "Téléchargements"]


def _usable(candidate: Path) -> bool:
    try:
        if not candidate.is_file():
            return False
        if os.name != "nt" and not os.access(candidate, os.X_OK):
            # Fichier tout juste téléchargé (macOS, Linux) : pas encore exécutable.
            candidate.chmod(candidate.stat().st_mode | 0o100)
        return True
    except OSError:
        return False


def find_rom_converto() -> Optional[Path]:
    """`rom-converto` déjà présent sur l'ordinateur, jamais embarqué.
    Cherché dans : le fichier choisi par l'utilisateur, la variable
    `R36S_ROM_CONVERTO`, le `PATH`, le dossier de l'application (et son
    sous-dossier `tools`), puis le dossier Téléchargements (le bouton
    « Télécharger rom-converto » y dépose le fichier)."""
    candidates: List[Path] = []
    preferred = _preferred_rom_converto
    if preferred is not None and is_rom_converto_file_name(preferred):
        candidates.append(preferred)
    configured = os.environ.get("R36S_ROM_CONVERTO")
    if configured:
        candidates.append(Path(configured))
    on_path = shutil.which("rom-converto")
    if on_path:
        candidates.append(Path(on_path))
    windows = os.name == "nt"
    for base in (Path(sys.executable).resolve().parent, Path(__file__).resolve().parents[2]):
        for folder in (base, base / "tools"):
            candidates.append(folder / ("rom-converto.exe" if windows else "rom-converto"))
    for folder in _downloads_folders():
        try:
            found = sorted(folder.glob("rom-converto*"), key=lambda p: p.name.lower())
        except OSError:
            continue
        candidates += [
            p for p in found if is_rom_converto_file_name(p) and (p.suffix.lower() == ".exe") == windows
        ]
    for candidate in candidates:
        if _usable(candidate):
            return candidate
    return None


_MEDIA_UNIT = 0x200
_NCCH_NO_CRYPTO = 0x04  # NCCH, octet de drapeaux n° 7 (3dbrew : « NoCrypto »)


def cci_is_decrypted(path: Path) -> Optional[bool]:
    """Lit l'en-tête d'une image de cartouche 3DS (`.3ds`/`.cci`) :
    `True` décryptée, `False` cryptée, `None` si ce n'en est pas une
    (en-tête NCSD ou NCCH absent, fichier coupé)."""
    try:
        with open(path, "rb") as handle:
            header = handle.read(0x200)
            if len(header) < 0x200 or header[0x100:0x104] != b"NCSD":
                return None
            offset = int.from_bytes(header[0x120:0x124], "little") * _MEDIA_UNIT
            if offset == 0:
                return None
            handle.seek(offset)
            ncch = handle.read(0x200)
    except OSError:
        return None
    if len(ncch) < 0x200 or ncch[0x100:0x104] != b"NCCH":
        return None
    return bool(ncch[0x18F] & _NCCH_NO_CRYPTO)


def _needs_rom_converto(source: Path) -> bool:
    """Un `.3ds` déjà décrypté est seulement recopié : pas besoin de l'outil."""
    return not (source.suffix.lower() == ".3ds" and cci_is_decrypted(source) is True)


def convert_3ds_to_cci(source: Path, target: Path, should_cancel: Optional[Callable[[], bool]] = None) -> None:
    """Écrit `target` (`.cci` décrypté) à partir de `source` (`.cia` ou
    `.3ds`), qui reste en place. Lève `RomConvertoMissing`,
    `ConversionFailed` (rien n'est laissé derrière) ou
    `InsufficientDiskSpace` (rien n'est écrit)."""
    tool: Optional[Path] = None
    if _needs_rom_converto(source):
        tool = find_rom_converto()
        if tool is None:
            raise RomConvertoMissing()
    workdir: Optional[Path] = None
    try:
        size = source.stat().st_size
        is_cia = source.suffix.lower() == ".cia"
        # `.cia` : décrypté puis `.cci` ; `.3ds` : le `.cci` seul.
        _check_disk_space(source.parent, (2 if is_cia else 1) * size)
        workdir = Path(tempfile.mkdtemp(prefix=".r36s_conversion_", dir=source.parent))
        built = workdir / target.name
        if tool is None:
            shutil.copyfile(source, built)
        elif is_cia:
            decrypted = workdir / "decrypte.cia"
            try:
                _run_tool(tool, ["ctr", "decrypt", str(source), str(decrypted)], workdir / "decrypt.log", should_cancel, "rom_converto")
            except ConversionFailed:
                # Refusé : peut-être un `.cia` déjà décrypté. La conversion
                # dira le reste, et la vérification de l'en-tête tranche.
                decrypted = source
            if not decrypted.is_file():
                decrypted = source
            _run_tool(
                tool,
                ["ctr", "convert", str(decrypted), str(built), "--trim"],
                workdir / "convert.log",
                should_cancel,
                "rom_converto",
            )
        else:
            _run_tool(tool, ["ctr", "decrypt", str(source), str(built)], workdir / "decrypt.log", should_cancel, "rom_converto")
        state = cci_is_decrypted(built) if built.is_file() else None
        if state is None:
            raise ConversionFailed("verify")
        if state is False:
            raise ConversionFailed("still_encrypted")
        if target.exists():
            raise ConversionFailed("cci_exists")
        os.replace(built, target)
    except (ConversionFailed, InsufficientDiskSpace, RomConvertoMissing, _ConversionCancelled):
        raise
    except OSError as exc:
        raise ConversionFailed("io") from exc
    except Exception as exc:
        raise ConversionFailed("corrupt") from exc
    finally:
        if workdir is not None:
            shutil.rmtree(workdir, ignore_errors=True)


def _cue_files(cue: Path) -> List[str]:
    """Noms cités par les lignes `FILE` d'un `.cue`."""
    names = []
    for line in cue.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if stripped.upper().startswith("FILE "):
            rest = stripped[5:].strip()
            if rest.startswith('"') and '"' in rest[1:]:
                names.append(rest[1 : rest.index('"', 1)])
            else:
                names.append(rest.rsplit(" ", 1)[0])
    return names


def convert_chd_to_img(source: Path, target_cue: Path, should_cancel: Optional[Callable[[], bool]] = None) -> Path:
    """Écrit `target_cue` et l'`.img` du même nom (une seule piste de
    données, toutes pistes comprises) à partir du `.chd` `source`, qui reste
    en place. Renvoie le chemin de l'`.img`. `chdman verify` d'abord (un
    `.chd` abîmé n'est jamais extrait), puis `chdman extractcd` dans un
    dossier caché ; le `.cue` doit citer l'`.img` seul, qui doit exister et
    ne pas être vide. Lève `ChdmanMissing`, `ConversionFailed` (rien n'est
    laissé derrière) ou `InsufficientDiskSpace` (rien n'est écrit)."""
    chdman = find_chdman()
    if chdman is None:
        raise ChdmanMissing()
    target_img = target_cue.with_suffix(".img")
    workdir: Optional[Path] = None
    try:
        if chd_kind(source) != "cd":
            raise ConversionFailed("not_cd")
        header = _chd_header(source)
        logical = header[0] if header is not None else 0
        # Le disque décompressé : au plus sa taille logique (un `.cue` en plus).
        _check_disk_space(source.parent, max(logical, source.stat().st_size) + 1024 * 1024)
        workdir = Path(tempfile.mkdtemp(prefix=".r36s_conversion_", dir=source.parent))
        _run_chdman(chdman, ["verify", "-i", str(source)], workdir / "verify.log", should_cancel)
        built_cue = workdir / target_cue.name
        built_img = workdir / target_img.name
        _run_chdman(
            chdman,
            ["extractcd", "-i", str(source), "-o", str(built_cue), "-ob", str(built_img)],
            workdir / "extractcd.log",
            should_cancel,
        )
        if not built_cue.is_file() or not built_img.is_file() or built_img.stat().st_size == 0:
            raise ConversionFailed("verify")
        cited = _cue_files(built_cue)
        if not cited or any(PurePosixPath(name.replace("\\", "/")).name != built_img.name for name in cited):
            raise ConversionFailed("verify")
        if any(name != built_img.name for name in cited):
            # Ancien chdman : chemin complet du dossier caché dans le `.cue`.
            # Le nom seul, pour qu'il suive le fichier à côté du `.chd`.
            text = built_cue.read_text(encoding="utf-8", errors="replace")
            for name in set(cited):
                text = text.replace(f'"{name}"', f'"{built_img.name}"')
            built_cue.write_text(text, encoding="utf-8")
        if target_cue.exists() or target_img.exists():
            raise ConversionFailed("img_exists")
        os.replace(built_img, target_img)
        try:
            os.replace(built_cue, target_cue)
        except OSError:
            target_img.unlink()
            raise
        return target_img
    except (ConversionFailed, InsufficientDiskSpace, ChdmanMissing, _ConversionCancelled):
        raise
    except OSError as exc:
        raise ConversionFailed("io") from exc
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
    journal: Path,
    source: Path,
    original: Path,
    created: Path,
    extras: Sequence[Tuple[Path, Path]] = (),
    created_extras: Sequence[Path] = (),
    game_list: Optional[dict] = None,
) -> None:
    """`extras` : les autres fichiers du même jeu (pistes `.bin` d'un `.cue`)
    mis de côté avec lui -- remis ensemble, jamais l'un sans l'autre.
    `created_extras` : les autres fichiers créés (l'`.img` à côté du `.cue`),
    retirés avec lui à l'annulation."""
    record = {
        "source": str(source),
        "destination": str(original),
        "created": str(created),
        "created_size": created.stat().st_size,
        "converted_at": datetime.now(timezone.utc).isoformat(),
    }
    if extras:
        record["extras"] = [{"source": str(extra_source), "destination": str(extra_dest)} for extra_source, extra_dest in extras]
    if created_extras:
        record["created_extras"] = [{"path": str(path), "size": path.stat().st_size} for path in created_extras]
    if game_list:
        record["game_list"] = game_list
    with open(journal, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        handle.flush()


def _read_cubegm_list(path: Path) -> Tuple[List[str], bool]:
    """Lignes de `filelist.csv` (sans fin de ligne) et présence du BOM."""
    raw = path.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw[3:].decode("utf-8", errors="replace") if bom else raw.decode("utf-8", errors="replace")
    return [line for line in text.splitlines() if line.strip()], bom


def _write_cubegm_list(path: Path, lines: List[str], bom: bool) -> None:
    """Même format que le menu d'origine : UTF-8 (BOM gardé), CRLF."""
    data = "".join(line + "\r\n" for line in lines).encode("utf-8")
    temporary = path.with_name(path.name + ".r36s_tmp")
    temporary.write_bytes((b"\xef\xbb\xbf" if bom else b"") + data)
    os.replace(temporary, path)


def _add_to_cubegm_list(chd: Path, img: Path) -> Optional[dict]:
    """Le menu d'origine n'affiche que les jeux de `filelist.csv` : la ligne
    du `.chd` (s'il y en avait une) pointe désormais vers l'`.img`, sinon une
    ligne est ajoutée (`fichier,nom,nom`). Renvoie de quoi l'annuler
    (`old`/`new`), ou `None` si la liste n'a pas pu être modifiée -- l'`.img`
    reste, le jeu n'apparaît simplement pas dans le menu."""
    path = chd.parent / CUBEGM_LIST_NAME
    try:
        lines, bom = _read_cubegm_list(path)
        prefix = chd.name.lower() + ","
        old = next((line for line in lines if line.lstrip("\ufeff").lower().startswith(prefix)), None)
        title = img.stem.split(" (")[0].strip() or img.stem
        if old is not None:
            new = img.name + old.lstrip("\ufeff")[len(chd.name):]
            lines[lines.index(old)] = new
        else:
            new = f"{img.name},{title},{title}"
            lines.append(new)
        _write_cubegm_list(path, lines, bom)
    except OSError:
        return None
    return {"path": str(path), "old": old, "new": new}


def _remove_from_cubegm_list(game_list: dict) -> None:
    """Annulation : remet la ligne d'origine, ou retire celle ajoutée."""
    path = Path(game_list["path"])
    try:
        lines, bom = _read_cubegm_list(path)
    except OSError:
        return
    new, old = game_list.get("new"), game_list.get("old")
    if new not in lines:
        return
    if old is not None:
        lines[lines.index(new)] = old
    else:
        lines.remove(new)
    try:
        _write_cubegm_list(path, lines, bom)
    except OSError:
        pass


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
    annulables) ; `ChdmanMissing` et `RomConvertoMissing` sont levés avant
    de toucher à quoi que ce soit."""
    _check_writable(plan.root)
    if any(move.reason in (CHD_REASON, IMG_REASON) for move in plan.moves) and find_chdman() is None:
        raise ChdmanMissing()
    if (
        any(move.reason == CCI_REASON and _needs_rom_converto(move.members[0]) for move in plan.moves)
        and find_rom_converto() is None
    ):
        raise RomConvertoMissing()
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
        if move.reason == IMG_REASON:
            target = img_cue_target(source)
        else:
            target = source.with_suffix(_TARGET_SUFFIX.get(move.reason, ".zip"))
        also_created: List[Path] = [target.with_suffix(".img")] if move.reason == IMG_REASON else []
        if target.exists() or any(path.exists() for path in also_created):
            result.skipped_existing.append(move)
            continue
        try:
            if move.reason == IMG_REASON:
                convert_chd_to_img(source, target, should_cancel)
            elif move.reason == CHD_REASON:
                convert_disc_to_chd(move.members, target, should_cancel)
            elif move.reason == CCI_REASON:
                convert_3ds_to_cci(source, target, should_cancel)
            else:
                convert_7z_to_zip(source, target)
            try:
                moved = _set_aside(plan.root, move.members)
            except ConversionFailed:
                # Retour à l'état de départ : jamais un `.zip`/`.chd`/`.cci` et son
                # original côte à côte (la console afficherait le jeu deux fois).
                for created in [target, *also_created]:
                    try:
                        created.unlink()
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
        game_list = None
        if move.reason == IMG_REASON and _in_cubegm_list(source):
            game_list = _add_to_cubegm_list(source, also_created[0])
        _append_entry(journal, source, moved[0][1], target, moved[1:], also_created, game_list)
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
        created_all = [(created, entry.get("created_size"))] + [
            (Path(extra["path"]), extra.get("size")) for extra in entry.get("created_extras", [])
        ]
        if conflict is None and any(
            not made.is_file() or made.stat().st_size != size for made, size in created_all
        ):
            conflict = "created_changed"
        if conflict is None:
            # Fichier simplement déplacé (« Trier mes téléchargements ») :
            # le ramener suffit, il n'y a rien de créé à retirer.
            moved_only = created == original
            restored: List[Tuple[Path, Path]] = []
            try:
                for pair_source, pair_original in pairs:
                    pair_source.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(pair_original), str(pair_source))
                    restored.append((pair_source, pair_original))
                if not moved_only:
                    for made, _size in created_all:
                        made.unlink()
                if entry.get("game_list"):
                    _remove_from_cubegm_list(entry["game_list"])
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
