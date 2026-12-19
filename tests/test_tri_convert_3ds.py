"""« Convertir des jeux », jeux 3DS → `.cci` décrypté (`tri/convert.py`) :
de vrais fichiers dans `tmp_path`, `rom-converto` simulé (aucun
sous-processus lancé -- `conftest.py` les interdit) : il écrit de faux
en-têtes NCSD/NCCH, jamais une vraie ROM."""

from __future__ import annotations

from pathlib import Path

import pytest

from r36s_studio.tri import convert as convert_module
from r36s_studio.tri.apply import has_journal
from r36s_studio.tri.convert import (
    CCI_REASON,
    RomConvertoMissing,
    apply_conversion,
    build_convert_plan,
    cci_is_decrypted,
    find_rom_converto,
    is_rom_converto_file_name,
    rom_converto_download_url,
    undo_conversion,
)
from r36s_studio.tri.plan import CONVERT_JOURNAL_FILENAME

_NCCH_OFFSET_UNITS = 2  # première partie NCCH à 0x400


def cci_bytes(decrypted: bool, fill: bytes = b"\x00") -> bytes:
    """Faux en-tête de cartouche 3DS : NCSD + une partie NCCH, drapeau
    « NoCrypto » posé ou non."""
    data = bytearray(fill * 0x800)
    data[0x100:0x104] = b"NCSD"
    data[0x120:0x124] = _NCCH_OFFSET_UNITS.to_bytes(4, "little")
    ncch = _NCCH_OFFSET_UNITS * 0x200
    data[ncch + 0x100 : ncch + 0x104] = b"NCCH"
    data[ncch + 0x18F] = 0x04 if decrypted else 0x00
    return bytes(data)


def _write(path: Path, content: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def _names(folder: Path):
    return sorted(p.name for p in folder.iterdir())


@pytest.fixture
def fake_rom_converto(monkeypatch):
    """`rom-converto` présent ; `decrypt` et `convert` écrivent un `.cci`
    décrypté (ou crypté si `state['output_encrypted']`) ; `state['fail']`
    fait échouer la commande nommée ; `state['calls']` garde les commandes."""
    state = {"fail": set(), "calls": [], "output_encrypted": False}
    monkeypatch.setattr(convert_module, "find_rom_converto", lambda: Path("rom-converto"))

    def run(tool, args, log, should_cancel, failure):
        state["calls"].append(list(args))
        assert failure == "rom_converto"
        command = args[1]
        if command in state["fail"]:
            raise convert_module.ConversionFailed(failure)
        output = Path(args[3])
        if command == "decrypt" and output.suffix == ".cia":
            output.write_bytes(b"CIA decrypte")
        else:
            output.write_bytes(cci_bytes(decrypted=not state["output_encrypted"]))

    monkeypatch.setattr(convert_module, "_run_tool", run)
    return state


# --- en-tête --------------------------------------------------------------


def test_header_tells_decrypted_encrypted_and_not_a_cartridge(tmp_path):
    assert cci_is_decrypted(_write(tmp_path / "a.3ds", cci_bytes(True))) is True
    assert cci_is_decrypted(_write(tmp_path / "b.3ds", cci_bytes(False))) is False
    assert cci_is_decrypted(_write(tmp_path / "c.3ds", b"pas une cartouche" * 100)) is None
    assert cci_is_decrypted(_write(tmp_path / "d.3ds", cci_bytes(True)[:0x300])) is None  # fichier coupé
    assert cci_is_decrypted(tmp_path / "absent.3ds") is None


# --- aperçu -----------------------------------------------------------------


def test_plan_offers_cia_anywhere_and_3ds_in_a_3ds_folder(tmp_path):
    _write(tmp_path / "n3ds" / "Kawashima.cia", b"cia")
    _write(tmp_path / "3ds" / "Zelda.3ds", cci_bytes(False))
    _write(tmp_path / "n3ds" / "Deja.cci", cci_bytes(True))  # déjà au bon format : pas touché
    _write(tmp_path / "test" / "Mario.cia", b"cia")  # cas réel : dossier au nom quelconque

    plan = build_convert_plan(str(tmp_path), "rocknix")

    assert {move.reason for move in plan.moves} == {CCI_REASON}
    assert sorted(move.members[0].name for move in plan.moves) == ["Kawashima.cia", "Mario.cia", "Zelda.3ds"]


def test_a_3ds_outside_a_3ds_folder_needs_a_cartridge_header(tmp_path):
    _write(tmp_path / "jeux" / "Zelda.3ds", cci_bytes(False))
    _write(tmp_path / "modeles" / "Voiture.3ds", b"MM 3D Studio" * 100)  # modèle 3D, pas un jeu

    plan = build_convert_plan(str(tmp_path), "rocknix")

    assert [move.members[0].name for move in plan.moves] == ["Zelda.3ds"]


def test_plan_works_when_the_chosen_folder_is_the_3ds_folder(tmp_path):
    _write(tmp_path / "ROMs" / "n3ds" / "Kawashima.cia", b"cia")

    plan = build_convert_plan(str(tmp_path / "ROMs" / "n3ds"), "rocknix")

    assert [move.members[0].name for move in plan.moves] == ["Kawashima.cia"]


def test_plan_leaves_a_game_whose_cci_already_exists(tmp_path):
    _write(tmp_path / "n3ds" / "Kawashima.cia", b"cia")
    _write(tmp_path / "n3ds" / "Kawashima.cci", cci_bytes(True))

    plan = build_convert_plan(str(tmp_path), "rocknix")

    assert plan.moves == []
    assert [(m.members[0].name, m.reason) for m in plan.left_in_place] == [("Kawashima.cia", "cci_exists")]


def test_a_7z_in_a_3ds_folder_is_not_offered_as_a_zip(tmp_path):
    _write(tmp_path / "n3ds" / "Game.7z", b"7z")

    plan = build_convert_plan(str(tmp_path), "treefrogui")

    assert not any(move.reason == "convert" for move in plan.moves)


# --- conversion -------------------------------------------------------------


def test_a_cia_is_decrypted_then_converted_and_the_original_set_aside(tmp_path, fake_rom_converto):
    _write(tmp_path / "n3ds" / "Kawashima.cia", b"cia crypte")
    plan = build_convert_plan(str(tmp_path), "rocknix")

    result = apply_conversion(plan)

    assert result.moved_files == 1 and not result.failures
    assert _names(tmp_path / "n3ds") == ["Kawashima.cci"]
    assert cci_is_decrypted(tmp_path / "n3ds" / "Kawashima.cci") is True
    assert _names(tmp_path / "_originaux" / "n3ds") == ["Kawashima.cia"]
    assert [call[:2] for call in fake_rom_converto["calls"]] == [["ctr", "decrypt"], ["ctr", "convert"]]
    assert fake_rom_converto["calls"][1][-1] == "--trim"
    assert has_journal(str(tmp_path), CONVERT_JOURNAL_FILENAME)


def test_an_encrypted_3ds_is_decrypted_straight_to_cci(tmp_path, fake_rom_converto):
    _write(tmp_path / "3ds" / "Zelda.3ds", cci_bytes(False))
    plan = build_convert_plan(str(tmp_path), "rocknix")

    result = apply_conversion(plan)

    assert result.moved_files == 1
    assert _names(tmp_path / "3ds") == ["Zelda.cci"]
    assert [call[:2] for call in fake_rom_converto["calls"]] == [["ctr", "decrypt"]]


def test_a_decrypted_3ds_is_only_copied_and_needs_no_tool(tmp_path, monkeypatch):
    monkeypatch.setattr(convert_module, "find_rom_converto", lambda: None)
    _write(tmp_path / "3ds" / "Zelda.3ds", cci_bytes(True, fill=b"\x07"))
    plan = build_convert_plan(str(tmp_path), "rocknix")

    result = apply_conversion(plan)

    assert result.moved_files == 1
    assert (tmp_path / "3ds" / "Zelda.cci").read_bytes() == cci_bytes(True, fill=b"\x07")


def test_missing_tool_stops_before_touching_anything(tmp_path, monkeypatch):
    monkeypatch.setattr(convert_module, "find_rom_converto", lambda: None)
    _write(tmp_path / "n3ds" / "Kawashima.cia", b"cia")
    plan = build_convert_plan(str(tmp_path), "rocknix")

    with pytest.raises(RomConvertoMissing):
        apply_conversion(plan)

    assert _names(tmp_path / "n3ds") == ["Kawashima.cia"]
    assert not (tmp_path / "_originaux").exists()


def test_a_result_still_encrypted_is_never_kept(tmp_path, fake_rom_converto):
    fake_rom_converto["output_encrypted"] = True
    _write(tmp_path / "n3ds" / "Kawashima.cia", b"cia")
    plan = build_convert_plan(str(tmp_path), "rocknix")

    result = apply_conversion(plan)

    assert result.moved_files == 0
    assert [(path.name, reason) for path, reason in result.failures] == [("Kawashima.cia", "still_encrypted")]
    assert _names(tmp_path / "n3ds") == ["Kawashima.cia"]
    assert not (tmp_path / "_originaux").exists()


def test_a_cia_refused_by_decrypt_is_still_tried_as_already_decrypted(tmp_path, fake_rom_converto):
    fake_rom_converto["fail"] = {"decrypt"}
    _write(tmp_path / "n3ds" / "Deja decrypte.cia", b"cia")
    plan = build_convert_plan(str(tmp_path), "rocknix")

    result = apply_conversion(plan)

    assert result.moved_files == 1
    convert_call = fake_rom_converto["calls"][1]
    assert convert_call[:2] == ["ctr", "convert"] and Path(convert_call[2]).name == "Deja decrypte.cia"


def test_tool_failure_leaves_the_game_as_it_was(tmp_path, fake_rom_converto):
    fake_rom_converto["fail"] = {"decrypt", "convert"}
    _write(tmp_path / "n3ds" / "Kawashima.cia", b"cia")
    plan = build_convert_plan(str(tmp_path), "rocknix")

    result = apply_conversion(plan)

    assert [reason for _path, reason in result.failures] == ["rom_converto"]
    assert _names(tmp_path / "n3ds") == ["Kawashima.cia"]


def test_undo_puts_the_cia_back_and_removes_the_cci(tmp_path, fake_rom_converto):
    _write(tmp_path / "n3ds" / "Kawashima.cia", b"cia")
    apply_conversion(build_convert_plan(str(tmp_path), "rocknix"))

    undo = undo_conversion(str(tmp_path))

    assert undo.restored == 1 and not undo.conflicts
    assert _names(tmp_path / "n3ds") == ["Kawashima.cia"]


# --- outil ------------------------------------------------------------------


@pytest.mark.parametrize(
    "name, expected",
    [
        ("rom-converto.exe", True),
        ("rom-converto", True),
        ("rom-converto-cli-windows-x64.exe", True),
        ("rom-converto-cli-macos-arm64", True),
        ("rom-converto-cli-keyless-windows-x64.exe", False),
        ("rom-converto-gui-windows-x64.exe", False),
        ("rom-converto-gui-windows-x64-setup.exe", False),
        ("chdman.exe", False),
    ],
)
def test_only_the_command_line_tool_with_keys_is_accepted(name, expected):
    assert is_rom_converto_file_name(name) is expected


def test_tool_downloaded_in_the_downloads_folder_is_found(tmp_path, monkeypatch):
    monkeypatch.setattr(convert_module, "_preferred_rom_converto", None)
    monkeypatch.delenv("R36S_ROM_CONVERTO", raising=False)
    monkeypatch.setattr(convert_module.shutil, "which", lambda name: None)
    monkeypatch.setattr(convert_module.sys, "executable", str(tmp_path / "app" / "python"))
    monkeypatch.setattr(convert_module, "__file__", str(tmp_path / "a" / "b" / "c" / "convert.py"))
    downloads = tmp_path / "Downloads"
    monkeypatch.setattr(convert_module, "_downloads_folders", lambda: [downloads])
    windows = convert_module.os.name == "nt"
    suffix = ".exe" if windows else ""
    _write(downloads / f"rom-converto-gui-windows-x64{suffix}", b"")
    _write(downloads / f"rom-converto-cli-keyless-linux-x64{suffix}", b"")
    assert find_rom_converto() is None
    tool = _write(downloads / f"rom-converto-cli-linux-x64{suffix}", b"")

    assert find_rom_converto() == tool


def test_download_link_points_to_the_command_line_tool_of_this_system():
    assert rom_converto_download_url("win32", "AMD64").endswith("/rom-converto-cli-windows-x64.exe")
    assert rom_converto_download_url("darwin", "arm64").endswith("/rom-converto-cli-macos-arm64")
    assert rom_converto_download_url("linux", "x86_64").endswith("/rom-converto-cli-linux-x64")
    assert rom_converto_download_url("linux", "aarch64").endswith("/rom-converto-cli-linux-arm64")
