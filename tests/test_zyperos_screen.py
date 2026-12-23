"""Écran d'une carte ZyperOS réglé d'après le .dtb d'origine
(`dtb_graft.zyperos_panel_overlay`, `screen_backup.install_zyperos_screen`).
Vérifié le 2026-12-19 hors des tests : à partir d'un vrai .dtb noyau R36S
(`rk3326-r36s-linux.dtb` de dArkOSen), le fichier produit est identique
octet pour octet à `overlays/panel-0.dtbo` de l'image ZyperOS 1.1.2."""

from __future__ import annotations

from r36s_studio.partitions import boot_sets, dtb_graft, screen_backup
from tests.test_dtb_graft import _u32, build_dtb


def _mode(clock_hz: int, h: tuple, v: tuple) -> dict:
    names = ("active", "front-porch", "sync-len", "back-porch")
    out = {"clock-frequency": _u32(clock_hz)}
    for axis, values in (("h", h), ("v", v)):
        out.update({axis + name: _u32(value) for name, value in zip(names, values)})
    return out


def stock_dtb() -> bytes:
    return build_dtb(
        {
            "compatible": b"rockchip,rk3326-odroidgo2-linux\0",
            "dsi@ff450000": {
                "panel@0": {
                    "width-mm": _u32(52),
                    "height-mm": _u32(70),
                    "dsi,flags": _u32(0xA03),
                    "dsi,format": _u32(0),
                    "dsi,lanes": _u32(4),
                    # type, attente, longueur, octets (relevé sur un .dtb d'usine)
                    "panel-init-sequence": bytes.fromhex("390004b9f11283" "05960111" "05140129"),
                    "display-timings": {
                        "native-mode": _u32(0xA0),
                        # 76 Hz : écarté au profit du mode le plus proche de 60 Hz
                        "original": _mode(50000000, (640, 300, 70, 300), (480, 17, 5, 13)),
                        "60Hz": _mode(50000000, (640, 450, 70, 450), (480, 17, 5, 13)),
                    },
                },
            },
        }
    )


def test_panel_description_lines():
    assert dtb_graft.panel_description(stock_dtb()) == [
        "G size=52,70 delays=20,150,20,120,20 format=rgb888 lanes=4 flags=0xe03",
        "M clock=50000 horizontal=640,450,70,450 vertical=480,17,5,13 default=1",
        "I seq=b9f11283",
        "I seq=11 wait=96",
        "I seq=29 wait=14",
    ]


def test_overlay_structure_matches_zyperos_panels():
    props = dtb_graft.properties(dtb_graft.zyperos_panel_overlay(stock_dtb()))
    assert props[("/fragment@0", "target")] == b"\xff\xff\xff\xff"
    assert props[("/fragment@0/__overlay__", "compatible")] == b"rocknix,generic-dsi\0"
    assert props[("/__fixups__", "internal_display")] == b"/fragment@0:target:0\0"
    lines = props[("/fragment@0/__overlay__", "panel_description")].split(b"\0")
    assert lines[-1] == b"" and lines[2] == b"I seq=b9f11283"


def test_no_panel_no_overlay():
    assert dtb_graft.zyperos_panel_overlay(build_dtb({"compatible": b"x\0"})) is None
    assert dtb_graft.zyperos_panel_overlay(b"not a dtb") is None


def test_install_on_zyperos_boot(tmp_path):
    saved = tmp_path / "saved"
    saved.mkdir()
    (saved / "rk3326-r35s-linux.dtb").write_bytes(stock_dtb())
    boot = tmp_path / "R36SBOOT"
    (boot / "a").mkdir(parents=True)
    (boot / "a" / "rk3326-gameconsole-r36s.dtb").write_bytes(stock_dtb())
    (boot / "r36s-boot.txt").write_text("#zy_panel=0\n", encoding="ascii")

    names = screen_backup.install_original_screen(saved, boot)

    assert names == {"rk3326-r35s-linux.dtb": "overlays/mipi-panel.dtbo"}
    assert (boot / "overlays" / "mipi-panel.dtbo").read_bytes() == dtb_graft.zyperos_panel_overlay(stock_dtb())
    assert (boot / "r36s-boot.txt").read_text(encoding="ascii") == "#zy_panel=0\n"
    assert not (boot / boot_sets.ORIGINAL_SCREEN_DIR).exists()
    assert screen_backup.placement_lines(saved, names)[0].endswith("-> overlays/mipi-panel.dtbo")
    # « Choisir l'écran » : le dossier `a/` de ZyperOS n'est pas un jeu d'écran.
    assert boot_sets.list_sets(boot) == []


def test_choose_screen_by_motherboard_on_zyperos(tmp_path):
    """Carte ZyperOS sans carte d'origine : écrans proposés par carte mère,
    appliqués en `overlays/mipi-panel.dtbo`, retour possible ; `r36s-boot.txt`
    jamais touché."""
    boot = tmp_path / "R36SBOOT"
    (boot / "overlays").mkdir(parents=True)
    (boot / "a").mkdir()
    (boot / "a" / "rk3326-gameconsole-r36s.dtb").write_bytes(b"zyperos")
    (boot / "r36s-boot.txt").write_text("#zy_panel=0\n", encoding="ascii")
    for panel in ("0", "1", "4", "4v22", "plus"):
        (boot / "overlays" / f"panel-{panel}.dtbo").write_bytes(panel.encode())

    sets = boot_sets.list_sets(boot)
    assert [s.set_id for s in sets] == [
        "overlays/panel-4.dtbo",
        "overlays/panel-0.dtbo",
        "overlays/panel-4v22.dtbo",
        "overlays/panel-1.dtbo",
    ]
    assert sets[1].name == "R36S-V12 · Panel 0"

    boot_sets.apply_set(boot, "overlays/panel-0.dtbo")
    assert (boot / "overlays" / "mipi-panel.dtbo").read_bytes() == b"0"
    boot_sets.apply_set(boot, "overlays/panel-4v22.dtbo")  # écran suivant
    assert (boot / "overlays" / "mipi-panel.dtbo").read_bytes() == b"4v22"
    boot_sets.restore_original(boot)
    assert not (boot / "overlays" / "mipi-panel.dtbo").exists()
    assert (boot / "r36s-boot.txt").read_text(encoding="ascii") == "#zy_panel=0\n"


def test_install_without_usable_screen_writes_nothing(tmp_path):
    saved = tmp_path / "saved"
    saved.mkdir()
    (saved / "rk3326-r35s-linux.dtb").write_bytes(build_dtb({"compatible": b"x\0"}))
    boot = tmp_path / "R36SBOOT"
    boot.mkdir()
    (boot / "r36s-boot.txt").write_text("", encoding="ascii")
    assert screen_backup.install_original_screen(saved, boot) is None
    assert not (boot / "overlays").exists()
