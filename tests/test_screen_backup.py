"""Fichiers d'écran de la carte d'origine mis de côté avant un flash puis
reposés sur la carte flashée (`partitions/screen_backup.py`). Noms relevés
sur le BOOT d'une R36S d'usine et dans le README de dArkOSen."""

from __future__ import annotations

import json
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from r36s_studio.partitions import boot_sets, screen_backup
from tests.test_dtb_graft import tiny_dtb

UBOOT_USINE, NOYAU_USINE = tiny_dtb("uboot-usine"), tiny_dtb("noyau-usine")


def _factory_boot(root):
    """BOOT d'une R36S d'usine, avec les doublons macOS et les .V1 du cas réel."""
    root.mkdir()
    for name, data in {
        "rg351mp-kernel.dtb": UBOOT_USINE,
        "rk3326-r35s-linux.dtb": NOYAU_USINE,
        "rg351mp-kernel.dtb.V1": b"ancien",
        "boot.ini": b"ini-usine",
        "Image": b"noyau",
        "._rg351mp-kernel.dtb": b"macos",
        "._boot.ini": b"macos",
    }.items():
        (root / name).write_bytes(data)
    return root


def test_save_keeps_screen_files_only_once_per_card(tmp_path):
    boot = _factory_boot(tmp_path / "boot")
    backups = tmp_path / "backups"

    folder, created = screen_backup.save_original_screen(boot, backups, "ab" * 32, now=datetime(2026, 10, 14, 11, 3))

    assert created
    assert sorted(p.name for p in folder.iterdir()) == ["boot.ini", "origine.json", "rg351mp-kernel.dtb", "rk3326-r35s-linux.dtb"]
    assert json.loads((folder / "origine.json").read_text(encoding="utf-8"))["fingerprint"] == "ab" * 32
    (boot / "rg351mp-kernel.dtb").write_bytes(b"modifie")  # même empreinte : jamais recopié ni écrasé
    assert screen_backup.save_original_screen(boot, backups, "ab" * 32) == (folder, False)
    assert (folder / "rg351mp-kernel.dtb").read_bytes() == UBOOT_USINE


def test_save_without_dtb_saves_nothing(tmp_path):
    boot = tmp_path / "boot"
    boot.mkdir()
    (boot / "boot.ini").write_bytes(b"x")
    assert screen_backup.save_original_screen(boot, tmp_path / "backups", "cd" * 32) is None
    assert not (tmp_path / "backups").exists()


def test_install_renames_like_the_flashed_firmware_and_comes_first(tmp_path):
    folder, _ = screen_backup.save_original_screen(_factory_boot(tmp_path / "boot"), tmp_path / "b", "ef" * 32)
    target = tmp_path / "darkosen"
    (target / "Panels" / "Panel1").mkdir(parents=True)
    for name in ("rg351mp-uboot.dtb", "rk3326-r36s-linux.dtb", "boot.ini", "Panels/Panel1/x.dtb"):
        (target / name).write_bytes(b"darkosen")

    names = screen_backup.install_original_screen(folder, target)

    assert names == {"rg351mp-kernel.dtb": "rg351mp-uboot.dtb", "rk3326-r35s-linux.dtb": "rk3326-r36s-linux.dtb"}
    assert (target / "ecran-d-origine" / "rg351mp-uboot.dtb").read_bytes() == UBOOT_USINE
    assert not (target / "ecran-d-origine" / "boot.ini").exists()  # noyau d'usine : jamais sur un autre firmware
    sets = boot_sets.list_sets(target)
    assert sets[0].set_id == boot_sets.ORIGINAL_SCREEN_DIR
    boot_sets.apply_set(target, boot_sets.ORIGINAL_SCREEN_DIR)
    assert (target / "rk3326-r36s-linux.dtb").read_bytes() == NOYAU_USINE


def test_install_skips_firmware_without_root_dtb(tmp_path):
    folder, _ = screen_backup.save_original_screen(_factory_boot(tmp_path / "boot"), tmp_path / "b", "01" * 32)
    rocknix = tmp_path / "rocknix"
    (rocknix / "device_trees").mkdir(parents=True)
    assert screen_backup.install_original_screen(folder, rocknix) is None
    assert not (rocknix / "ecran-d-origine").exists()


def test_target_names_on_a_real_darkosen_boot():
    """Racine du BOOT d'une vraie carte dArkOSen (2026-10-14) : deux .dtb
    pour u-boot, celui des R36S et celui des clones."""
    darkosen = ["rg351mp-uboot.dtb", "rg351v-uboot.dtb", "rk3326-r36s-linux.dtb"]
    assert screen_backup.target_names(["rg351mp-kernel.dtb", "rk3326-r35s-linux.dtb"], darkosen) == {
        "rg351mp-kernel.dtb": "rg351mp-uboot.dtb",
        "rk3326-r35s-linux.dtb": "rk3326-r36s-linux.dtb",
    }


def test_target_names_never_guess_when_ambiguous():
    assert screen_backup.target_names(["rg351x-kernel.dtb"], ["rg351v-uboot.dtb", "rg351mp-uboot.dtb"]) == {
        "rg351x-kernel.dtb": "rg351x-kernel.dtb"
    }
    assert screen_backup.target_names(["custom.dtb"], ["rg351mp-uboot.dtb"]) == {"custom.dtb": "custom.dtb"}


def test_save_runner_never_blocks_the_flash(qapp, tmp_path):
    """Carte illisible : résultat « failed », jamais une exception."""
    from r36s_studio.gui.partition_runner import OriginalScreenSaveRunner

    runner = OriginalScreenSaveRunner("/dev/fake-disk-test-1", backups_dir=tmp_path)
    results = []
    runner.finished_save.connect(lambda *args: results.append(args))
    with patch("r36s_studio.gui.partition_runner.locate_mounted", side_effect=OSError("débranchée")):
        runner.run()
    assert results == [(None, "failed", "débranchée")]

    boot = _factory_boot(tmp_path / "boot")
    results.clear()
    with patch("r36s_studio.gui.partition_runner.locate_mounted", return_value=MagicMock(mountpoint=str(boot))), patch(
        "r36s_studio.gui.partition_runner.unmount_forced"
    ):
        runner.run()
    assert results[0][1] == "saved"


def test_worker_installs_after_flash_and_skips_rocknix(tmp_path, capsys):
    from r36s_studio.__main__ import _install_original_screen_after_flash

    folder, _ = screen_backup.save_original_screen(_factory_boot(tmp_path / "boot"), tmp_path / "b", "23" * 32)
    target = tmp_path / "flashed"
    target.mkdir()
    (target / "rg351mp-uboot.dtb").write_bytes(b"x")
    device = MagicMock(path="/dev/fake-disk-test-2")
    with patch("r36s_studio.__main__.locate_mounted", return_value=MagicMock(mountpoint=str(target))), patch(
        "r36s_studio.__main__.unmount_forced"
    ):
        _install_original_screen_after_flash(device, str(folder), rocknix=False)
        _install_original_screen_after_flash(device, str(folder), rocknix=True)
    out = capsys.readouterr().out
    assert (target / "ecran-d-origine" / "rg351mp-uboot.dtb").read_bytes() == UBOOT_USINE
    assert "Écran d'origine reposé" in out and "ROCKNIX choisit son écran autrement" in out


def test_dialog_import_button_asks_a_folder_then_emits_it(qapp, tmp_path):
    from r36s_studio.gui.boot_sets_ui import BootSetsDialog

    dialog = BootSetsDialog()
    emitted = []
    dialog.import_requested.connect(emitted.append)
    with patch.object(dialog, "_ask_folder", return_value=str(tmp_path)):
        dialog.import_button.click()
    with patch.object(dialog, "_ask_folder", return_value=None):
        dialog.import_button.click()  # annulé : rien
    assert emitted == [str(tmp_path)]


def test_runner_import_refuses_folder_without_dtb_before_any_elevation(qapp, tmp_path):
    from r36s_studio.gui.boot_sets_ui import BootSetsRunner, action_argv

    boot = tmp_path / "boot"
    boot.mkdir()
    (boot / "rg351mp-uboot.dtb").write_bytes(b"x")
    elevated = MagicMock()
    runner = BootSetsRunner("/dev/fake-disk-test-5", action_argv(import_dir=str(tmp_path / "vide")), elevated=elevated)
    (tmp_path / "vide").mkdir()
    with patch("r36s_studio.gui.boot_sets_ui.locate_mounted", return_value=MagicMock(mountpoint=str(boot))), patch(
        "r36s_studio.gui.boot_sets_ui.unmount_forced"
    ):
        assert runner._run() == (None, "import_no_dtb")
    elevated.assert_not_called()

    folder, _ = screen_backup.save_original_screen(_factory_boot(tmp_path / "usine"), tmp_path / "b", "45" * 32)
    runner = BootSetsRunner("/dev/fake-disk-test-5", action_argv(import_dir=str(folder)))
    with patch("r36s_studio.gui.boot_sets_ui.locate_mounted", return_value=MagicMock(mountpoint=str(boot))), patch(
        "r36s_studio.gui.boot_sets_ui.unmount_forced"
    ):
        result, error = runner._run()
    assert error is None and result["sets"][0]["set_id"] == "ecran-d-origine"


# --- Choix du fichier posé : boot.ini de la carte, fichiers abîmés, copie relue ---

# boot.ini relevés sur de vraies cartes (dossiers « Ecrans d'origine », 2026-10) :
# R36S d'usine (bootargs raccourcis) et dArkOSen.
FACTORY_BOOT_INI = """odroidgoa-uboot-config

########################################################################
# Changes made to this are overwritten every time there's a new upgrade
# boot.ini.default
########################################################################

# Boot Arguments
setenv bootargs "rootwait rw fsck.repair=yes net.ifnames=0 fbcon=rotate:0 console=/dev/ttyFIQ0 quiet splash"

# Booting
setenv loadaddr "0x02000000"
setenv initrd_loadaddr "0x01100000"
setenv dtb_loadaddr "0x01f00000"

load mmc 1:1 ${loadaddr} Image
load mmc 1:1 ${initrd_loadaddr} uInitrd

load mmc 1:1 ${dtb_loadaddr} rk3326-r35s-linux.dtb

booti ${loadaddr} ${initrd_loadaddr} ${dtb_loadaddr}
"""
DARKOSEN_BOOT_INI = """odroidgoa-uboot-config

setenv bootargs "root=LABEL=ROOTFS rootwait rw fsck.repair=yes net.ifnames=0 fbcon=rotate:0 console=/dev/ttyFIQ0 quiet splash consoleblank=0 vt.global_cursor_default=0"

# Booting
setenv loadaddr "0x02000000"
setenv initrd_loadaddr "0x01100000"
setenv dtb_loadaddr "0x01f00000"

load mmc 1:1 ${loadaddr} Image
load mmc 1:1 ${initrd_loadaddr} uInitrd

load mmc 1:1 ${dtb_loadaddr} rk3326-r36s-linux.dtb

booti ${loadaddr} ${initrd_loadaddr} ${dtb_loadaddr}
"""
KERNELS = ["rk3326-r35s-linux.dtb", "rk3326-rg351mp-linux.dtb", "rk3326-r36s-linux.dtb"]




@pytest.mark.parametrize(
    "ini, loaded",
    [
        (FACTORY_BOOT_INI, ["rk3326-r35s-linux.dtb"]),
        (DARKOSEN_BOOT_INI, ["rk3326-r36s-linux.dtb"]),
        # Variable puis adresse `fdt_addr_r` (forme des portages Android).
        ('setenv dtb_name "rk3326-rg351mp-linux.dtb"\nload mmc 1:1 ${fdt_addr_r} ${dtb_name}\n', ["rk3326-rg351mp-linux.dtb"]),
        # Ligne commentée : jamais comptée.
        ("# load mmc 1:1 ${dtb_loadaddr} rk3326-rg351mp-linux.dtb\n" + FACTORY_BOOT_INI, ["rk3326-r35s-linux.dtb"]),
        # Nom construit : rien n'est deviné.
        ("load mmc 1:1 ${dtb_loadaddr} rk3326-${model}-linux.dtb\n", []),
    ],
)
def test_boot_ini_names_the_loaded_dtb(tmp_path, ini, loaded):
    (tmp_path / "boot.ini").write_text(ini, encoding="utf-8")
    assert screen_backup._boot_ini_mentions(tmp_path, KERNELS) == loaded


def test_boot_ini_absent_names_nothing_and_name_case_is_ignored(tmp_path):
    assert screen_backup._boot_ini_mentions(tmp_path, KERNELS) == []
    (tmp_path / "BOOT.INI").write_bytes(b"\xff\xfe load rk3326-r35s-linux.dtb")  # FAT : casse ignorée
    assert screen_backup._boot_ini_mentions(tmp_path, KERNELS) == ["rk3326-r35s-linux.dtb"]


def test_two_kernel_dtbs_on_the_new_card_boot_ini_decides(tmp_path):
    """Carte ArkOS : `rk3326-r35s-linux.dtb` et `rk3326-rg351mp-linux.dtb` à
    la racine, un seul chargé. Avant : nom d'origine gardé, donc jamais lu
    si le `boot.ini` charge l'autre."""
    folder, _ = screen_backup.save_original_screen(_factory_boot(tmp_path / "boot"), tmp_path / "b", "77" * 32)
    target = tmp_path / "arkos"
    target.mkdir()
    for name in ("rg351mp-kernel.dtb", "rk3326-r35s-linux.dtb", "rk3326-rg351mp-linux.dtb"):
        (target / name).write_bytes(tiny_dtb("arkos"))
    (target / "boot.ini").write_text(FACTORY_BOOT_INI.replace("rk3326-r35s-linux.dtb", "rk3326-rg351mp-linux.dtb"))

    names = screen_backup.install_original_screen(folder, target)

    assert names == {"rg351mp-kernel.dtb": "rg351mp-kernel.dtb", "rk3326-r35s-linux.dtb": "rk3326-rg351mp-linux.dtb"}
    (target / "boot.ini").unlink()  # sans boot.ini : rien n'est deviné, nom d'origine
    assert screen_backup.install_original_screen(folder, target)["rk3326-r35s-linux.dtb"] == "rk3326-r35s-linux.dtb"


def test_damaged_dtb_is_never_placed(tmp_path):
    """Carte d'origine défaillante : un .dtb illisible est écarté ; s'ils le
    sont tous, l'import est refusé (IMPORT_NO_DTB) avant toute écriture."""
    saved = tmp_path / "saved"
    saved.mkdir()
    (saved / "rg351mp-kernel.dtb").write_bytes(b"\xfe" * 512)  # octets faux, sans erreur de lecture
    (saved / "rk3326-r35s-linux.dtb").write_bytes(NOYAU_USINE)
    (saved / "overlay.dtbo").write_bytes(tiny_dtb("overlay"))  # .dtbo : jamais un fichier d'écran
    target = tmp_path / "darkosen"
    target.mkdir()
    for name in ("rg351mp-uboot.dtb", "rk3326-r36s-linux.dtb"):
        (target / name).write_bytes(tiny_dtb("darkosen"))

    assert screen_backup.install_original_screen(saved, target) == {"rk3326-r35s-linux.dtb": "rk3326-r36s-linux.dtb"}
    assert screen_backup.placement_lines(saved, {"rk3326-r35s-linux.dtb": "rk3326-r36s-linux.dtb"}) == [
        f"{saved / 'rk3326-r35s-linux.dtb'} (compatible rockchip,noyau-usine) -> ecran-d-origine/rk3326-r36s-linux.dtb"
    ]

    (saved / "rk3326-r35s-linux.dtb").write_bytes(b"")
    assert not screen_backup.has_screen_files(saved)


def test_copy_read_back_mismatch_keeps_the_card_file(tmp_path, monkeypatch):
    source, dest = tmp_path / "source.dtb", tmp_path / "carte" / "rk3326-r36s-linux.dtb"
    source.write_bytes(NOYAU_USINE)
    dest.parent.mkdir()
    dest.write_bytes(b"systeme")
    real = boot_sets._sha256
    monkeypatch.setattr(boot_sets, "_sha256", lambda path: "faux" if path.name.endswith(".r36s-tmp") else real(path))

    with pytest.raises(OSError, match="relue"):
        boot_sets._copy_atomic(source, dest)
    assert dest.read_bytes() == b"systeme" and not list(dest.parent.glob("*.r36s-tmp"))

    monkeypatch.setattr(boot_sets, "_sha256", real)
    boot_sets._copy_atomic(source, dest)
    assert dest.read_bytes() == NOYAU_USINE


def test_warning_shown_before_placing_the_original_screen_only(qapp):
    from r36s_studio.gui.boot_sets_ui import BootSetsDialog
    from r36s_studio.gui.strings import tr

    dialog = BootSetsDialog()
    dialog.set_result({"sets": [{"set_id": "ecran-d-origine", "name": "x"}, {"set_id": "Panels/Panel1", "name": "Panel1"}]}, [])
    warning = tr("boot_sets_original_screen_warning")
    for row, shown in ((0, True), (1, False)):
        dialog._list.setCurrentRow(row)
        dialog.try_button.click()
        assert (warning in dialog._confirm_text.text()) is shown
