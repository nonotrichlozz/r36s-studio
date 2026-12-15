# Copyright (c) 2026 Arétro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Configuration utilisateur persistée (§6) : `~/.config/r36s-studio/
config.json` (`%APPDATA%\\r36s-studio\\config.json` sous Windows, même
convention que `gui/logs.py:log_dir()`). Contient uniquement des
préférences locales -- jamais de secret (§9).

Aujourd'hui : le mode d'interface choisi (assisté/expert, §5 mode
assisté) et le firmware retenu pour le flash (mode expert), mémorisés
d'un lancement à l'autre. Un fichier absent ou corrompu retombe
silencieusement sur les valeurs par défaut plutôt que de lever -- une
préférence perdue n'est jamais bloquante, contrairement à une détection
de carte ratée (§4.5), mais le principe est le même."""

from __future__ import annotations

import json
import os
import platform
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from r36s_studio.i18n import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES
from r36s_studio.identify.firmware_catalog import FIRMWARE_BY_ID

DEFAULT_UI_MODE = "assisted"
_VALID_UI_MODES = {"assisted", "expert"}

# Langue de l'interface (`r36s_studio/i18n.py`) -- mémorisée comme
# `ui_mode`, même repli silencieux sur le français pour une valeur
# inconnue (fichier édité à la main, langue retirée d'une version à
# l'autre). Appliquée au démarrage seulement (`gui/app.py::run`).
_VALID_LANGUAGES = set(SUPPORTED_LANGUAGES)

# Firmware choisi pour l'étape de flash (§4.6 étape C, mode expert
# uniquement -- le parcours de clonage du mode assisté n'a pas de choix
# de firmware, il restaure la propre sauvegarde de l'utilisateur).
# Mémorisé d'un lancement à l'autre comme `ui_mode`, avec le même
# principe de repli silencieux sur la valeur par défaut. Dérivé du
# catalogue (`identify/firmware_catalog.py`) plutôt qu'un second ensemble
# à resynchroniser à la main à chaque ajout d'entrée. ROCKNIX plutôt
# qu'ArkOS par défaut : c'est le seul firmware téléchargeable
# automatiquement (identify/rocknix.py) -- dArkOS, maintenu, n'attache
# aucune image à ses releases GitHub (§4.6).
DEFAULT_FIRMWARE = "rocknix"
_VALID_FIRMWARES = set(FIRMWARE_BY_ID)

# Système de fichiers choisi pour « Remettre la carte à zéro » (§4.3 bis,
# mode expert uniquement). Mémorisé comme `firmware`/`ui_mode`. Ajouté
# après un signalement sur une SF3000HD (carte inutilisable après un
# formatage exFAT) -- précisé depuis : ce n'est pas la console en soi, sa
# carte d'origine est en exFAT et le menu d'origine la lit (vérifié sur la
# carte le 2026-09-28). Le contexte probable est l'installation de
# TreeFrogUI, dont le guide n'exige explicitement le FAT32 que pour la
# R36HD (voir docs/claude/reset-card.md). exFAT reste le défaut (le cas le
# plus courant, §4.3 bis -- l'EASYROMS d'une R36S d'origine est déjà en
# exFAT sur le matériel de test) ; FAT32 reste un choix explicite, jamais
# présumé.
DEFAULT_RESET_CARD_FILESYSTEM = "exfat"
_VALID_RESET_CARD_FILESYSTEMS = {"exfat", "fat32"}

# Section « Consoles diverses » : seule la clé de licence vit ici
# (`consoles_diverses_licence_key`, saisie dans les réglages de la
# section). Exception assumée au « config.json sans secret » : c'est une
# clé par client, révocable côté serveur (r36s-studio-cloud, KV
# LICENCES), pas un mot de passe -- et le trousseau système qui la
# stockait avant a produit deux bugs réels sous Windows. L'adresse du
# serveur est en dur (`consoles_diverses/settings_store.py::adresse_
# serveur`) : l'ancienne clé `consoles_diverses_server_url` d'un
# `config.json` existant est ignorée et disparaît au prochain
# enregistrement.

# Outil « Doublons de jeux » (docs/doublons.md) -- liste par défaut des
# dossiers ignorés (« cochables », modifiable par l'utilisateur ensuite,
# jamais un ensemble figé comme `_VALID_FIRMWARES` ci-dessus). "Tout
# dossier commençant par un point" reste une règle structurelle du
# parcours (`doublons/scan.py`), jamais une entrée de cette liste.
DEFAULT_DOUBLONS_IGNORED_FOLDERS = [
    "cubegm",
    "rootfs",
    "BGM",
    "Music",
    "Movie",
    "Photo",
    "Ebook",
    "SteamLibrary",
    ".res",
    "Imgs",
    "media",
    "bios",
]

# Coché par défaut au premier lancement (§ garde-fou 1 de l'outil «
# Doublons de jeux ») -- l'utilisateur décoche sciemment pour agir pour
# de vrai, jamais l'inverse.
DEFAULT_DOUBLONS_SIMULATION_MODE = True

# Destination du déplacement des doublons (signalé : « permettre de
# choisir l'emplacement du dossier de destination, au lieu de _doublons
# imposé à la racine ») -- `doublons_last_destination` mémorise le
# dernier choix explicite (§5 demandé : « proposition suivante »), `None`
# tant qu'aucun choix explicite n'a encore été fait (repli sur
# `doublons.move.default_destination(root)`, jamais cette valeur-ci
# directement). `doublons_recent_destinations` est un historique distinct
# -- toutes les destinations réellement utilisées pour un déplacement
# réel (jamais en simulation, rien n'y est écrit), pour que « Tout
# annuler » retrouve un journal même après un changement de destination
# entre deux sessions (§4 demandé explicitement) ; plafonné pour ne
# jamais grossir sans limite, le plus récent en tête.
_MAX_DOUBLONS_RECENT_DESTINATIONS = 10

# Même valeur que `imaging/source.py::DEFAULT_STALL_TIMEOUT_SECONDS`
# (dupliquée : `config.py` n'importe rien d'`imaging/`). En dessous de
# 10 s, une carte simplement lente (~6 Mo/s) pourrait être abandonnée à tort.
DEFAULT_SOURCE_STALL_TIMEOUT_SECONDS = 60
_MIN_SOURCE_STALL_TIMEOUT_SECONDS = 10

# Essais de jeux de fichiers du BOOT (`partitions/boot_sets.py`, écran d'une
# image clone...) : identifiant de carte (`carte.json` sur le BOOT) -> liste
# d'essais. « tried » au moment de l'essai ; « failed »/« booted » seulement
# sur la réponse de l'utilisateur -- l'app ne conclut jamais seule.
BOOT_SET_OUTCOMES = ("tried", "failed", "booted")


@dataclass
class AppConfig:
    ui_mode: str = DEFAULT_UI_MODE
    language: str = DEFAULT_LANGUAGE
    firmware: str = DEFAULT_FIRMWARE
    reset_card_filesystem: str = DEFAULT_RESET_CARD_FILESYSTEM
    consoles_diverses_licence_key: str = ""
    doublons_ignored_folders: List[str] = field(default_factory=lambda: list(DEFAULT_DOUBLONS_IGNORED_FOLDERS))
    doublons_simulation_mode: bool = DEFAULT_DOUBLONS_SIMULATION_MODE
    doublons_last_destination: Optional[str] = None
    doublons_recent_destinations: List[str] = field(default_factory=list)
    # Dernier dossier ouvert pour choisir des jeux (liste de jeux, copie
    # USB vers KNULLI) : seul point de départ des sélecteurs, rien d'autre.
    last_games_folder: str = ""
    # Vérification des mises à jour (update_check.py) : au plus une par
    # jour, `last_update_check` = date ISO (AAAA-MM-JJ) du dernier essai.
    check_updates: bool = True
    last_update_check: str = ""
    # Dernière version plus récente trouvée : garde le badge affiché aux
    # lancements suivants sans nouvel appel réseau, jusqu'à ce que
    # APP_VERSION la rattrape. Lien non stocké : nom de fichier stable.
    latest_update_tag: str = ""
    latest_update_notes: str = ""
    # Double lecture de la source pendant une sauvegarde
    # (`imaging/source_verify.py`) : une carte dégradée peut renvoyer des
    # données fausses sans erreur d'E/S (incident réel). Activée par
    # défaut ; la désactiver (case du mode expert) divise environ par deux
    # le temps de lecture.
    verify_backup_source: bool = True
    # Chien de garde de lecture (`imaging/source.py::StallWatchedReader`) :
    # cas réel, une carte noname qui bloque une lecture pendant des heures
    # sans erreur. Abandon si aucune donnée n'arrive pendant ce délai.
    source_stall_timeout_seconds: int = DEFAULT_SOURCE_STALL_TIMEOUT_SECONDS
    # {card_id: [{"set_id", "name", "date" (AAAA-MM-JJ), "outcome"}]}
    boot_set_trials: Dict[str, List[Dict[str, str]]] = field(default_factory=dict)
    # `QMainWindow.saveGeometry()` en base64 : taille et position choisies
    # par l'utilisateur, retrouvées au lancement suivant ("" = taille d'ouverture).
    window_geometry: str = ""
    # chdman.exe choisi par l'utilisateur (« Convertir des jeux », bouton
    # « Choisir chdman.exe… ») : essayé avant tout le reste par
    # `tri/convert.py::find_chdman`, ignoré s'il n'existe plus. "" = aucun.
    chdman_path: str = ""
    # rom-converto choisi par l'utilisateur (« Convertir des jeux », jeux
    # 3DS, bouton « Choisir rom-converto… ») : essayé avant tout le reste par
    # `tri/convert.py::find_rom_converto`, ignoré s'il n'existe plus. "" = aucun.
    rom_converto_path: str = ""


def config_dir() -> Path:
    if platform.system() == "Windows":
        base = Path(os.environ.get("APPDATA", str(Path.home())))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    path = base / "r36s-studio"
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_path() -> Path:
    return config_dir() / "config.json"


def load_config() -> AppConfig:
    path = config_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return AppConfig()
    if not isinstance(raw, dict):  # JSON valide mais pas un objet (modifié à la main)
        return AppConfig()

    ui_mode = raw.get("ui_mode")
    if ui_mode not in _VALID_UI_MODES:
        ui_mode = DEFAULT_UI_MODE
    language = raw.get("language")
    if language not in _VALID_LANGUAGES:
        language = DEFAULT_LANGUAGE
    firmware = raw.get("firmware")
    if firmware not in _VALID_FIRMWARES:
        firmware = DEFAULT_FIRMWARE
    reset_card_filesystem = raw.get("reset_card_filesystem")
    if reset_card_filesystem not in _VALID_RESET_CARD_FILESYSTEMS:
        reset_card_filesystem = DEFAULT_RESET_CARD_FILESYSTEM
    consoles_diverses_licence_key = raw.get("consoles_diverses_licence_key")
    if not isinstance(consoles_diverses_licence_key, str):
        consoles_diverses_licence_key = ""
    doublons_ignored_folders = raw.get("doublons_ignored_folders")
    if not isinstance(doublons_ignored_folders, list) or not all(
        isinstance(name, str) for name in doublons_ignored_folders
    ):
        doublons_ignored_folders = list(DEFAULT_DOUBLONS_IGNORED_FOLDERS)
    doublons_simulation_mode = raw.get("doublons_simulation_mode")
    if not isinstance(doublons_simulation_mode, bool):
        doublons_simulation_mode = DEFAULT_DOUBLONS_SIMULATION_MODE
    doublons_last_destination = raw.get("doublons_last_destination")
    if not isinstance(doublons_last_destination, str) or not doublons_last_destination.strip():
        doublons_last_destination = None
    doublons_recent_destinations = raw.get("doublons_recent_destinations")
    if not isinstance(doublons_recent_destinations, list) or not all(
        isinstance(path, str) for path in doublons_recent_destinations
    ):
        doublons_recent_destinations = []
    last_games_folder = raw.get("last_games_folder")
    if not isinstance(last_games_folder, str):
        last_games_folder = ""
    check_updates = raw.get("check_updates")
    if not isinstance(check_updates, bool):
        check_updates = True
    last_update_check = raw.get("last_update_check")
    if not isinstance(last_update_check, str):
        last_update_check = ""
    latest_update_tag = raw.get("latest_update_tag")
    latest_update_notes = raw.get("latest_update_notes")
    if not isinstance(latest_update_tag, str) or not isinstance(latest_update_notes, str):
        latest_update_tag = latest_update_notes = ""
    verify_backup_source = raw.get("verify_backup_source")
    if not isinstance(verify_backup_source, bool):
        verify_backup_source = True
    source_stall_timeout_seconds = raw.get("source_stall_timeout_seconds")
    # `bool` est une sous-classe d'`int` : `true` dans le JSON ne doit pas valoir 1 s.
    if (
        not isinstance(source_stall_timeout_seconds, int)
        or isinstance(source_stall_timeout_seconds, bool)
        or source_stall_timeout_seconds < _MIN_SOURCE_STALL_TIMEOUT_SECONDS
    ):
        source_stall_timeout_seconds = DEFAULT_SOURCE_STALL_TIMEOUT_SECONDS
    return AppConfig(
        ui_mode=ui_mode,
        language=language,
        firmware=firmware,
        reset_card_filesystem=reset_card_filesystem,
        consoles_diverses_licence_key=consoles_diverses_licence_key.strip(),
        doublons_ignored_folders=doublons_ignored_folders,
        doublons_simulation_mode=doublons_simulation_mode,
        doublons_last_destination=doublons_last_destination,
        doublons_recent_destinations=doublons_recent_destinations[:_MAX_DOUBLONS_RECENT_DESTINATIONS],
        last_games_folder=last_games_folder,
        check_updates=check_updates,
        last_update_check=last_update_check,
        latest_update_tag=latest_update_tag,
        latest_update_notes=latest_update_notes,
        verify_backup_source=verify_backup_source,
        source_stall_timeout_seconds=source_stall_timeout_seconds,
        boot_set_trials=_valid_boot_set_trials(raw.get("boot_set_trials")),
        window_geometry=window_geometry if isinstance(window_geometry := raw.get("window_geometry"), str) else "",
        chdman_path=chdman_path if isinstance(chdman_path := raw.get("chdman_path"), str) else "",
        rom_converto_path=(
            rom_converto_path if isinstance(rom_converto_path := raw.get("rom_converto_path"), str) else ""
        ),
    )


def _valid_boot_set_trials(raw) -> Dict[str, List[Dict[str, str]]]:
    """Garde les essais bien formés, jette le reste sans lever."""
    if not isinstance(raw, dict):
        return {}
    keys = ("set_id", "name", "date", "outcome")
    result = {}
    for card_id, trials in raw.items():
        if not isinstance(card_id, str) or not isinstance(trials, list):
            continue
        kept = [
            {k: t[k] for k in keys}
            for t in trials
            if isinstance(t, dict)
            and all(isinstance(t.get(k), str) for k in keys)
            and t["outcome"] in BOOT_SET_OUTCOMES
        ]
        if kept:
            result[card_id] = kept
    return result


def save_config(config: AppConfig) -> None:
    path = config_path()
    path.write_text(json.dumps(asdict(config), indent=2, ensure_ascii=False), encoding="utf-8")


def record_doublons_destination(config: AppConfig, destination: str) -> None:
    """Mémorise `destination` comme dernier choix (`doublons_last_
    destination`, § proposition suivante) et l'ajoute en tête de
    l'historique (`doublons_recent_destinations`, dédupliqué, plafonné à
    `_MAX_DOUBLONS_RECENT_DESTINATIONS`) -- modifie `config` en place,
    ne sauvegarde jamais elle-même (`save_config` reste à la charge de
    l'appelant, comme pour toute autre modification de configuration dans
    ce module). Appelée uniquement pour un déplacement réel (jamais en
    simulation, où rien n'est écrit sur disque -- § docstring du champ)."""
    config.doublons_last_destination = destination
    remaining = [path for path in config.doublons_recent_destinations if path != destination]
    config.doublons_recent_destinations = [destination, *remaining][:_MAX_DOUBLONS_RECENT_DESTINATIONS]


def record_boot_set_trial(config: AppConfig, card_id: str, set_id: str, name: str, date: str) -> None:
    """Note un essai (« tried », daté) ; un jeu déjà essayé remonte en fin
    de liste avec la nouvelle date. Ne sauvegarde pas (`save_config`)."""
    trials = [t for t in config.boot_set_trials.get(card_id, []) if t["set_id"] != set_id]
    trials.append({"set_id": set_id, "name": name, "date": date, "outcome": "tried"})
    config.boot_set_trials[card_id] = trials


def set_boot_set_outcome(config: AppConfig, card_id: str, set_id: str, outcome: str) -> None:
    """Réponse de l'utilisateur après le démarrage (« failed »/« booted »)."""
    if outcome not in BOOT_SET_OUTCOMES:
        raise ValueError(outcome)
    for trial in config.boot_set_trials.get(card_id, []):
        if trial["set_id"] == set_id:
            trial["outcome"] = outcome


# Tuile « Web » personnelle (accueil, réservée à l'auteur du projet --
# jamais destinée à un client). Lue uniquement depuis cette variable
# d'environnement à chaque appel, jamais un champ d'`AppConfig` : un
# champ persisté finirait dans `config.json` sur le disque, copiable par
# erreur dans un rapport de bug ou une capture d'écran -- une variable
# d'environnement ne quitte jamais la machine qui la définit. Absente par
# défaut, y compris dans tout binaire empaqueté distribué (aucun script
# de `packaging/`, aucun `.spec`, ne la définit ni ne la code en dur) --
# `os.environ.get` se comporte identiquement en développement et dans un
# exécutable PyInstaller figé (`sys.frozen`), rien de spécifique à gérer
# pour ce dernier cas.
def personal_web_url() -> Optional[str]:
    """URL du tableau de bord personnel si configurée pour cette session,
    `None` si la variable est absente ou si elle n'est pas en https --
    jamais d'URL non sécurisée ouverte automatiquement."""
    url = os.environ.get("R36S_STUDIO_WEB_URL", "").strip()
    if not url.startswith("https://"):
        return None
    return url
