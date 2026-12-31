from r36s_studio.gui.strings import tr
from r36s_studio.identify.firmware_catalog import FIRMWARE_BY_ID, FIRMWARE_CATALOG, FirmwareEntry


def test_one_entry_per_id_no_duplicates():
    ids = [entry.id for entry in FIRMWARE_CATALOG]
    assert len(ids) == len(set(ids))
    assert FIRMWARE_BY_ID.keys() == set(ids)


def test_clone_safe_entries():
    clone_safe = [entry for entry in FIRMWARE_CATALOG if entry.is_clone_safe]
    assert [entry.id for entry in clone_safe] == ["archr_clone", "emuelec"]


def test_automatic_download_entries():
    manual = [entry.id for entry in FIRMWARE_CATALOG if entry.releases_url is not None]
    automatic = [entry.id for entry in FIRMWARE_CATALOG if entry.releases_url is None]
    assert automatic == ["darkosen", "rocknix", "knulli", "archr", "archr_clone", "zyperos", "muos"]
    assert "rocknix" not in manual
    # Seul KNULLI passe par `auto_download` (ROCKNIX a son choix de variante).
    assert [entry.id for entry in FIRMWARE_CATALOG if entry.auto_download is not None] == [
        "darkosen",
        "knulli",
        "archr",
        "archr_clone",
        "zyperos",
        "muos",
    ]


def test_knulli_is_experimental_non_commercial_and_r36s_only():
    entry = FIRMWARE_BY_ID["knulli"]
    assert entry.status == "experimental"
    assert entry.non_commercial and entry.r36s_only and not entry.is_clone_safe
    assert "non commerciale" in tr(entry.desc_key)
    assert "TF2" in tr(entry.first_boot_note_key) and "secteur" in tr(entry.first_boot_note_key)
    assert "Choisir l'écran de la console" in tr(entry.first_boot_note_key)


def test_darkosen_is_a_separate_maintained_entry_never_offered_for_clones():
    """dArkOSen (djparentx) n'est pas dArkOS (southoz) : entrée distincte,
    lien vers son propre dépôt, jamais sûre pour un clone (son README les
    exclut tous)."""
    entry = FIRMWARE_BY_ID["darkosen"]
    assert entry.status == "maintained"
    assert entry.is_clone_safe is False
    assert entry.is_android is False
    # Téléchargement automatique depuis le 2026-12-08 : archive 7-Zip en
    # morceaux, décompressée par l'app ; vraie R36S seulement.
    assert entry.releases_url is None
    assert entry.r36s_only is True
    download = entry.auto_download
    assert download.depot == "djparentx/dArkOSen-R36S"
    assert download.archive_morceaux is True


def test_darkosen_pattern_matches_the_published_parts_only():
    import re

    motif = FIRMWARE_BY_ID["darkosen"].auto_download.motif_fichier
    for name in ("dArkOSen_R36_11112026.7z.001", "dArkOSen_R36_11112026.7z.002", "dArkOSen_R36_11112026.7z"):
        assert re.search(motif, name), name
    for name in ("dArkOSen_cleanup.sh", "dArkOSen_R36_11112026.img", "dArkOSen_R36_11112026.7z.001.sha256"):
        assert not re.search(motif, name), name


def test_darkosen_description_warns_about_clones_extraction_and_model_choice():
    desc = tr("file_firmware_darkosen_desc")
    assert "clone" in desc
    assert ".7z.001" in desc and ".img" in desc and "Télécharger la dernière version" in desc
    assert "modèle" in desc


def test_every_entry_has_a_valid_status():
    for entry in FIRMWARE_CATALOG:
        assert entry.status in ("maintained", "archived", "experimental")


def test_arkos_is_maintained():
    # L'entrée pointe vers dArkOS (southoz/dArkOSRE-R36), maintenu -- seul
    # le projet ArkOS d'origine est archivé.
    assert FIRMWARE_BY_ID["arkos"].status == "maintained"


def test_every_title_and_desc_key_resolves():
    for entry in FIRMWARE_CATALOG:
        assert tr(entry.title_key)
        assert tr(entry.desc_key)
        assert tr(f"firmware_status_{entry.status}")


def test_firmware_entry_is_frozen():
    entry = FIRMWARE_CATALOG[0]
    try:
        entry.status = "maintained"  # type: ignore[misc]
    except Exception:
        pass
    else:
        raise AssertionError("FirmwareEntry devrait être immuable")


def test_firmware_entry_defaults():
    entry = FirmwareEntry("x", "t", "d", status="experimental")
    assert entry.is_clone_safe is False
    assert entry.is_android is False
    assert entry.releases_url is None


def test_android_entries_are_exactly_r36droid_and_andr36oid():
    """§4.6 : Windows ne sait lire aucune partition d'une image Android et
    propose de la formater dès qu'il la découvre -- `MainWindow` s'appuie
    sur ce drapeau pour avertir l'utilisateur et éjecter automatiquement
    après un flash (§5)."""
    android = {entry.id for entry in FIRMWARE_CATALOG if entry.is_android}
    assert android == {"r36droid", "andr36oid"}


def test_darkosen_comes_first():
    """2026-10-14 : seul firmware actif aux images sur GitHub, sélecteur de
    .dtb intégré, a fait redémarrer une R36S d'origine."""
    assert FIRMWARE_CATALOG[0].id == "darkosen"


def test_archr_entries_download_the_matching_image_only():
    import re

    original = FIRMWARE_BY_ID["archr"]
    clone = FIRMWARE_BY_ID["archr_clone"]
    assert original.r36s_only and not original.is_clone_safe
    assert clone.is_clone_safe and not clone.r36s_only
    names = ["ArchR-R36S.aarch64-20261105-original.img.gz", "ArchR-R36S.aarch64-20261105-clone.img.gz"]
    assert [n for n in names if re.search(original.auto_download.motif_fichier, n)] == names[:1]
    assert [n for n in names if re.search(clone.auto_download.motif_fichier, n)] == names[1:]
    for entry in (original, clone):
        fallback = entry.auto_download.url_directe.rsplit("/", 1)[-1]
        assert re.search(entry.auto_download.motif_fichier, fallback)
        assert dict(entry.auto_download.sha256_connus)[fallback]
        assert "overlay-generator" in tr(entry.first_boot_note_key)


def test_zyperos_entry_downloads_the_r36s_image_only():
    """ZyperOS (2026-12-19) : une image par console dans la même release,
    seule celle de la R36S est visée ; vraie R36S seulement (guide officiel :
    clones non pris en charge) ; SHA-256 relevée dans le `SHA256SUMS` publié."""
    import re

    entry = FIRMWARE_BY_ID["zyperos"]
    assert entry.status == "experimental"
    assert entry.r36s_only and not entry.is_clone_safe and not entry.is_android
    assert entry.releases_url is None
    download = entry.auto_download
    assert download.depot == "tarikbc/ZyperOS"
    names = [
        "ZyperOS-v1.1.2-r36s.img.xz",
        "ZyperOS-v1.1.2-pixel2.img.xz",
        "ZyperOS-v1.1.2-brick.img.xz",
        "ZyperOS-v1.1.2-g350.img.xz",
        "ZyperOS-v1.1.2-r36s-sources-1.tar",
        "ZyperOS-v1.1.2-r36s-update.zpk",
        "ZyperOS-v1.1.2-r36s-system.zpk",
    ]
    assert [n for n in names if re.search(download.motif_fichier, n)] == names[:1]
    assert re.search(download.motif_fichier, "ZyperOS-v1.2.0-r36s.img.xz")
    fallback = download.url_directe.rsplit("/", 1)[-1]
    assert re.search(download.motif_fichier, fallback)
    assert dict(download.sha256_connus)[fallback] == "e6916c12ea87da2cdeead47744815531a896af1338d3362a8f237d6e009e3b9b"
    note = tr(entry.first_boot_note_key)
    assert "ZYPEROS" in note and "r36s-boot.txt" not in note  # écran réglé par l'app, jamais à la main


def test_muos_entry_downloads_the_card_image_only():
    """muOS / MustardOS R36S (2026-12-27) : portage communautaire, une image
    pour tous les modèles ; seule l'image complète `.img.xz` est visée (pas
    le paquet de mise à jour, les sommes ni les sources) ; SHA-256 du
    `digest` GitHub, ou somme de la v2.0.0 (Supernova) pour le repli."""
    import re

    entry = FIRMWARE_BY_ID["muos"]
    assert entry.status == "experimental"
    assert entry.non_commercial and not entry.r36s_only and not entry.is_clone_safe
    assert not entry.is_android and entry.releases_url is None
    download = entry.auto_download
    assert download.depot == "laurorual/MustardOS-R36S-port"
    names = [
        "MustardOS-R36S-port-v1.3.4.img.xz",
        "MustardOS-R36S-port-v1.3.4.img.xz.sha256",
        "MustardOS-R36S-port-v1.3.4.p2.img.gz",
        "MustardOS-R36S-port-v1.3.4.p2.img.sha256",
        "MustardOS-R36S-port-v1.3.4-source-1.zip",
        "MustardOS-R36S-port-v1.3.4-source-2.zip",
    ]
    assert [n for n in names if re.search(download.motif_fichier, n)] == names[:1]
    assert re.search(download.motif_fichier, "MustardOS-R36S-port-v1.3.2.1.img.xz")
    assert re.search(download.motif_fichier, "MustardOS-R36S-port-v2.0.0.img.xz")
    fallback = download.url_directe.rsplit("/", 1)[-1]
    assert re.search(download.motif_fichier, fallback)
    assert dict(download.sha256_connus)[fallback] == "e851186852c7baa473920db5ce923fff0a5ad7a692f2f4722c2d7cfc573e6e25"
    note = tr(entry.first_boot_note_key)
    assert "select-model" in note and "TF1" in note and "exFAT" in note
