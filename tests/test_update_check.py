import io
import json

import pytest

from r36s_studio import update_check


@pytest.fixture(autouse=True)
def _windows_unless_said_otherwise(monkeypatch):
    """Fichier attendu et lancement de l'installeur dépendent de l'OS :
    Windows par défaut, quel que soit l'OS qui lance les tests."""
    monkeypatch.setattr(update_check.sys, "platform", "win32")


def test_is_newer_compares_numerically():
    assert update_check.is_newer("v0.10.0", "0.9.1")
    # Comparaison de chaînes : "0.1.9" > "0.1.23" -- il faut des nombres.
    assert update_check.is_newer("v0.1.25", "0.1.23")
    assert not update_check.is_newer("v0.1.9", "0.1.23")
    assert not update_check.is_newer("v0.1.0", "0.1.0")
    assert not update_check.is_newer("v0.0.9", "0.1.0")
    assert not update_check.is_newer("nightly", "0.1.0")


def _run_check(fetch):
    """`UpdateCheckRunner.run` appelé directement (pas de thread) avec
    `fetch_latest_release` remplacé : (checked, update_available)."""
    from unittest.mock import patch

    from r36s_studio.gui.partition_runner import UpdateCheckRunner

    runner = UpdateCheckRunner()
    checked, available = [], []
    runner.checked.connect(lambda *a: checked.append(a))
    runner.update_available.connect(lambda *a: available.append(a))
    with patch("r36s_studio.update_check.APP_VERSION", "0.1.23"), patch(
        "r36s_studio.update_check.fetch_latest_release", side_effect=fetch
    ):
        runner.run()
    return checked, available


def test_runner_reports_a_newer_version(qapp):
    """Le cas qui manquait : une version plus récente existe en ligne."""
    checked, available = _run_check(lambda: update_check.LatestRelease("v0.1.25", "Notes"))
    assert checked == [("nouvelle", "v0.1.25")]
    assert available == [("v0.1.25", "Notes")]


def test_runner_reports_up_to_date(qapp):
    checked, available = _run_check(lambda: update_check.LatestRelease("v0.1.23", ""))
    assert checked == [("a_jour", "v0.1.23")] and available == []


def test_runner_reports_the_failure_reason(qapp):
    def offline():
        raise OSError("hors ligne")

    checked, available = _run_check(offline)
    assert checked == [("erreur", "OSError: hors ligne")] and available == []

# --- mise à jour automatique (installeur Windows vérifié) -------------------

import hashlib

import pytest

_INSTALLER = b"MZ" + b"installeur-de-test" * 100
_SHA = hashlib.sha256(_INSTALLER).hexdigest()
_URL = "https://github.com/nonotrichlozz/r36s-studio/releases/download/v9.0.0/R36S-Studio-Setup.exe"


def _release_json(**asset_overrides):
    asset = {
        "name": "R36S-Studio-Setup.exe",
        "browser_download_url": _URL,
        "size": len(_INSTALLER),
        "digest": f"sha256:{_SHA}",
    }
    asset.update(asset_overrides)
    return json.dumps({"tag_name": "v9.0.0", "body": "Notes", "assets": [asset]}).encode()


def test_fetch_latest_release_reads_the_verifiable_installer():
    release = update_check.fetch_latest_release(opener=lambda req, timeout: io.BytesIO(_release_json()))
    assert release.tag == "v9.0.0" and release.notes == "Notes"
    assert release.installer_url == _URL
    assert release.installer_size == len(_INSTALLER)
    assert release.installer_sha256 == _SHA
    assert release.can_auto_install


@pytest.mark.parametrize(
    "overrides",
    [
        {"digest": None},  # pas de SHA-256 publiée : jamais d'installation automatique
        {"digest": "md5:abc"},
        {"browser_download_url": "https://exemple.invalid/R36S-Studio-Setup.exe"},
        {"browser_download_url": "https://github.com/autre/depot/releases/download/v9/R36S-Studio-Setup.exe"},
        {"size": 0},
        {"size": 10 * 1024 * 1024 * 1024},
        {"name": "autre.exe"},
    ],
)
def test_fetch_latest_release_refuses_an_untrustworthy_installer(overrides):
    release = update_check.fetch_latest_release(opener=lambda req, timeout: io.BytesIO(_release_json(**overrides)))
    assert release.tag == "v9.0.0"
    assert not release.can_auto_install


def test_fetch_latest_release_raises_on_network_error():
    def offline(req, timeout):
        raise OSError("hors ligne")

    with pytest.raises(OSError):
        update_check.fetch_latest_release(opener=offline)


def _release():
    return update_check.LatestRelease("v9.0.0", "Notes", _URL, len(_INSTALLER), _SHA)


def test_download_installer_verifies_and_keeps_a_good_file(tmp_path):
    path = update_check.download_installer(
        _release(), tmp_path, opener=lambda req, timeout: io.BytesIO(_INSTALLER), block_size=64
    )
    assert path.read_bytes() == _INSTALLER
    assert path.name == "R36S-Studio-Setup-v9.0.0.exe"
    assert not list(tmp_path.glob("*.part"))


def test_download_installer_reuses_an_already_verified_file(tmp_path):
    update_check.download_installer(_release(), tmp_path, opener=lambda req, timeout: io.BytesIO(_INSTALLER))

    def must_not_download(req, timeout):
        raise AssertionError("fichier déjà vérifié : pas de nouveau téléchargement")

    assert update_check.download_installer(_release(), tmp_path, opener=must_not_download).is_file()


@pytest.mark.parametrize(
    "content",
    [_INSTALLER[:-1], _INSTALLER[:-1] + b"X", _INSTALLER + b"en trop"],
    ids=["incomplet", "modifie", "trop-long"],
)
def test_download_installer_never_keeps_a_bad_file(tmp_path, content):
    with pytest.raises(update_check.InstallerDownloadError):
        update_check.download_installer(_release(), tmp_path, opener=lambda req, timeout: io.BytesIO(content))
    assert list(tmp_path.iterdir()) == []


def test_download_installer_refuses_a_release_without_checksum(tmp_path):
    with pytest.raises(update_check.InstallerDownloadError):
        update_check.download_installer(update_check.LatestRelease("v9.0.0", "Notes", _URL, 10, ""), tmp_path)


def test_launch_installer_runs_it_silently(tmp_path, monkeypatch):
    # Constantes de Windows seulement : absentes quand la suite tourne ailleurs.
    monkeypatch.setattr(update_check.subprocess, "DETACHED_PROCESS", 8, raising=False)
    monkeypatch.setattr(update_check.subprocess, "CREATE_NEW_PROCESS_GROUP", 512, raising=False)
    calls = []
    update_check.launch_installer(tmp_path / "setup.exe", popen=lambda args, **kwargs: calls.append(args))
    assert calls == [[str(tmp_path / "setup.exe"), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/RELANCER=1"]]


def test_auto_install_only_for_the_packaged_windows_and_macos_app(monkeypatch):
    monkeypatch.setattr(update_check.sys, "platform", "linux")
    monkeypatch.setattr(update_check.sys, "frozen", True, raising=False)
    assert not update_check.auto_install_supported()
    monkeypatch.setattr(update_check.sys, "platform", "darwin")
    assert update_check.auto_install_supported()
    monkeypatch.setattr(update_check.sys, "platform", "win32")
    assert update_check.auto_install_supported()
    monkeypatch.delattr(update_check.sys, "frozen")
    assert not update_check.auto_install_supported()


def test_download_installer_never_renames_the_installer(tmp_path, monkeypatch):
    """2026-12-12 : l'antivirus de Windows refuse parfois de renommer un .exe
    tout juste écrit -- l'installeur est écrit directement sous son nom."""

    def refuse(*args, **kwargs):
        raise PermissionError("[WinError 5] Accès refusé")

    monkeypatch.setattr("pathlib.Path.rename", refuse)
    monkeypatch.setattr("pathlib.Path.replace", refuse)
    path = update_check.download_installer(_release(), tmp_path, opener=lambda req, timeout: io.BytesIO(_INSTALLER))
    assert path.read_bytes() == _INSTALLER


def test_download_runner_reports_an_unexpected_error(qapp, monkeypatch):
    from r36s_studio.gui.partition_runner import UpdateDownloadRunner

    def boom(release):
        raise PermissionError("[WinError 5] Accès refusé")

    monkeypatch.setattr(update_check, "download_installer", boom)
    runner = UpdateDownloadRunner(_release())
    failures = []
    runner.failed.connect(failures.append)
    runner.run()
    assert failures and "WinError 5" in failures[0]


# --- macOS : .dmg de la même puce, ouvert dans le Finder ---------------------

_DMG = b"koly" * 300
_DMG_SHA = hashlib.sha256(_DMG).hexdigest()
_DMG_BASE = "https://github.com/nonotrichlozz/r36s-studio/releases/download/v9.0.0/"


def _release_with_every_asset():
    assets = [
        {"name": "R36S-Studio-Setup.exe", "browser_download_url": _URL, "size": len(_INSTALLER), "digest": f"sha256:{_SHA}"},
    ] + [
        {"name": name, "browser_download_url": _DMG_BASE + name, "size": len(_DMG), "digest": f"sha256:{_DMG_SHA}"}
        for name in ("R36S-Studio-macOS-AppleSilicon.dmg", "R36S-Studio-macOS-Intel.dmg")
    ]
    return json.dumps({"tag_name": "v9.0.0", "body": "Notes", "assets": assets}).encode()


@pytest.mark.parametrize(
    "machine, expected",
    [("arm64", "R36S-Studio-macOS-AppleSilicon.dmg"), ("x86_64", "R36S-Studio-macOS-Intel.dmg"), ("ppc", None)],
)
def test_macos_picks_the_dmg_of_its_own_chip(monkeypatch, machine, expected):
    monkeypatch.setattr(update_check.sys, "platform", "darwin")
    monkeypatch.setattr(update_check.platform, "machine", lambda: machine)
    release = update_check.fetch_latest_release(opener=lambda req, timeout: io.BytesIO(_release_with_every_asset()))
    if expected is None:
        assert not release.can_auto_install
    else:
        assert release.installer_url == _DMG_BASE + expected and release.installer_sha256 == _DMG_SHA


def test_macos_downloads_the_dmg_and_opens_it_in_the_finder(tmp_path, monkeypatch):
    monkeypatch.setattr(update_check.sys, "platform", "darwin")
    release = update_check.LatestRelease("v9.0.0", "Notes", _DMG_BASE + "R36S-Studio-macOS-Intel.dmg", len(_DMG), _DMG_SHA)
    path = update_check.download_installer(release, tmp_path, opener=lambda req, timeout: io.BytesIO(_DMG))
    assert path.name == "R36S-Studio-macOS-Intel-v9.0.0.dmg"

    calls = []
    update_check.launch_installer(path, popen=lambda args, **kwargs: calls.append(args))
    assert calls == [["open", str(path)]]
