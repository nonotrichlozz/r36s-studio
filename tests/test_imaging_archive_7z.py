"""Tests de `imaging/archive_7z.py` -- image système dans une archive
7-Zip, entière ou découpée en morceaux `.7z.001`, `.7z.002`... (dArkOSen,
2026-12-08). Les archives sont fabriquées par py7zr dans `tmp_path`."""

from __future__ import annotations

import os
from collections import namedtuple

import py7zr
import pytest

from r36s_studio.imaging import archive_7z
from r36s_studio.imaging.archive_7z import (
    ArchiveExtractCancelled,
    ArchiveImageError,
    archive_parts,
    extract_image,
    is_seven_zip_archive,
    is_seven_zip_name,
)


def _image_bytes(size=3 * 1024 * 1024):
    # Contenu peu compressible mais déterministe.
    return bytes((i * 131 + (i >> 9)) % 251 for i in range(size))


def _make_archive(tmp_path, image, inner="dArkOSen_R36_11112026.img", extra=None):
    archive = tmp_path / "dArkOSen_R36_11112026.7z"
    source = tmp_path / "source"
    source.mkdir(exist_ok=True)
    (source / inner).parent.mkdir(parents=True, exist_ok=True)
    (source / inner).write_bytes(image)
    with py7zr.SevenZipFile(archive, "w") as out:
        out.write(source / inner, arcname=inner)
        for name, data in (extra or {}).items():
            (source / name).write_bytes(data)
            out.write(source / name, arcname=name)
    return archive


def _split(archive, parts):
    data = archive.read_bytes()
    size = -(-len(data) // parts)
    paths = []
    for index in range(parts):
        part = archive.with_name(f"{archive.name}.{index + 1:03d}")
        part.write_bytes(data[index * size : (index + 1) * size])
        paths.append(part)
    archive.unlink()
    return paths


def test_names_and_header_are_recognized(tmp_path):
    assert is_seven_zip_name("C:/x/dArkOSen_R36_11112026.7z.001")
    assert is_seven_zip_name("a.7z") and is_seven_zip_name("a.7Z.002")
    assert not is_seven_zip_name("a.img") and not is_seven_zip_name("a.7z.1")
    renamed = tmp_path / "pas-une-image.img"
    renamed.write_bytes(archive_7z.SEVEN_ZIP_SIGNATURE + b"reste")
    assert is_seven_zip_archive(str(renamed))
    plain = tmp_path / "vraie.img"
    plain.write_bytes(b"\x00" * 16)
    assert not is_seven_zip_archive(str(plain))
    assert not is_seven_zip_archive(str(tmp_path / "absent.img"))


def test_split_archive_is_extracted_from_any_part(tmp_path):
    image = _image_bytes()
    parts = _split(_make_archive(tmp_path, image), 3)
    progress = []
    result = extract_image(str(parts[1]), on_progress=lambda done, total: progress.append((done, total)))
    assert result == tmp_path / "dArkOSen_R36_11112026.img"
    assert result.read_bytes() == image
    assert progress[-1] == (len(image), len(image))
    assert not list(tmp_path.glob("*.incomplet"))


def test_whole_archive_and_nested_image_name(tmp_path):
    image = _image_bytes(512 * 1024)
    archive = _make_archive(tmp_path, image, inner="dossier/systeme.img", extra={"lisezmoi.txt": b"bonjour"})
    out = tmp_path / "sortie"
    result = extract_image(str(archive), out)
    assert result == out / "systeme.img"
    assert result.read_bytes() == image


def test_parts_must_be_complete(tmp_path):
    parts = _split(_make_archive(tmp_path, _image_bytes(1024 * 1024)), 3)
    assert archive_parts(str(parts[2])) == parts
    parts[1].unlink()  # trou au milieu
    with pytest.raises(ArchiveImageError) as err:
        archive_parts(str(parts[0]))
    assert err.value.code == "ARCHIVE_PART_MISSING"
    parts[0].unlink()  # plus de .001
    with pytest.raises(ArchiveImageError) as err:
        archive_parts(str(parts[2]))
    assert err.value.code == "ARCHIVE_PART_MISSING"


def test_missing_last_part_is_reported_as_corrupt(tmp_path):
    parts = _split(_make_archive(tmp_path, _image_bytes()), 2)
    parts[1].unlink()  # le .001 seul : en-tête de fin absent
    with pytest.raises(ArchiveImageError) as err:
        extract_image(str(parts[0]))
    assert err.value.code == "ARCHIVE_CORRUPT"
    assert not (tmp_path / "dArkOSen_R36_11112026.img").exists()


def test_damaged_data_never_leaves_an_image(tmp_path):
    image = _image_bytes()
    parts = _split(_make_archive(tmp_path, image), 2)
    data = bytearray(parts[0].read_bytes())
    data[len(data) // 2] ^= 0xFF  # au milieu des données compressées
    parts[0].write_bytes(bytes(data))
    with pytest.raises(ArchiveImageError) as err:
        extract_image(str(parts[0]))
    assert err.value.code == "ARCHIVE_CORRUPT"
    assert not (tmp_path / "dArkOSen_R36_11112026.img").exists()
    assert not list(tmp_path.glob("*.incomplet"))


def test_archive_without_image_is_refused(tmp_path):
    source = tmp_path / "notes.txt"
    source.write_bytes(b"rien")
    archive = tmp_path / "x.7z"
    with py7zr.SevenZipFile(archive, "w") as out:
        out.write(source, arcname="notes.txt")
    with pytest.raises(ArchiveImageError) as err:
        extract_image(str(archive))
    assert err.value.code == "ARCHIVE_NO_IMAGE"


def test_not_enough_space_is_refused_before_writing(tmp_path, monkeypatch):
    archive = _make_archive(tmp_path, _image_bytes(256 * 1024))
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(archive_7z.shutil, "disk_usage", lambda path: usage(10, 10, 1000))
    with pytest.raises(ArchiveImageError) as err:
        extract_image(str(archive))
    assert err.value.code == "ARCHIVE_NO_SPACE"
    assert err.value.needed_bytes > 256 * 1024
    assert not (tmp_path / "dArkOSen_R36_11112026.img").exists()


def test_cancel_removes_the_partial_image(tmp_path):
    parts = _split(_make_archive(tmp_path, _image_bytes()), 2)
    # Annulé dès le premier bloc décompressé (py7zr peut tout écrire d'un coup
    # pour une petite image).
    with pytest.raises(ArchiveExtractCancelled):
        extract_image(str(parts[0]), should_cancel=lambda: True)
    assert not (tmp_path / "dArkOSen_R36_11112026.img").exists()
    assert not list(tmp_path.glob("*.incomplet"))


def test_existing_image_is_replaced_only_on_success(tmp_path):
    image = _image_bytes(512 * 1024)
    archive = _make_archive(tmp_path, image)
    old = tmp_path / "dArkOSen_R36_11112026.img"
    old.write_bytes(b"ancienne")
    assert extract_image(str(archive)).read_bytes() == image
    assert os.path.getsize(old) == len(image)



def test_image_is_written_in_place_and_the_marker_removed(tmp_path):
    """Plus de renommage `.part` -> `.img` (refusé par Windows pendant plus
    d'une minute, 2026-12-08) : écriture directe, témoin `.incomplet`
    retiré à la fin."""
    image = _image_bytes(256 * 1024)
    result = extract_image(str(_make_archive(tmp_path, image)))
    assert result.read_bytes() == image
    assert not list(tmp_path.glob("*.incomplet")) and not list(tmp_path.glob("*.part"))


def test_complete_image_from_a_previous_try_is_reused(tmp_path, monkeypatch):
    image = _image_bytes(256 * 1024)
    archive = _make_archive(tmp_path, image)
    first = extract_image(str(archive))
    progress = []

    def must_not_extract(*args, **kwargs):
        raise AssertionError("décompressée une deuxième fois")

    monkeypatch.setattr(py7zr.SevenZipFile, "extract", must_not_extract)
    again = extract_image(str(archive), on_progress=lambda done, total: progress.append((done, total)))
    assert again == first and again.read_bytes() == image
    assert progress[-1] == (len(image), len(image))  # relecture suivie


def test_image_marked_incomplete_or_altered_is_redone(tmp_path):
    image = _image_bytes(256 * 1024)
    archive = _make_archive(tmp_path, image)
    target = extract_image(str(archive))
    marker = target.with_name(target.name + ".incomplet")
    marker.write_bytes(b"")  # essai précédent interrompu
    assert extract_image(str(archive)).read_bytes() == image
    assert not marker.exists()
    data = bytearray(target.read_bytes())
    data[100] ^= 0xFF  # même taille, contenu différent
    target.write_bytes(bytes(data))
    assert extract_image(str(archive)).read_bytes() == image


def test_image_opened_by_another_program_gives_a_clear_code(tmp_path, monkeypatch):
    archive = _make_archive(tmp_path, _image_bytes(256 * 1024))
    real_open = open

    def locked_open(path, mode="r", *args, **kwargs):
        if str(path).endswith(".img") and "w" in mode:
            raise PermissionError(5, "Accès refusé")
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(archive_7z, "open", locked_open, raising=False)
    with pytest.raises(ArchiveImageError) as err:
        extract_image(str(archive))
    assert err.value.code == "ARCHIVE_LOCKED"
