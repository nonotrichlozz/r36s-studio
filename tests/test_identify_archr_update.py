"""Mise à jour hors ligne d'Arch R (`identify/archr_update.py`)."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest

from r36s_studio.identify import archr_update
from r36s_studio.identify.archr_update import (
    ArchrUpdateCancelled,
    ArchrUpdateCopyMismatch,
    ArchrUpdateNoSpace,
    copy_update_to_card,
    resolve_latest_update,
    update_id_of,
    updates_already_on_card,
)

_SHA_A = "a" * 64
_SHA_B = "b" * 64


def _asset(name, sha=None, size=700_000_000, url=None):
    return {
        "name": name,
        "size": size,
        "browser_download_url": url or f"https://github.com/archr-linux/archr-repo/releases/download/offline/{name}",
        "digest": f"sha256:{sha}" if sha else None,
    }


class _Opener:
    """Réponses de l'API GitHub par URL ; une URL inconnue lève OSError."""

    def __init__(self, responses):
        self.responses = responses
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        if url not in self.responses:
            raise OSError(f"pas de réponse pour {url}")
        return io.BytesIO(json.dumps(self.responses[url]).encode())


def _tag_url():
    return archr_update.API_RELEASE_BY_TAG.format(repo=archr_update.ARCHR_UPDATE_REPO, tag="offline")


def _assets_url(page, release_id=42):
    return archr_update.API_RELEASE_ASSETS.format(repo=archr_update.ARCHR_UPDATE_REPO, release_id=release_id, page=page)


def test_update_id_only_for_full_files():
    assert update_id_of("archr-update-20261218.1.tar") == (20261218, 1)
    assert update_id_of("archr-update-20261218.12.tar") == (20261218, 12)
    assert update_id_of("archr-update-20261218.1-from-20261217.1.tar") is None
    assert update_id_of("archr-update-20261218.1.tar.sha256") is None


def test_picks_the_newest_full_file_never_a_delta():
    opener = _Opener(
        {
            _tag_url(): {"id": 42, "assets": []},
            _assets_url(1): [
                _asset("archr-update-20261217.1.tar", _SHA_A),
                _asset("archr-update-20261218.2-from-20261218.1.tar", _SHA_B),
                _asset("archr-update-20261218.1.tar", _SHA_B),
                _asset("archr-update-20261209.3.tar", _SHA_A),
            ],
        }
    )
    update = resolve_latest_update(opener=opener)
    assert update.name == "archr-update-20261218.1.tar"
    assert update.update_id == "20261218.1"
    assert update.sha256 == _SHA_B
    assert update.from_latest


def test_newer_sequence_number_same_day_wins():
    opener = _Opener(
        {
            _tag_url(): {"id": 42, "assets": []},
            _assets_url(1): [_asset("archr-update-20261218.2.tar", _SHA_A), _asset("archr-update-20261218.10.tar", _SHA_B)],
        }
    )
    assert resolve_latest_update(opener=opener).update_id == "20261218.10"


def test_file_without_checksum_or_outside_github_is_skipped():
    opener = _Opener(
        {
            _tag_url(): {"id": 42, "assets": []},
            _assets_url(1): [
                _asset("archr-update-20261230.1.tar"),  # pas de digest
                _asset("archr-update-20261229.1.tar", _SHA_A, url="https://example.com/archr-update-20261229.1.tar"),
                _asset("archr-update-20261228.1.tar", _SHA_A, size=10 * 1024**3),
                _asset("archr-update-20261220.1.tar", _SHA_B),
            ],
        }
    )
    assert resolve_latest_update(opener=opener).name == "archr-update-20261220.1.tar"


def test_paginates_release_assets():
    page1 = [_asset(f"archr-update-202611{d:02d}.1-from-x.tar", _SHA_A) for d in range(1, 30)] * 4  # 116 > 100
    page1 = page1[:100]
    opener = _Opener(
        {
            _tag_url(): {"id": 42, "assets": page1[:5]},
            _assets_url(1): page1,
            _assets_url(2): [_asset("archr-update-20261231.1.tar", _SHA_B)],
        }
    )
    assert resolve_latest_update(opener=opener).name == "archr-update-20261231.1.tar"


def test_api_unreachable_falls_back_to_known_file_with_checksum():
    update = resolve_latest_update(opener=_Opener({}))
    assert update.name == archr_update.FALLBACK_UPDATE_NAME
    assert update.sha256 == archr_update.FALLBACK_UPDATE_SHA256
    assert update.url.startswith("https://github.com/archr-linux/archr-repo/releases/download/offline/")
    assert not update.from_latest


def _source(tmp_path: Path, content: bytes = b"archr" * 1000) -> Path:
    folder = tmp_path / "telechargements"
    folder.mkdir()
    source = folder / "archr-update-20261218.1.tar"
    source.write_bytes(content)
    return source


def test_copy_lands_in_update_folder_and_reports_write_then_readback(tmp_path):
    source = _source(tmp_path)
    card = tmp_path / "ARCHR_ROMS"
    card.mkdir()
    events = []
    copied = copy_update_to_card(
        source,
        str(card),
        expected_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        on_progress=lambda done, total, speed: events.append((done, total)),
    )
    assert copied == card / "update" / source.name
    assert copied.read_bytes() == source.read_bytes()
    assert list((card / "update").iterdir()) == [copied]  # aucun .partiel laissé
    assert events[-1] == (2 * len(source.read_bytes()), 2 * len(source.read_bytes()))


def test_copy_mismatch_deletes_only_the_partial_copy(tmp_path):
    source = _source(tmp_path)
    card = tmp_path / "ARCHR_ROMS"
    (card / "update").mkdir(parents=True)
    (card / "update" / "archr-update-20261201.1.tar").write_bytes(b"ancienne")
    with pytest.raises(ArchrUpdateCopyMismatch):
        copy_update_to_card(source, str(card), expected_sha256="0" * 64)
    assert sorted(p.name for p in (card / "update").iterdir()) == ["archr-update-20261201.1.tar"]
    assert source.exists()


def test_cancel_removes_partial_copy(tmp_path):
    source = _source(tmp_path)
    card = tmp_path / "ARCHR_ROMS"
    card.mkdir()
    with pytest.raises(ArchrUpdateCancelled):
        copy_update_to_card(source, str(card), expected_sha256=_SHA_A, should_cancel=lambda: True)
    assert list((card / "update").iterdir()) == []


def test_not_enough_space_refused_before_writing(tmp_path, monkeypatch):
    source = _source(tmp_path)
    card = tmp_path / "ARCHR_ROMS"
    card.mkdir()

    class _Usage:
        free = 10

    monkeypatch.setattr(archr_update.shutil, "disk_usage", lambda path: _Usage())
    with pytest.raises(ArchrUpdateNoSpace):
        copy_update_to_card(source, str(card), expected_sha256=_SHA_A)
    assert list((card / "update").iterdir()) == []


def test_updates_already_on_card_lists_bundles_only(tmp_path):
    folder = tmp_path / "update"
    folder.mkdir()
    (folder / "archr-update-20261201.1.tar").write_bytes(b"x")
    (folder / "notes.txt").write_bytes(b"x")
    assert updates_already_on_card(str(tmp_path)) == ["archr-update-20261201.1.tar"]
    assert updates_already_on_card(str(tmp_path / "absent")) == []
