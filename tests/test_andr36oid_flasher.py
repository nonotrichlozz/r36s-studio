# Copyright (c) 2026 Aretro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Outil officiel d'andr36oid (2026-12-28) : choix du fichier selon
l'ordinateur, décompression sûre, ouverture, entrée du catalogue et bouton
de la fenêtre Choix du fichier."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

import pytest

from r36s_studio import andr36oid_flasher
from r36s_studio.andr36oid_flasher import EXE_NAME, FlasherToolError, asset_pattern, extract, launch
from r36s_studio.identify.firmware_catalog import FIRMWARE_BY_ID

# Vraie liste de la release v1.1.1 (API GitHub, 2026-12-28).
_RELEASE_ASSETS = [
    "andr36oid-sdflasher-v1.1.1-windows-amd64-portable.zip",
    "andr36oid-sdflasher-v1.1.1-windows-arm64-portable.zip",
    "andr36oid-sdflasher-1.1.1-linux-amd64.AppImage",
    "andr36oid-sdflasher-1.1.1-linux-amd64.deb",
    "andr36oid-sdflasher-1.1.1-linux-arm64.AppImage",
    "andr36oid-sdflasher-1.1.1-linux-arm64.deb",
    "andr36oid-sdflasher-v1.1.1-android-mapping.txt",
    "andr36oid-sdflasher-v1.1.1-android-universal.apk",
    "andr36oid-sdflasher-v1.1.1-linux-amd64.flatpak",
    "andr36oid-sdflasher-v1.1.1-linux-arm64.flatpak",
    "andr36oid-sdflasher-v1.1.1-macos-amd64.zip",
    "andr36oid-sdflasher-v1.1.1-macos-arm64.zip",
    "SHA256SUMS",
]


def _matching(pattern):
    return [name for name in _RELEASE_ASSETS if re.search(pattern, name)]


def test_windows_gets_the_portable_zip_of_its_processor():
    assert _matching(asset_pattern("Windows", "AMD64")) == [_RELEASE_ASSETS[0]]
    assert _matching(asset_pattern("Windows", "ARM64")) == [_RELEASE_ASSETS[1]]
    # Nom de la v1.0.4 (`x64`) toujours accepté.
    assert re.search(asset_pattern("Windows", "AMD64"), "andr36oid-sdflasher-v1.0.4-windows-x64-portable.zip")


def test_other_computers_keep_the_versions_page():
    assert asset_pattern("Linux", "x86_64") is None
    assert asset_pattern("Darwin", "arm64") is None


def _make_zip(path: Path, members):
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return path


def test_extract_puts_the_tool_in_a_folder_named_after_the_zip(tmp_path):
    zip_path = _make_zip(
        tmp_path / _RELEASE_ASSETS[0],
        {EXE_NAME: b"exe", "andr36oid-sdflasher-helper.exe": b"helper", "opengl32.dll": b"dll", "licenses/GPL.txt": b"gpl"},
    )
    exe = extract(zip_path, tmp_path / "Outils")
    assert exe == tmp_path / "Outils" / "andr36oid-sdflasher-v1.1.1-windows-amd64-portable" / EXE_NAME
    assert exe.read_bytes() == b"exe"
    assert (exe.parent / "licenses" / "GPL.txt").read_bytes() == b"gpl"
    assert not list((tmp_path / "Outils").glob("*.incomplet"))
    # Déjà décompressé : réutilisé tel quel.
    exe.write_bytes(b"deja-la")
    assert extract(zip_path, tmp_path / "Outils").read_bytes() == b"deja-la"


@pytest.mark.parametrize("bad_name", ["../evil.exe", "/abs/evil.exe", "C:/evil.exe", "sub/../../evil.exe"])
def test_extract_refuses_paths_leaving_the_folder(tmp_path, bad_name):
    zip_path = _make_zip(tmp_path / "outil.zip", {EXE_NAME: b"exe", bad_name: b"x"})
    with pytest.raises(FlasherToolError):
        extract(zip_path, tmp_path / "Outils")
    assert not (tmp_path / "evil.exe").exists()
    assert not (tmp_path / "Outils" / "outil").exists()


def test_extract_refuses_an_archive_without_the_tool(tmp_path):
    zip_path = _make_zip(tmp_path / "outil.zip", {"readme.txt": b"x"})
    with pytest.raises(FlasherToolError):
        extract(zip_path, tmp_path / "Outils")


def test_extract_refuses_a_damaged_archive(tmp_path):
    zip_path = tmp_path / "outil.zip"
    zip_path.write_bytes(b"pas une archive")
    with pytest.raises(FlasherToolError):
        extract(zip_path, tmp_path / "Outils")


def test_launch_opens_the_tool_from_its_folder(tmp_path):
    exe = tmp_path / EXE_NAME
    exe.write_bytes(b"exe")
    calls = []
    launch(exe, popen=lambda args, **kwargs: calls.append((args, kwargs)))
    assert calls[0][0] == [str(exe)]
    assert calls[0][1]["cwd"] == str(tmp_path)


def test_launch_reports_a_tool_that_cannot_start(tmp_path):
    exe = tmp_path / EXE_NAME
    exe.write_bytes(b"exe")

    def refuse(args, **kwargs):
        raise OSError("refusé")

    with pytest.raises(FlasherToolError):
        launch(exe, popen=refuse)
    with pytest.raises(FlasherToolError):
        launch(tmp_path / "absent.exe", popen=lambda *a, **k: None)


def test_tools_folder_can_be_forced(tmp_path):
    assert andr36oid_flasher.tools_dir(tmp_path) == tmp_path / "Outils" / "andr36oid SD Flasher"


def test_tools_folder_is_outside_documents_on_windows(tmp_path, monkeypatch):
    """Premier essai réel (2026-12-28) : dans Documents, l'outil s'est vu
    refuser ses renommages (« Accès refusé ») -- sous Windows il va dans
    LOCALAPPDATA."""
    monkeypatch.setattr(andr36oid_flasher.platform, "system", lambda: "Windows")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert andr36oid_flasher.tools_dir() == tmp_path / "Local" / "R36S Studio" / "Outils" / "andr36oid SD Flasher"
    monkeypatch.delenv("LOCALAPPDATA")
    assert "Documents" in andr36oid_flasher.tools_dir().parts


def test_tools_folder_stays_in_documents_elsewhere(monkeypatch):
    monkeypatch.setattr(andr36oid_flasher.platform, "system", lambda: "Linux")
    assert "Documents" in andr36oid_flasher.tools_dir().parts


def test_catalog_entry_uses_the_official_tool():
    entry = FIRMWARE_BY_ID["andr36oid"]
    assert entry.flasher_tool and entry.is_android
    assert entry.auto_download is None
    # Repli des ordinateurs sans version portable : la page des versions.
    assert entry.releases_url is not None
    assert entry.first_boot_note_key == "andr36oid_tool_note"
    assert all(not other.flasher_tool for other in FIRMWARE_BY_ID.values() if other.id != "andr36oid")


def test_file_dialog_offers_the_tool_button_on_windows(qapp, monkeypatch):
    from r36s_studio.gui.screens import FileDialog

    monkeypatch.setattr(andr36oid_flasher, "asset_pattern", lambda *a, **k: "^x$")
    dialog = FileDialog()
    dialog.show()
    dialog.set_mode("flash", firmware="andr36oid")
    assert dialog._flasher_tool_button.isVisible() is True
    assert dialog._releases_button.isVisible() is False
    assert dialog._rocknix_download_button.isVisible() is False
    emitted = []
    dialog.flasher_tool_requested.connect(emitted.append)
    dialog._flasher_tool_button.click()
    assert emitted == ["andr36oid"]

    dialog.set_mode("flash", firmware="arkos")
    assert dialog._flasher_tool_button.isVisible() is False
    dialog.set_mode("backup")
    assert dialog._flasher_tool_button.isVisible() is False


def test_file_dialog_keeps_the_versions_page_elsewhere(qapp, monkeypatch):
    from r36s_studio.gui.screens import FileDialog

    monkeypatch.setattr(andr36oid_flasher, "asset_pattern", lambda *a, **k: None)
    dialog = FileDialog()
    dialog.show()
    dialog.set_mode("flash", firmware="andr36oid")
    assert dialog._flasher_tool_button.isVisible() is False
    assert dialog._releases_button.isVisible() is True


# --- Le vrai parcours du bouton (bug du 2026-12-28 : le `.zip` de l'outil
# était écarté par le filtre des images flashables) ---------------------

class _FakeResponse:
    def __init__(self, body: bytes):
        self._body = body

    def read(self, n=-1):
        data, self._body = (self._body, b"") if n is None or n < 0 else (self._body[:n], self._body[n:])
        return data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _latest_release_opener(assets):
    import json

    body = json.dumps({"tag_name": "v1.1.1", "draft": False, "prerelease": False, "body": "", "assets": assets}).encode()
    return lambda url, data=None: _FakeResponse(body)


def _asset(name, digest="sha256:" + "ab" * 32):
    return {
        "name": name,
        "browser_download_url": f"https://github.com/andr36oid/andr36oid_sdflasher/releases/download/v1.1.1/{name}",
        "size": 40_000_000,
        "digest": digest,
    }


def test_button_download_finds_the_windows_zip_of_the_real_release():
    from r36s_studio.consoles_diverses.telechargement import resoudre

    names = _RELEASE_ASSETS
    fichier = resoudre(
        andr36oid_flasher.telechargement("Windows", "AMD64"),
        opener=_latest_release_opener([_asset(n) for n in names]),
    )
    assert fichier.nom == "andr36oid-sdflasher-v1.1.1-windows-amd64-portable.zip"
    assert fichier.sha256 == "ab" * 32


def test_button_download_refuses_a_zip_without_checksum():
    from r36s_studio.consoles_diverses.telechargement import TelechargementErreur, resoudre

    with pytest.raises(TelechargementErreur):
        resoudre(
            andr36oid_flasher.telechargement("Windows", "AMD64"),
            opener=_latest_release_opener([_asset("andr36oid-sdflasher-v1.1.1-windows-amd64-portable.zip", digest=None)]),
        )


def test_firmware_downloads_still_refuse_zips():
    """Le `.zip` n'est accepté que pour l'outil : un firmware ordinaire (ou
    une fiche du catalogue distant) ne télécharge toujours que des images."""
    from r36s_studio.consoles_diverses.telechargement import Telechargement, TelechargementErreur, resoudre

    ordinaire = Telechargement(depot=andr36oid_flasher.REPO, motif_fichier=r"\.zip$", exiger_sha256=True)
    with pytest.raises(TelechargementErreur):
        resoudre(ordinaire, opener=_latest_release_opener([_asset("andr36oid-sdflasher-v1.1.1-windows-amd64-portable.zip")]))


def test_no_button_download_outside_windows():
    assert andr36oid_flasher.telechargement("Linux", "x86_64") is None
