"""Tests de l'écran « Ranger mes jeux » (`gui/tri_screen.py`,
docs/tri-roms.md) : aperçu avant action, confirmation jamais sautée,
annulation du rangement."""

from __future__ import annotations

import pytest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication

from r36s_studio.gui.main_window import MainWindow
from r36s_studio.gui.tri_screen import TriScreen
from r36s_studio.tri.apply import ApplyResult, apply_plan
from r36s_studio.tri.plan import build_plan

from . import tri_fixtures as fx


def _wait(runner) -> None:
    runner.wait(10_000)
    for _ in range(5):
        QCoreApplication.processEvents()


def _top_level_texts(screen: TriScreen):
    tree = screen._preview_tree
    return [tree.topLevelItem(index).text(0) for index in range(tree.topLevelItemCount())]


def test_default_firmware_follows_the_flash_choice_when_it_has_a_table(qapp):
    screen = TriScreen()
    screen.set_default_firmware("emuelec")
    assert screen.selected_firmware() == "emuelec"


def test_default_firmware_falls_back_to_rocknix_without_a_table(qapp):
    screen = TriScreen()
    screen.set_default_firmware("minui")
    assert screen.selected_firmware() == "rocknix"


def test_verification_status_is_shown_for_the_selected_firmware(qapp):
    screen = TriScreen()
    screen.set_default_firmware("rocknix")
    assert "pas encore vérifiés" in screen._verification_label.text()
    screen.set_default_firmware("treefrogui")
    assert "vérifiés sur une vraie carte" in screen._verification_label.text()


def test_preview_lists_each_destination_folder_and_set_aside_files(qapp, tmp_path):
    fx.write(tmp_path / "Mario.sfc", fx.raw())
    fx.write(tmp_path / "Zelda.gba", fx.gba())
    fx.write(tmp_path / "mystere.bin", fx.raw())
    screen = TriScreen()

    screen.show_preview(build_plan(str(tmp_path), "rocknix"))

    texts = _top_level_texts(screen)
    assert texts[0].startswith("gba — 1 jeu(x)")
    assert texts[1].startswith("snes — 1 jeu(x)")
    assert texts[2].startswith("_non_identifies — 1")
    assert screen.current_page() == TriScreen.PAGE_PREVIEW
    assert screen._sort_button.isEnabled()
    assert screen._case_warning_frame.isHidden()


def test_preview_warns_about_a_differently_cased_folder(qapp, tmp_path):
    fx.write(tmp_path / "SNES/Deja.sfc", fx.raw())
    fx.write(tmp_path / "Nouveau.sfc", fx.raw())
    screen = TriScreen()

    screen.show_preview(build_plan(str(tmp_path), "rocknix"))

    assert not screen._case_warning_frame.isHidden()
    assert "« SNES »" in screen._case_warning_label.text()
    assert any(text.startswith("Laissés à leur place") for text in _top_level_texts(screen))


def test_nothing_to_sort_disables_the_sort_button(qapp, tmp_path):
    fx.write(tmp_path / "snes/Deja.sfc", fx.raw())
    screen = TriScreen()

    screen.show_preview(build_plan(str(tmp_path), "rocknix"))

    assert not screen._sort_button.isEnabled()


def test_sort_button_goes_through_the_confirmation_page(qapp, tmp_path):
    fx.write(tmp_path / "Mario.sfc", fx.raw())
    screen = TriScreen()
    screen.show_preview(build_plan(str(tmp_path), "rocknix"))

    screen._sort_button.click()

    assert screen.current_page() == TriScreen.PAGE_CONFIRM
    # Rien n'a bougé tant que la confirmation n'est pas donnée.
    assert (tmp_path / "Mario.sfc").exists()


def test_full_flow_scan_confirm_move_then_undo(qapp, tmp_path):
    fx.write(tmp_path / "Mario.sfc", fx.raw())
    fx.write(tmp_path / "Zelda.gba", fx.gba())
    screen = TriScreen()
    screen.set_default_firmware("rocknix")

    screen.start_scan(str(tmp_path))
    _wait(screen._plan_runner)
    assert screen.current_page() == TriScreen.PAGE_PREVIEW

    screen._sort_button.click()
    screen._confirm_button.click()
    _wait(screen._apply_runner)

    assert screen.current_page() == TriScreen.PAGE_RESULT
    assert (tmp_path / "snes/Mario.sfc").exists()
    assert (tmp_path / "gba/Zelda.gba").exists()
    assert "2 fichier(s) déplacé(s)" in screen._result_label.text()
    assert not screen._undo_button.isHidden()

    screen._undo_button.click()
    _wait(screen._undo_runner)

    assert (tmp_path / "Mario.sfc").exists()
    assert (tmp_path / "Zelda.gba").exists()
    assert "2 fichier(s) remis à leur place" in screen._result_label.text()


def test_previous_sort_can_be_undone_from_the_preview(qapp, tmp_path):
    fx.write(tmp_path / "Mario.sfc", fx.raw())
    apply_plan(build_plan(str(tmp_path), "rocknix"))
    fx.write(tmp_path / "Autre.sfc", fx.raw())
    screen = TriScreen()

    screen.show_preview(build_plan(str(tmp_path), "rocknix"))

    assert not screen._undo_previous_button.isHidden()


def test_refused_folder_shows_a_message_on_the_choose_page(qapp, tmp_path):
    root = tmp_path / "snes"
    fx.write(root / "Jeu.sfc", fx.raw())
    screen = TriScreen()
    screen.set_default_firmware("rocknix")

    screen.start_scan(str(root))
    _wait(screen._plan_runner)

    assert screen.current_page() == TriScreen.PAGE_CHOOSE
    assert not screen._choose_error_frame.isHidden()
    assert "nom d'une console" in screen._choose_error_label.text()


def test_interrupted_result_is_titled_as_such(qapp, tmp_path):
    screen = TriScreen()
    screen._root = str(tmp_path)
    screen.show_apply_result(ApplyResult(moved_files=3, aborted=True))
    assert screen._result_title.text() == "Rangement interrompu"


@patch("r36s_studio.gui.main_window.filter_devices", return_value=[])
@patch("r36s_studio.gui.main_window.list_devices", return_value=[])
def test_sort_row_of_expert_home_opens_the_tri_screen_and_back_returns_home(mock_list, mock_filter, qapp):
    window = MainWindow()
    window._app_config.firmware = "emuelec"

    window._home.sort_games_requested.emit()

    assert window._root_stack.currentWidget() is window._tri_screen
    assert window._tri_screen.selected_firmware() == "emuelec"

    window._tri_screen.back_requested.emit()
    assert window._root_stack.currentWidget() is not window._tri_screen


@patch("r36s_studio.gui.main_window.filter_devices", return_value=[])
@patch("r36s_studio.gui.main_window.list_devices", return_value=[])
def test_filter_row_of_expert_home_opens_its_own_screen(mock_list, mock_filter, qapp):
    window = MainWindow()

    window._home.filter_games_requested.emit()

    assert window._root_stack.currentWidget() is window._filter_screen
    assert window._root_stack.currentWidget() is not window._tri_screen
    window._filter_screen.back_requested.emit()
    assert window._root_stack.currentWidget() is not window._filter_screen


def test_sort_in_place_resets_the_destination(qapp):
    screen = TriScreen()
    screen.set_destination("/somewhere")
    assert not screen._destination_reset_button.isHidden()

    screen._destination_reset_button.click()

    assert screen._destination is None
    assert screen._destination_reset_button.isHidden()


def test_filter_screen_end_to_end_on_a_console_folder(qapp, tmp_path):
    """Écran distinct : critères, aperçu par catégorie, confirmation, puis
    annulation -- sur un dossier « SNES » que le tri refuserait."""
    from r36s_studio.gui.tri_screen import FilterScreen

    snes = tmp_path / "SNES"
    fx.write(snes / "Mario (Europe).sfc", fx.raw())
    fx.write(snes / "Mario (Japan).sfc", fx.raw())
    fx.write(snes / "Pong homebrew.sfc", fx.raw())
    screen = FilterScreen()
    screen._region_checks["Europe"].setChecked(True)

    screen.start_scan(str(snes))
    _wait(screen._plan_runner)

    assert screen.current_page() == FilterScreen.PAGE_PREVIEW
    assert "1 jeu(x) mis de côté" in screen._preview_summary_label.text()
    assert "2 gardé(s)" in screen._preview_summary_label.text()
    assert screen._preview_risk_frame.isHidden()
    assert "_hors_filtre — 1 jeu(x) mis de côté (région ou langue)" in _top_level_texts(screen)
    assert screen._sort_button.text() == "Écarter"

    screen._sort_button.click()
    screen._confirm_button.click()
    _wait(screen._apply_runner)

    assert (snes / "_hors_filtre/Mario (Japan).sfc").exists()
    assert screen._undo_button.text() == "Annuler le filtrage"
    screen._undo_button.click()
    _wait(screen._undo_runner)
    assert (snes / "Mario (Japan).sfc").exists()


def test_filter_screen_asks_for_a_criterion_before_scanning(qapp):
    from r36s_studio.gui.tri_screen import FilterScreen

    screen = FilterScreen()
    with patch("r36s_studio.gui.tri_screen.QFileDialog.getExistingDirectory") as mock_dialog:
        screen._on_choose_folder_clicked()

    mock_dialog.assert_not_called()
    assert not screen._choose_error_frame.isHidden()


def test_filter_preview_names_the_card_when_working_at_its_root(qapp, tmp_path):
    from r36s_studio.gui.tri_screen import FilterScreen
    from r36s_studio.tri.plan import SortPlan
    from r36s_studio.tri.regions import RegionFilter

    plan = SortPlan(root=tmp_path, firmware_id="", region_filter=RegionFilter(regions=frozenset({"Europe"})))
    plan.kept_count = 1437
    plan.card_volume = "EASYROMS (E:)"
    screen = FilterScreen()

    screen.show_preview(plan)

    assert screen._preview_summary_label.text().splitlines()[0] == "EASYROMS (E:) — 1 437 jeu(x)"


def test_filter_preview_shows_the_volume_size_next_to_the_card_name(qapp, tmp_path):
    from r36s_studio.gui.tri_screen import FilterScreen
    from r36s_studio.tri.plan import SortPlan

    plan = SortPlan(root=tmp_path, firmware_id="")
    plan.kept_count = 12
    plan.card_volume = "EASYROMS (E:)"
    plan.card_volume_bytes = 76_805_570_560
    screen = FilterScreen()

    screen.show_preview(plan)

    assert screen._preview_summary_label.text().splitlines()[0] == "EASYROMS (E:), 71.5 Go — 12 jeu(x)"


def test_filter_warns_when_the_folder_contains_no_game(qapp, tmp_path):
    """Mauvais dossier (ou volume système d'une carte) : un avertissement
    clair plutôt qu'un aperçu vide sans explication."""
    from r36s_studio.gui.tri_screen import FilterScreen

    fx.write(tmp_path / "extlinux/extlinux.conf", b"conf")
    fx.write(tmp_path / "Image.png", b"png")
    screen = FilterScreen()
    screen._region_checks["Europe"].setChecked(True)

    screen.start_scan(str(tmp_path))
    _wait(screen._plan_runner)

    assert "2 fichier(s) examiné(s), aucun n'est un jeu reconnu." in screen._preview_summary_label.text()
    assert not screen._preview_risk_frame.isHidden()
    assert "aucun jeu" in screen._preview_verification_label.text()
    assert not screen._sort_button.isEnabled()


def test_convert_screen_end_to_end_then_undo(qapp, tmp_path):
    """« Convertir des jeux » : aperçu, confirmation jamais sautée,
    conversion, original gardé, annulation."""
    import py7zr

    from r36s_studio.gui.tri_screen import ConvertScreen

    folder = tmp_path / "md"
    folder.mkdir()
    with py7zr.SevenZipFile(folder / "Sonic.7z", "w") as archive:
        archive.writestr(b"rom" * 1000, "Sonic.md")
    screen = ConvertScreen()
    screen.set_default_firmware("treefrogui")

    screen.start_scan(str(tmp_path))
    _wait(screen._plan_runner)

    assert screen.current_page() == ConvertScreen.PAGE_PREVIEW
    assert "1 jeu(x) à convertir" in screen._preview_summary_label.text()
    assert screen._sort_button.text() == "Convertir"
    screen._sort_button.click()
    assert screen.current_page() == ConvertScreen.PAGE_CONFIRM
    screen._confirm_button.click()
    _wait(screen._apply_runner)

    assert "1 jeu(x) converti(s)." in screen._result_label.text()
    assert (folder / "Sonic.zip").exists() and (tmp_path / "_originaux/md/Sonic.7z").exists()
    assert screen._undo_button.text() == "Annuler la conversion"
    screen._undo_button.click()
    _wait(screen._undo_runner)
    assert (folder / "Sonic.7z").exists() and not (folder / "Sonic.zip").exists()


@patch("r36s_studio.gui.main_window.filter_devices", return_value=[])
@patch("r36s_studio.gui.main_window.list_devices", return_value=[])
def test_convert_row_of_expert_home_opens_its_screen_with_the_flash_firmware(mock_list, mock_filter, qapp):
    window = MainWindow()
    window._app_config.firmware = "treefrogui"

    window._home.convert_games_requested.emit()

    assert window._root_stack.currentWidget() is window._convert_screen
    assert window._convert_screen.selected_firmware() == "treefrogui"
    window._convert_screen.back_requested.emit()
    assert window._root_stack.currentWidget() is not window._convert_screen


@pytest.mark.parametrize(
    "system, expected_text, url_name",
    [("win32", "chdman.exe", "CHDMAN_DOWNLOAD_URL"), ("darwin", "Homebrew", "CHDMAN_DOWNLOAD_URL_MAC")],
)
def test_convert_screen_explains_how_to_get_chdman_and_opens_the_download_page(qapp, system, expected_text, url_name):
    """Sous macOS : ni chdman.exe ni MAME pour Mac, la formule Homebrew."""
    from r36s_studio.gui import strings, tri_screen
    from r36s_studio.gui.tri_screen import ConvertScreen

    with patch("r36s_studio.gui.tri_screen.find_chdman", return_value=None), patch.object(
        tri_screen.sys, "platform", system
    ), patch.object(strings, "MAC_TEXTS", system == "darwin"):
        screen = ConvertScreen()
        screen._update_chdman_status()
        assert expected_text in screen._chdman_label.text()
        assert (".exe" in screen._chdman_choose_button.text()) == (system == "win32")
        assert not screen._chdman_download_button.isHidden()
        with patch("r36s_studio.gui.tri_screen.webbrowser.open") as opened:
            screen._chdman_download_button.click()
        opened.assert_called_once_with(getattr(tri_screen, url_name))

    with patch("r36s_studio.gui.tri_screen.find_chdman", return_value="C:/tools/chdman.exe"):
        screen._chdman_recheck_button.click()
        assert "C:/tools/chdman.exe" in screen._chdman_label.text()
        assert screen._chdman_download_button.isHidden()


def _chdman_file(folder, name="chdman.exe"):
    folder.mkdir(parents=True, exist_ok=True)
    tool = folder / name
    tool.write_bytes(b"")
    return tool


def test_choosing_chdman_updates_the_screen_at_once(qapp, tmp_path, monkeypatch):
    from r36s_studio.gui.tri_screen import ConvertScreen
    from r36s_studio.tri import convert as convert_module

    monkeypatch.setattr(convert_module, "_preferred_chdman", None)
    with patch("r36s_studio.gui.tri_screen.find_chdman", return_value=None):
        screen = ConvertScreen()
    assert not screen._chdman_choose_button.isHidden() and screen._chdman_change_button.isHidden()
    chosen = _chdman_file(tmp_path / "Téléchargements" / "mame")
    remembered = []
    screen.chdman_path_changed.connect(remembered.append)

    with patch("r36s_studio.gui.tri_screen.QFileDialog.getOpenFileName", return_value=(str(chosen), "")):
        screen._chdman_choose_button.click()

    assert remembered == [str(chosen)]
    assert str(chosen) in screen._chdman_label.text()
    # Trouvé : seul le petit bouton « Changer… » reste, pour corriger plus tard.
    assert screen._chdman_choose_button.isHidden() and not screen._chdman_change_button.isHidden()
    assert screen._chdman_change_button.text() == "Changer…"
    assert screen._chdman_download_button.isHidden()


def test_a_file_that_is_not_chdman_is_refused_with_a_clear_message(qapp, tmp_path, monkeypatch):
    from r36s_studio.gui.tri_screen import ConvertScreen
    from r36s_studio.tri import convert as convert_module

    monkeypatch.setattr(convert_module, "_preferred_chdman", None)
    other = _chdman_file(tmp_path, "notepad.exe")
    with patch("r36s_studio.gui.tri_screen.find_chdman", return_value=None):
        screen = ConvertScreen()
        remembered = []
        screen.chdman_path_changed.connect(remembered.append)
        with patch("r36s_studio.gui.tri_screen.QFileDialog.getOpenFileName", return_value=(str(other), "")):
            screen._chdman_choose_button.click()

    assert remembered == [] and convert_module._preferred_chdman is None
    assert not screen._choose_error_frame.isHidden()
    assert "notepad.exe" in screen._choose_error_label.text()
    assert not screen._chdman_choose_button.isHidden()


@patch("r36s_studio.gui.main_window.filter_devices", return_value=[])
@patch("r36s_studio.gui.main_window.list_devices", return_value=[])
def test_the_chosen_chdman_is_saved_and_found_again_at_next_launch(mock_list, mock_filter, qapp, tmp_path, monkeypatch):
    from r36s_studio import config as app_config
    from r36s_studio.tri import convert as convert_module

    monkeypatch.setattr(convert_module, "_preferred_chdman", None)
    chosen = _chdman_file(tmp_path / "mame")
    window = MainWindow()
    window._convert_screen.chdman_path_changed.emit(str(chosen))
    assert app_config.load_config().chdman_path == str(chosen)

    convert_module.set_preferred_chdman(None)
    MainWindow()  # lancement suivant

    assert convert_module.find_chdman() == chosen


def test_convert_screen_offers_to_download_rom_converto_for_3ds_games(qapp, tmp_path, monkeypatch):
    """Jeux 3DS : sans rom-converto, le bouton ouvre le lien direct du
    fichier ; un fichier choisi est retenu ; une fois trouvé, seul « Changer… »
    reste."""
    from r36s_studio.gui.tri_screen import ConvertScreen
    from r36s_studio.tri import convert as convert_module

    monkeypatch.setattr(convert_module, "_preferred_rom_converto", None)
    with patch("r36s_studio.gui.tri_screen.find_rom_converto", return_value=None):
        screen = ConvertScreen()
        assert "rom-converto" in screen._rom_converto_label.text()
        assert not screen._rom_converto_download_button.isHidden()
        assert screen._rom_converto_change_button.isHidden()
        with patch("r36s_studio.gui.tri_screen.webbrowser.open") as opened:
            screen._rom_converto_download_button.click()
        assert "github.com/DevYukine/rom-converto/releases/latest" in opened.call_args[0][0]

        wrong = tmp_path / "rom-converto-gui-windows-x64.exe"
        wrong.write_bytes(b"")
        with patch("r36s_studio.gui.tri_screen.QFileDialog.getOpenFileName", return_value=(str(wrong), "")):
            screen._rom_converto_choose_button.click()
        assert "gui" in screen._choose_error_label.text()

    chosen = tmp_path / "rom-converto-cli-windows-x64.exe"
    chosen.write_bytes(b"")
    remembered = []
    screen.rom_converto_path_changed.connect(remembered.append)
    with patch("r36s_studio.gui.tri_screen.QFileDialog.getOpenFileName", return_value=(str(chosen), "")), patch(
        "r36s_studio.gui.tri_screen.find_rom_converto", return_value=chosen
    ):
        screen._rom_converto_choose_button.click()

    assert remembered == [str(chosen)]
    assert str(chosen) in screen._rom_converto_label.text()
    assert screen._rom_converto_download_button.isHidden() and not screen._rom_converto_change_button.isHidden()
