import zipfile

from r36s_studio.tri.convert import undo_conversion
from r36s_studio.tri.downloads import apply_downloads, build_downloads_plan
from r36s_studio.tri.plan import DOWNLOADS_JOURNAL_FILENAME

NES = b"NES\x1a" + b"\x00" * 600


def _zip(path, **files):
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in files.items():
            archive.writestr(name.replace("__", "."), data)


def _setup(tmp_path):
    downloads, card = tmp_path / "dl", tmp_path / "card"
    downloads.mkdir()
    card.mkdir()
    _zip(downloads / "mario.zip", mario__nes=NES)
    (downloads / "sonic.sfc").write_bytes(b"x" * 600)
    (downloads / "facture.pdf").write_bytes(b"pdf")
    _zip(downloads / "documents.zip", a__txt=b"a", b__doc=b"b")
    _zip(downloads / "faux.zip", faux__nes=b"pas un jeu")
    return downloads, card


def test_only_games_move_and_undo_restores_everything(tmp_path):
    downloads, card = _setup(tmp_path)
    before = sorted(p.name for p in downloads.iterdir())
    plan = build_downloads_plan(str(downloads), "arkos", str(card))
    assert sorted(m.members[0].name for m in plan.moves) == ["faux.zip", "mario.zip", "sonic.sfc"]

    result = apply_downloads(plan)

    assert result.moved_files == 2
    assert [path.name for path, _ in result.failures] == ["faux.zip"]
    assert (card / "nes" / "mario.nes").read_bytes() == NES
    assert (card / "snes" / "sonic.sfc").is_file()
    assert not list(card.rglob(".r36s_*"))
    for name in ("facture.pdf", "documents.zip", "faux.zip"):
        assert (downloads / name).is_file()

    undone = undo_conversion(str(downloads), DOWNLOADS_JOURNAL_FILENAME)

    assert undone.restored == 2 and not undone.conflicts
    assert not (card / "nes" / "mario.nes").exists()
    assert sorted(p.name for p in downloads.iterdir() if p.name != "_originaux") == before


def test_game_already_on_card_is_left_alone(tmp_path):
    downloads, card = _setup(tmp_path)
    (card / "nes").mkdir()
    (card / "nes" / "mario.nes").write_bytes(b"ancien")

    apply_downloads(build_downloads_plan(str(downloads), "arkos", str(card)))

    assert (card / "nes" / "mario.nes").read_bytes() == b"ancien"
    assert (downloads / "mario.zip").is_file()
