# Copyright (c) 2026 Arétro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Catalogue des firmwares proposés à l'étape de flash (§4.6, mode expert
uniquement -- le parcours de clonage du mode assisté n'a pas de choix de
firmware, il restaure la propre sauvegarde de l'utilisateur, §5). Une
entrée par choix radio de `FileDialog`.

Centralise ce qui était auparavant éparpillé en plusieurs branches à
trois choix codées en dur dans `gui/screens.py`/`gui/main_window.py`
(`_on_firmware_toggled`, `_update_firmware_buttons_visibility`, le repli
`{"rocknix": ..., "emuelec": ...}` de `set_mode`, et le ternaire
`_on_releases_requested`) -- nécessaire dès qu'on dépasse trois choix,
chaque branchement en dur devenant un endroit de plus où un nouveau
firmware peut être oublié en silence (cas réel confirmé en lisant ce
code : `_on_releases_requested` retombait déjà sur l'URL ArkOS pour tout
firmware non reconnu, avant ce module).

Téléchargement automatique : ROCKNIX (images attachées directement aux
releases GitHub, `identify/rocknix.py`), KNULLI (`auto_download`, depuis
le 2026-10-19) et Arch R (`auto_download`, depuis le 2026-11-05). Les autres restent en lien manuel : vérifié directement sur les pages de releases
avant d'ajouter ce catalogue, les releases officielles d'AmberELEC ne
publient que des images taguées RG351/RG552 (aucun asset RK3326/R36S), et
celles d'EmuELEC ne publient que des images Amlogic (aucun asset RK3326/
R36S non plus) -- ni l'une ni l'autre n'a donc la structure « une image
par SoC » qui rend le téléchargement automatique de ROCKNIX possible.
Toutes les entrées ajoutées ici (AmberELEC, MinUI, R36Droid, andr36oid)
sont donc en lien manuel, comme ArkOS -- `releases_url=None` reste réservé
au seul cas d'automatisation existant."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from .releases import DARKOS_R36S_RELEASES_URL, DARKOSEN_R36S_RELEASES_URL, EMUELEC_R36S_RELEASES_URL

# Vérifiées manuellement (WebFetch sur les pages de releases réelles)
# avant l'ajout de ce catalogue -- pas de nouveau module de téléchargement
# automatique pour elles (voir docstring de module) :
# - AmberELEC : conçu pour RG351/RG552 (même famille de SoC RK3326 que la
#   R36S, mais compatibilité R36S elle-même non confirmée).
# - MinUI : le dépôt officiel (`shauninman/MinUI`) ne prend pas en charge
#   la R36S ; le portage actif pour R36S vit dans un fork communautaire
#   (`Turro75/MyMinUI`, releases R36S régulières en 2026).
# - R36Droid/andr36oid : deux portages Android (LineageOS) indépendants
#   pour R36S/RK3326, tous deux communautaires et expérimentaux.
AMBERELEC_R36S_RELEASES_URL = "https://github.com/AmberELEC/AmberELEC/releases"
MINUI_R36S_RELEASES_URL = "https://github.com/Turro75/MyMinUI/releases"
R36DROID_RELEASES_URL = "https://github.com/creeperxyz86/R36Droid/releases"
ANDR36OID_RELEASES_URL = "https://github.com/andr36oid/releases/releases"


# KNULLI (2026-10-19) : image dédiée « Game Console R36S » depuis la
# release Scarab 20260511, attachée à la release GitHub avec son `digest`
# SHA-256. Le motif exclut les autres images rk3326 (G350, Mini M, Pixel2).
# `url_directe` = repli si l'API ne répond pas ; sa SHA-256 a été recalculée
# sur le fichier téléchargé (identique au `digest` publié).
KNULLI_RELEASES_URL = "https://github.com/knulli-cfw/knulli-linux/releases"
KNULLI_R36S_FILE = "knulli-rk3326-r36s-scarab-20260510.img.gz"
KNULLI_R36S_SHA256 = "068f405b5edcb0414430ce5ed24119ea62a945fe1be088cf9ca0bf22aabda466"


@dataclass(frozen=True)
class AutoDownload:
    """Téléchargement direct depuis la dernière release GitHub, par
    `consoles_diverses/telechargement.py::resoudre` (même chemin que les
    fiches du catalogue en ligne). SHA-256 toujours exigée."""

    depot: str
    motif_fichier: str
    url_directe: str
    sha256_connus: Tuple[Tuple[str, str], ...]
    # Image livrée en archive 7-Zip (entière ou en morceaux `.7z.001`...) :
    # morceaux pris dans la release la plus récente qui les a tous
    # (`telechargement.resoudre_morceaux`), puis décompressés avant la
    # Confirmation (`imaging/archive_7z.py`). `url_directe` inutilisée.
    archive_morceaux: bool = False


KNULLI_R36S_DOWNLOAD = AutoDownload(
    depot="knulli-cfw/knulli-linux",
    motif_fichier=r"^knulli-rk3326-r36s-.*\.img\.gz$",
    url_directe=f"{KNULLI_RELEASES_URL}/download/20260511/{KNULLI_R36S_FILE}",
    sha256_connus=((KNULLI_R36S_FILE, KNULLI_R36S_SHA256),),
)


# Arch R (2026-11-05, v3.0 annoncée ce jour sur r/R36S) : images attachées
# aux releases GitHub (`archr-linux/Arch-R`), une pour la vraie R36S
# (`-original`) et une pour les clones (`-clone`), nommage stable depuis la
# 2.0 RC-2 : `ArchR-R36S.aarch64-AAAAMMJJ-{original,clone}.img.gz`. La SHA-256
# vient du `digest` GitHub de l'asset ; `url_directe` (repli si l'API ne
# répond pas) pointe vers la 2.1.1, dont les sommes sont publiées dans ses
# notes de version -- relevées le 2026-11-05. La 3.0 exige un flash neuf ; sa
# partition de jeux exFAT (ARCHR_ROMS) n'apparaît qu'au premier démarrage.
# L'écran : un overlay de dalle (mipi-panel.dtbo) se génère sur
# arch-r.io/overlay-generator si l'écran reste noir -- R36S Studio ne le
# pose pas lui-même (pas encore vérifié sur du vrai matériel).
ARCHR_RELEASES_URL = "https://github.com/archr-linux/Arch-R/releases"
ARCHR_FALLBACK_TAG = "v2.1.1"
ARCHR_R36S_FILE = "ArchR-R36S.aarch64-20260709-original.img.gz"
ARCHR_R36S_SHA256 = "035b58c446e0ffc7f6e23d1c8ef574fd0970307af6c3a41817abe82239aaf577"
ARCHR_CLONE_FILE = "ArchR-R36S.aarch64-20260709-clone.img.gz"
ARCHR_CLONE_SHA256 = "3ea0b970595e0086bd7478e0d17acf71adf1368499b45f1bba21ef6ab63660e2"

ARCHR_R36S_DOWNLOAD = AutoDownload(
    depot="archr-linux/Arch-R",
    motif_fichier=r"^ArchR-R36S\.aarch64-\d{8}-original\.img\.gz$",
    url_directe=f"{ARCHR_RELEASES_URL}/download/{ARCHR_FALLBACK_TAG}/{ARCHR_R36S_FILE}",
    sha256_connus=((ARCHR_R36S_FILE, ARCHR_R36S_SHA256),),
)
ARCHR_CLONE_DOWNLOAD = AutoDownload(
    depot="archr-linux/Arch-R",
    motif_fichier=r"^ArchR-R36S\.aarch64-\d{8}-clone\.img\.gz$",
    url_directe=f"{ARCHR_RELEASES_URL}/download/{ARCHR_FALLBACK_TAG}/{ARCHR_CLONE_FILE}",
    sha256_connus=((ARCHR_CLONE_FILE, ARCHR_CLONE_SHA256),),
)


# ZyperOS (2026-12-19) : firmware libre (GPL-3.0), fork de TortOS, image pour
# la R36S attachée aux releases GitHub (`tarikbc/ZyperOS`) en `.img.xz`, avec un
# fichier `SHA256SUMS` publié. Relevé le 2026-12-19 sur la v1.1.2 :
# `ZyperOS-v1.1.2-r36s.img.xz` (383 381 564 octets). Seule l'image « r36s »
# est visée par le motif (les autres consoles ont chacune la leur). Le guide
# officiel R36S ne liste comme cartes mères que les vraies R36S (V12, V21,
# V22, V30, Y02, R36XX-V21, R36H, RK3326-D3) et dit que les clones ne sont pas
# pris en charge, d'où `r36s_only`. Le réglage de l'écran se fait dans leur
# installateur ; avec l'image brute il se change après coup dans le fichier
# `r36s-boot.txt` du lecteur R36SBOOT. Jamais flashée sur une vraie R36S
# depuis R36S Studio.
ZYPEROS_RELEASES_URL = "https://github.com/tarikbc/ZyperOS/releases"
ZYPEROS_FALLBACK_TAG = "v1.1.2"
ZYPEROS_R36S_FILE = "ZyperOS-v1.1.2-r36s.img.xz"
ZYPEROS_R36S_SHA256 = "e6916c12ea87da2cdeead47744815531a896af1338d3362a8f237d6e009e3b9b"

ZYPEROS_R36S_DOWNLOAD = AutoDownload(
    depot="tarikbc/ZyperOS",
    motif_fichier=r"^ZyperOS-v\d+\.\d+\.\d+-r36s\.img\.xz$",
    url_directe=f"{ZYPEROS_RELEASES_URL}/download/{ZYPEROS_FALLBACK_TAG}/{ZYPEROS_R36S_FILE}",
    sha256_connus=((ZYPEROS_R36S_FILE, ZYPEROS_R36S_SHA256),),
)


# muOS / MustardOS pour R36S (2026-12-27) : portage communautaire non
# officiel (`laurorual/MustardOS-R36S-port`, annoncé en v1.3.4 sur r/R36S).
# Une seule image pour tous les modèles, attachée à chaque release GitHub :
# `MustardOS-R36S-port-v<version>.img.xz` (+ `.sha256`, + paquet de mise à
# jour `.p2.img.gz` et sources `-source-N.zip`, exclus par le motif). Nommage
# relevé dans `docs/release-notes.md` du dépôt. SHA-256 = `digest` GitHub de
# l'asset ; repli `url_directe` si l'API ne répond pas : v2.0.0 (MustardOS 2612
# Supernova, 2026-12-31), somme recalculée sur le fichier téléchargé, identique
# au `.sha256` publié. Modèle autre que « Panel 0 » :
# `select-model` sur la petite partition MUOSDIAG, avant le premier démarrage.
# Composants non commerciaux (cœurs, thèmes CC BY-NC) : ne jamais le vendre.
MUOS_R36S_RELEASES_URL = "https://github.com/laurorual/MustardOS-R36S-port/releases"
MUOS_R36S_FALLBACK_TAG = "v2.0.0"
MUOS_R36S_FILE = "MustardOS-R36S-port-v2.0.0.img.xz"
MUOS_R36S_SHA256 = "e851186852c7baa473920db5ce923fff0a5ad7a692f2f4722c2d7cfc573e6e25"

MUOS_R36S_DOWNLOAD = AutoDownload(
    depot="laurorual/MustardOS-R36S-port",
    motif_fichier=r"^MustardOS-R36S-port-v\d+(\.\d+)+\.img\.xz$",
    url_directe=f"{MUOS_R36S_RELEASES_URL}/download/{MUOS_R36S_FALLBACK_TAG}/{MUOS_R36S_FILE}",
    sha256_connus=((MUOS_R36S_FILE, MUOS_R36S_SHA256),),
)


# dArkOSen (2026-12-08) : image publiée sur les releases GitHub en archive
# 7-Zip découpée (`dArkOSen_R36_11112026.7z.001` + `.002`, 2,7 Go en tout,
# nom relevé sur les fichiers téléchargés par Arétro). La release la plus
# récente peut ne contenir qu'un script (« debloat ») : on prend la plus
# récente qui a tous les morceaux, avec le `digest` SHA-256 de GitHub pour
# chacun -- sans lui, rien n'est téléchargé. Jamais essayé de bout en bout
# depuis l'app.
DARKOSEN_R36S_DOWNLOAD = AutoDownload(
    depot="djparentx/dArkOSen-R36S",
    motif_fichier=r"^dArkOSen_R36_\d{8}\.7z(\.\d{3})?$",
    url_directe="",
    sha256_connus=(),
    archive_morceaux=True,
)


@dataclass(frozen=True)
class FirmwareEntry:
    id: str
    title_key: str
    desc_key: str
    status: str  # "maintained" | "archived" | "experimental"
    is_clone_safe: bool = False
    # Constaté sur du vrai matériel : Windows ne sait lire aucune des
    # partitions d'une image Android (boot/system/vendor/userdata...) et
    # propose de les formater dès qu'il les découvre -- une par partition
    # illisible (quatre boîtes « Vous devez formater le disque » observées
    # pour R36Droid), qu'un débutant risque d'accepter et de détruire ce
    # qui vient d'être écrit (§4.6/§5 : `MainWindow` en tire un
    # avertissement explicite dans le journal après le flash, et un
    # `--eject-after` best-effort côté CLI).
    is_android: bool = False
    # None = téléchargement automatique : ROCKNIX (identify/rocknix.py,
    # choix de variante) ou `auto_download` (KNULLI).
    releases_url: Optional[str] = None
    auto_download: Optional[AutoDownload] = None
    # Composants à usage non commercial : fenêtre « Usage personnel
    # uniquement » avant le téléchargement, comme « Consoles diverses ».
    non_commercial: bool = False
    # Image faite pour la vraie R36S seulement : avertissement avant la
    # Confirmation si la carte vient d'un clone (`console_profile`).
    r36s_only: bool = False
    # Consigne de premier démarrage (clé de `gui/strings.py`), affichée dans
    # la Confirmation et après le flash du fichier téléchargé.
    first_boot_note_key: Optional[str] = None
    # Outil officiel du firmware qui installe lui-même le système
    # (andr36oid, 2026-12-28, `andr36oid_flasher.py`) : sous Windows, R36S
    # Studio le télécharge (SHA-256 vérifiée), le décompresse et l'ouvre au
    # lieu de flasher une image. Ailleurs, `releases_url` comme avant.
    flasher_tool: bool = False


# ArkOS : seul le projet d'origine est archivé (lecture seule depuis
# décembre 2025). L'entrée pointe vers dArkOS (southoz/dArkOSRE-R36),
# vérifié sur l'API GitHub le 2026-09-25 : non archivé, dernière release
# `dArkOSRE-R36(03082026)` publiée le 2026-03-10 (tag au format
# MMJJAAAA, soit le 8 mars et non le 3 août), dernier commit le
# 2026-05-01, R36S et clones G80CA/R36 Max/Ultra en cours d'ajout --
# d'où « maintenu ». Toujours en lien manuel : aucune image attachée aux
# releases (Mega, Google Drive, OneDrive, torrent).
FIRMWARE_CATALOG: Tuple[FirmwareEntry, ...] = (
    # dArkOSen en tête (2026-10-14) : seul firmware actif dont les images
    # sont sur GitHub, sélecteur de .dtb intégré (repris de dArkOSRE), et il
    # a fait redémarrer une R36S d'origine qu'aucun autre système ne
    # lançait, avec l'écran d'origine reposé (`partitions/screen_backup.py`).
    # « maintenu » (vérifié le 2026-09-29, voir `identify/
    # releases.py::DARKOSEN_R36S_RELEASES_URL`). Jamais `is_clone_safe` :
    # son README l'exclut explicitement de tout clone -- d'où `r36s_only`
    # (même contrôle de la carte que KNULLI avant la Confirmation).
    # Téléchargement automatique depuis le 2026-12-08 (archive 7-Zip en
    # morceaux, décompressée par l'app : `DARKOSEN_R36S_DOWNLOAD`).
    FirmwareEntry(
        "darkosen",
        "file_firmware_darkosen_title",
        "file_firmware_darkosen_desc",
        status="maintained",
        releases_url=None,
        auto_download=DARKOSEN_R36S_DOWNLOAD,
        r36s_only=True,
    ),
    FirmwareEntry(
        "arkos",
        "file_firmware_arkos_title",
        "file_firmware_arkos_desc",
        status="maintained",
        releases_url=DARKOS_R36S_RELEASES_URL,
    ),
    FirmwareEntry(
        "rocknix",
        "file_firmware_rocknix_title",
        "file_firmware_rocknix_desc",
        status="maintained",
        releases_url=None,
    ),
    # KNULLI R36S (2026-10-19) : expérimental tant qu'il n'a pas été flashé
    # sur une vraie R36S. Un seul écran (`boot/rk3326-rg351mp-linux.dtb`,
    # « R35S/R36S fix by lxc »), aucun sélecteur ; écran d'origine posé pour
    # « Choisir l'écran de la console » (`partitions/boot_sets.py`).
    FirmwareEntry(
        "knulli",
        "file_firmware_knulli_title",
        "file_firmware_knulli_desc",
        status="experimental",
        releases_url=None,
        auto_download=KNULLI_R36S_DOWNLOAD,
        non_commercial=True,
        r36s_only=True,
        first_boot_note_key="knulli_r36s_first_boot_note",
    ),
    # Arch R (2026-11-05) : expérimental tant qu'il n'a pas été flashé sur
    # une vraie console avec R36S Studio. Deux entrées, comme les deux images
    # publiées : la vraie R36S (contrôle de clone avant la Confirmation,
    # comme KNULLI) et les clones.
    FirmwareEntry(
        "archr",
        "file_firmware_archr_title",
        "file_firmware_archr_desc",
        status="experimental",
        releases_url=None,
        auto_download=ARCHR_R36S_DOWNLOAD,
        r36s_only=True,
        first_boot_note_key="archr_first_boot_note",
    ),
    FirmwareEntry(
        "archr_clone",
        "file_firmware_archr_clone_title",
        "file_firmware_archr_clone_desc",
        status="experimental",
        is_clone_safe=True,
        releases_url=None,
        auto_download=ARCHR_CLONE_DOWNLOAD,
        first_boot_note_key="archr_first_boot_note",
    ),
    # ZyperOS (2026-12-19) : expérimental tant qu'il n'a pas été flashé sur une
    # vraie R36S avec R36S Studio. Vraie R36S seulement (guide officiel).
    FirmwareEntry(
        "zyperos",
        "file_firmware_zyperos_title",
        "file_firmware_zyperos_desc",
        status="experimental",
        releases_url=None,
        auto_download=ZYPEROS_R36S_DOWNLOAD,
        r36s_only=True,
        first_boot_note_key="zyperos_first_boot_note",
    ),
    # muOS (2026-12-27) : expérimental, jamais flashé avec R36S Studio.
    # Panel 0 (vraie R36S V12) par défaut, clones via son sélecteur de modèle :
    # ni `r36s_only` ni `is_clone_safe`.
    FirmwareEntry(
        "muos",
        "file_firmware_muos_title",
        "file_firmware_muos_desc",
        status="experimental",
        releases_url=None,
        auto_download=MUOS_R36S_DOWNLOAD,
        non_commercial=True,
        first_boot_note_key="muos_first_boot_note",
    ),
    FirmwareEntry(
        "emuelec",
        "file_firmware_emuelec_title",
        "file_firmware_emuelec_desc",
        status="experimental",
        is_clone_safe=True,
        releases_url=EMUELEC_R36S_RELEASES_URL,
    ),
    FirmwareEntry(
        "amberelec",
        "file_firmware_amberelec_title",
        "file_firmware_amberelec_desc",
        status="experimental",
        releases_url=AMBERELEC_R36S_RELEASES_URL,
    ),
    FirmwareEntry(
        "minui",
        "file_firmware_minui_title",
        "file_firmware_minui_desc",
        status="experimental",
        releases_url=MINUI_R36S_RELEASES_URL,
    ),
    FirmwareEntry(
        "r36droid",
        "file_firmware_r36droid_title",
        "file_firmware_r36droid_desc",
        status="experimental",
        is_android=True,
        releases_url=R36DROID_RELEASES_URL,
    ),
    # andr36oid (2026-12-28) : son propre outil (« SD Flasher ») partage la
    # carte entre Android et EASYROMS et règle l'écran ; R36S Studio le
    # télécharge et l'ouvre (`andr36oid_flasher.py`). À essayer sur la R36S
    # noire d'origine (V12) : jamais lancé depuis l'app.
    FirmwareEntry(
        "andr36oid",
        "file_firmware_andr36oid_title",
        "file_firmware_andr36oid_desc",
        status="experimental",
        is_android=True,
        releases_url=ANDR36OID_RELEASES_URL,
        flasher_tool=True,
        first_boot_note_key="andr36oid_tool_note",
    ),
)

FIRMWARE_BY_ID: Dict[str, FirmwareEntry] = {entry.id: entry for entry in FIRMWARE_CATALOG}

__all__ = [
    "MUOS_R36S_DOWNLOAD",
    "ZYPEROS_R36S_DOWNLOAD",
    "DARKOSEN_R36S_DOWNLOAD",
    "ARCHR_CLONE_DOWNLOAD",
    "ARCHR_R36S_DOWNLOAD",
    "AutoDownload", "FirmwareEntry", "FIRMWARE_CATALOG", "FIRMWARE_BY_ID", "KNULLI_R36S_DOWNLOAD"]
