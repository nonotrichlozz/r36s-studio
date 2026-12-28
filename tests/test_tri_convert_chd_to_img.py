"""« Convertir des jeux », sens inverse : `.chd` → `.img` + `.cue`
(`tri/convert.py`, `chd_to_img=True`), pour les consoles restées sur leur
système d'origine qui ne lisent pas le `.chd`. De vrais fichiers dans
`tmp_path`, `chdman` simulé (aucun sous-processus lancé)."""

from __future__ import annotations

from pathlib import Path

import pytest

from r36s_studio.doublons.move import InsufficientDiskSpace
from r36s_studio.tri import convert as convert_module
from r36s_studio.tri.apply import has_journal
from r36s_studio.tri.convert import (
    CHD_REASON,
    IMG_REASON,
    ChdmanMissing,
    apply_conversion,
    build_convert_plan,
    chd_kind,
    undo_conversion,
)
from r36s_studio.tri.plan import CONVERT_JOURNAL_FILENAME

ASTERIX = "Asterix (Europe) (En,Fr,De,Nl)"


def _chd(path: Path, tag: bytes = b"CHT2", version: int = 5, logical: int = 4000) -> Path:
    """Faux `.chd` : en-tête v5 (ou v4) et une métadonnée `tag`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if version == 5:
        header = bytearray(124)
        header[:8] = b"MComprHD"
        header[8:12] = (124).to_bytes(4, "big")
        header[12:16] = (5).to_bytes(4, "big")
        header[32:40] = logical.to_bytes(8, "big")
        header[48:56] = (124).to_bytes(8, "big")
    else:
        header = bytearray(108)
        header[:8] = b"MComprHD"
        header[8:12] = (108).to_bytes(4, "big")
        header[12:16] = (4).to_bytes(4, "big")
        header[28:36] = logical.to_bytes(8, "big")
        header[36:44] = (108).to_bytes(8, "big")
    data = b"TRACK:1 TYPE:MODE2_RAW SUBTYPE:NONE FRAMES:1\x00"
    meta = tag + bytes([0]) + len(data).to_bytes(3, "big") + (0).to_bytes(8, "big") + data
    path.write_bytes(bytes(header) + meta + b"\x00" * 200)
    return path


@pytest.fixture
def fake_chdman(monkeypatch):
    """`extractcd` écrit un `.cue` qui cite l'`.img` (nom seul, ou chemin
    complet si `state['full_path']`) ; `state['fail']` le fait échouer."""
    state = {"fail": None, "calls": [], "full_path": False}
    monkeypatch.setattr(convert_module, "find_chdman", lambda: Path("chdman"))

    def run(chdman, args, log, should_cancel):
        state["calls"].append(list(args))
        if state["fail"] == args[0]:
            raise convert_module.ConversionFailed("chdman")
        if args[0] == "extractcd":
            cue = Path(args[args.index("-o") + 1])
            img = Path(args[args.index("-ob") + 1])
            img.write_bytes(b"\x05" * 2352 * 3)
            cited = str(img) if state["full_path"] else img.name
            cue.write_text(f'FILE "{cited}" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n')

    monkeypatch.setattr(convert_module, "_run_chdman", run)
    return state


def test_chd_kind_reads_the_disc_type_from_the_metadata(tmp_path):
    assert chd_kind(_chd(tmp_path / "a.chd", b"CHT2")) == "cd"
    assert chd_kind(_chd(tmp_path / "b.chd", b"CHCD", version=4)) == "cd"
    assert chd_kind(_chd(tmp_path / "c.chd", b"GDDD")) == "hd"
    assert chd_kind(_chd(tmp_path / "d.chd", b"CHGD")) == "gd"
    (tmp_path / "e.chd").write_bytes(b"pas un chd du tout" * 10)
    assert chd_kind(tmp_path / "e.chd") is None


def test_plan_offers_cd_chd_anywhere_and_leaves_the_rest_with_a_reason(tmp_path):
    _chd(tmp_path / f"{ASTERIX}.chd")  # posé n'importe où (Téléchargements)
    _chd(tmp_path / "PS" / "Crash.chd")
    _chd(tmp_path / "mame" / "kinst.chd", b"GDDD")
    _chd(tmp_path / "dreamcast" / "Sonic.chd", b"CHGD")
    _chd(tmp_path / "segacd" / "Sonic CD.chd")
    _chd(tmp_path / "PS" / "Done.chd")
    (tmp_path / "PS" / "Done.img").write_bytes(b"deja la")

    plan = build_convert_plan(str(tmp_path), "treefrogui", chd_to_img=True)

    assert sorted(move.members[0].name for move in plan.moves) == sorted(["Crash.chd", f"{ASTERIX}.chd"])
    assert {move.reason for move in plan.moves} == {IMG_REASON}
    reasons = {move.members[0].name: move.reason for move in plan.left_in_place}
    assert reasons == {
        "kinst.chd": "chd_other_console",
        "Sonic.chd": "chd_other_console",
        "Sonic CD.chd": "chd_other_console",
        "Done.chd": "img_exists",
    }


def test_a_hard_disk_chd_outside_a_known_folder_is_never_extracted(tmp_path):
    _chd(tmp_path / "jeux" / "disque.chd", b"GDDD")
    plan = build_convert_plan(str(tmp_path), "treefrogui", chd_to_img=True)
    assert plan.moves == []
    assert [move.reason for move in plan.left_in_place] == ["chd_not_cd"]


def test_in_reverse_mode_no_disc_is_offered_as_a_chd(tmp_path):
    psx = tmp_path / "psx"
    psx.mkdir()
    (psx / "Alundra.bin").write_bytes(b"\x01" * 100)
    (psx / "Alundra.cue").write_text('FILE "Alundra.bin" BINARY\n  TRACK 01 MODE2/2352\n')

    assert [m.reason for m in build_convert_plan(str(tmp_path), "rocknix").moves] == [CHD_REASON]
    assert build_convert_plan(str(tmp_path), "rocknix", chd_to_img=True).moves == []


def test_chd_becomes_img_and_cue_and_the_chd_is_set_aside(tmp_path, fake_chdman):
    _chd(tmp_path / f"{ASTERIX}.chd")
    plan = build_convert_plan(str(tmp_path), "treefrogui", chd_to_img=True)

    result = apply_conversion(plan)

    assert result.moved_files == 1 and result.failures == []
    assert (tmp_path / f"{ASTERIX}.img").stat().st_size == 2352 * 3
    cue = (tmp_path / f"{ASTERIX}.cue").read_text()
    assert f'FILE "{ASTERIX}.img" BINARY' in cue
    assert not (tmp_path / f"{ASTERIX}.chd").exists()
    assert (tmp_path / "_originaux" / f"{ASTERIX}.chd").is_file()
    assert [call[0] for call in fake_chdman["calls"]] == ["verify", "extractcd"]
    assert not any(p.name.startswith(".r36s_conversion_") for p in tmp_path.iterdir())
    assert has_journal(str(tmp_path), CONVERT_JOURNAL_FILENAME)


def test_a_full_path_in_the_cue_is_reduced_to_the_file_name(tmp_path, fake_chdman):
    fake_chdman["full_path"] = True
    _chd(tmp_path / "Game.chd")
    apply_conversion(build_convert_plan(str(tmp_path), "treefrogui", chd_to_img=True))
    assert 'FILE "Game.img" BINARY' in (tmp_path / "Game.cue").read_text()


def test_undo_brings_the_chd_back_and_removes_both_files(tmp_path, fake_chdman):
    _chd(tmp_path / "Game.chd")
    apply_conversion(build_convert_plan(str(tmp_path), "treefrogui", chd_to_img=True))

    result = undo_conversion(str(tmp_path))

    assert result.restored == 1 and result.conflicts == []
    assert sorted(p.name for p in tmp_path.iterdir() if p.is_file()) == ["Game.chd"]
    assert not has_journal(str(tmp_path), CONVERT_JOURNAL_FILENAME)


def test_undo_refuses_when_the_img_was_changed(tmp_path, fake_chdman):
    _chd(tmp_path / "Game.chd")
    apply_conversion(build_convert_plan(str(tmp_path), "treefrogui", chd_to_img=True))
    (tmp_path / "Game.img").write_bytes(b"autre chose")

    result = undo_conversion(str(tmp_path))

    assert result.restored == 0 and len(result.conflicts) == 1
    assert (tmp_path / "Game.cue").exists() and not (tmp_path / "Game.chd").exists()


@pytest.mark.parametrize("step", ["verify", "extractcd"])
def test_a_chdman_failure_leaves_the_chd_exactly_as_it_was(tmp_path, fake_chdman, step):
    fake_chdman["fail"] = step
    _chd(tmp_path / "Game.chd")

    result = apply_conversion(build_convert_plan(str(tmp_path), "treefrogui", chd_to_img=True))

    assert result.moved_files == 0 and [reason for _p, reason in result.failures] == ["chdman"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Game.chd"]


def test_without_chdman_nothing_is_touched(tmp_path, monkeypatch):
    monkeypatch.setattr(convert_module, "find_chdman", lambda: None)
    _chd(tmp_path / "Game.chd")
    plan = build_convert_plan(str(tmp_path), "treefrogui", chd_to_img=True)

    with pytest.raises(ChdmanMissing):
        apply_conversion(plan)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Game.chd"]


def test_an_img_appearing_after_the_preview_is_never_overwritten(tmp_path, fake_chdman):
    _chd(tmp_path / "Game.chd")
    plan = build_convert_plan(str(tmp_path), "treefrogui", chd_to_img=True)
    (tmp_path / "Game.img").write_bytes(b"a moi")

    result = apply_conversion(plan)

    assert result.moved_files == 0 and len(result.skipped_existing) == 1
    assert (tmp_path / "Game.img").read_bytes() == b"a moi"
    assert fake_chdman["calls"] == []


def test_not_enough_space_stops_before_writing_anything(tmp_path, fake_chdman, monkeypatch):
    _chd(tmp_path / "Game.chd")
    plan = build_convert_plan(str(tmp_path), "treefrogui", chd_to_img=True)

    def no_space(folder, needed):
        raise InsufficientDiskSpace(str(folder), needed, 0)

    monkeypatch.setattr(convert_module, "_check_disk_space", no_space)
    with pytest.raises(InsufficientDiskSpace):
        apply_conversion(plan)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Game.chd"]


def _cubegm_ps(tmp_path: Path, lines=("tekken3.img,Tekken 3,铁拳 3",)) -> Path:
    """Dossier `PS` du menu d'origine (cas réel : D:\\PS d'une fausse R36S)."""
    ps = tmp_path / "PS"
    ps.mkdir()
    (ps / "filelist.csv").write_bytes(b"\xef\xbb\xbf" + "".join(line + "\r\n" for line in lines).encode("utf-8"))
    (ps / "tekken3.img").write_bytes(b"t")
    _chd(ps / f"{ASTERIX}.chd")
    return ps


def test_in_the_original_menu_folder_the_chd_is_offered_without_the_box(tmp_path):
    ps = _cubegm_ps(tmp_path)
    plan = build_convert_plan(str(ps), "treefrogui")
    assert [(m.members[0].name, m.reason) for m in plan.moves] == [(f"{ASTERIX}.chd", IMG_REASON)]


def test_elsewhere_an_unchecked_box_explains_why_the_chd_is_left(tmp_path):
    _chd(tmp_path / "jeux" / "Game.chd")
    plan = build_convert_plan(str(tmp_path), "treefrogui")
    assert plan.moves == []
    assert [m.reason for m in plan.left_in_place] == ["chd_box_unchecked"]


def test_original_menu_gets_a_name_without_commas_and_a_new_list_line(tmp_path, fake_chdman):
    ps = _cubegm_ps(tmp_path)
    apply_conversion(build_convert_plan(str(ps), "treefrogui"))

    new = "Asterix (Europe) (En Fr De Nl)"
    assert (ps / f"{new}.img").is_file() and (ps / f"{new}.cue").is_file()
    assert f'FILE "{new}.img"' in (ps / f"{new}.cue").read_text()
    raw = (ps / "filelist.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and raw.count(b"\r\n") == 2
    assert raw.decode("utf-8-sig").splitlines() == ["tekken3.img,Tekken 3,铁拳 3", f"{new}.img,Asterix,Asterix"]

    undo_conversion(str(ps))
    assert (ps / "filelist.csv").read_bytes().decode("utf-8-sig").splitlines() == ["tekken3.img,Tekken 3,铁拳 3"]
    assert (ps / f"{ASTERIX}.chd").is_file() and not (ps / f"{new}.img").exists()


def test_an_existing_list_line_for_the_chd_now_points_to_the_img(tmp_path, fake_chdman):
    ps = tmp_path / "PS"
    ps.mkdir()
    (ps / "filelist.csv").write_text("Game.chd,Super Game,超级\r\n", encoding="utf-8")
    _chd(ps / "Game.chd")
    apply_conversion(build_convert_plan(str(ps), "treefrogui"))
    assert (ps / "filelist.csv").read_text(encoding="utf-8").splitlines() == ["Game.img,Super Game,超级"]
    undo_conversion(str(ps))
    assert (ps / "filelist.csv").read_text(encoding="utf-8").splitlines() == ["Game.chd,Super Game,超级"]
