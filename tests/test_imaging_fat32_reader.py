"""« Utiliser toute la carte » depuis une image de carte au menu d'origine
en FAT32 (`imaging/fat32_reader.py`, `imaging/sf3000_clone.py`).

Cas réel du 2026-12-16 : image FAT32 (« MSDOS5.0 ») de 16 Go restaurée en
copie brute sur une carte de 128 Go, « Utiliser toute la carte » jamais
proposé. Images FAT32 construites dans `tmp_path` : structure vide écrite
par le vrai formateur (`imaging/fat32.py::format_fat32`), fichiers et
dossiers posés ici selon la spécification (noms longs, nom court en
minuscules sans nom long, fichier fragmenté, dossier sur plusieurs
clusters). Aucun vrai périphérique."""

from __future__ import annotations

import contextlib
import hashlib
import json
import struct
from unittest.mock import patch

import pytest

from r36s_studio import __main__ as cli
from r36s_studio.devices import Device
from r36s_studio.imaging import sf3000_clone
from r36s_studio.imaging.exfat_reader import ExFatError
from r36s_studio.imaging.fat32 import RESERVED_SECTORS, format_fat32, plan_fat32_layout
from r36s_studio.imaging.fat32_reader import Fat32Volume

SECTOR = 512
PART_LBA = 32
PART_BYTES = 40 * 1024 * 1024  # 1 secteur par cluster : dossiers sur plusieurs clusters
EOC = 0x0FFFFFFF
STAMP_DATE = ((2024 - 1980) << 9) | (5 << 5) | 6
STAMP_TIME = (10 << 11) | (20 << 5) | (30 // 2)

BIG = bytes(range(256)) * 40  # 10 240 octets, 20 clusters
FRAG = b"F" * 1500


def _lfn_checksum(short: bytes) -> int:
    total = 0
    for byte in short:
        total = (((total & 1) << 7) + (total >> 1) + byte) & 0xFF
    return total


class _Builder:
    def __init__(self, path, label):
        self.path = path
        with open(path, "wb") as f:
            f.truncate(PART_LBA * SECTOR + PART_BYTES + 1024 * 1024)
            mbr = bytearray(SECTOR)
            mbr[440:444] = b"\x12\x34\x56\x78"
            entry = bytearray(16)
            entry[4] = 0x0C
            entry[8:12] = PART_LBA.to_bytes(4, "little")
            entry[12:16] = (PART_BYTES // SECTOR).to_bytes(4, "little")
            mbr[446:462] = entry
            mbr[510:512] = b"\x55\xaa"
            f.write(mbr)
        format_fat32(str(path), PART_LBA * SECTOR, PART_BYTES, label)
        layout = plan_fat32_layout(PART_BYTES // SECTOR, PART_BYTES)
        self.cluster = layout.sectors_per_cluster * SECTOR
        self.fat = [PART_LBA * SECTOR + RESERVED_SECTORS * SECTOR + k * layout.fat_size_sectors * SECTOR for k in range(2)]
        self.heap = PART_LBA * SECTOR + layout.first_data_sector * SECTOR
        self.next_free = 3
        self.f = open(path, "r+b")
        self.serial = 0

    def close(self):
        self.f.close()

    def _set_fat(self, cluster, value):
        for base in self.fat:
            self.f.seek(base + 4 * cluster)
            self.f.write(struct.pack("<I", value))

    def _alloc(self, count, gap=False):
        clusters = []
        for _ in range(count):
            clusters.append(self.next_free)
            self.next_free += 2 if gap else 1
        for a, b in zip(clusters, clusters[1:] + [None]):
            self._set_fat(a, b if b is not None else EOC)
        return clusters

    def _write(self, clusters, data):
        for i, c in enumerate(clusters):
            self.f.seek(self.heap + (c - 2) * self.cluster)
            self.f.write(data[i * self.cluster : (i + 1) * self.cluster])

    def _entries(self, name, attr, first, size, short=None, case=0):
        if short is None:
            self.serial += 1
            short = f"F{self.serial:05d}~1".encode().ljust(8) + b"   "
            units = [ord(c) for c in name] + [0]
            units += [0xFFFF] * (-len(units) % 13)
            chunks = [units[i : i + 13] for i in range(0, len(units), 13)]
            out = []
            for seq in range(len(chunks), 0, -1):
                e = bytearray(32)
                e[0] = seq | (0x40 if seq == len(chunks) else 0)
                c = b"".join(struct.pack("<H", u) for u in chunks[seq - 1])
                e[1:11], e[14:26], e[28:32] = c[0:10], c[10:22], c[22:26]
                e[11], e[13] = 0x0F, _lfn_checksum(short)
                out.append(bytes(e))
        else:
            out = []
        e = bytearray(32)
        e[0:11] = short
        e[11], e[12] = attr, case
        struct.pack_into("<HHHH", e, 20, first >> 16, STAMP_TIME, STAMP_DATE, first & 0xFFFF)
        struct.pack_into("<I", e, 28, size)
        out.append(bytes(e))
        return b"".join(out)

    def add_dir(self, cluster, parent_cluster, items, root=False):
        """Pose `items` dans le dossier qui commence à `cluster`."""
        data = b""
        if not root:
            data += self._entries(".", 0x10, cluster, 0, short=b".          ")
            data += self._entries("..", 0x10, parent_cluster, 0, short=b"..         ")
        else:
            data += bytes(32)  # étiquette posée par format_fat32, gardée
        for item in items:
            kind, name = item[0], item[1]
            opts = item[3] if len(item) > 3 else {}
            if kind == "dir":
                (sub,) = self._alloc(1)
                self._write([sub], bytes(self.cluster))
                data += self._entries(name, 0x10, sub, 0, short=opts.get("short"), case=opts.get("case", 0))
                self.add_dir(sub, 0 if root else cluster, item[2])
            else:
                content = item[2]
                count = -(-len(content) // self.cluster)
                clusters = self._alloc(count, gap=opts.get("fragmented", False)) if count else [0]
                if count:
                    self._write(clusters, content)
                data += self._entries(name, opts.get("attrs", 0x20), clusters[0], len(content),
                                      short=opts.get("short"), case=opts.get("case", 0))
        if root:
            self.f.seek(self.heap)
            label = self.f.read(32)
            data = label + data[32:]
        count = -(-len(data) // self.cluster)
        extra = self._alloc(count - 1) if count > 1 else []
        if extra:
            self._set_fat(cluster, extra[0])
        chain = [cluster] + extra
        data = data.ljust(count * self.cluster, b"\x00")
        self._write(chain, data)


def build_fat32_image(path, tree, label="SDXC"):
    b = _Builder(path, label)
    try:
        b.add_dir(2, 0, tree, root=True)
    finally:
        b.close()
    return path


def tree():
    many = [("file", f"jeu numéro {i:02d}.gba", f"jeu {i}".encode()) for i in range(40)]
    return [
        ("dir", "cubegm", [
            ("file", "rkgame", b"\x7fELF" + b"r" * 3000, {"short": b"RKGAME     ", "case": 0x08}),
            ("file", "setting.xml", b"<xml/>", {"short": b"SETTING XML", "case": 0x18}),
        ], {"short": b"CUBEGM     ", "case": 0x08}),
        ("dir", "PS", [
            ("file", "Crash Bandicoot 3.img", BIG),
            ("file", "fragmenté.bin", FRAG, {"fragmented": True}),
            ("file", "vide.txt", b""),
            ("file", "caché.dat", b"h", {"attrs": 0x22}),
        ]),
        ("dir", "GBA", many),
        ("dir", "System Volume Information", [("file", "IndexerVolumeGuid", b"guid")]),
    ]


@pytest.fixture
def image(tmp_path):
    return build_fat32_image(tmp_path / "saver.img", tree())


def _device(size_bytes=128 * 1024**3, path="\\\\.\\PhysicalDrive9902") -> Device:
    return Device(path=path, display="Carte factice", size_bytes=size_bytes, removable=True, bus="USB",
                  is_system=False, mountpoints=[])


# --- lecteur FAT32 -------------------------------------------------------------


def test_fat32_image_opens_as_a_card_with_the_original_menu(image):
    with sf3000_clone.open_sf3000_image(str(image)) as (_f, volume):
        assert isinstance(volume, Fat32Volume)
        assert volume.filesystem == "fat32"
        assert volume.label == "SDXC"
        paths = ["/".join(e.parts) for e in volume.walk()]
    # Nom court en minuscules sans nom long (indicateurs de casse de Windows).
    assert "cubegm/rkgame" in paths and "cubegm/setting.xml" in paths
    assert "PS/fragmenté.bin" in paths and "GBA/jeu numéro 39.gba" in paths
    # Chaque dossier avant son contenu ; ni « . » ni « .. ».
    assert paths.index("PS") < paths.index("PS/vide.txt")
    assert not [p for p in paths if p.endswith("/.") or p.endswith("/..")]


def test_fat32_read_file_contiguous_fragmented_and_empty(image):
    with sf3000_clone.open_sf3000_image(str(image)) as (_f, volume):
        files = {"/".join(e.parts): e for e in volume.walk() if not e.is_dir}
        read = lambda p: b"".join(volume.read_file(files[p], 1024))  # noqa: E731
        assert read("PS/Crash Bandicoot 3.img") == BIG
        assert read("PS/fragmenté.bin") == FRAG
        assert read("PS/vide.txt") == b""
        assert files["PS/caché.dat"].attributes & 0x02
        assert files["cubegm/rkgame"].mtime is not None


def test_fat32_used_bytes_counts_allocated_clusters(image):
    with sf3000_clone.open_sf3000_image(str(image)) as (_f, volume):
        content = sf3000_clone.scan_image(volume)
        assert content.total_bytes <= volume.used_bytes() < 1024 * 1024
        assert content.file_count == 2 + 4 + 40  # System Volume Information sautée


def test_fat32_looping_chain_raises_instead_of_hanging(tmp_path):
    path = build_fat32_image(tmp_path / "boucle.img", tree())
    with open(path, "rb") as f:
        volume = Fat32Volume(f, PART_LBA * SECTOR)
        big = next(e for e in volume.walk() if e.parts[-1] == "Crash Bandicoot 3.img")
    fat = PART_LBA * SECTOR + RESERVED_SECTORS * SECTOR
    with open(path, "r+b") as f:
        f.seek(fat + 4 * (big.first_cluster + 1))
        f.write(struct.pack("<I", big.first_cluster))
    with open(path, "rb") as f:
        volume = Fat32Volume(f, PART_LBA * SECTOR)
        with pytest.raises(ExFatError):
            b"".join(volume.read_file(big))


def test_whole_card_is_offered_for_a_fat32_image(image, monkeypatch):
    monkeypatch.setattr(sf3000_clone.platform, "system", lambda: "Windows")
    assert sf3000_clone.whole_card_used_bytes(str(image), _device()) > 0


def test_head_for_a_fat32_image_declares_a_fat32_partition(image):
    head = sf3000_clone.build_head(image.read_bytes()[: sf3000_clone.HEAD_BYTES], _device(), "fat32")
    assert head[446 + 4] == 0x0C
    assert head[440:444] == b"\x12\x34\x56\x78"


# --- formatage ------------------------------------------------------------------


def test_windows_formats_fat32_itself_then_asks_for_a_drive_letter(tmp_path, monkeypatch):
    card = tmp_path / "carte.bin"
    size = 80 * 1024 * 1024
    with open(card, "wb") as f:
        f.truncate(size)
    device = _device(size_bytes=size)

    @contextlib.contextmanager
    def fake_target(_device):
        yield str(card)

    monkeypatch.setattr(sf3000_clone.platform, "system", lambda: "Windows")
    monkeypatch.setattr(sf3000_clone, "prepared_write_target", fake_target)
    monkeypatch.setattr(sf3000_clone.time, "sleep", lambda s: None)
    with patch("r36s_studio.imaging.reset_card._windows_assign_drive_letter_after_raw_format", return_value="E") as letter, \
         patch("r36s_studio.imaging.games_partition._format_windows") as native:
        assert sf3000_clone.format_whole_card(device, "SDXC", "fat32") == "E"
    letter.assert_called_once_with(device.path)
    native.assert_not_called()  # Format-Volume refuse le FAT32 au-delà de 32 Go
    with open(card, "rb") as f:
        volume = Fat32Volume(f, sf3000_clone.HEAD_BYTES)
        assert volume.label == "SDXC"
        assert list(volume.walk()) == []
        expected = sf3000_clone.partition_sector_count(device) * SECTOR
        assert volume.volume_bytes == expected


def test_macos_formats_fat32_with_newfs_msdos(monkeypatch):
    import plistlib
    import subprocess

    device = _device(path="/dev/disk9903")
    new = {"PartitionMapPartitionOffset": sf3000_clone.HEAD_BYTES,
           "TotalSize": sf3000_clone.partition_sector_count(device) * SECTOR, "MountPoint": "/Volumes/SDXC"}
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=plistlib.dumps(new), stderr=b"")

    monkeypatch.setattr(sf3000_clone.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(sf3000_clone.subprocess, "run", fake_run)
    assert sf3000_clone.format_whole_card(device, "SDXC", "fat32") == "/Volumes/SDXC"
    assert ["/sbin/newfs_msdos", "-F", "32", "-c", "64", "-v", "SDXC", "/dev/rdisk9903s1"] in calls
    assert not [c for c in calls if c[0].endswith("newfs_exfat")]


# --- commande clone-sf3000 ----------------------------------------------------


def test_cli_clone_of_a_fat32_image_keeps_fat32_and_copies_everything(image, tmp_path, capsys):
    card = tmp_path / "carte"
    card.mkdir()
    device = _device()
    with patch.object(cli.platform, "system", return_value="Windows"), \
         patch("r36s_studio.__main__.list_devices", return_value=[device]), \
         patch.object(sf3000_clone, "write_layout") as layout, \
         patch.object(sf3000_clone, "format_whole_card", return_value="Z") as fmt, \
         patch.object(sf3000_clone, "drop_volume_cache", side_effect=lambda device, root: root), \
         patch.object(sf3000_clone, "long_path_root", return_value=str(card)), \
         patch.object(sf3000_clone, "_set_attributes"), \
         patch("r36s_studio.__main__.is_sf3000_card", return_value=True):
        args = cli.build_parser().parse_args(["clone-sf3000", "--image", str(image), "--device", device.path, "--worker"])
        code = args.func(args)
    out = capsys.readouterr().out
    assert code == 0, out
    assert layout.call_args[0][1][446 + 4] == 0x0C
    assert fmt.call_args[0][1:] == ("SDXC", "fat32")
    messages = [json.loads(line).get("msg", "") for line in out.splitlines() if line.startswith("{")]
    assert any("Formatage FAT32" in m for m in messages)
    assert (card / "cubegm" / "rkgame").read_bytes().startswith(b"\x7fELF")
    assert hashlib.sha256((card / "PS" / "Crash Bandicoot 3.img").read_bytes()).digest() == hashlib.sha256(BIG).digest()
    assert (card / "GBA" / "jeu numéro 07.gba").read_bytes() == b"jeu 7"
    assert not (card / "System Volume Information").exists()
    assert not sf3000_clone.has_marker(str(card))
