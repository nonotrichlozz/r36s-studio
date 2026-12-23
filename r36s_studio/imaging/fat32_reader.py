# Copyright (c) 2026 Arétro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Lecteur FAT32 en lecture seule, pendant de `exfat_reader.py` pour les
images de carte au menu d'origine (`cubegm/rkgame`) formatées en FAT32.

Cas réel (2026-12-16) : une carte de console au menu d'origine en FAT32
(étiquette OEM « MSDOS5.0 », formatée par Windows), sauvegardée en 16 Go et
restaurée sur 128 Go : « Utiliser toute la carte » n'était pas proposé (le
lecteur ne savait lire que l'exFAT), la copie brute a laissé 112 Go
inutilisés. Même interface que `ExFatVolume` (`walk`, `read_file`,
`used_bytes`, `label`, `cluster_size`) pour que `sf3000_clone.py` copie
l'un ou l'autre sans distinction.

Comme `exfat_reader.py`, **lève** `ExFatError` (nom historique : « image
illisible ou incohérente ») sur toute incohérence, au lieu de sauter un
fichier : une copie incomplète présentée comme réussie serait pire qu'un
refus. Spécification : Microsoft « FAT32 File System Specification »
(fatgen103)."""

from __future__ import annotations

import sys
import time
from array import array
from datetime import datetime
from typing import BinaryIO, Iterator, List, Optional, Tuple

from .card_probe import _Reader
from .exfat_reader import ATTR_DIRECTORY, ExFatEntry, ExFatError

_FAT_MASK = 0x0FFFFFFF
_BAD_CLUSTER = 0x0FFFFFF7
_END_OF_CHAIN = 0x0FFFFFF8
_ATTR_VOLUME_ID = 0x08
_ATTR_LONG_NAME = 0x0F
# Taille maximale d'un répertoire FAT (65 536 entrées de 32 octets).
_MAX_DIR_BYTES = 65536 * 32
# Indicateurs de casse de Windows (octet 12 de l'entrée courte) : nom ou
# extension en minuscules, sans entrée de nom long (ex. « cubegm »).
_LOWER_BASE = 0x08
_LOWER_EXT = 0x10


def is_fat32_boot_sector(boot: bytes) -> bool:
    return len(boot) >= 90 and boot[82:90] == b"FAT32   " and boot[510:512] == b"\x55\xaa"


def _decode_dos_time(date: int, clock: int) -> Optional[float]:
    """Date FAT (heure locale, comme la lit Windows) -> epoch."""
    try:
        moment = datetime(
            1980 + (date >> 9), (date >> 5) & 0x0F, date & 0x1F, clock >> 11, (clock >> 5) & 0x3F, (clock & 0x1F) * 2
        )
    except ValueError:
        return None
    return time.mktime(moment.timetuple())


def _lfn_checksum(short_name: bytes) -> int:
    total = 0
    for byte in short_name:
        total = (((total & 1) << 7) + (total >> 1) + byte) & 0xFF
    return total


def _short_name(entry: bytes) -> str:
    raw = bytearray(entry[0:11])
    if raw[0] == 0x05:  # premier caractère réellement 0xE5
        raw[0] = 0xE5
    base = bytes(raw[0:8]).decode("cp437").rstrip(" ")
    ext = bytes(raw[8:11]).decode("cp437").rstrip(" ")
    if entry[12] & _LOWER_BASE:
        base = base.lower()
    if entry[12] & _LOWER_EXT:
        ext = ext.lower()
    return f"{base}.{ext}" if ext else base


class Fat32Volume:
    filesystem = "fat32"

    def __init__(self, f: BinaryIO, partition_start_bytes: int):
        self._r = _Reader(f, partition_start_bytes)
        boot = self._r.read(0, 512)
        if not is_fat32_boot_sector(boot):
            raise ExFatError("la partition n'est pas en FAT32")
        bytes_per_sector = int.from_bytes(boot[11:13], "little")
        sectors_per_cluster = boot[13]
        reserved = int.from_bytes(boot[14:16], "little")
        num_fats = boot[16]
        fat_size = int.from_bytes(boot[36:40], "little")
        total_sectors = int.from_bytes(boot[32:36], "little")
        if bytes_per_sector not in (512, 1024, 2048, 4096) or not sectors_per_cluster or not num_fats or not fat_size:
            raise ExFatError("secteur de démarrage FAT32 incohérent")
        self.cluster_size = bytes_per_sector * sectors_per_cluster
        self.volume_bytes = total_sectors * bytes_per_sector
        self._fat_offset = reserved * bytes_per_sector
        first_data_sector = reserved + num_fats * fat_size
        self._heap_offset = first_data_sector * bytes_per_sector
        # Clusters de données réels, bornés par la taille de la FAT.
        self.cluster_count = min(
            (total_sectors - first_data_sector) // sectors_per_cluster, fat_size * bytes_per_sector // 4 - 2
        )
        self._root_cluster = int.from_bytes(boot[44:48], "little")
        boot_label = boot[71:82].decode("ascii", "replace").strip()
        self.label = "" if boot_label.upper() == "NO NAME" else boot_label
        root_label = self._root_label()
        if root_label is not None:
            self.label = root_label

    # --- clusters -----------------------------------------------------------

    def _next(self, cluster: int) -> int:
        return self._r.fat_entry(self._fat_offset, cluster, _FAT_MASK)

    def _valid(self, cluster: int) -> bool:
        return 2 <= cluster < self.cluster_count + 2

    def _chain(self, first: int, count: Optional[int], max_bytes: Optional[int] = None) -> List[int]:
        """`count` clusters de la chaîne (fichier), ou toute la chaîne
        jusqu'à sa fin (`count` None : répertoire)."""
        if count == 0:
            return []
        clusters: List[int] = []
        seen = set()
        cluster = first
        while count is None or len(clusters) < count:
            if not self._valid(cluster) or cluster in seen:
                raise ExFatError(f"chaîne de clusters interrompue (cluster {cluster})")
            if max_bytes is not None and len(clusters) * self.cluster_size >= max_bytes:
                raise ExFatError("répertoire démesuré")
            seen.add(cluster)
            clusters.append(cluster)
            nxt = self._next(cluster)
            if nxt >= _END_OF_CHAIN:
                if count is not None and len(clusters) < count:
                    raise ExFatError(f"chaîne de clusters trop courte (cluster {cluster})")
                break
            if nxt == _BAD_CLUSTER:
                raise ExFatError(f"cluster défectueux dans une chaîne (cluster {cluster})")
            cluster = nxt
        return clusters

    def _read_runs(self, clusters: List[int], length: int, chunk_size: int) -> Iterator[bytes]:
        chunk_clusters = max(1, chunk_size // self.cluster_size)
        i = 0
        while i < len(clusters) and length > 0:
            j = i + 1
            while j < len(clusters) and j - i < chunk_clusters and clusters[j] == clusters[j - 1] + 1:
                j += 1
            n = min(length, (j - i) * self.cluster_size)
            yield self._r.read(self._heap_offset + (clusters[i] - 2) * self.cluster_size, n)
            length -= n
            i = j

    # --- répertoires --------------------------------------------------------

    def _dir_data(self, first: int) -> bytes:
        clusters = self._chain(first, None, _MAX_DIR_BYTES)
        return b"".join(self._read_runs(clusters, len(clusters) * self.cluster_size, 4 * 1024 * 1024))

    def _root_label(self) -> Optional[str]:
        data = self._dir_data(self._root_cluster)
        for i in range(0, len(data) - 31, 32):
            e = data[i : i + 32]
            if e[0] == 0x00:
                break
            if e[0] != 0xE5 and e[11] & _ATTR_VOLUME_ID and e[11] != _ATTR_LONG_NAME:
                return e[0:11].decode("cp437").rstrip(" ")
        return None

    def _entries(self, parent: Tuple[str, ...], first: int) -> Iterator[ExFatEntry]:
        data = self._dir_data(first)
        lfn: dict = {}
        lfn_checksum: Optional[int] = None
        for i in range(0, len(data) - 31, 32):
            e = data[i : i + 32]
            if e[0] == 0x00:
                return
            if e[0] == 0xE5:
                lfn, lfn_checksum = {}, None
                continue
            attributes = e[11]
            if attributes == _ATTR_LONG_NAME:
                if e[0] & 0x40:  # dernier morceau, écrit en premier
                    lfn, lfn_checksum = {}, e[13]
                chars = (e[1:11] + e[14:26] + e[28:32]).decode("utf-16-le", "replace")
                lfn[e[0] & 0x1F] = chars.split("\x00")[0]
                continue
            if attributes & _ATTR_VOLUME_ID:
                lfn, lfn_checksum = {}, None
                continue
            if lfn and lfn_checksum == _lfn_checksum(e[0:11]):
                name = "".join(lfn[k] for k in sorted(lfn))
            else:
                name = _short_name(e)
            lfn, lfn_checksum = {}, None
            if name in (".", ".."):
                continue
            if not name:
                raise ExFatError("nom de fichier vide")
            is_dir = bool(attributes & ATTR_DIRECTORY)
            size = 0 if is_dir else int.from_bytes(e[28:32], "little")
            first_cluster = (int.from_bytes(e[20:22], "little") << 16) | int.from_bytes(e[26:28], "little")
            yield ExFatEntry(
                parts=parent + (name,),
                is_dir=is_dir,
                size=size,
                valid_size=size,
                first_cluster=first_cluster,
                no_fat_chain=False,
                attributes=attributes,
                mtime=_decode_dos_time(int.from_bytes(e[24:26], "little"), int.from_bytes(e[22:24], "little")),
            )

    def walk(self) -> Iterator[ExFatEntry]:
        """Toute l'arborescence, chaque dossier avant son contenu."""
        stack: List[Tuple[Tuple[str, ...], int]] = [((), self._root_cluster)]
        while stack:
            parent, first = stack.pop()
            children = list(self._entries(parent, first))
            for entry in children:
                yield entry
            for entry in reversed(children):
                if entry.is_dir:
                    if not self._valid(entry.first_cluster):
                        raise ExFatError(f"dossier sans cluster valide : {'/'.join(entry.parts)}")
                    stack.append((entry.parts, entry.first_cluster))

    def read_file(self, entry: ExFatEntry, chunk_size: int = 1024 * 1024) -> Iterator[bytes]:
        count = -(-entry.size // self.cluster_size)
        yield from self._read_runs(self._chain(entry.first_cluster, count), entry.size, chunk_size)

    def used_bytes(self) -> int:
        """Espace occupé d'après la FAT (clusters non libres)."""
        table = array("I", self._r.read(self._fat_offset, (self.cluster_count + 2) * 4))
        if sys.byteorder != "little":
            table.byteswap()
        # Entrée libre = 0 (les 4 bits hauts réservés sont à zéro en
        # pratique ; sinon le cluster compte comme occupé : estimation
        # seulement, pour les durées affichées).
        free = table[2:].count(0)
        return (self.cluster_count - free) * self.cluster_size


__all__ = ["Fat32Volume", "is_fat32_boot_sector"]
