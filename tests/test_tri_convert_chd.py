"""« Convertir des jeux », disques PlayStation → `.chd` (`tri/convert.py`) :
de vrais fichiers dans `tmp_path`, `chdman` simulé (aucun sous-processus
lancé -- `conftest.py` les interdit) : il écrit un faux `.chd`."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from r36s_studio.doublons.move import InsufficientDiskSpace
from r36s_studio.tri import convert as convert_module
from r36s_studio.tri.apply import has_journal
from r36s_studio.tri.convert import (
    CHD_REASON,
    ChdmanMissing,
    apply_conversion,
    build_convert_plan,
    undo_conversion,
)
from r36s_studio.tri.plan import CONVERT_JOURNAL_FILENAME

CUE = 'FILE "{name}.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n'


@pytest.fixture
def fake_chdman(monkeypatch):
    """`chdman` présent ; `createcd` écrit un faux `.chd` ; `state['fail']`
    le fait échouer ; `state['calls']` garde les commandes lancées."""
    state = {"fail": False, "calls": []}
    monkeypatch.setattr(convert_module, "find_chdman", lambda: Path("chdman"))

    def run(chdman, args, log, should_cancel):
        state["calls"].append(list(args))
        if args[0] == "createcd":
            if state["fail"]:
                raise convert_module.ConversionFailed("chdman")
            source = Path(args[args.index("-i") + 1])
            Path(args[args.index("-o") + 1]).write_bytes(b"MComprHD" + source.read_bytes()[:16])

    monkeypatch.setattr(convert_module, "_run_chdman", run)
    return state


def _disc(folder: Path, name: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.bin").write_bytes(b"\x01" * 4000)
    cue = folder / f"{name}.cue"
    cue.write_text(CUE.format(name=name), encoding="utf-8")
    return cue


def _zip_disc(path: Path, name: str, with_cue: bool = True) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(f"{name}.bin", b"\x02" * 3000)
        if with_cue:
            archive.writestr(f"{name}.cue", CUE.format(name=name))
    return path


def _names(folder: Path):
    return sorted(p.name for p in folder.iterdir())


def test_plan_offers_discs_only_in_a_psx_folder(tmp_path):
    _disc(tmp_path / "psx", "Alundra")
    _zip_disc(tmp_path / "psx" / "Dino Crisis 2.zip", "Dino Crisis 2")
    (tmp_path / "psx" / "Game.iso").write_bytes(b"i" * 100)
    _disc(tmp_path / "snes", "NotPs1")  # hors d'un dossier PlayStation : jamais touché

    plan = build_convert_plan(str(tmp_path), "rocknix")

    assert {move.reason for move in plan.moves} == {CHD_REASON}
    assert sorted(move.members[0].name for move in plan.moves) == ["Alundra.cue", "Dino Crisis 2.zip", "Game.iso"]
    alundra = next(move for move in plan.moves if move.members[0].name == "Alundra.cue")
    assert sorted(member.name for member in alundra.members) == ["Alundra.bin", "Alundra.cue"]
    assert not any("snes" in member.parts for move in plan.moves for member in move.members)


def test_plan_works_when_the_chosen_folder_is_the_psx_folder_or_a_game_inside_it(tmp_path):
    psx = tmp_path / "psx"
    _disc(psx / "Alone in the Dark (France)", "Alone")

    for chosen in (psx, psx / "Alone in the Dark (France)"):
        plan = build_convert_plan(str(chosen), "rocknix")
        assert [move.members[0].name for move in plan.moves] == ["Alone.cue"]


def test_plan_leaves_unusable_discs_with_a_reason(tmp_path):
    psx = tmp_path / "psx"
    psx.mkdir()
    (psx / "Missing.cue").write_text(CUE.format(name="Missing"))  # piste absente
    _zip_disc(psx / "NoCue.zip", "NoCue", with_cue=False)
    (psx / "Orphan.bin").write_bytes(b"x")
    _disc(psx, "Multi (Disc 1)")
    (psx / "Multi.m3u").write_text("Multi (Disc 1).cue\n")
    _disc(psx, "Done")
    (psx / "Done.chd").write_bytes(b"deja la")

    plan = build_convert_plan(str(tmp_path), "rocknix")

    assert plan.moves == []
    reasons = {move.members[0].name: move.reason for move in plan.left_in_place}
    assert reasons["Missing.cue"] == "disc_image_missing_files"
    assert reasons["NoCue.zip"] == "archive_no_disc"
    assert reasons["Orphan.bin"] == "bin_without_cue"
    assert reasons["Multi (Disc 1).cue"] == "referenced_by_m3u"
    assert reasons["Done.cue"] == "chd_exists"


def test_a_7z_in_a_psx_folder_is_not_offered_as_a_zip(tmp_path):
    import py7zr

    (tmp_path / "psx").mkdir()
    with py7zr.SevenZipFile(tmp_path / "psx" / "Game.7z", "w") as archive:
        archive.writestr(b"x" * 100, "Game.bin")

    plan = build_convert_plan(str(tmp_path), "treefrogui")

    assert not any(move.reason == "convert" for move in plan.moves)


def test_cue_and_bin_become_a_chd_and_both_originals_are_set_aside(tmp_path, fake_chdman):
    _disc(tmp_path / "psx", "Alundra (France)")
    plan = build_convert_plan(str(tmp_path), "rocknix")

    result = apply_conversion(plan)

    assert result.moved_files == 1 and not result.failures
    assert _names(tmp_path / "psx") == ["Alundra (France).chd"]
    assert _names(tmp_path / "_originaux" / "psx") == ["Alundra (France).bin", "Alundra (France).cue"]
    assert [call[0] for call in fake_chdman["calls"]] == ["createcd", "verify"]
    assert has_journal(str(tmp_path), CONVERT_JOURNAL_FILENAME)


def test_a_zip_with_a_disc_becomes_a_chd_named_after_the_zip(tmp_path, fake_chdman):
    _zip_disc(tmp_path / "psx" / "Dino Crisis 2 (France).zip", "inner name")
    plan = build_convert_plan(str(tmp_path), "rocknix")

    result = apply_conversion(plan)

    assert result.moved_files == 1 and not result.failures
    assert (tmp_path / "psx" / "Dino Crisis 2 (France).chd").is_file()
    assert (tmp_path / "_originaux" / "psx" / "Dino Crisis 2 (France).zip").is_file()
    assert not any(p.name.startswith(".r36s_conversion_") for p in (tmp_path / "psx").iterdir())


def test_undo_puts_every_file_of_the_game_back_and_removes_the_chd(tmp_path, fake_chdman):
    _disc(tmp_path / "psx", "Alundra")
    apply_conversion(build_convert_plan(str(tmp_path), "rocknix"))

    result = undo_conversion(str(tmp_path))

    assert result.restored == 1 and not result.conflicts
    assert _names(tmp_path / "psx") == ["Alundra.bin", "Alundra.cue"]
    assert not (tmp_path / "psx" / "Alundra.chd").exists()
    assert not has_journal(str(tmp_path), CONVERT_JOURNAL_FILENAME)


def test_undo_is_all_or_nothing_when_one_file_of_the_game_cannot_come_back(tmp_path, fake_chdman):
    _disc(tmp_path / "psx", "Alundra")
    apply_conversion(build_convert_plan(str(tmp_path), "rocknix"))
    (tmp_path / "psx" / "Alundra.bin").write_bytes(b"recree par l'utilisateur")

    result = undo_conversion(str(tmp_path))

    assert result.restored == 0 and result.conflicts[0].reason == "source_occupied"
    assert (tmp_path / "psx" / "Alundra.chd").is_file()  # le .chd n'est pas retiré
    assert not (tmp_path / "psx" / "Alundra.cue").exists()
    assert (tmp_path / "_originaux" / "psx" / "Alundra.cue").is_file()
    assert has_journal(str(tmp_path), CONVERT_JOURNAL_FILENAME)


def test_without_chdman_nothing_is_touched(tmp_path, monkeypatch):
    _disc(tmp_path / "psx", "Alundra")
    plan = build_convert_plan(str(tmp_path), "rocknix")
    monkeypatch.setattr(convert_module, "find_chdman", lambda: None)

    with pytest.raises(ChdmanMissing):
        apply_conversion(plan)

    assert _names(tmp_path / "psx") == ["Alundra.bin", "Alundra.cue"]


def test_a_chdman_failure_leaves_the_game_exactly_as_it_was(tmp_path, fake_chdman):
    _disc(tmp_path / "psx", "Alundra")
    plan = build_convert_plan(str(tmp_path), "rocknix")
    fake_chdman["fail"] = True

    result = apply_conversion(plan)

    assert result.moved_files == 0
    assert [(path.name, reason) for path, reason in result.failures] == [("Alundra.cue", "chdman")]
    assert _names(tmp_path / "psx") == ["Alundra.bin", "Alundra.cue"]


def test_an_existing_chd_is_never_overwritten(tmp_path, fake_chdman):
    _disc(tmp_path / "psx", "Alundra")
    plan = build_convert_plan(str(tmp_path), "rocknix")
    (tmp_path / "psx" / "Alundra.chd").write_bytes(b"deja la")

    result = apply_conversion(plan)

    assert result.moved_files == 0 and len(result.skipped_existing) == 1
    assert (tmp_path / "psx" / "Alundra.chd").read_bytes() == b"deja la"
    assert _names(tmp_path / "psx") == ["Alundra.bin", "Alundra.chd", "Alundra.cue"]


def test_not_enough_space_stops_before_writing_anything(tmp_path, fake_chdman, monkeypatch):
    cue = _disc(tmp_path / "psx", "Alundra")

    def no_space(path, needed):
        raise InsufficientDiskSpace(str(path), needed, 0)

    monkeypatch.setattr(convert_module, "_check_disk_space", no_space)
    with pytest.raises(InsufficientDiskSpace):
        convert_module.convert_disc_to_chd([cue], cue.with_suffix(".chd"))
    assert _names(tmp_path / "psx") == ["Alundra.bin", "Alundra.cue"]


def test_find_chdman_honours_the_environment_variable(tmp_path, monkeypatch):
    tool = tmp_path / "mon_chdman.exe"
    tool.write_bytes(b"")
    monkeypatch.setenv("R36S_CHDMAN", str(tool))

    assert convert_module.find_chdman() == tool


# --- chdman choisi par l'utilisateur (« Choisir chdman.exe… ») -------------


@pytest.fixture
def prefer(monkeypatch):
    """`set_preferred_chdman`, remis à son état d'origine après le test."""
    monkeypatch.setattr(convert_module, "_preferred_chdman", None)
    return convert_module.set_preferred_chdman


def _tool(folder: Path, name: str = "chdman.exe") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    tool = folder / name
    tool.write_bytes(b"")
    return tool


def test_the_chdman_chosen_by_the_user_comes_before_everything_else(tmp_path, monkeypatch, prefer):
    monkeypatch.setenv("R36S_CHDMAN", str(_tool(tmp_path / "variable")))
    chosen = _tool(tmp_path / "Téléchargements" / "mame")
    prefer(str(chosen))

    assert convert_module.find_chdman() == chosen


def test_a_chosen_chdman_that_no_longer_exists_is_ignored(tmp_path, monkeypatch, prefer):
    fallback = _tool(tmp_path / "variable")
    monkeypatch.setenv("R36S_CHDMAN", str(fallback))
    prefer(str(tmp_path / "supprime" / "chdman.exe"))

    assert convert_module.find_chdman() == fallback


def test_a_chosen_file_that_is_not_chdman_is_never_run(tmp_path, monkeypatch, prefer):
    fallback = _tool(tmp_path / "variable")
    monkeypatch.setenv("R36S_CHDMAN", str(fallback))
    prefer(str(_tool(tmp_path, "cmd.exe")))  # config.json modifié à la main

    assert convert_module.find_chdman() == fallback
    assert convert_module.is_chdman_file_name("D:/MAME/CHDMAN.EXE")
    assert convert_module.is_chdman_file_name("/usr/bin/chdman")
    assert not convert_module.is_chdman_file_name("D:/MAME/chdman.exe.txt")


def test_the_conversion_thread_uses_the_chdman_chosen_just_before_it_starts(tmp_path, monkeypatch, prefer):
    import threading

    monkeypatch.delenv("R36S_CHDMAN", raising=False)
    root = tmp_path / "carte"
    _disc(root / "psx", "Alundra")
    plan = build_convert_plan(str(root), "rocknix")
    used = []

    def run(chdman, args, log, should_cancel):
        used.append(chdman)
        if args[0] == "createcd":
            Path(args[args.index("-o") + 1]).write_bytes(b"MComprHD")

    monkeypatch.setattr(convert_module, "_run_chdman", run)
    chosen = _tool(tmp_path / "mame")
    prefer(str(chosen))  # choisi après l'analyse, avant la conversion
    results = []
    worker = threading.Thread(target=lambda: results.append(apply_conversion(plan)))
    worker.start()
    worker.join(10)

    assert results[0].moved_files == 1
    assert used == [chosen, chosen]  # createcd puis verify


def test_find_chdman_looks_in_homebrew_on_macos(monkeypatch, prefer):
    """Une app ouverte depuis le Finder n'a pas Homebrew dans son `PATH` :
    ses dossiers sont essayés directement, sous macOS seulement."""
    seen = []
    monkeypatch.delenv("R36S_CHDMAN", raising=False)
    monkeypatch.setattr(convert_module.shutil, "which", lambda name: None)
    monkeypatch.setattr(Path, "is_file", lambda self: seen.append(self) or False)

    monkeypatch.setattr(convert_module.sys, "platform", "darwin")
    assert convert_module.find_chdman() is None
    assert {Path("/opt/homebrew/bin"), Path("/usr/local/bin")} <= {path.parent for path in seen}

    seen.clear()
    monkeypatch.setattr(convert_module.sys, "platform", "win32")
    convert_module.find_chdman()
    assert Path("/opt/homebrew/bin") not in {path.parent for path in seen}
