# Copyright (c) 2026 Arnaud
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Image système livrée dans une archive 7-Zip, entière (`.7z`) ou
découpée en morceaux (`.7z.001`, `.7z.002`...) -- cas de dArkOSen
(2026-12-08 : `dArkOSen_R36_11112026.7z.001` + `.002`, 2,7 Go en tout).

L'archive est décompressée **avant** toute élévation et toute écriture sur
une carte : le résultat est une image `.img` ordinaire, posée à côté des
morceaux, qui suit ensuite le chemin habituel (contrôle de format,
fenêtre Confirmation, flash). Rien ici ne touche un périphérique.

- Les morceaux sont lus bout à bout comme un seul fichier
  (`_ConcatReader`) : une archive découpée par 7-Zip n'est qu'un fichier
  coupé en tranches. Il faut tous les morceaux, du `.001` au dernier,
  sans trou.
- py7zr (déjà une dépendance, `tri/convert.py`) décompresse sur un seul
  thread quand on lui passe un objet fichier : une exception levée par
  notre écrivain (annulation) remonte donc normalement. La somme CRC32
  de chaque fichier de l'archive est contrôlée par py7zr (`CrcError`).
- Une seule image attendue dans l'archive (le plus gros `.img`), écrite
  directement sous son nom final avec un témoin `<nom>.incomplet` tant
  qu'elle n'est pas entière -- jamais d'image tronquée prise pour une
  vraie (voir `extract_image`).
- Place libre vérifiée avant de commencer (taille décompressée annoncée
  par l'archive + marge)."""

from __future__ import annotations

import io
import os
import re
import shutil
import zlib
from pathlib import Path
from typing import Callable, List, Optional, Tuple

_PART_PATTERN = re.compile(r"^(?P<base>.+\.7z)\.(?P<num>\d{3})$", re.IGNORECASE)
SEVEN_ZIP_SIGNATURE = b"7z\xbc\xaf\x27\x1c"
# Marge de place libre au-delà de la taille décompressée (système de
# fichiers, fichier `.part`).
FREE_SPACE_MARGIN_BYTES = 256 * 1024 * 1024
MAX_PARTS = 99
# Fichier témoin posé à côté de l'image pendant son écriture (voir
# `extract_image` : plus de renommage final, refusé par Windows).
INCOMPLETE_SUFFIX = ".incomplet"
CHECK_BLOCK_BYTES = 4 * 1024 * 1024

ProgressCallback = Callable[[int, int], None]
CancelCheck = Callable[[], bool]


class ArchiveImageError(Exception):
    """Archive inutilisable. `code` : `ARCHIVE_PART_MISSING`,
    `ARCHIVE_NO_IMAGE`, `ARCHIVE_NO_SPACE`, `ARCHIVE_CORRUPT`,
    `ARCHIVE_LOCKED` (image ouverte par un autre programme)."""

    def __init__(self, code: str, msg: str, needed_bytes: int = 0) -> None:
        super().__init__(msg)
        self.code = code
        self.needed_bytes = needed_bytes


class ArchiveExtractCancelled(Exception):
    """Annulé par l'utilisateur ; le `.part` est supprimé."""


def is_seven_zip_name(path: str) -> bool:
    """`.7z` ou un morceau `.7z.NNN`, d'après le nom seulement."""
    name = Path(path).name
    return name.lower().endswith(".7z") or _PART_PATTERN.match(name) is not None


def is_seven_zip_archive(path: str) -> bool:
    """Nom d'archive 7-Zip, ou en-tête 7-Zip (un `.7z` renommé)."""
    if is_seven_zip_name(path):
        return True
    try:
        with open(path, "rb") as handle:
            return handle.read(len(SEVEN_ZIP_SIGNATURE)) == SEVEN_ZIP_SIGNATURE
    except OSError:
        return False


def archive_parts(path: str) -> List[Path]:
    """Tous les morceaux de l'archive dont `path` fait partie (n'importe
    lequel peut être choisi), dans l'ordre, du `.001` au dernier présent.
    Un fichier `.7z` entier donne `[path]`. Lève `ArchiveImageError
    (ARCHIVE_PART_MISSING)` si le `.001` manque ou s'il y a un trou."""
    chosen = Path(path)
    match = _PART_PATTERN.match(chosen.name)
    if match is None:
        return [chosen]
    base = match.group("base")
    width = len(match.group("num"))
    folder = chosen.parent
    parts: List[Path] = []
    for index in range(1, MAX_PARTS + 1):
        candidate = folder / f"{base}.{index:0{width}d}"
        if not candidate.is_file():
            break
        parts.append(candidate)
    if not parts:
        raise ArchiveImageError("ARCHIVE_PART_MISSING", f"Morceau {base}.{1:0{width}d} introuvable dans {folder}")
    chosen_index = int(match.group("num"))
    if chosen_index > len(parts):
        raise ArchiveImageError(
            "ARCHIVE_PART_MISSING",
            f"Morceau {base}.{len(parts) + 1:0{width}d} introuvable dans {folder}",
        )
    # Un morceau plus loin que le premier manquant serait le signe d'un trou.
    after_gap = folder / f"{base}.{len(parts) + 2:0{width}d}"
    if after_gap.is_file():
        raise ArchiveImageError(
            "ARCHIVE_PART_MISSING",
            f"Morceau {base}.{len(parts) + 1:0{width}d} introuvable dans {folder}",
        )
    return parts


class _ConcatReader(io.RawIOBase):
    """Plusieurs fichiers lus comme un seul, avec `seek` (py7zr lit l'en-tête
    à la fin de l'archive, puis revient au début des données)."""

    def __init__(self, paths: List[Path]) -> None:
        super().__init__()
        self._handles = [open(p, "rb") for p in paths]
        self._sizes = [os.fstat(h.fileno()).st_size for h in self._handles]
        self._starts: List[int] = []
        total = 0
        for size in self._sizes:
            self._starts.append(total)
            total += size
        self._total = total
        self._pos = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        if whence == io.SEEK_SET:
            new = offset
        elif whence == io.SEEK_CUR:
            new = self._pos + offset
        elif whence == io.SEEK_END:
            new = self._total + offset
        else:
            raise ValueError(f"whence invalide : {whence}")
        if new < 0:
            raise ValueError("position négative")
        self._pos = new
        return new

    def readinto(self, buffer) -> int:
        view = memoryview(buffer).cast("B")
        written = 0
        while written < len(view) and self._pos < self._total:
            index = self._part_index(self._pos)
            handle = self._handles[index]
            inside = self._pos - self._starts[index]
            available = self._sizes[index] - inside
            want = min(len(view) - written, available)
            handle.seek(inside)
            n = handle.readinto(view[written : written + want])
            if not n:
                raise OSError(f"lecture interrompue dans le morceau {index + 1}")
            written += n
            self._pos += n
        return written

    def _part_index(self, pos: int) -> int:
        for index in range(len(self._starts) - 1, -1, -1):
            if pos >= self._starts[index]:
                return index
        return 0

    @property
    def total_size(self) -> int:
        return self._total

    def close(self) -> None:
        for handle in self._handles:
            try:
                handle.close()
            except OSError:
                pass
        super().close()


def _image_entry(archive) -> Tuple[str, int, Optional[int]]:
    """(nom dans l'archive, taille décompressée, CRC32) du plus gros `.img`."""
    best: Optional[Tuple[str, int, Optional[int]]] = None
    for info in archive.list():
        if info.is_directory:
            continue
        name = info.filename
        size = info.uncompressed or 0
        if not name.lower().endswith(".img"):
            continue
        if best is None or size > best[1]:
            best = (name, size, info.crc32)
    if best is None:
        raise ArchiveImageError("ARCHIVE_NO_IMAGE", "Aucune image .img dans l'archive")
    return best


def _safe_output_name(entry_name: str) -> str:
    name = entry_name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not name or name.startswith(".") or not name.lower().endswith(".img"):
        raise ArchiveImageError("ARCHIVE_NO_IMAGE", f"Nom d'image refusé dans l'archive : {entry_name!r}")
    return name


def _crc32_of(path: Path, size: int, on_progress: Optional[ProgressCallback], should_cancel: Optional[CancelCheck]) -> int:
    crc = 0
    done = 0
    with open(path, "rb") as handle:
        while True:
            if should_cancel is not None and should_cancel():
                raise ArchiveExtractCancelled(f"Vérification annulée après {done} octets")
            block = handle.read(CHECK_BLOCK_BYTES)
            if not block:
                break
            crc = zlib.crc32(block, crc)
            done += len(block)
            if on_progress is not None:
                on_progress(done, size)
    return crc & 0xFFFFFFFF


def _already_extracted(
    final: Path,
    marker: Path,
    size: int,
    crc32: Optional[int],
    on_progress: Optional[ProgressCallback],
    should_cancel: Optional[CancelCheck],
) -> bool:
    """Image déjà sortie de cette archive lors d'un essai précédent : jamais
    marquée inachevée, bonne taille, et même CRC32 que celle annoncée par
    l'archive (relire 8 Go prend environ une minute, décompresser plus de
    cinq)."""
    if crc32 is None or marker.exists() or not final.is_file():
        return False
    try:
        if final.stat().st_size != size:
            return False
        return _crc32_of(final, size, on_progress, should_cancel) == crc32
    except OSError:
        return False


def extract_image(
    path: str,
    destination_dir: Optional[Path] = None,
    *,
    on_progress: Optional[ProgressCallback] = None,
    should_cancel: Optional[CancelCheck] = None,
) -> Path:
    """Décompresse l'image `.img` de l'archive 7-Zip dont `path` est un
    morceau (ou l'archive entière) dans `destination_dir` (par défaut : le
    dossier des morceaux) et renvoie son chemin.

    L'image est écrite **directement sous son nom final** : Windows a refusé
    pendant plus d'une minute de renommer un `.part` de 8 Go tout juste
    écrit (`[WinError 5]`, 2026-12-08, deux essais, 0.1.28 et 0.1.29). À la
    place, un fichier témoin `<image>.incomplet` existe pendant toute
    l'écriture et n'est supprimé qu'une fois l'image entière et sa CRC
    contrôlée : une image accompagnée de son témoin n'est jamais réutilisée.
    Une image déjà entière (pas de témoin, bonne taille, bonne CRC32) n'est
    pas refaite."""
    import py7zr  # import tardif : le worker élevé n'en a jamais besoin
    from py7zr.io import Py7zIO, WriterFactory

    parts = archive_parts(path)
    folder = Path(destination_dir) if destination_dir is not None else parts[0].parent
    reader = _ConcatReader(parts)
    final: Optional[Path] = None
    marker: Optional[Path] = None
    try:
        try:
            archive = py7zr.SevenZipFile(reader, mode="r")
        except Exception as exc:  # en-tête illisible : morceau manquant, tronqué ou abîmé
            raise ArchiveImageError("ARCHIVE_CORRUPT", f"Archive illisible : {exc}") from exc
        with archive:
            entry_name, size, crc32 = _image_entry(archive)
            folder.mkdir(parents=True, exist_ok=True)
            candidate = folder / _safe_output_name(entry_name)
            candidate_marker = candidate.with_name(candidate.name + INCOMPLETE_SUFFIX)
            if _already_extracted(candidate, candidate_marker, size, crc32, on_progress, should_cancel):
                return candidate
            free = shutil.disk_usage(folder).free
            if candidate.is_file():
                free += candidate.stat().st_size  # elle sera remplacée
            needed = size + FREE_SPACE_MARGIN_BYTES
            if free < needed:
                raise ArchiveImageError(
                    "ARCHIVE_NO_SPACE",
                    f"Place libre insuffisante dans {folder} : {free} octets, {needed} nécessaires",
                    needed_bytes=needed,
                )
            try:
                candidate_marker.write_bytes(b"")
                handle = open(candidate, "wb")
            except PermissionError as exc:
                raise ArchiveImageError(
                    "ARCHIVE_LOCKED", f"{candidate.name} est ouvert par un autre programme : {exc}"
                ) from exc
            final, marker = candidate, candidate_marker

            class _Writer(Py7zIO):
                def __init__(self) -> None:
                    self._handle = handle
                    self._done = 0

                def write(self, data) -> int:
                    if should_cancel is not None and should_cancel():
                        raise ArchiveExtractCancelled(f"Décompression annulée après {self._done} octets")
                    self._handle.write(data)
                    self._done += len(data)
                    if on_progress is not None:
                        on_progress(self._done, size)
                    return len(data)

                def read(self, size_=None) -> bytes:
                    return b""

                def seek(self, offset: int, whence: int = 0) -> int:
                    return self._handle.seek(offset, whence)

                def flush(self) -> None:
                    self._handle.flush()

                def size(self) -> int:
                    return self._done

            writers: List[_Writer] = []

            class _Factory(WriterFactory):
                def create(self, filename: str) -> Py7zIO:
                    if writers:  # une seule image attendue : jamais deux écritures dans le même fichier
                        raise ArchiveImageError("ARCHIVE_NO_IMAGE", "Plusieurs fichiers pour une même image")
                    writer = _Writer()
                    writers.append(writer)
                    return writer

            try:
                archive.extract(path=folder.resolve(), targets=[entry_name], factory=_Factory())
            except (ArchiveExtractCancelled, ArchiveImageError):
                raise
            except Exception as exc:  # CRC faux, données tronquées : py7zr, lzma lèvent chacun les leurs
                raise ArchiveImageError("ARCHIVE_CORRUPT", f"Décompression impossible : {exc}") from exc
            finally:
                handle.close()
            if not writers or writers[0].size() != size:
                done = writers[0].size() if writers else 0
                raise ArchiveImageError("ARCHIVE_CORRUPT", f"Image incomplète : {done} octets sur {size}")
            if on_progress is not None:
                on_progress(size, size)
            # Image entière et CRC contrôlée par py7zr : le témoin disparaît.
            try:
                marker.unlink()
            except FileNotFoundError:
                pass
            return final
    except BaseException:
        # Échec ou annulation : image retirée si possible ; sinon le témoin
        # reste, et elle ne sera jamais prise pour une image entière.
        if final is not None:
            try:
                final.unlink()
                if marker is not None and marker.exists():
                    marker.unlink()
            except OSError:
                pass
        raise
    finally:
        reader.close()


__all__ = [
    "ArchiveExtractCancelled",
    "ArchiveImageError",
    "archive_parts",
    "extract_image",
    "is_seven_zip_archive",
    "is_seven_zip_name",
]
