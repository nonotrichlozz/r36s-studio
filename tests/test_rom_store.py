import hashlib

import pytest

from r36s_studio import rom_store


def _fake_script() -> bytes:
    return b"#!/bin/sh\necho test\n"


def test_prepare_places_installer_in_ports(tmp_path, monkeypatch):
    data = _fake_script()
    monkeypatch.setattr(rom_store, "SHA256", hashlib.sha256(data).hexdigest())
    root = rom_store.prepare(base_dir=tmp_path, fetch=lambda url: data)
    target = root / "ports" / rom_store.FILE_NAME
    assert target.read_bytes() == data
    assert not (root / "ports" / (rom_store.FILE_NAME + ".part")).exists()


def test_prepare_reuses_verified_file_without_download(tmp_path, monkeypatch):
    data = _fake_script()
    monkeypatch.setattr(rom_store, "SHA256", hashlib.sha256(data).hexdigest())
    rom_store.prepare(base_dir=tmp_path, fetch=lambda url: data)

    def no_network(url):
        raise AssertionError("ne doit pas retélécharger")

    rom_store.prepare(base_dir=tmp_path, fetch=no_network)


def test_prepare_rejects_wrong_checksum(tmp_path):
    with pytest.raises(rom_store.RomStoreChecksumMismatch):
        rom_store.prepare(base_dir=tmp_path, fetch=lambda url: b"pas le bon fichier")
    assert not (rom_store.staging_dir(tmp_path) / "ports" / rom_store.FILE_NAME).exists()


def test_url_is_pinned_to_release_tag():
    assert f"store-v{rom_store.VERSION}/" in rom_store.URL
    assert rom_store.URL.startswith("https://")
    assert len(rom_store.SHA256) == 64
