# Copyright (c) 2026 Arétro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Point d'entrée CLI :

- `python -m r36s_studio list` (phase 1) — cartes SD détectées.
- `python -m r36s_studio backup --device X --output Y` (phase 2) —
  sauvegarde en lecture seule d'une carte SD vers un fichier `.img`.
- `python -m r36s_studio flash --image X --device Y` (phase 3) — écrit une
  image (`.img`, `.img.gz`, `.img.xz`) sur une carte SD, avec confirmation
  explicite (règle §2 n°6) et vérification SHA-256.
- `python -m r36s_studio reset-card --device X [--label ÉTIQUETTE]
  [--filesystem exfat|fat32]` (§4.3 bis, mode expert uniquement, sous
  « Par sécurité ») — « Remettre la carte à zéro » : efface toute la
  table de partitions et recrée une seule partition (exFAT par défaut,
  FAT32 sur demande -- pour les consoles anciennes qui ne lisent pas
  l'exFAT) occupant toute la carte, pour une carte laissée en plusieurs
  partitions illisibles après des essais de firmware. Même confirmation
  explicite obligatoire que `flash` (règle §2 n°6).
- `python -m r36s_studio clone-sf3000 --image X --device Y [--no-verify]`
  -- carte SF3000 (Windows) : une seule partition sur toute la carte
  (exFAT ou FAT32, comme l'image), puis copie des fichiers de l'image un par un au lieu de
  l'écriture brute (`imaging/sf3000_clone.py`). Même confirmation que
  `flash`.
- `python -m r36s_studio gui` (phase 4) — assistant graphique PySide6,
  branché sur `backup`/`flash` via un worker élevé (§3).
- `python -m r36s_studio copy-games --device X --games-source Y` (phase 5,
  §4.4/§4.6) — copie un dossier de jeux vers la carte. Contrairement à
  `backup`/`flash`, écrit sur une partition déjà montée par le système
  (EASYROMS est FAT/NTFS/exFAT, pas un accès disque brut) : elles ne passent jamais par le worker élevé (§3), donc pas
  de `--worker` ni `--progress-file` sur ces sous-commandes.
- `python -m r36s_studio extract-easyroms --device X [--output-dir DIR]`
  (phase 6, §4.4/§4.5) — l'inverse de `copy-games` : copie la partition
  EASYROMS vers un dossier horodaté de l'ordinateur (voir
  `partitions/archives.py`), pour la remettre sur une autre carte. Ni
  élévation ni écriture sur la carte : mêmes conditions que `copy-games`.
  `inject-boot`/`extract-boot` retirées le 2026-10-14 (doublon de la
  sauvegarde système).
- `python -m r36s_studio eject --device X` — démonte toutes les partitions
  de la carte et l'éjecte (§4.5) ; émet
  une confirmation explicite que la carte peut être retirée physiquement.
- `python -m r36s_studio identify --boot-dir DIR` (phase 8, mode assisté
  §5) — lance `identify.identify_from_boot_directory` sur un dossier
  local de `.dtb`, sans carte physique ni montage : pour valider le
  parseur DTB et la future table de correspondance sur des variantes de
  console fournies par d'autres utilisateurs, pas seulement sur la carte
  du développeur. Sortie texte simple (pas le protocole JSON Lines, §3 --
  cette commande est un outil de diagnostic interactif, pas un worker
  piloté par la GUI).

`--worker`, `--progress-file` et `--cancel-file` sur `backup`/`flash` sont
un détail d'implémentation réservé à la GUI (§3 : le worker, même binaire,
lancé avec les privilèges admin) — volontairement absents de `--help`.

**Mode développement** (`--allow-disk-image` / `R36S_STUDIO_DEV=1`) — les
disk images/périphériques loop (`.dmg` montée sur macOS, `losetup` sur
Linux) sont exclus de la liste des cartes SD par les providers `devices/`,
ce qui rend `copy-games`/le futur `detect` impossibles à
tester sans carte réelle. Ce mode lève *uniquement* cette exclusion — les
règles de `safety` (disque système, taille, bus...) restent inchangées,
et il est toujours désactivé en mode worker (`--worker`), donc jamais
accessible depuis la GUI même si la variable d'environnement est présente
dans le shell qui l'a lancée. Toujours accompagné d'un avertissement visible
(voir `_warn_dev_mode_if_enabled`)."""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, TextIO

from r36s_studio import APP_VERSION
from r36s_studio.detect import COPY_GAMES, EXTRACT_EASYROMS, ROCKNIX_BOOT_LABEL, arkos_step_refusal
from r36s_studio.devices import Device, list_devices
from r36s_studio.doublons.journal_check import verify_journal
from r36s_studio.identify import identify_from_boot_directory, result_to_dict
from r36s_studio.imaging import (
    DEFAULT_RESET_LABEL,
    CardTooSmallForReset,
    GamesPartitionNotFound,
    OperationCancelled,
    ProgressEvent,
    SevenZipArchiveError,
    UnsupportedImageFormatError,
    backup_device,
    backup_system_only,
    check_fat32_feasible,
    create_and_format_games_partition_if_worthwhile,
    create_single_partition,
    erase_partition_table,
    estimate_system_backup_size,
    estimate_system_backup_size_unprivileged,
    estimate_total_bytes,
    flash_device,
    format_reset_partition,
)
from r36s_studio.imaging import sf3000_clone
from r36s_studio.identify.rocknix_r36s import DEFAULT_PANEL, PANELS, R36sConfigMissing, prepare_r36s_card
from r36s_studio.imaging.card_probe import is_darkosen_card, is_rocknix_card, is_sf3000_card, own_games_partition_bytes
from r36s_studio.imaging.games_partition import GAMES_PARTITION_WORTHWHILE_BYTES, _peek_free_games_partition_bytes
from r36s_studio.imaging.exfat_reader import ExFatError
from r36s_studio.imaging.fat32 import Fat32VolumeTooSmall
from r36s_studio.imaging.flash import ImageLargerThanDevice, UnstableImageRefused
from r36s_studio.imaging.source import DEFAULT_STALL_TIMEOUT_SECONDS, SourceNotResponding, has_stuck_reads
from r36s_studio.imaging.source_verify import ImageModified, SourceUnstable, sidecar_path
from r36s_studio.imaging.mbr import SECTOR_SIZE
from r36s_studio.imaging.winlock import VolumeInUseError
from r36s_studio.partitions import (
    BOOT_LABEL,
    EASYROMS_LABEL,
    MacosNtfsWriteUnsupported,
    MountpointNotWritable,
    PartitionNotFound,
    PartitionNotMounted,
    archives,
    copy_games,
    extract_easyroms,
    locate_mounted,
    unmount_forced,
)
from r36s_studio.partitions import boot_sets, drive_letter, post_flash_copy, screen_backup
from r36s_studio.partitions.eject import eject as eject_device
from r36s_studio.protocol import configure as configure_protocol
from r36s_studio.protocol import (
    emit_boot_sets_result,
    emit_done,
    emit_drive_letter_result,
    emit_drivers_result,
    emit_eject_result,
    emit_identify_result,
    emit_error,
    emit_estimate,
    emit_log,
    emit_phase,
    emit_post_flash_note,
    emit_progress,
    emit_stalled,
    emit_step_progress,
)
from r36s_studio.safety import DEFAULT_MAX_SIZE_BYTES, SafetyConfig, filter_devices

DEV_MODE_ENV_VAR = "R36S_STUDIO_DEV"
_DEV_MODE_FALSY = {"", "0", "false", "False"}


def _capacity_go(size_bytes: int) -> float:
    """Capacité d'une carte entière, en « Go », calculée en base 1024 --
    même choix et même raison que `gui/screens.py::_capacity_go` (bug
    corrigé, signalé sur du vrai matériel : l'app affichait « 31,9 Go » là
    où l'Explorateur Windows affiche « 29,7 Go » pour la même carte,
    calculée elle aussi en base 1024 sous l'étiquette « Go »). Dupliquée
    ici plutôt qu'importée de `gui/` : trop petite pour justifier un
    module utilitaire partagé, et `__main__.py` ne doit pas dépendre de
    `gui/` (§3 : le CLI fonctionne sans PySide6)."""
    return size_bytes / (1024**3)


def _resolve_device(
    device_path: str, max_size_bytes: int, allow_disk_image: bool = False
) -> Optional[Device]:
    """Retourne le `Device` correspondant à `device_path` s'il fait partie
    de la liste filtrée par `safety`, sinon None. Un périphérique refusé
    par le filtre est traité exactement comme un périphérique inexistant —
    jamais grisé, jamais accessible par son chemin. Laisse remonter
    `NotImplementedError` si l'OS courant n'a pas de provider (à charge de
    l'appelant de la distinguer d'un simple périphérique introuvable).

    `allow_disk_image` (mode développement, voir `_dev_mode_enabled`) ne
    fait que lever l'exclusion des disk images/loop côté `devices/` — il
    est transmis tel quel à `list_devices`, jamais à `SafetyConfig` : les
    règles de sécurité elles-mêmes restent strictement inchangées."""
    devices = list_devices(allow_disk_image=allow_disk_image)
    config = SafetyConfig(max_size_bytes=max_size_bytes)
    safe_devices = {d.path: d for d in filter_devices(devices, config)}
    return safe_devices.get(device_path)


def _add_dev_args(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "--allow-disk-image",
        action="store_true",
        help=(
            "Mode développement : autorise les disk images/périphériques loop "
            "(.dmg montée, losetup...) dans la liste des cartes SD, pour tester "
            "sans carte réelle. Ne relâche aucune autre règle de sécurité. "
            "Jamais utilisé par la GUI."
        ),
    )


def _dev_mode_enabled(args: argparse.Namespace) -> bool:
    """Mode développement : `--allow-disk-image` ou la variable
    d'environnement `R36S_STUDIO_DEV` lèvent l'exclusion des disk
    images/loop (voir `devices/macos.py`, `devices/linux.py`) — jamais les
    autres règles de sécurité, qui vivent dans `safety` et n'ont aucune
    connaissance de ce mode.

    Toujours désactivé en mode worker (`--worker`), quoi qu'il arrive :
    c'est cette seule vérification, et non l'absence du flag dans l'argv de
    la GUI, qui garantit que le mode développement n'est jamais accessible
    depuis la GUI — même si `R36S_STUDIO_DEV` traîne dans l'environnement du
    shell qui l'a lancée."""
    if getattr(args, "worker", False):
        return False
    if getattr(args, "allow_disk_image", False):
        return True
    return os.environ.get(DEV_MODE_ENV_VAR, "") not in _DEV_MODE_FALSY


def _warn_dev_mode_if_enabled(args: argparse.Namespace) -> bool:
    """Affiche un avertissement impossible à manquer avant toute opération
    quand le mode développement est actif (règle §2 : la sécurité ne doit
    jamais être discrète) — à la fois sur le vrai stderr (visible même en
    mode worker, où stdout est redirigé vers le fichier de progression) et
    via `emit_log` (visible dans le protocole JSON Lines lui-même)."""
    enabled = _dev_mode_enabled(args)
    if enabled:
        message = (
            "MODE DÉVELOPPEMENT ACTIF : les disk images/périphériques loop sont "
            "autorisés comme cartes SD (--allow-disk-image / R36S_STUDIO_DEV). "
            "Ne jamais activer ce mode en usage normal."
        )
        print(f"⚠️  {message}", file=sys.stderr)
        emit_log(message, level="warning")
    return enabled


def _open_progress_file(args: argparse.Namespace) -> Optional[TextIO]:
    """Si `--progress-file` est fourni (worker lancé par la GUI, §3), les
    événements JSON Lines sont redirigés vers ce fichier plutôt que vers
    stdout — la GUI le surveille, ne pouvant pas lire en flux la sortie
    standard d'un processus élevé à travers la frontière de privilège."""
    path = getattr(args, "progress_file", None)
    if not path:
        return None
    f = open(path, "a", encoding="utf-8")
    configure_protocol(f)
    return f


def _make_should_cancel(args: argparse.Namespace):
    """Si `--cancel-file` est fourni, l'opération s'arrête proprement dès
    que ce fichier apparaît — c'est le bouton Annuler de l'écran Exécution
    (§5) qui le crée."""
    path = getattr(args, "cancel_file", None)
    if not path:
        return None
    return lambda: os.path.exists(path)


def cmd_list(args: argparse.Namespace) -> int:
    dev_mode = _warn_dev_mode_if_enabled(args)
    try:
        devices = list_devices(allow_disk_image=dev_mode)
    except NotImplementedError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1

    config = SafetyConfig(max_size_bytes=args.max_size)
    safe_devices = filter_devices(devices, config)

    if not safe_devices:
        print("Aucune carte SD détectée.")
        return 0

    for device in safe_devices:
        size_go = _capacity_go(device.size_bytes)
        mounts = ", ".join(device.mountpoints) if device.mountpoints else "-"
        print(f"{device.path}\t{device.display}\t{size_go:.1f} Go\t{device.bus}\t{mounts}")

    return 0


def _positive_seconds(value: str) -> int:
    seconds = int(value)
    if seconds < 1:
        raise argparse.ArgumentTypeError("doit être un nombre de secondes positif")
    return seconds


def _make_progress_emitter():
    """`on_progress` des commandes à plusieurs passes (copie puis
    relecture, `source_verify.py`) : émet un événement `phase` à chaque
    changement de passe, pour que la GUI affiche « Vérification de la
    source… » plutôt qu'une barre qui repart de zéro sans explication."""
    current = {"phase": "copy"}

    def on_progress(event: ProgressEvent) -> None:
        if event.phase != current["phase"]:
            current["phase"] = event.phase
            emit_phase(event.phase)
        emit_progress(event.done, event.total, event.speed)

    return on_progress


def cmd_backup(args: argparse.Namespace) -> int:
    progress_file = _open_progress_file(args)
    try:
        dev_mode = _warn_dev_mode_if_enabled(args)
        try:
            device = _resolve_device(args.device, args.max_size, allow_disk_image=dev_mode)
        except NotImplementedError as exc:
            emit_error("UNSUPPORTED_OS", str(exc))
            return 1

        if device is None:
            emit_error(
                "DEVICE_NOT_ALLOWED",
                f"Périphérique introuvable ou refusé par la sécurité : {args.device} "
                "(voir `python -m r36s_studio list`)",
            )
            return 1

        if args.estimate_only:
            # Repli élevé pour l'estimation de la sauvegarde système sans
            # les jeux (§4.3) -- appelé uniquement quand `partitions/
            # locate.py::list_partitions` (non élevé) n'a pas pu produire
            # d'estimation lui-même (taille manquante pour au moins une
            # partition). N'écrit jamais rien, `--output` n'a pas de sens
            # ici.
            if not args.system_only:
                emit_error("INVALID_ARGS", "--estimate-only n'est utilisable qu'avec --system-only")
                return 1
            try:
                size_bytes = estimate_system_backup_size(device.path)
            except GamesPartitionNotFound as exc:
                emit_error("GAMES_PARTITION_NOT_FOUND", str(exc))
                return 1
            except SourceNotResponding as exc:  # avant `OSError` (sous-classe)
                emit_error("SOURCE_NOT_RESPONDING", str(exc))
                return 1
            except (OSError, subprocess.CalledProcessError) as exc:
                emit_error("IO_ERROR", str(exc))
                return 1
            emit_estimate(size_bytes)
            emit_done(True)
            return 0

        if args.output is None:
            emit_error("INVALID_ARGS", "--output est requis (sauf avec --estimate-only)")
            return 1

        if os.path.exists(args.output):
            emit_error("OUTPUT_EXISTS", f"Le fichier de sortie existe déjà : {args.output}")
            return 1

        # Pré-vol (§5 mode assisté, parcours de clonage) : jamais un échec
        # après une longue copie déjà lancée -- vérifié ici, sur le
        # backend, comme seule autorité réelle (un pré-contrôle côté GUI,
        # plus rapide, ne fait qu'éviter de lancer ce worker élevé pour
        # rien). `device.size_bytes` pour une copie complète est un
        # majorant sûr, sans lecture supplémentaire : `backup_device` ne
        # dépasse jamais la taille du périphérique source (il s'arrête à
        # la fin de la dernière partition utilisée). Pour la sauvegarde
        # système, réutilise l'estimation non élevée déjà disponible
        # (`list_partitions`, §4.3) et ne retombe sur le calcul exact
        # élevé que si elle manque une taille.
        try:
            required_bytes = (
                device.size_bytes
                if not args.system_only
                else (
                    estimate_system_backup_size_unprivileged(device.path)
                    or estimate_system_backup_size(device.path)
                )
            )
        except GamesPartitionNotFound as exc:
            emit_error("GAMES_PARTITION_NOT_FOUND", str(exc))
            return 1
        except SourceNotResponding as exc:
            emit_error("SOURCE_NOT_RESPONDING", str(exc))
            return 1
        try:
            free_bytes = shutil.disk_usage(Path(args.output).resolve().parent).free
        except OSError as exc:
            emit_error("IO_ERROR", str(exc))
            return 1
        if free_bytes < required_bytes:
            emit_error(
                "INSUFFICIENT_DISK_SPACE",
                f"Espace libre insuffisant sur {Path(args.output).resolve().parent} : "
                f"{free_bytes} octets disponibles, ~{required_bytes} nécessaires.",
            )
            return 1

        if args.system_only:
            emit_log(
                f"Sauvegarde système (sans les jeux) de {device.display} ({device.path}) vers {args.output}"
            )
        else:
            emit_log(f"Sauvegarde de {device.display} ({device.path}) vers {args.output}")

        if args.no_source_verify:
            emit_log("Double lecture de la source désactivée (réglage) : la sauvegarde sera deux fois plus rapide mais non vérifiée.", level="warning")

        backup_function = backup_system_only if args.system_only else backup_device
        try:
            copied = backup_function(
                device,
                args.output,
                on_progress=_make_progress_emitter(),
                should_cancel=_make_should_cancel(args),
                double_read=not args.no_source_verify,
                stall_timeout=args.stall_timeout,
                on_stall=emit_stalled,
            )
        except SourceNotResponding as exc:
            # Avant `OSError` ci-dessous (sous-classe) : cas réel, une carte
            # dégradée qui bloque une lecture pendant des heures sans erreur.
            emit_error("SOURCE_NOT_RESPONDING", str(exc))
            emit_done(False)
            return 1
        except SourceUnstable as exc:
            # L'image n'est jamais supprimée (peut-être la seule copie d'une
            # carte en train de mourir) : renommée en `.instable` par
            # `quarantine_unstable_image`, plages listées à côté.
            emit_error("SOURCE_UNSTABLE", f"{exc} -- image mise de côté : {exc.image_path}")
            emit_done(False)
            return 1
        except GamesPartitionNotFound as exc:
            emit_error("GAMES_PARTITION_NOT_FOUND", str(exc))
            return 1
        except OperationCancelled as exc:
            emit_error("CANCELLED", f"Sauvegarde annulée après {exc.done} octets")
            emit_done(False)
            return 1
        except (OSError, subprocess.CalledProcessError) as exc:
            emit_error("IO_ERROR", str(exc))
            return 1

        emit_log(f"{copied} octets copiés")

        if args.eject_after:
            # Chaîne l'éjection de la carte source dans ce même worker déjà
            # élevé (§5 mode assisté, `_run_wizard_source_eject`) plutôt que
            # d'en relancer un second dédié -- évite une invite UAC
            # supplémentaire dans le cas courant. Contrairement à
            # `--eject-after` de `cmd_flash` (best-effort, jamais fatal),
            # `emit_eject_result` rapporte le résultat séparément :
            # `_start_worker`/`_on_wizard_source_eject_result` (GUI) s'en
            # servent pour décider d'enchaîner directement sur la détection
            # de la carte neuve ou de retomber sur le worker d'éjection
            # dédié -- mais la sauvegarde elle-même, déjà réussie et
            # vérifiée à ce stade, ne doit jamais échouer à cause d'un
            # échec d'éjection qui la suivrait.
            emit_log("Éjection automatique de la carte source...")
            try:
                eject_device(device.path)
            except Exception as exc:
                emit_log(f"Éjection automatique impossible : {exc}", level="warning")
                emit_eject_result(False, str(exc))
            else:
                emit_log(f"{device.display} peut maintenant être retirée en toute sécurité.")
                emit_eject_result(True)

        emit_done(True)
        return 0
    finally:
        if progress_file is not None:
            progress_file.close()


def _confirm_flash(device: Device, prompt=input) -> bool:
    """Dernier rempart avant l'écriture (règle §2 n°6) : affiche le modèle
    et la taille du périphérique cible, exige que l'utilisateur tape "OUI"
    en toutes lettres — jamais de confirmation implicite ou de sélection
    par défaut. En mode worker (`--worker`), la GUI a déjà obtenu cette
    confirmation sur son propre écran (§5 point 4) : `cmd_flash` ne
    rappelle pas cette fonction dans ce cas."""
    size_go = _capacity_go(device.size_bytes)
    print(
        f"⚠️  Toutes les données de « {device.display} » "
        f"({size_go:.1f} Go, {device.path}) seront définitivement effacées."
    )
    answer = prompt("Tapez OUI en majuscules pour confirmer : ")
    return answer.strip() == "OUI"


def _create_games_partition_after_flash(device: Device) -> None:
    """Partition de jeux sur l'espace libre restant après la restauration
    d'une sauvegarde système (carte sans partition de jeux, voir
    `cmd_flash`) -- best-effort, journalisé dans tous les cas, ne lève
    jamais."""
    try:
        games_result = create_and_format_games_partition_if_worthwhile(device)
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        emit_log(f"Espace de jeux non recréé : {exc}", level="warning")
        return
    if games_result is None:
        emit_log("Pas assez d'espace libre restant pour créer un espace de jeux supplémentaire.")
        return
    emit_log(f"Espace de jeux recréé sur l'espace libre restant ({games_result.size_bytes} octets).")
    if games_result.drive_letter:
        # Bug corrigé, confirmé sur du vrai matériel (§4.3 bis) : sans lettre
        # de lecteur, un volume exFAT fraîchement formaté n'apparaît pas dans
        # l'Explorateur malgré un formatage réussi.
        emit_log(f"La carte est disponible sous {games_result.drive_letter}:.")


def _report_space_after_own_games_partition(device: Device, games_bytes: int) -> None:
    """Carte qui a déjà sa partition de jeux : rien n'est créé derrière
    (voir `cmd_flash`). Une petite partition (firmware neuf, 99 Mo pour
    dArkOSen) sera agrandie par la console ; une grande (sauvegarde
    complète d'une carte plus petite, déjà agrandie une fois) ne le sera
    plus -- l'espace restant serait perdu sans qu'on le dise."""
    free_bytes = _peek_free_games_partition_bytes(device)
    # ponytail: seuil de 1 Go pour « déjà agrandie », jamais mesuré sur une carte.
    if games_bytes < GAMES_PARTITION_WORTHWHILE_BYTES or free_bytes < GAMES_PARTITION_WORTHWHILE_BYTES:
        emit_log(
            "Le reste de la carte est laissé libre : ta console va agrandir sa partition de jeux "
            "toute seule au premier démarrage, elle redémarrera une ou deux fois."
        )
        return
    emit_log(
        f"Ta carte est plus grande que la sauvegarde : {_format_size(free_bytes)} restent inutilisés. "
        "Pour en profiter, restaure plutôt ta sauvegarde système, puis copie tes jeux sur la carte.",
        level="warning",
    )


def _prepare_rocknix_r36s_after_flash(device: Device, rocknix: bool, panels_dir: str, panel: str) -> None:
    """Réglages R36S sur la partition ROCKNIX (`identify/rocknix_r36s.py`),
    demandés par la GUI quand l'utilisateur a répondu que la carte est pour
    une R36S. Best-effort comme l'éjection : un échec n'annule jamais le
    flash déjà vérifié, mais il est dit clairement (sans ces réglages, la
    console ne démarre pas)."""
    try:
        if not rocknix:
            raise ValueError("la carte écrite n'est pas une carte ROCKNIX")
        partition = locate_mounted(device.path, ROCKNIX_BOOT_LABEL)
        installed = prepare_r36s_card(partition.mountpoint, panels_dir, panel)
        unmount_forced(partition)
    except (OSError, ValueError, PartitionNotFound, PartitionNotMounted, R36sConfigMissing) as exc:
        emit_log(
            "Réglage R36S non fait : la console risque de ne pas démarrer. "
            "Recommence le flash ; si ça se reproduit, signale-le.",
            level="warning",
        )
        emit_log(f"Détail : {exc}", level="warning")
        return
    emit_log("Carte réglée pour une R36S (démarrage et écran).")
    if installed is None:
        emit_log(
            "Aucun fichier d'écran disponible (pas d'internet ?) : l'écran risque de rester gris. "
            "Reflashe la carte une fois connecté à internet.",
            level="warning",
        )
    else:
        emit_log(f"Écran installé : {installed}.")


def _copy_files_after_flash(device: Device, specs) -> None:
    """Copies demandées par une fiche du catalogue (`--copy-after-flash`,
    `partitions/post_flash_copy.py`), ex. le `dtb.img` de ROCKNIX sur
    H700. Best-effort comme les réglages R36S ci-dessus : un échec n'annule
    jamais le flash déjà vérifié, mais il est dit clairement (sans ces
    fichiers, la console risque de ne pas démarrer)."""
    copies = [post_flash_copy.PostFlashCopy(*spec) for spec in specs]
    par_partition = {}
    for copie in copies:
        par_partition.setdefault(copie.partition, []).append(copie)
    for label, groupe in par_partition.items():
        try:
            for copie in groupe:
                post_flash_copy.valider(copie)
            partition = locate_mounted(device.path, label)
            try:
                ecrites = post_flash_copy.appliquer(partition.mountpoint, groupe)
            finally:
                unmount_forced(partition)
        except (OSError, PartitionNotFound, PartitionNotMounted, post_flash_copy.PostFlashCopyError) as exc:
            emit_log(
                "Réglage de la carte après installation non fait : la console risque de ne pas démarrer. "
                "Recommence l'installation ; si ça se reproduit, signale-le.",
                level="warning",
            )
            emit_log(f"Détail : {exc}", level="warning")
            continue
        for destination in ecrites:
            emit_log(f"Carte réglée pour la console : {destination} posé sur {label}.")


def _install_original_screen_after_flash(device: Device, saved_dir: str, rocknix: bool) -> None:
    """Fichiers d'écran de la carte d'origine, mis de côté par la GUI avant
    le flash, posés dans `ecran-d-origine/` du BOOT flashé et renommés
    comme ceux du firmware écrit (`partitions/screen_backup.py`). Bonus :
    un échec est un avertissement, jamais un échec du flash vérifié."""
    if rocknix:
        emit_log("Écran d'origine non reposé : ROCKNIX choisit son écran autrement (fichier d'écran).")
        return
    try:
        partition = locate_mounted(device.path, BOOT_LABEL)
        applied = False
        try:
            names = screen_backup.install_original_screen(saved_dir, partition.mountpoint)
            if names is not None:
                # KNULLI R36S : son propre écran laisse la plupart des R36S
                # avec un écran noir -- celui de la console est appliqué
                # tout de suite, par greffe seulement (`dtb_graft.py`).
                applied = screen_backup.apply_knulli_screen_if_safe(partition.mountpoint)
        finally:
            unmount_forced(partition)
    except (OSError, PartitionNotFound, PartitionNotMounted, subprocess.CalledProcessError) as exc:
        emit_log(
            "L'écran d'origine n'a pas pu être reposé sur la carte : il reste sur l'ordinateur.",
            level="warning",
        )
        emit_log(f"Détail : {exc} ({saved_dir})", level="warning")
        return
    if names is None:
        emit_log("Écran d'origine non reposé : ce système n'a pas de fichier d'écran à remplacer.")
        emit_log(f"Fichiers gardés sur l'ordinateur : {saved_dir}")
        return
    if screen_backup.ZYPEROS_PANEL_OVERLAY in names.values():
        emit_log("Écran de ta console réglé sur la carte ZyperOS : l'image doit s'afficher dès le premier démarrage.")
    else:
        emit_log("Écran d'origine reposé sur la carte : proposé en premier dans « Choisir l'écran de la console ».")
    for line in screen_backup.placement_lines(saved_dir, names):
        emit_log(line)
    if applied:
        emit_log("Écran de ta console appliqué sur la carte KNULLI : l'image doit s'afficher dès le premier démarrage.")


def cmd_flash(args: argparse.Namespace) -> int:
    progress_file = _open_progress_file(args)
    try:
        if not os.path.exists(args.image):
            emit_error("IMAGE_NOT_FOUND", f"Fichier image introuvable : {args.image}")
            return 1

        dev_mode = _warn_dev_mode_if_enabled(args)
        try:
            device = _resolve_device(args.device, args.max_size, allow_disk_image=dev_mode)
        except NotImplementedError as exc:
            emit_error("UNSUPPORTED_OS", str(exc))
            return 1

        if device is None:
            emit_error(
                "DEVICE_NOT_ALLOWED",
                f"Périphérique introuvable ou refusé par la sécurité : {args.device} "
                "(voir `python -m r36s_studio list`)",
            )
            return 1

        # Pré-vol (§5 mode assisté, parcours de clonage) : une carte plus
        # petite que l'image tronque et corrompt la table GPT secondaire
        # (déjà rencontré) -- `estimate_total_bytes` est exacte et non
        # privilégiée pour `.img`/`.img.xz` (lue depuis le pied du fichier,
        # sans décompression), minimale pour `.img.gz` au-delà de 4 Gio
        # (`flash_device` lève alors `ImageLargerThanDevice` en cours de
        # route si l'image ne tient pas). `None` seulement pour un pied
        # tronqué/non standard (cas résiduel) : le contrôle est alors
        # sauté plutôt que bloqué -- `flash_device` échouera de toute
        # façon avec une vraie erreur d'écriture (ENOSPC) si ça ne rentre
        # pas, jamais une troncature silencieuse.
        total_hint = estimate_total_bytes(args.image)
        if total_hint is not None and total_hint > device.size_bytes:
            emit_error(
                "DESTINATION_TOO_SMALL",
                f"Image de {total_hint} octets, carte cible « {device.display} » de {device.size_bytes} octets.",
            )
            return 1

        if not args.worker and not _confirm_flash(device):
            emit_error("CONFIRMATION_REFUSED", "Écriture annulée : confirmation non reçue.")
            return 1

        emit_log(f"Écriture de {args.image} sur {device.display} ({device.path})")

        try:
            result = flash_device(
                device,
                args.image,
                on_progress=_make_progress_emitter(),
                should_cancel=_make_should_cancel(args),
                allow_unstable=args.allow_unstable,
                on_warning=lambda msg: emit_log(msg, level="warning"),
            )
        except UnstableImageRefused as exc:
            emit_error("UNSTABLE_IMAGE", str(exc))
            return 1
        except ImageLargerThanDevice as exc:
            emit_error("DESTINATION_TOO_SMALL", str(exc))
            emit_done(False)
            return 1
        except ImageModified as exc:
            # Refusé avant `prepared_write_target` : la carte n'a pas été touchée.
            emit_error("IMAGE_MODIFIED", str(exc))
            return 1
        except OperationCancelled as exc:
            emit_error("CANCELLED", f"Écriture annulée après {exc.done} octets")
            emit_done(False)
            return 1
        except SevenZipArchiveError as exc:
            emit_error("SEVEN_ZIP_ARCHIVE", str(exc))
            return 1
        except UnsupportedImageFormatError as exc:
            emit_error("UNSUPPORTED_IMAGE_FORMAT", str(exc))
            return 1
        except VolumeInUseError as exc:
            # Bug corrigé, confirmé sur du vrai matériel : FSCTL_LOCK_VOLUME
            # refusé (ERROR_ACCESS_DENIED) même sur un worker déjà élevé --
            # un autre processus (Explorateur, indexeur, antivirus) tient
            # encore un descripteur sur le volume, jamais un problème de
            # privilèges ni une carte débranchée (§4.3). Code dédié pour ne
            # pas retomber sur le message générique IO_ERROR, faux dans ce
            # cas précis (`winlock._lock_volume` a déjà réessayé plusieurs
            # fois avant d'abandonner).
            emit_error("VOLUME_IN_USE", str(exc))
            return 1
        except (OSError, subprocess.CalledProcessError, ValueError) as exc:
            emit_error("IO_ERROR", str(exc))
            return 1

        emit_log(f"{result.bytes_written} octets écrits")

        if not result.verified:
            emit_error(
                "VERIFY_FAILED",
                f"Le hash relu ({result.written_sha256}) ne correspond pas à la "
                f"source ({result.source_sha256})",
            )
            emit_done(False)
            return 1

        emit_log(f"Vérification SHA-256 réussie ({result.source_sha256})")

        # Décision automatique, après l'écriture et la vérification (§4.3) :
        # une restauration d'image (sauvegarde « système sans les jeux »,
        # mais aussi n'importe quel firmware plus petit que la carte de
        # destination) peut laisser de l'espace non partitionné. L'app
        # dispose de toute l'information nécessaire (taille de l'image déjà
        # écrite, taille réelle de la carte) pour décider seule s'il vaut la
        # peine d'y recréer une partition de jeux -- l'utilisateur ne peut
        # pas le savoir lui-même, surtout avec un firmware qu'il découvre
        # (§1). Plus de drapeau `--create-games-partition` à passer :
        # tentée pour tout flash, sur toute plateforme, jamais seulement
        # pour un fichier reconnu comme une sauvegarde système de cette
        # session (comparaison de chemin, GUI -- retirée, trop fragile et
        # trop étroite : ni les images d'origine externe ni le mode expert
        # n'en bénéficiaient). Jamais un échec du flash déjà réussi pour ce
        # motif (best-effort, même principe que `--eject-after` ci-dessous)
        # -- journalisé dans tous les cas (§4.4 : jamais une décision
        # silencieuse), que le résultat soit « rien à faire », un succès ou
        # un échec.
        #
        # Exception : carte de console SF3000 (menu d'origine ou TreeFrogUI,
        # `cubegm/rkgame` sur la première partition). Son système ne lit que
        # la première partition (`/mnt/sdcard`) : une partition de jeux
        # séparée y serait de l'espace perdu, invisible pour la console
        # (constaté sur un clone de carte d'origine en 128 Go). Détection en
        # lecture seule, sur la carte telle qu'elle vient d'être écrite --
        # donc pareil en mode expert et dans le parcours guidé, qui passent
        # tous deux par ici. Étendre la partition principale n'est pas
        # possible sans risque (exFAT, voir docs/claude/imaging.md) :
        # l'espace restant reste non partitionné, et le journal le dit.
        #
        # Exception : carte ROCKNIX. ROCKNIX agrandit lui-même sa partition
        # de stockage jusqu'à la fin de la carte au premier démarrage
        # (`resizepart 2 100%`) ; un espace de jeux créé derrière elle
        # l'en empêche (« Can't have overlapping partitions » dans
        # fs-resize.log, stockage resté à 32 Mo, écran noir après le logo).
        #
        # Généralisé (2026-10-17) : un firmware téléchargé agrandit lui-même
        # sa partition de données au premier démarrage (ArkOS, dArkOS,
        # EmuELEC ; Knulli : `autoresize=true` dans knulli-boot.conf).
        # Constaté avec dArkOSen (EASYROMS restée à 99 Mo, pleine, derrière
        # une partition de 20,9 Go que la console ne lit pas), puis Knulli
        # sur RG40XXV (partition « SHARE », étiquette alors inconnue). Les
        # noms varient d'un firmware à l'autre : la règle ne dépend plus
        # d'eux. Seule une sauvegarde système faite par l'app (reconnue à
        # son `.sha256blocks`, partition de jeux retirée, `system_backup.
        # py`) reçoit un espace de jeux créé par l'app. Une sauvegarde
        # système d'avant le 2026-10-10 (sans `.sha256blocks`) n'en reçoit
        # donc plus : l'espace reste libre, et le journal le dit.
        rocknix = is_rocknix_card(device.path)
        if is_sf3000_card(device.path):
            emit_log(
                "Carte de console SF3000 reconnue (cubegm/rkgame) : pas d'espace de jeux séparé, "
                "la console ne lit que la première partition. Le reste de la carte reste inutilisé."
            )
        elif rocknix:
            emit_log(
                "Carte ROCKNIX reconnue : pas d'espace de jeux séparé, ROCKNIX utilisera "
                "toute la carte au premier démarrage."
            )
        elif (games_bytes := own_games_partition_bytes(device.path)) > 0:
            _report_space_after_own_games_partition(device, games_bytes)
        elif not os.path.exists(sidecar_path(args.image)):
            emit_log(
                "Le reste de la carte est laissé libre : ce n'est pas une sauvegarde faite par R36S Studio, "
                "le système de ta console l'occupera lui-même au premier démarrage (elle peut redémarrer "
                "une ou deux fois)."
            )
        else:
            _create_games_partition_after_flash(device)

        # Consigne propre à dArkOSen, décidée sur la carte écrite et non sur
        # le firmware choisi dans la liste (incident 2026-10-17 : affichée
        # après un flash de Knulli, dArkOSen restant sélectionné).
        if is_darkosen_card(device.path):
            emit_post_flash_note("darkosen_model_selection")

        if args.rocknix_r36s_panels:
            _prepare_rocknix_r36s_after_flash(device, rocknix, args.rocknix_r36s_panels, args.rocknix_panel)

        if args.original_screen:
            _install_original_screen_after_flash(device, args.original_screen, rocknix)

        if args.copy_after_flash:
            _copy_files_after_flash(device, args.copy_after_flash)

        if args.eject_after:
            # Généralisé au-delà d'Android (§4.6) : au moins une partition
            # de tout firmware du catalogue est illisible pour Windows (le
            # système ext4 "Linux" pour ArkOS/ROCKNIX/EmuELEC/AmberELEC/
            # MinUI, plusieurs partitions en plus pour Android), qui
            # propose alors de la formater dès qu'il la remarque -- ce qui
            # arrive généralement tout de suite après l'écriture, dès que
            # `prepared_write_target` relâche le disque (§4.3, `IOCTL_
            # DISK_UPDATE_PROPERTIES`, qui force justement Windows à
            # redécouvrir les partitions). Éjecter tout de suite, dans ce
            # même worker déjà élevé (pas de nouvelle invite), réduit la
            # fenêtre pendant laquelle ces propositions de formatage
            # peuvent apparaître -- sans garantie de gagner la course à
            # chaque fois (non vérifié sur du vrai matériel, §5 : le
            # message explicite du journal de bord reste le filet de
            # sécurité qui compte vraiment, y compris si la carte est un
            # jour rebranchée ailleurs). Un échec d'éjection ici ne remet
            # jamais en cause le flash déjà réussi -- best-effort,
            # seulement journalisé.
            #
            # Bug corrigé, signalé sur du vrai matériel : ce message
            # affichait « (firmware Android) » y compris après un flash
            # ArkOS -- resté d'avant la généralisation de `--eject-after`
            # à tout le catalogue (§4.6), jamais mis à jour alors que ce
            # drapeau n'est plus spécifique à Android depuis. Message
            # neutre désormais, sans conséquence fonctionnelle (l'éjection
            # elle-même n'a jamais dépendu de ce texte) mais trompeur pour
            # qui lit le journal.
            # Bug corrigé, confirmé sur du vrai matériel : ce résultat
            # n'était jusqu'ici *que* journalisé (`emit_log`, best-effort)
            # -- indiscernable côté GUI d'un succès, `_on_worker_finished`
            # masquait donc systématiquement le bouton Éjecter dès que ce
            # drapeau était posé (`format_prompt_flash`), en supposant la
            # carte déjà éjectée. Un échec silencieux de cette éjection
            # chaînée laissait alors la carte réellement non éjectée, sans
            # aucun moyen évident de le refaire dans le prolongement du
            # flash -- l'utilisateur devait deviner qu'il fallait passer par
            # l'étape F séparée, qui redemande sa propre élévation (§3,
            # aucun équivalent de `MacosAuthorizationSession` sur Windows) :
            # exactement la « invite UAC dédiée, deux minutes plus tard »
            # rapportée. `emit_eject_result` (même mécanisme que `backup
            # --eject-after`, §5 mode assisté) rapporte désormais ce
            # résultat séparément -- `_on_worker_finished` (GUI) ne masque
            # le bouton que si ce résultat confirme un succès, jamais par
            # défaut.
            emit_log("Éjection automatique de la carte...")
            try:
                eject_device(device.path)
            except Exception as exc:
                emit_log(f"Éjection automatique impossible : {exc}", level="warning")
                emit_eject_result(False, str(exc))
            else:
                emit_log(f"{device.display} peut maintenant être retirée en toute sécurité.")
                emit_eject_result(True)

        emit_done(True)
        return 0
    finally:
        if progress_file is not None:
            progress_file.close()


_RESET_CARD_STEP_COUNT = 4


def cmd_reset_card(args: argparse.Namespace) -> int:
    """« Remettre la carte à zéro » (§4.3 bis) : après des essais de
    firmware, une carte peut rester en trois à cinq partitions illisibles
    pour un PC (constaté en usage réel) -- Windows ne sait pas la remettre
    simplement en état de carte de stockage normale. Efface toute la table
    de partitions et recrée une seule partition (`--filesystem`, exFAT par
    défaut ou FAT32) occupant toute la carte, en quatre étapes réelles
    (`imaging/reset_card.py`, qui réutilise le verrouillage/démontage de
    `imaging/winlock.py`, et le formatage natif déjà en place pour la
    partition de jeux, `imaging/games_partition.py::format_games_
    partition` -- sauf pour le cas Windows+FAT32, § `imaging/reset_card.py
    ::format_reset_partition`, contourné par un formateur FAT32 écrit à la
    main : `Format-Volume`/`format.exe`/`diskpart` refusent tous le FAT32
    au-delà de 32 Go, ce qui le rend impossible en pratique sur une carte
    SD R36S typique avec l'outil natif). Écrit sur le périphérique brut,
    exactement comme `flash` : même confirmation explicite obligatoire
    (règle §2 n°6) -- réutilise `_confirm_flash`, son texte générique
    s'applique tel quel ici.

    Bug corrigé, confirmé sur du vrai matériel : le formatage échouait
    *silencieusement* (aucune partition exFAT créée, carte restée brute)
    -- chaque étape est désormais journalisée avant et après (`emit_log`)
    et suivie d'une progression réelle (`emit_step_progress`, jamais un
    minuteur, §2 n°5 -- la barre n'avance qu'à chaque étape effectivement
    terminée, avec son nom affiché à la place d'un débit/temps restant qui
    n'auraient pas de sens ici) : un échec à mi-parcours ne peut plus
    ressembler à un succès, ni rester muet sur l'étape en cause.

    Éjecte automatiquement à la fin (dernière étape suivie par la barre)
    -- contrairement à la première version de cette commande : bien
    qu'une partition exFAT neuve ne déclenche pas le risque de
    proposition de formatage propre à `--eject-after` (§4.6), l'éjection
    reste une étape réelle et attendue de l'opération elle-même, pas une
    action facultative proposée après coup. Best-effort (comme `--eject-
    after`) : un échec d'éjection ne remet jamais en cause la remise à
    zéro déjà réussie."""
    progress_file = _open_progress_file(args)
    try:
        device = _resolve_device_or_report(args)
        if device is None:
            return 1

        label = args.label or DEFAULT_RESET_LABEL
        filesystem = args.filesystem
        fs_label = "exFAT" if filesystem == "exfat" else "FAT32"

        # Demande explicite : « si le FAT32 s'avère impossible sur une
        # taille donnée, le dire clairement avant de lancer l'opération,
        # jamais après » -- avant même la confirmation, pour ne pas
        # demander à l'utilisateur de confirmer une opération dont on sait
        # déjà qu'elle ne peut pas aboutir. L'effacement de la table
        # (étape 1/4, juste en dessous) est irréversible ; découvrir
        # l'impossibilité seulement à l'étape de formatage (3/4) serait
        # déjà trop tard.
        if filesystem == "fat32":
            try:
                check_fat32_feasible(device)
            except (CardTooSmallForReset, Fat32VolumeTooSmall) as exc:
                emit_error("RESET_CARD_FAILED", f"FAT32 impossible sur cette carte : {exc}")
                return 1

        if not args.worker and not _confirm_flash(device):
            emit_error("CONFIRMATION_REFUSED", "Remise à zéro annulée : confirmation non reçue.")
            return 1

        emit_step_progress(0, _RESET_CARD_STEP_COUNT, "Effacement de la table de partitions…")
        emit_log(f"Effacement de la table de partitions de {device.display} ({device.path})...")
        try:
            erase_partition_table(device)
        except (OSError, subprocess.CalledProcessError, ValueError) as exc:
            emit_error("RESET_CARD_FAILED", f"Effacement de la table de partitions : {exc}")
            emit_done(False)
            return 1
        emit_log("Table de partitions effacée.")

        emit_step_progress(1, _RESET_CARD_STEP_COUNT, "Création de la partition…")
        try:
            plan = create_single_partition(device, filesystem)
        except (CardTooSmallForReset, OSError, subprocess.CalledProcessError, ValueError) as exc:
            emit_error("RESET_CARD_FAILED", f"Création de la partition : {exc}")
            emit_done(False)
            return 1
        emit_log(f"Nouvelle partition créée ({plan.size_bytes} octets).")

        emit_step_progress(2, _RESET_CARD_STEP_COUNT, f"Formatage {fs_label}…")
        try:
            drive_letter = format_reset_partition(device, plan, label, filesystem)
        except (Fat32VolumeTooSmall, OSError, subprocess.CalledProcessError, ValueError) as exc:
            emit_error("RESET_CARD_FAILED", f"Formatage {fs_label} : {exc}")
            emit_done(False)
            return 1
        emit_log(f"Partition formatée en {fs_label}, étiquette « {label} » posée.")
        if drive_letter:
            # Bug corrigé, confirmé sur du vrai matériel : `Get-Volume`
            # montrait déjà un volume exFAT correctement formaté, mais
            # sans lettre de lecteur il n'apparaissait pas dans
            # l'Explorateur -- la carte semblait non reconnue alors
            # qu'elle était parfaitement formatée.
            emit_log(f"La carte est disponible sous {drive_letter}:.")

        if args.no_eject:
            # Installation de TreeFrogUI (`consoles_diverses/treefrog.py`) :
            # la carte reçoit ensuite des fichiers, elle doit rester là.
            emit_log("Carte laissée branchée : des fichiers vont y être copiés.")
        else:
            emit_step_progress(3, _RESET_CARD_STEP_COUNT, "Éjection de la carte…")
            emit_log("Éjection automatique de la carte...")
            try:
                eject_device(device.path)
            except Exception as exc:
                emit_log(f"Éjection automatique impossible : {exc}", level="warning")
            else:
                emit_log(f"{device.display} peut maintenant être retirée en toute sécurité.")

        emit_step_progress(_RESET_CARD_STEP_COUNT, _RESET_CARD_STEP_COUNT, "Terminé.")
        emit_done(True)
        return 0
    finally:
        if progress_file is not None:
            progress_file.close()


def cmd_clone_sf3000(args: argparse.Namespace) -> int:
    """« Utiliser toute la carte » pour une image de carte SF3000
    (`imaging/sf3000_clone.py`) : une seule partition sur toute la carte,
    dans le système de fichiers de l'image (exFAT ou FAT32), puis copie des fichiers un par un depuis l'image au lieu de
    l'écriture brute. Tout ce qui peut être refusé (image non SF3000, nom
    de fichier impossible sous Windows, carte trop petite) l'est avant la
    première écriture. L'image n'est jamais que lue ; en cas d'échec après
    la première écriture, la carte est à refaire depuis le début (fichier
    témoin `MARKER_NAME` laissé à sa racine)."""
    progress_file = _open_progress_file(args)
    try:
        if not os.path.exists(args.image):
            emit_error("IMAGE_NOT_FOUND", f"Fichier image introuvable : {args.image}")
            return 1
        if platform.system() not in ("Windows", "Darwin"):
            emit_error("UNSUPPORTED_OS", "« Utiliser toute la carte » n'est disponible que sous Windows et macOS.")
            return 1
        device = _resolve_device_or_report(args)
        if device is None:
            return 1

        try:
            with sf3000_clone.open_sf3000_image(args.image) as (image_f, volume):
                return _clone_sf3000(args, device, image_f, volume)
        except sf3000_clone.NotSf3000Image as exc:
            emit_error("NOT_SF3000_IMAGE", str(exc))
            return 1
        except OSError as exc:
            emit_error("IO_ERROR", str(exc))
            emit_done(False)
            return 1
    finally:
        if progress_file is not None:
            progress_file.close()


def _clone_sf3000(args: argparse.Namespace, device: Device, image_f, volume) -> int:
    emit_log("Lecture de la liste des fichiers de l'image...")
    try:
        content = sf3000_clone.scan_image(volume)
    except sf3000_clone.InvalidFileNames as exc:
        emit_error("INVALID_FILE_NAMES", f"Noms impossibles sous Windows : {exc}")
        return 1
    except (ExFatError, EOFError, OSError) as exc:
        emit_error("NOT_SF3000_IMAGE", str(exc))
        return 1
    emit_log(
        f"{content.file_count} fichiers et {content.dir_count} dossiers, {_format_size(content.total_bytes)} à copier."
    )
    available = sf3000_clone.partition_sector_count(device) * SECTOR_SIZE
    if content.required_bytes() > available:
        emit_error(
            "DESTINATION_TOO_SMALL",
            f"{content.required_bytes()} octets nécessaires, {available} disponibles sur « {device.display} ».",
        )
        return 1

    image_f.seek(0)
    head = sf3000_clone.build_head(image_f.read(sf3000_clone.HEAD_BYTES), device, volume.filesystem)

    if not args.worker and not _confirm_flash(device):
        emit_error("CONFIRMATION_REFUSED", "Écriture annulée : confirmation non reçue.")
        return 1

    should_cancel = _make_should_cancel(args)

    def on_progress(event: ProgressEvent) -> None:
        emit_progress(event.done, event.total, event.speed)

    emit_log(f"Préparation de {device.display} ({device.path}) : un seul espace sur toute la carte...")
    try:
        sf3000_clone.write_layout(device, head)
        if volume.filesystem == "fat32":
            emit_log("Formatage FAT32, comme l'image (clusters de 32 Kio)...")
        else:
            emit_log(f"Formatage exFAT (clusters de {sf3000_clone.CLUSTER_SIZE // 1024} Kio)...")
        location = sf3000_clone.format_whole_card(device, volume.label, volume.filesystem)
    except VolumeInUseError as exc:
        emit_error("VOLUME_IN_USE", str(exc))
        emit_done(False)
        return 1
    except (OSError, subprocess.CalledProcessError, ValueError, NotImplementedError) as exc:
        emit_error("WHOLE_CARD_PREPARE_FAILED", str(exc))
        emit_done(False)
        return 1
    if not location:
        emit_error("WHOLE_CARD_PREPARE_FAILED", "Aucune lettre de lecteur attribuée à la carte formatée.")
        emit_done(False)
        return 1
    # Lettre de lecteur (Windows) ou point de montage (macOS).
    shown = f"{location}:" if len(location) == 1 else location
    emit_log(f"Carte formatée ({_format_size(available)}), disponible sous {shown}.")
    root = sf3000_clone.long_path_root(location)

    emit_log("Copie des fichiers...")
    try:
        sf3000_clone.write_marker(root)
        hashes = sf3000_clone.copy_files(volume, content, root, on_progress=on_progress, should_cancel=should_cancel)
    except OperationCancelled as exc:
        emit_error("CANCELLED", f"Copie annulée après {exc.done} octets : la carte est incomplète.")
        emit_done(False)
        return 1
    except (OSError, ExFatError, EOFError) as exc:
        emit_error("WHOLE_CARD_COPY_FAILED", str(exc))
        emit_done(False)
        return 1
    emit_log(f"{content.file_count} fichiers copiés.")

    if args.no_verify:
        emit_log("Vérification des fichiers désactivée à la demande.", level="warning")
    else:
        emit_log("Vérification : relecture de chaque fichier sur la carte...")
        try:
            root = sf3000_clone.drop_volume_cache(device, root)
        except OSError as exc:
            # Relecture quand même, mais possiblement depuis le cache : dit.
            emit_log(
                f"Carte non démontée avant la vérification ({exc}) ; relecture possiblement depuis le cache.",
                level="warning",
            )
        try:
            sf3000_clone.verify_files(hashes, root, content.total_bytes, on_progress=on_progress, should_cancel=should_cancel)
        except sf3000_clone.VerifyMismatch as exc:
            emit_error("VERIFY_FAILED", f"Fichier différent de la source après copie : {exc.path}")
            emit_done(False)
            return 1
        except OperationCancelled as exc:
            emit_error("CANCELLED", f"Vérification annulée après {exc.done} octets.")
            emit_done(False)
            return 1
        except OSError as exc:
            emit_error("WHOLE_CARD_COPY_FAILED", f"Relecture : {exc}")
            emit_done(False)
            return 1
        emit_log("Vérification SHA-256 réussie pour chaque fichier.")

    try:
        sf3000_clone.remove_marker(root)
    except OSError as exc:
        emit_error("WHOLE_CARD_COPY_FAILED", f"Fichier témoin non retiré : {exc}")
        emit_done(False)
        return 1
    if not is_sf3000_card(device.path):
        emit_error("WHOLE_CARD_COPY_FAILED", "cubegm/rkgame introuvable sur la carte après la copie.")
        emit_done(False)
        return 1
    emit_log("Carte SF3000 prête : le système de la console est en place sur toute la carte.")

    if args.eject_after:
        emit_log("Éjection automatique de la carte...")
        try:
            eject_device(device.path)
        except Exception as exc:
            emit_log(f"Éjection automatique impossible : {exc}", level="warning")
            emit_eject_result(False, str(exc))
        else:
            emit_log(f"{device.display} peut maintenant être retirée en toute sécurité.")
            emit_eject_result(True)

    emit_done(True)
    return 0


def _format_size(size_bytes: int) -> str:
    """Base 1024, comme `gui/screens.py::_format_size` (dupliqué : le CLI ne
    dépend pas de PySide6)."""
    return f"{_capacity_go(size_bytes):.1f} Go"


def _resolve_device_or_report(args: argparse.Namespace) -> Optional[Device]:
    """Commun à `copy-games`/`extract-easyroms` : résout `--device` et émet
    l'erreur adaptée (jamais d'accès par un chemin refusé par `safety`)."""
    dev_mode = _warn_dev_mode_if_enabled(args)
    try:
        device = _resolve_device(args.device, args.max_size, allow_disk_image=dev_mode)
    except NotImplementedError as exc:
        emit_error("UNSUPPORTED_OS", str(exc))
        return None

    if device is None:
        emit_error(
            "DEVICE_NOT_ALLOWED",
            f"Périphérique introuvable ou refusé par la sécurité : {args.device} "
            "(voir `python -m r36s_studio list`)",
        )
        return None
    return device


def _refuse_non_arkos_card(device: Device, step: str) -> bool:
    """Étapes A/B/D/E : revérification côté worker du refus déjà fait par
    l'interface avant élévation (`detect.arkos_step_refusal`) -- jamais
    une erreur de partition introuvable sur une carte saine d'un autre
    système."""
    refusal = arkos_step_refusal(device, step)
    if refusal is None:
        return False
    emit_error(
        "CARD_SYSTEM_INCOMPATIBLE",
        f"Système de la carte : {refusal.value} -- étape réservée aux cartes ArkOS ({device.path})",
    )
    return True




def cmd_copy_games(args: argparse.Namespace) -> int:
    device = _resolve_device_or_report(args)
    if device is None or _refuse_non_arkos_card(device, COPY_GAMES):
        return 1

    if not os.path.isdir(args.games_source):
        emit_error("SOURCE_NOT_FOUND", f"Dossier de jeux introuvable : {args.games_source}")
        return 1

    emit_log(f"Copie de {args.games_source} sur la partition EASYROMS de {device.display}")

    def on_progress(event: ProgressEvent) -> None:
        emit_progress(event.done, event.total, event.speed)

    try:
        copied = copy_games(
            device, args.games_source, on_progress=on_progress, should_cancel=_make_should_cancel(args)
        )
    except OperationCancelled as exc:
        emit_error("CANCELLED", f"Copie annulée après {exc.done} octets")
        emit_done(False)
        return 1
    except MacosNtfsWriteUnsupported as exc:
        emit_error("EASYROMS_NTFS_MACOS", str(exc))
        return 1
    except PartitionNotFound as exc:
        emit_error("PARTITION_NOT_FOUND", str(exc))
        return 1
    except PartitionNotMounted as exc:
        emit_error("PARTITION_NOT_MOUNTED", str(exc))
        return 1
    except MountpointNotWritable as exc:
        emit_error("MOUNTPOINT_NOT_WRITABLE", str(exc))
        return 1
    except (OSError, subprocess.CalledProcessError) as exc:
        emit_error("IO_ERROR", str(exc))
        return 1

    emit_log(f"{copied} octets copiés")
    emit_done(True)
    return 0




def cmd_extract_easyroms(args: argparse.Namespace) -> int:
    device = _resolve_device_or_report(args)
    if device is None or _refuse_non_arkos_card(device, EXTRACT_EASYROMS):
        return 1

    base_dir = Path(args.output_dir) if args.output_dir else None
    dest_dir = archives.new_archive_path(EASYROMS_LABEL, base_dir=base_dir)

    emit_log(f"Extraction d'EASYROMS de {device.display} vers {dest_dir}")

    def on_progress(event: ProgressEvent) -> None:
        emit_progress(event.done, event.total, event.speed)

    try:
        copied = extract_easyroms(
            device, str(dest_dir), on_progress=on_progress, should_cancel=_make_should_cancel(args)
        )
    except OperationCancelled as exc:
        emit_error("CANCELLED", f"Extraction annulée après {exc.done} octets")
        emit_done(False)
        return 1
    except PartitionNotFound as exc:
        emit_error("PARTITION_NOT_FOUND", str(exc))
        return 1
    except PartitionNotMounted as exc:
        emit_error("PARTITION_NOT_MOUNTED", str(exc))
        return 1
    except MountpointNotWritable as exc:
        emit_error("MOUNTPOINT_NOT_WRITABLE", str(exc))
        return 1
    except (OSError, subprocess.CalledProcessError) as exc:
        emit_error("IO_ERROR", str(exc))
        return 1

    emit_log(f"{copied} octets copiés dans {dest_dir}")
    emit_done(True)
    return 0


def cmd_identify(args: argparse.Namespace) -> int:
    """Lance `identify_from_boot_directory` sur un dossier local -- sans
    carte physique, sans montage, aucune commande système. Pensé pour
    valider le parseur DTB et la future table de correspondance sur des
    variantes de console fournies par d'autres utilisateurs (un dossier
    de `.dtb` reçu par e-mail, une archive déjà extraite...), pas
    seulement sur la propre carte du développeur.

    Avec `--progress-file` (worker élevé, Windows : BOOT EFI lisible
    seulement en administrateur, `gui/elevate.py::run_elevated_identify`),
    le résultat part en un événement `identify_result` dans ce fichier."""
    result = identify_from_boot_directory(args.boot_dir)
    progress_file = _open_progress_file(args)
    if progress_file is not None:
        try:
            emit_identify_result(result_to_dict(result))
            emit_done(True)
        finally:
            progress_file.close()
        return 0

    print(f"Dossier examiné : {result.scanned_directory}")
    if result.examined_files:
        print(f"Fichiers .dtb trouvés ({len(result.examined_files)}) :")
        for path in result.examined_files:
            print(f"  {path}")
    else:
        print("Aucun fichier .dtb trouvé.")

    if result.is_clone:
        print("Console clone détectée (nom de .dtb, critère validé par l'outil officiel ArkOS) : "
              "les systèmes prévus pour la R36S standard peuvent ne pas démarrer sur ce matériel ; "
              "dArkOS et EmuELEC annoncent prendre en charge ces consoles, "
              "EmuELEC a été vérifié sur un clone réel.")

    if result.info is not None:
        print(f"Carte identifiée : {result.info.board_compatible}")
        print(f"Écran : {result.info.panel_compatible or '(non trouvé)'}")
        if result.info.timings:
            print("Timings :")
            for key, value in result.info.timings.items():
                print(f"  {key} = {value}")
        return 0

    print(f"Échec de l'identification : {result.failure_reason.value}")
    return 1


def cmd_assign_letter(args: argparse.Namespace) -> int:
    """Lettre de lecteur pour la partition de jeux qui n'en a pas (Windows,
    `partitions/drive_letter.py`). N'écrit rien sur la carte : pas de
    confirmation. Résultat dans un événement `drive_letter_result`."""
    progress_file = _open_progress_file(args)
    try:
        device = _resolve_device_or_report(args)
        if device is None:
            return 1
        try:
            assigned = drive_letter.assign_games_drive_letters(device.path)
        except (OSError, ValueError) as exc:
            emit_error("IO_ERROR", str(exc))
            return 1
        for item in assigned:
            emit_log(
                f"Espace de jeux : système de fichiers {item.filesystem or 'inconnu'}, "
                f"NoDefaultDriveLetter={item.no_default_drive_letter}"
            )
            if item.letter:
                emit_log(f"L'espace de jeux de ta carte est disponible sous {item.letter}: dans l'Explorateur.")
            else:
                emit_log("Windows n'a donné aucune lettre à l'espace de jeux de ta carte.", level="warning")
        emit_drive_letter_result([item.to_dict() for item in assigned])
        return 0
    finally:
        if progress_file is not None:
            progress_file.close()


def cmd_install_unisoc_drivers(args: argparse.Namespace) -> int:
    """Pilotes USB UniSoc depuis le zip d'outils d'une procédure
    (`consoles_diverses/procedures/pilotes.py`, Windows, élevé). Le worker
    revérifie lui-même la SHA-256 du zip avant d'en lancer quoi que ce
    soit. Aucune écriture sur une carte : pas de confirmation."""
    progress_file = _open_progress_file(args)
    try:
        if platform.system() != "Windows":
            emit_error("UNSUPPORTED_OS", "Pilotes UniSoc : Windows uniquement.")
            return 1
        from r36s_studio.consoles_diverses.procedures import pilotes

        try:
            resultat = pilotes.installer(Path(args.zip), args.sha256)
        except pilotes.PilotesErreur as exc:
            code = "DRIVERS_CHECKSUM" if exc.code == "empreinte" else "DRIVERS_INSTALL_FAILED"
            emit_error(code, str(exc))
            return 1
        except (OSError, ValueError) as exc:
            emit_error("DRIVERS_INSTALL_FAILED", str(exc))
            return 1
        emit_log(f"Pilotes UniSoc : pnputil a rendu {resultat.code_retour}, installés : {resultat.installes}")
        emit_drivers_result(pilotes.resultat_vers_dict(resultat))
        return 0
    finally:
        if progress_file is not None:
            progress_file.close()


def cmd_boot_sets(args: argparse.Namespace) -> int:
    """Jeux de fichiers de rechange du BOOT (`partitions/boot_sets.py`) :
    liste par défaut, `--apply ID`, `--restore` ou `--import DOSSIER`
    (fichiers d'écran de l'ordinateur, `partitions/screen_backup.py`). Le résultat (état de la
    carte + jeux) part en un événement `boot_sets_result`. La confirmation
    avant d'écrire est côté GUI, comme pour `copy-games`."""
    progress_file = _open_progress_file(args)
    try:
        return _run_boot_sets(args)
    finally:
        if progress_file is not None:
            progress_file.close()


def _run_boot_sets(args: argparse.Namespace) -> int:
    device = _resolve_device_or_report(args)
    if device is None:
        return 1
    try:
        partition = locate_mounted(device.path, BOOT_LABEL)
    except PartitionNotFound as exc:
        emit_error("PARTITION_NOT_FOUND", str(exc))
        return 1
    except PartitionNotMounted as exc:
        emit_error("PARTITION_NOT_MOUNTED", str(exc))
        return 1
    except (OSError, subprocess.CalledProcessError) as exc:
        emit_error("IO_ERROR", str(exc))
        return 1

    root = partition.mountpoint
    placed: List[str] = []
    try:
        if args.apply:
            emit_log(f"Essai du jeu « {args.apply} » sur le BOOT de {device.display}")
            boot_sets.apply_set(root, args.apply)
        elif args.restore:
            emit_log(f"Retour aux fichiers d'origine du BOOT de {device.display}")
            boot_sets.restore_original(root)
        elif args.import_dir:
            emit_log(f"Fichiers d'écran de {args.import_dir} posés sur le BOOT de {device.display}")
            if not screen_backup.has_screen_files(args.import_dir):
                emit_error("IMPORT_NO_DTB", f"Aucun .dtb à la racine de {args.import_dir}")
                return 1
            names = screen_backup.install_original_screen(args.import_dir, root)
            if names is None:
                emit_error("IMPORT_UNSUPPORTED", f"Aucun .dtb à la racine du BOOT de {device.display}")
                return 1
            placed = screen_backup.placement_lines(args.import_dir, names)
            for line in placed:
                emit_log(line)
        result = boot_sets.describe(root)
        if placed:
            result["placed"] = placed  # journal de la fenêtre : les lignes du worker élevé n'y vont pas
    except (boot_sets.UnknownBootSet, boot_sets.OriginalsMissing) as exc:
        emit_error("SOURCE_NOT_FOUND", str(exc))
        return 1
    except (OSError, ValueError) as exc:
        emit_error("IO_ERROR", str(exc))
        return 1
    finally:
        unmount_forced(partition)

    emit_boot_sets_result(result)
    emit_done(True)
    return 0


def cmd_doublons_verify_journal(args: argparse.Namespace) -> int:
    """Signalé explicitement : « donne-moi une commande pour comparer le
    journal avec ce qui existe réellement à la source et à destination,
    pour vérifier qu'aucun fichier n'a été perdu » -- lecture seule,
    aucun périphérique, aucune élévation (`doublons/journal_check.py`,
    même principe d'autonomie que le reste du package)."""
    report = verify_journal(args.destination)

    if not report.entries:
        print(f"Aucune entrée de journal trouvée dans « {report.destination} ».")
        return 0

    counts = {"MOVED": 0, "RESTORED": 0, "LOST": 0, "DUPLICATED": 0}
    for entry in report.entries:
        counts[entry.status] += 1

    print(f"Journal de « {report.destination} » : {len(report.entries)} entrée(s).")
    print(f"  Déplacés (normal)      : {counts['MOVED']}")
    print(f"  Restaurés (annulation) : {counts['RESTORED']}")
    print(f"  Perdus                 : {counts['LOST']}")
    print(f"  En double (source+dest): {counts['DUPLICATED']}")

    if report.lost:
        print("\nFichiers perdus (absents à la fois de la source et de la destination) :")
        for entry in report.lost:
            print(f"  - source      : {entry.source}")
            print(f"    destination : {entry.destination}")
            print(f"    déplacé le  : {entry.moved_at}")

    if report.duplicated:
        print("\nFichiers présents des deux côtés (source ET destination, à nettoyer à la main) :")
        for entry in report.duplicated:
            print(f"  - {entry.source}")
            print(f"    {entry.destination}")

    if report.ok:
        print("\nAucun fichier perdu.")
        return 0
    print(f"\n{len(report.lost)} fichier(s) perdu(s) -- voir la liste ci-dessus.")
    return 1


def cmd_eject(args: argparse.Namespace) -> int:
    """Bug corrigé, confirmé sur du vrai matériel : sur Windows, ouvrir
    `\\\\.\\PhysicalDriveN` pour `IOCTL_STORAGE_EJECT_MEDIA` (`partitions/
    eject.py::_windows_eject` -> `imaging/winlock.py::eject_media`) exige
    l'élévation, exactement comme l'écriture brute (§4.3) -- mais cette
    commande tournait jusqu'ici uniquement dans le processus GUI, à
    privilèges normaux (`ERROR_ACCESS_DENIED`, erreur 5). `--worker`/
    `--progress-file`/`--cancel-file` (`_add_worker_args`, ci-dessous) la
    rendent utilisable par `gui.worker_runner.WorkerRunner` comme `backup`/
    `flash` -- la GUI ne l'appelle donc plus jamais directement, seulement
    via un worker élevé (`gui/main_window.py::_start_eject`)."""
    progress_file = _open_progress_file(args)
    try:
        device = _resolve_device_or_report(args)
        if device is None:
            return 1

        emit_log(f"Éjection de {device.display}")

        try:
            eject_device(device.path)
        except NotImplementedError as exc:
            emit_error("UNSUPPORTED_OS", str(exc))
            return 1
        except (OSError, subprocess.CalledProcessError) as exc:
            # Code dédié (déjà utilisé côté GUI pour un échec local avant ce
            # correctif, `friendly_error_message("EJECT_FAILED")`) plutôt
            # que le générique IO_ERROR -- son message (« ferme les
            # fichiers ouverts... ou retire-la manuellement ») est plus
            # précis pour ce cas précis qu'un renvoi vers « vérifie que la
            # carte est branchée ».
            emit_error("EJECT_FAILED", str(exc))
            return 1

        emit_log(f"{device.display} peut maintenant être retirée en toute sécurité.")
        emit_done(True)
        return 0
    finally:
        if progress_file is not None:
            progress_file.close()


def cmd_gui(args: argparse.Namespace) -> int:
    from r36s_studio.gui.app import run

    return run()


def _add_worker_args(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    subparser.add_argument("--progress-file", help=argparse.SUPPRESS)
    subparser.add_argument("--cancel-file", help=argparse.SUPPRESS)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="r36s_studio")
    # Quitte aussitôt (test de fumée de l'installeur, release.yml).
    parser.add_argument("--version", action="version", version=f"R36S Studio {APP_VERSION}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="Liste les cartes SD détectées")
    list_parser.add_argument(
        "--max-size",
        type=int,
        default=DEFAULT_MAX_SIZE_BYTES,
        help="Taille maximale acceptée en octets (défaut : 1 To)",
    )
    _add_dev_args(list_parser)
    list_parser.set_defaults(func=cmd_list)

    backup_parser = subparsers.add_parser(
        "backup", help="Sauvegarde une carte SD (lecture seule) vers un fichier image"
    )
    backup_parser.add_argument(
        "--device", required=True, help="Chemin du périphérique à sauvegarder (voir `list`)"
    )
    backup_parser.add_argument(
        "--output", help="Fichier image de destination (requis sauf avec --estimate-only)"
    )
    backup_parser.add_argument(
        "--system-only",
        action="store_true",
        help=(
            "Ne sauvegarde que les partitions système, jusqu'à la fin de la dernière "
            "partition avant la partition de jeux (EASYROMS ou STORAGE) -- exclut les "
            "jeux, typiquement 8-9 Go au lieu de 100 Go sur une carte R36S d'origine"
        ),
    )
    backup_parser.add_argument(
        "--estimate-only",
        action="store_true",
        help=(
            "N'écrit rien : calcule et affiche seulement la taille estimée -- repli "
            "élevé pour --system-only quand l'estimation non élevée échoue (§4.3)"
        ),
    )
    backup_parser.add_argument(
        "--max-size",
        type=int,
        default=DEFAULT_MAX_SIZE_BYTES,
        help="Taille maximale acceptée en octets (défaut : 1 To)",
    )
    backup_parser.add_argument(
        "--eject-after",
        action="store_true",
        help=(
            "Éjecte la carte source automatiquement après la sauvegarde, dans ce même "
            "worker déjà élevé (§5 mode assisté, parcours de clonage) -- évite une "
            "seconde invite d'élévation dédiée juste pour l'éjection. Contrairement au "
            "`--eject-after` de `flash` (best-effort, ne fait jamais échouer l'opération), "
            "le résultat est rapporté séparément (événement `eject_result`) sans jamais "
            "faire échouer la sauvegarde elle-même, déjà réussie à ce stade"
        ),
    )
    backup_parser.add_argument(
        "--no-source-verify",
        action="store_true",
        help=(
            "Ne relit pas la source après la copie (double lecture, activée par défaut, "
            "`config.json::verify_backup_source`) -- deux fois plus rapide, mais une carte "
            "qui renvoie des données fausses sans erreur ne sera pas détectée"
        ),
    )
    backup_parser.add_argument(
        "--stall-timeout",
        type=_positive_seconds,
        default=DEFAULT_STALL_TIMEOUT_SECONDS,
        help=(
            "Abandonne si la carte source ne renvoie plus aucune donnée pendant ce nombre "
            f"de secondes (défaut : {DEFAULT_STALL_TIMEOUT_SECONDS}, "
            "`config.json::source_stall_timeout_seconds`)"
        ),
    )
    _add_worker_args(backup_parser)
    _add_dev_args(backup_parser)
    backup_parser.set_defaults(func=cmd_backup)

    flash_parser = subparsers.add_parser(
        "flash",
        help="Écrit une image (.img, .img.gz, .img.xz) sur une carte SD, avec confirmation et vérification SHA-256",
    )
    flash_parser.add_argument(
        "--image", required=True, help="Fichier image source (.img, .img.gz, .img.xz)"
    )
    flash_parser.add_argument(
        "--device", required=True, help="Chemin du périphérique cible (voir `list`)"
    )
    flash_parser.add_argument(
        "--max-size",
        type=int,
        default=DEFAULT_MAX_SIZE_BYTES,
        help="Taille maximale acceptée en octets (défaut : 1 To)",
    )
    flash_parser.add_argument(
        "--eject-after",
        action="store_true",
        help=(
            "Éjecte la carte automatiquement après l'écriture et la vérification (§4.6 -- "
            "au moins une partition de tout firmware du catalogue est illisible pour "
            "Windows, qui propose sinon de la formater)"
        ),
    )
    flash_parser.add_argument(
        "--allow-unstable",
        action="store_true",
        help=(
            "Autorise l'écriture d'une image .img.instable (sauvegarde d'une carte source "
            "instable, non fiable) -- mode expert seulement, après confirmation explicite"
        ),
    )
    flash_parser.add_argument(
        "--rocknix-r36s-panels",
        metavar="DOSSIER",
        help=(
            "Carte ROCKNIX pour une R36S : règle extlinux.conf et pose le fichier d'écran, "
            "pris dans ce dossier (fichiers déjà téléchargés et vérifiés)"
        ),
    )
    flash_parser.add_argument(
        "--original-screen",
        metavar="DOSSIER",
        help=(
            "Fichiers d'écran de la carte d'origine (mis de côté avant le flash) : "
            "posés dans ecran-d-origine/ du BOOT flashé, renommés comme ceux du firmware écrit"
        ),
    )
    flash_parser.add_argument(
        "--copy-after-flash",
        nargs=3,
        action="append",
        metavar=("PARTITION", "SOURCE", "DESTINATION"),
        help=(
            "Après l'écriture, copie SOURCE vers DESTINATION à l'intérieur de la partition "
            "PARTITION de la carte (chemins relatifs ; répétable) -- ex. ROCKNIX "
            "device_trees/sun50i-h700-anbernic-rg40xx-v.dtb dtb.img"
        ),
    )
    flash_parser.add_argument(
        "--rocknix-panel",
        default=DEFAULT_PANEL,
        choices=[name for name, _ in PANELS],
        help="Écran à poser en premier (défaut : %(default)s)",
    )
    _add_worker_args(flash_parser)
    _add_dev_args(flash_parser)
    flash_parser.set_defaults(func=cmd_flash)

    reset_card_parser = subparsers.add_parser(
        "reset-card",
        help=(
            "Efface toute la table de partitions et recrée une seule partition exFAT "
            "occupant toute la carte -- pour une carte laissée en plusieurs partitions "
            "illisibles après des essais de firmware"
        ),
    )
    reset_card_parser.add_argument(
        "--device", required=True, help="Chemin du périphérique cible (voir `list`)"
    )
    reset_card_parser.add_argument(
        "--label",
        default=DEFAULT_RESET_LABEL,
        help=f"Étiquette du volume créé (défaut : {DEFAULT_RESET_LABEL})",
    )
    reset_card_parser.add_argument(
        "--filesystem",
        choices=["exfat", "fat32"],
        default="exfat",
        help=(
            "Système de fichiers du volume créé (défaut : exfat) -- fat32 quand le "
            "système de la console l'exige (ex. consoles anciennes sans exFAT)"
        ),
    )
    reset_card_parser.add_argument(
        "--no-eject",
        action="store_true",
        help="Laisse la carte branchée à la fin (des fichiers vont y être copiés)",
    )
    reset_card_parser.add_argument(
        "--max-size",
        type=int,
        default=DEFAULT_MAX_SIZE_BYTES,
        help="Taille maximale acceptée en octets (défaut : 1 To)",
    )
    _add_worker_args(reset_card_parser)
    _add_dev_args(reset_card_parser)
    reset_card_parser.set_defaults(func=cmd_reset_card)

    clone_sf3000_parser = subparsers.add_parser(
        "clone-sf3000",
        help=(
            "Carte SF3000 : un seul espace exFAT sur toute la carte, puis copie des fichiers "
            "de l'image un par un (Windows, macOS), avec confirmation et vérification SHA-256"
        ),
    )
    clone_sf3000_parser.add_argument("--image", required=True, help="Image .img d'une carte SF3000")
    clone_sf3000_parser.add_argument(
        "--device", required=True, help="Chemin du périphérique cible (voir `list`)"
    )
    clone_sf3000_parser.add_argument(
        "--no-verify",
        action="store_true",
        help="Ne relit pas chaque fichier après la copie (plus rapide, déconseillé)",
    )
    clone_sf3000_parser.add_argument(
        "--eject-after", action="store_true", help="Éjecte la carte à la fin"
    )
    clone_sf3000_parser.add_argument(
        "--max-size",
        type=int,
        default=DEFAULT_MAX_SIZE_BYTES,
        help="Taille maximale acceptée en octets (défaut : 1 To)",
    )
    _add_worker_args(clone_sf3000_parser)
    _add_dev_args(clone_sf3000_parser)
    clone_sf3000_parser.set_defaults(func=cmd_clone_sf3000)


    copy_games_parser = subparsers.add_parser(
        "copy-games", help="Copie un dossier de jeux vers la partition EASYROMS de la carte"
    )
    copy_games_parser.add_argument(
        "--device", required=True, help="Chemin du périphérique cible (voir `list`)"
    )
    copy_games_parser.add_argument(
        "--games-source", required=True, help="Dossier de jeux à copier"
    )
    copy_games_parser.add_argument(
        "--max-size",
        type=int,
        default=DEFAULT_MAX_SIZE_BYTES,
        help="Taille maximale acceptée en octets (défaut : 1 To)",
    )
    copy_games_parser.add_argument("--cancel-file", help=argparse.SUPPRESS)
    _add_dev_args(copy_games_parser)
    copy_games_parser.set_defaults(func=cmd_copy_games)


    extract_easyroms_parser = subparsers.add_parser(
        "extract-easyroms",
        help="Copie la partition EASYROMS de la carte source vers un dossier horodaté de l'ordinateur",
    )
    extract_easyroms_parser.add_argument(
        "--device", required=True, help="Chemin du périphérique source (voir `list`)"
    )
    extract_easyroms_parser.add_argument(
        "--output-dir",
        help="Dossier où créer l'archive horodatée (défaut : ~/R36S Studio)",
    )
    extract_easyroms_parser.add_argument(
        "--max-size",
        type=int,
        default=DEFAULT_MAX_SIZE_BYTES,
        help="Taille maximale acceptée en octets (défaut : 1 To)",
    )
    extract_easyroms_parser.add_argument("--cancel-file", help=argparse.SUPPRESS)
    _add_dev_args(extract_easyroms_parser)
    extract_easyroms_parser.set_defaults(func=cmd_extract_easyroms)

    identify_parser = subparsers.add_parser(
        "identify",
        help="Teste le module d'identification (§4.5) sur un dossier local de .dtb, sans carte physique",
    )
    identify_parser.add_argument(
        "--boot-dir",
        required=True,
        help="Dossier contenant des .dtb à analyser (BOOT déjà extrait, ou fourni par un autre utilisateur)",
    )
    _add_worker_args(identify_parser)
    identify_parser.set_defaults(func=cmd_identify)

    boot_sets_parser = subparsers.add_parser(
        "boot-sets",
        help="Liste, applique ou annule un jeu de fichiers de rechange du BOOT (écran...)",
    )
    boot_sets_parser.add_argument("--device", required=True, help="Chemin du périphérique (voir `list`)")
    boot_sets_action = boot_sets_parser.add_mutually_exclusive_group()
    boot_sets_action.add_argument("--apply", metavar="ID", help="Jeu à appliquer (identifiant donné par la liste)")
    boot_sets_action.add_argument("--restore", action="store_true", help="Remet les fichiers d'origine")
    boot_sets_action.add_argument(
        "--import",
        dest="import_dir",
        metavar="DOSSIER",
        help="Pose les .dtb de ce dossier dans ecran-d-origine/, renommés comme ceux du firmware",
    )
    boot_sets_parser.add_argument(
        "--max-size",
        type=int,
        default=DEFAULT_MAX_SIZE_BYTES,
        help="Taille maximale acceptée en octets (défaut : 1 To)",
    )
    _add_worker_args(boot_sets_parser)
    _add_dev_args(boot_sets_parser)
    boot_sets_parser.set_defaults(func=cmd_boot_sets)

    assign_letter_parser = subparsers.add_parser(
        "assign-letter",
        help="Donne une lettre de lecteur à la partition de jeux qui n'en a pas (Windows)",
    )
    assign_letter_parser.add_argument("--device", required=True, help="Chemin du périphérique (voir `list`)")
    assign_letter_parser.add_argument(
        "--max-size",
        type=int,
        default=DEFAULT_MAX_SIZE_BYTES,
        help="Taille maximale acceptée en octets (défaut : 1 To)",
    )
    _add_worker_args(assign_letter_parser)
    _add_dev_args(assign_letter_parser)
    assign_letter_parser.set_defaults(func=cmd_assign_letter)

    drivers_parser = subparsers.add_parser(
        "install-unisoc-drivers",
        help="Installe les pilotes USB UniSoc depuis le zip d'outils d'une console (Windows, administrateur)",
    )
    drivers_parser.add_argument("--zip", required=True, help="Zip d'outils Unisoc (ex. UnisocTools_RG_ROTATE.zip)")
    drivers_parser.add_argument("--sha256", required=True, help="SHA-256 attendue du zip")
    _add_worker_args(drivers_parser)
    drivers_parser.set_defaults(func=cmd_install_unisoc_drivers)

    doublons_verify_journal_parser = subparsers.add_parser(
        "doublons-verify-journal",
        help="Compare le journal d'un déplacement de doublons à l'état réel du disque (source/destination)",
    )
    doublons_verify_journal_parser.add_argument(
        "--destination",
        required=True,
        help="Dossier de destination du déplacement (celui qui contient journal.json)",
    )
    doublons_verify_journal_parser.set_defaults(func=cmd_doublons_verify_journal)

    eject_parser = subparsers.add_parser(
        "eject", help="Démonte toutes les partitions de la carte et l'éjecte"
    )
    eject_parser.add_argument("--device", required=True, help="Chemin du périphérique à éjecter (voir `list`)")
    eject_parser.add_argument(
        "--max-size",
        type=int,
        default=DEFAULT_MAX_SIZE_BYTES,
        help="Taille maximale acceptée en octets (défaut : 1 To)",
    )
    _add_worker_args(eject_parser)
    _add_dev_args(eject_parser)
    eject_parser.set_defaults(func=cmd_eject)

    gui_parser = subparsers.add_parser("gui", help="Lance l'assistant graphique (PySide6)")
    gui_parser.set_defaults(func=cmd_gui)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """`argv` à `None` retombe sur `sys.argv[1:]`, comme d'habitude. Dans
    les deux cas, une liste vide (aucune sous-commande) lance la GUI plutôt
    que de laisser `argparse` exiger une sous-commande. Nécessaire pour le
    binaire empaqueté (§6/§7, `packaging/entry.py`) : un double-clic depuis
    le Finder invoque l'exécutable sans le moindre argument, et une erreur
    argparse sur stderr ne serait jamais vue (aucune console visible) —
    l'appli semblerait juste ne rien faire. N'affecte aucun usage CLI
    existant, qui passe toujours une sous-commande explicite."""
    effective_argv = sys.argv[1:] if argv is None else argv
    if not effective_argv:
        effective_argv = ["gui"]
    parser = build_parser()
    args = parser.parse_args(effective_argv)
    code = args.func(args)
    if getattr(args, "worker", False) and has_stuck_reads():
        # Carte qui ne répond plus (`SOURCE_NOT_RESPONDING`) : le thread de
        # lecture peut rester coincé dans le noyau (`ReadFile` Windows) et
        # ne jamais rendre la main. Événements finaux déjà écrits et
        # fichier de progression refermé (`finally` des commandes) : on
        # quitte sans la finalisation de l'interpréteur, qui pourrait
        # attendre ce thread ou le verrou de son flux.
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
