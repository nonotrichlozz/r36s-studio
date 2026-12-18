# Copyright (c) 2026 Arétro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Exécute les jobs d'extraction/injection (`partitions/jobs.py`) sur un
thread Qt séparé, plutôt que via le worker élevé de `worker_runner.py`.

Contrairement à `backup`/`flash` (§3), ces jobs écrivent sur une partition
déjà montée par le système (ou sur un dossier de l'ordinateur, pour
l'extraction) — jamais sur le périphérique brut —, et ne nécessitent donc
aucune élévation de privilèges (voir `__main__.py`, qui ne leur donne
d'ailleurs ni `--worker` ni `--progress-file`). Pas de frontière de
privilège à franchir : on les appelle directement, dans ce process, sur un
`QThread` pour ne pas geler l'interface pendant la copie."""

from __future__ import annotations

import hashlib
import platform
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QThread, Signal

from r36s_studio import update_check
from r36s_studio.devices import Device
from r36s_studio.identify import IdentifyFailureReason, IdentifyResult, identify_from_boot_directory
from r36s_studio.identify.rocknix import (
    ChecksumMismatchError,
    DownloadCancelledError,
    RocknixAsset,
    RocknixAssetNotFoundError,
    RocknixReleaseError,
    default_firmware_downloads_dir,
    download_asset,
    resolve_latest_r36s_assets,
)
from r36s_studio.identify import archr_update, rocknix_r36s
from r36s_studio.imaging import archive_7z
from r36s_studio.imaging.copy import PROGRESS_INTERVAL, OperationCancelled, ProgressEvent
from r36s_studio.imaging.system_backup import GamesPartitionNotFound, estimate_system_backup_size_unprivileged
from r36s_studio.partitions import (
    BOOT_LABEL,
    EASYROMS_LABEL,
    MacosNtfsWriteUnsupported,
    MountpointNotWritable,
    PartitionNotFound,
    PartitionNotMounted,
    copy_games,
    extract_easyroms,
    locate_mounted,
    unmount_forced,
)
from r36s_studio.partitions import archives, drive_letter, screen_backup
from r36s_studio.safety.card_fingerprint import compute_boot_fingerprint, fingerprint_of_boot_dir

from .strings import tr


class PartitionJobRunner(QThread):
    """`mode` : "extract_easyroms" ou "copy_games" (§4.4/§4.6, extraction
    et copie des jeux). Émet les mêmes
    signaux que `WorkerRunner` pour la progression/l'erreur/la fin (pas de
    `log` : ces jobs n'émettent pas d'événements `emit_log`, contrairement
    au CLI `backup`/`flash`), pour que `main_window.py` puisse réutiliser
    `ExecuteScreen`/`ResultScreen` sans distinction."""

    # "qint64", pas "int" -- voir la note équivalente dans worker_runner.py :
    # un `int` C++ (32 bits, ~2,1 milliards max) déborde silencieusement dès
    # qu'une carte dépasse ~2 Go.
    progress = Signal("qint64", "qint64", float)  # done, total, speed
    error = Signal(str, str)  # code, msg
    finished_job = Signal(bool)  # ok -- nom distinct de QThread.finished

    def __init__(self, mode: str, device: Device, source_path: str, parent=None):
        super().__init__(parent)
        self._mode = mode
        self._device = device
        self._source_path = source_path
        self._cancelled = False

    def cancel(self) -> None:
        """Coopératif, comme `WorkerRunner.cancel()` : le job s'arrête
        proprement à la prochaine itération de sa boucle de copie."""
        self._cancelled = True

    def run(self) -> None:
        def on_progress(event: ProgressEvent) -> None:
            self.progress.emit(event.done, event.total, event.speed)

        def should_cancel() -> bool:
            return self._cancelled

        # Résolu ici, pas mémorisé en `__init__` ou dans un dict de module :
        # une résolution précoce capturerait la fonction d'origine avant
        # qu'un test ne puisse la patcher via
        # `r36s_studio.gui.partition_runner.copy_games`/etc.
        jobs = {
            "extract_easyroms": extract_easyroms,
            "copy_games": copy_games,
        }
        job = jobs[self._mode]

        try:
            job(self._device, self._source_path, on_progress=on_progress, should_cancel=should_cancel)
        except OperationCancelled as exc:
            self.error.emit("CANCELLED", tr("cancelled_after_bytes", done=exc.done))
            self.finished_job.emit(False)
            return
        except MacosNtfsWriteUnsupported as exc:
            self.error.emit("EASYROMS_NTFS_MACOS", str(exc))
            self.finished_job.emit(False)
            return
        except PartitionNotFound as exc:
            self.error.emit("PARTITION_NOT_FOUND", str(exc))
            self.finished_job.emit(False)
            return
        except PartitionNotMounted as exc:
            self.error.emit("PARTITION_NOT_MOUNTED", str(exc))
            self.finished_job.emit(False)
            return
        except MountpointNotWritable as exc:
            self.error.emit("MOUNTPOINT_NOT_WRITABLE", str(exc))
            self.finished_job.emit(False)
            return
        except OSError as exc:
            self.error.emit("IO_ERROR", str(exc))
            self.finished_job.emit(False)
            return

        self.finished_job.emit(True)


class WizardFingerprintRunner(QThread):
    """Empreinte de contenu de la carte (§5 mode assisté, garde-fou des
    étapes 1/3 du parcours de clonage, `safety/card_fingerprint.py`), sur
    un thread séparé -- `compute_boot_fingerprint` peut monter la
    partition BOOT et bloquer jusqu'à `MOUNT_WAIT_SECONDS` (§4.4). Geler
    l'interface pendant ce montage se lit comme un plantage, constaté en
    usage réel -- c'est tout le correctif : ne plus jamais appeler
    `compute_boot_fingerprint` directement sur le thread Qt principal."""

    finished_fingerprint = Signal(object)  # Optional[str]

    def __init__(self, device_path: str, parent=None):
        super().__init__(parent)
        self._device_path = device_path

    def run(self) -> None:
        self.finished_fingerprint.emit(compute_boot_fingerprint(self._device_path))


class RocknixListRunner(QThread):
    """Recherche des variantes ROCKNIX disponibles pour la R36S (§5, étape
    de flash) -- sur un thread séparé comme les autres runners de ce
    module : un aller-retour réseau bloquant sur le thread Qt principal se
    lirait comme un gel de l'interface, même piège que le montage d'une
    partition (§4.4). Une vraie release ROCKNIX peut publier plusieurs
    images RK3326 à la fois (variantes `-a`/`-b`, dont la différence reste
    à élucider, CLAUDE.md) -- ce runner ne tranche jamais entre elles, il
    les remonte toutes à `MainWindow` pour que
    `screens.RocknixVariantDialog` propose un choix explicite."""

    finished_list = Signal(object)  # List[Tuple[RocknixAsset, Optional[str]]]
    error = Signal(str, str)  # code, msg

    def cancel(self) -> None:
        """Rien à interrompre proprement pendant un simple aller-retour à
        l'API GitHub (bien plus court qu'un téléchargement d'image) --
        présent uniquement pour que le bouton Annuler du journal de bord
        (§5) ne lève jamais d'exception s'il est cliqué pendant cette
        étape, plutôt que pour une vraie annulation coopérative."""

    def run(self) -> None:
        try:
            variants = resolve_latest_r36s_assets()
        except RocknixAssetNotFoundError as exc:
            self.error.emit("ROCKNIX_ASSET_NOT_FOUND", str(exc))
            self.finished_list.emit([])
            return
        except RocknixReleaseError as exc:
            self.error.emit("ROCKNIX_DOWNLOAD_FAILED", str(exc))
            self.finished_list.emit([])
            return
        self.finished_list.emit(variants)


class UpdateCheckRunner(QThread):
    """Vérification des mises à jour (`update_check.py`) hors du thread Qt
    principal. N'émet `update_available` que si une version plus récente
    existe ; sinon (à jour, hors ligne, erreur) ne dit rien."""

    update_available = Signal(str, str)  # tag, notes
    # Même Release, avec l'installeur Windows vérifiable
    # (`update_check.LatestRelease`) -- pour la mise à jour automatique.
    release_available = Signal(object)
    # Résultat de chaque recherche, pour le journal (2026-11-10 : une
    # recherche sans rien de neuf passait inaperçue ; 2026-11-14 : un échec
    # aussi) : ("nouvelle" | "a_jour", tag vu en ligne) ou ("erreur", raison).
    checked = Signal(str, str)

    def run(self) -> None:
        try:
            latest = update_check.fetch_latest_release()
        except Exception as exc:  # noqa: BLE001 -- hors ligne, quota API, JSON inattendu
            self.checked.emit("erreur", f"{type(exc).__name__}: {exc}")
            return
        if update_check.is_newer(latest.tag):
            self.checked.emit("nouvelle", latest.tag)
            self.update_available.emit(latest.tag, latest.notes)
            self.release_available.emit(latest)
        else:
            self.checked.emit("a_jour", latest.tag)


class UpdateDownloadRunner(QThread):
    """Téléchargement en arrière-plan de l'installeur de la nouvelle
    version (`update_check.download_installer`, taille + SHA-256
    vérifiées). Silencieux pour l'utilisateur en cas d'échec : le bouton
    « Nouvelle version disponible » reste, avec l'ancienne page."""

    downloaded = Signal(str)  # chemin de l'installeur vérifié
    failed = Signal(str)

    def __init__(self, release, parent=None):
        super().__init__(parent)
        self._release = release

    def run(self) -> None:
        try:
            path = update_check.download_installer(self._release)
        except update_check.InstallerDownloadError as exc:
            self.failed.emit(str(exc))
            return
        except Exception as exc:  # noqa: BLE001 -- jamais un échec muet (thread)
            self.failed.emit(f"erreur inattendue : {exc}")
            return
        self.downloaded.emit(str(path))


class RocknixDownloadRunner(QThread):
    """Téléchargement d'une variante ROCKNIX déjà choisie par l'utilisateur
    (`RocknixListRunner`/`screens.RocknixVariantDialog` ci-dessus) -- ce
    runner ne choisit plus rien lui-même, `asset`/`expected_sha256` sont
    fournis au constructeur. Contrairement à dArkOS, dont le bouton se
    contente d'ouvrir la page des releases dans le navigateur
    (`identify/releases.py`, images sur Mega/Google Drive/OneDrive),
    ROCKNIX publie ses images directement en assets GitHub
    (`identify/rocknix.py`) : ce runner télécharge l'image choisie avec
    progression réelle, et vérifie sa somme de contrôle si elle est
    connue. Sur un thread séparé comme les autres runners de ce module --
    un téléchargement dure largement plus qu'un aller-retour réseau
    instantané."""

    # Mêmes types Qt que `PartitionJobRunner`/`WorkerRunner` -- voir la
    # note équivalente sur le débordement d'un `int` 32 bits au-delà de
    # ~2 Go.
    progress = Signal("qint64", "qint64", float)  # done, total, speed
    error = Signal(str, str)  # code, msg
    finished_download = Signal(bool, str)  # ok, chemin téléchargé ("" si échec)

    reused = Signal(str)  # nom d'un fichier déjà présent et vérifié, pas retéléchargé

    def __init__(
        self,
        asset: RocknixAsset,
        expected_sha256: Optional[str] = None,
        parent=None,
        transform=None,
        reuse_existing: bool = False,
    ):
        super().__init__(parent)
        self._asset = asset
        self._expected_sha256 = expected_sha256
        self._transform = transform  # déchiffrement MEGA (`consoles_diverses/mega.py`)
        # Morceaux d'archive dArkOSen (2,7 Go) : un fichier déjà là, de la
        # taille annoncée et à la SHA-256 attendue, n'est pas retéléchargé
        # (nouvel essai après une décompression ratée...). Jamais sans somme.
        self._reuse_existing = reuse_existing
        self._cancelled = False

    def cancel(self) -> None:
        """Coopératif, comme `PartitionJobRunner.cancel()` : consulté par
        `download_asset` avant chaque bloc -- le bouton Annuler du journal
        de bord (§5) reste actif pendant un téléchargement, pas seulement
        pendant une écriture disque."""
        self._cancelled = True

    def run(self) -> None:
        start = time.monotonic()
        last_emit = start

        def on_progress(done: int, total: int) -> None:
            nonlocal last_emit
            now = time.monotonic()
            # Même limitation qu'`imaging/copy.py::copy_range` (règle §2
            # n°5) -- mais toujours le dernier événement, `done == total`,
            # pour que la barre de progression finisse bien à 100 %.
            if now - last_emit < PROGRESS_INTERVAL and done != total:
                return
            last_emit = now
            elapsed = now - start
            speed = done / elapsed if elapsed > 0 else 0.0
            self.progress.emit(done, total, speed)

        destination = default_firmware_downloads_dir() / self._asset.name
        if self._reuse_existing and self._existing_is_valid(destination):
            self.reused.emit(self._asset.name)
            self.finished_download.emit(True, str(destination))
            return
        try:
            download_asset(
                self._asset,
                destination,
                expected_sha256=self._expected_sha256,
                on_progress=on_progress,
                should_cancel=lambda: self._cancelled,
                transform=self._transform,
            )
        except DownloadCancelledError as exc:
            self.error.emit("CANCELLED", str(exc))
            self.finished_download.emit(False, "")
            return
        except ChecksumMismatchError as exc:
            self.error.emit("ROCKNIX_CHECKSUM_MISMATCH", str(exc))
            self.finished_download.emit(False, "")
            return
        except RocknixReleaseError as exc:
            self.error.emit("ROCKNIX_DOWNLOAD_FAILED", str(exc))
            self.finished_download.emit(False, "")
            return

        self.finished_download.emit(True, str(destination))

    def _existing_is_valid(self, destination: Path) -> bool:
        if not self._expected_sha256 or not self._asset.size_bytes:
            return False
        try:
            if not destination.is_file() or destination.stat().st_size != self._asset.size_bytes:
                return False
            digest = hashlib.sha256()
            with open(destination, "rb") as handle:
                while True:
                    if self._cancelled:
                        return False
                    block = handle.read(4 * 1024 * 1024)
                    if not block:
                        break
                    digest.update(block)
        except OSError:
            return False
        return digest.hexdigest() == self._expected_sha256.lower()


class ArchiveExtractRunner(QThread):
    """Décompression de l'image `.img` d'une archive 7-Zip (entière ou en
    morceaux, dArkOSen) avant la fenêtre Confirmation
    (`imaging/archive_7z.py`). Rien n'est écrit sur une carte ici ;
    annulation coopérative comme `RocknixDownloadRunner`."""

    progress = Signal("qint64", "qint64", float)  # done, total, speed
    error = Signal(str, str)  # code, msg
    finished_extract = Signal(bool, str)  # ok, chemin de l'image ("" si échec)

    def __init__(self, archive_path: str, parent=None):
        super().__init__(parent)
        self._archive_path = archive_path
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        start = time.monotonic()
        last_emit = start

        def on_progress(done: int, total: int) -> None:
            nonlocal last_emit
            now = time.monotonic()
            if now - last_emit < PROGRESS_INTERVAL and done != total:
                return
            last_emit = now
            elapsed = now - start
            self.progress.emit(done, total, done / elapsed if elapsed > 0 else 0.0)

        try:
            image = archive_7z.extract_image(
                self._archive_path,
                on_progress=on_progress,
                should_cancel=lambda: self._cancelled,
            )
        except archive_7z.ArchiveExtractCancelled as exc:
            self.error.emit("ARCHIVE_CANCELLED", str(exc))
            self.finished_extract.emit(False, "")
            return
        except archive_7z.ArchiveImageError as exc:
            self.error.emit(exc.code, str(exc))
            self.finished_extract.emit(False, "")
            return
        except Exception as exc:  # filet : jamais d'exception qui traverse le thread
            self.error.emit("ARCHIVE_CORRUPT", str(exc))
            self.finished_extract.emit(False, "")
            return
        self.finished_extract.emit(True, str(image))


class RocknixPanelDownloadRunner(QThread):
    """Fichiers d'écran R36S (`identify/rocknix_r36s.py`) téléchargés dans
    le cache avant la confirmation du flash -- quelques Ko, mais un appel
    réseau ne tourne jamais sur le thread Qt principal. Ne lève jamais :
    renvoie le nombre de fichiers disponibles (vérifiés) sur le total."""

    finished_panels = Signal(int, int)  # disponibles, total

    def run(self) -> None:
        cache = rocknix_r36s.panels_cache_dir()
        rocknix_r36s.download_missing_panels(cache)
        self.finished_panels.emit(len(rocknix_r36s.available_panels(cache)), len(rocknix_r36s.PANELS))

@dataclass
class SystemBackupEstimate:
    """Résultat de `SystemBackupEstimateRunner` -- trois issues possibles :
    `size_bytes` renseigné (succès, `error`/`needs_elevation` restent
    respectivement `None`/`False`) ; `error` (code du protocole, §3)
    accompagné de `detail`, le message brut de l'exception d'origine --
    bug corrigé : sans lui, une erreur à cette étape n'affichait que le
    message générique « Une erreur est survenue », sans aucune cause
    exploitable, contrairement à toute autre opération de l'appli (§5 :
    le détail brut suit toujours le message principal dans le journal) ;
    ou `needs_elevation=True` (§4.3, confirmé sur du vrai matériel :
    `list_partitions` -- non élevé -- n'a pas pu exposer la taille d'au
    moins une partition à sommer) -- l'appelant relance alors un calcul
    élevé plutôt que d'afficher une erreur, la carte n'étant pas en
    cause. `board_compatible` est un pur bonus, jamais requis pour un
    résultat par ailleurs réussi -- y compris avec `needs_elevation`,
    déjà tenté à ce stade pour ne pas le refaire après coup."""

    size_bytes: Optional[int] = None
    error: Optional[str] = None
    detail: Optional[str] = None
    board_compatible: Optional[str] = None
    needs_elevation: bool = False


class GamesDriveLetterRunner(QThread):
    """Partition de jeux sans lettre de lecteur (Windows, `partitions/
    drive_letter.py`) : détection sans élévation, puis `assign(device_path)`
    -- le worker élevé, fourni par `main_window.py` -- seulement s'il en
    manque une. `finished_letters(chemin, résultat)` : `None` si rien à
    faire, sinon la liste renvoyée par `assign` ou le texte de l'exception."""

    finished_letters = Signal(str, object)

    def __init__(self, device_path: str, assign: Callable[[str], object], parent=None):
        super().__init__(parent)
        self._device_path = device_path
        self._assign = assign

    def run(self) -> None:
        if not drive_letter.games_partition_missing_letter(self._device_path):
            self.finished_letters.emit(self._device_path, None)
            return
        self.finished_letters.emit(self._device_path, self._assign(self._device_path))


class ArchrUpdateResolveRunner(QThread):
    """Recherche du fichier de mise à jour hors ligne Arch R le plus récent
    (`identify/archr_update.py`, appel à l'API GitHub) hors du thread Qt.
    Ne lève jamais : repli figé quand l'API ne répond pas."""

    resolved = Signal(object)  # archr_update.ArchrUpdate

    def cancel(self) -> None:
        """Bouton Annuler du journal : la recherche dure au plus quelques
        secondes, le téléchargement qui suit est annulable."""

    def run(self) -> None:
        self.resolved.emit(archr_update.resolve_latest_update())


class ArchrUpdateCopyRunner(QThread):
    """Copie du fichier de mise à jour Arch R téléchargé dans `roms/update/`
    de la partition de jeux (`ARCHR_ROMS`), puis relecture et contrôle de
    la SHA-256 -- une copie de fichier sur une partition montée, sans
    élévation ni écriture brute (même principe que `PartitionJobRunner`)."""

    progress = Signal("qint64", "qint64", float)  # done, total, speed
    error = Signal(str, str)  # code, msg
    finished_copy = Signal(bool, str)  # ok, chemin sur la carte ("" si échec)
    games_partition = Signal(str)  # point de montage trouvé (journal)
    previous_updates = Signal(object)  # list[str] déjà dans roms/update/

    def __init__(self, device: Device, source_path: str, expected_sha256: str, parent=None):
        super().__init__(parent)
        self._device = device
        self._source_path = source_path
        self._expected_sha256 = expected_sha256
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            partition = locate_mounted(self._device.path, EASYROMS_LABEL)
        except PartitionNotFound as exc:
            self.error.emit("ARCHR_GAMES_PARTITION_MISSING", str(exc))
            self.finished_copy.emit(False, "")
            return
        except PartitionNotMounted as exc:
            self.error.emit("PARTITION_NOT_MOUNTED", str(exc))
            self.finished_copy.emit(False, "")
            return
        self.games_partition.emit(str(partition.mountpoint))
        self.previous_updates.emit(archr_update.updates_already_on_card(partition.mountpoint))
        try:
            copied = archr_update.copy_update_to_card(
                Path(self._source_path),
                partition.mountpoint,
                expected_sha256=self._expected_sha256,
                on_progress=lambda done, total, speed: self.progress.emit(done, total, speed),
                should_cancel=lambda: self._cancelled,
            )
        except archr_update.ArchrUpdateCancelled:
            self.error.emit("CANCELLED", "copie de la mise à jour annulée")
            self.finished_copy.emit(False, "")
            return
        except archr_update.ArchrUpdateNoSpace as exc:
            self.error.emit("ARCHR_UPDATE_NO_SPACE", str(exc))
            self.finished_copy.emit(False, "")
            return
        except archr_update.ArchrUpdateCopyMismatch as exc:
            self.error.emit("ARCHR_UPDATE_COPY_MISMATCH", str(exc))
            self.finished_copy.emit(False, "")
            return
        except OSError as exc:
            self.error.emit("IO_ERROR", str(exc))
            self.finished_copy.emit(False, "")
            return
        unmount_forced(partition)
        self.finished_copy.emit(True, str(copied))


class IdentifyRunner(QThread):
    """Tuile « Rechercher ma console » de l'accueil assisté (§5, refonte
    menu de tuiles) -- version non décorative de `_best_effort_board_
    compatible` ci-dessous : celle-ci avale toute exception (son résultat
    n'est qu'un bonus pour un nom de fichier suggéré), celle-ci doit au
    contraire remonter un vrai résultat -- succès ou échec -- à afficher.
    Sur un thread séparé comme les autres runners de ce module : monter le
    BOOT peut bloquer jusqu'à `MOUNT_WAIT_SECONDS` (`locate_mounted`)."""

    finished_identify = Signal(object)  # IdentifyResult

    def __init__(
        self,
        device_path: str,
        parent=None,
        elevated_identify: Optional[Callable[[str], IdentifyResult]] = None,
    ):
        """`elevated_identify(boot_dir)` : relecture avec élévation quand
        l'OS refuse l'accès au BOOT (`ACCESS_DENIED` -- Windows, partition
        EFI), fournie par `main_window.py` sur Windows uniquement ; `None`
        ailleurs, le refus est alors rapporté tel quel."""
        super().__init__(parent)
        self._device_path = device_path
        self._elevated_identify = elevated_identify

    def run(self) -> None:
        try:
            boot = locate_mounted(self._device_path, BOOT_LABEL)
        except (PartitionNotFound, PartitionNotMounted) as exc:
            # Carte sans BOOT lisible -- `IdentifyResultDialog` n'a alors
            # qu'un seul type d'entrée à gérer (un `IdentifyResult`,
            # succès ou échec confondus), jamais une exception à part.
            self.finished_identify.emit(
                IdentifyResult(failure_reason=IdentifyFailureReason.MOUNT_FAILED, detail=str(exc))
            )
            return
        try:
            result = identify_from_boot_directory(boot.mountpoint)
            if result.failure_reason == IdentifyFailureReason.ACCESS_DENIED and self._elevated_identify is not None:
                result = self._elevated_identify(boot.mountpoint)
        finally:
            unmount_forced(boot)
        self.finished_identify.emit(result)


def _best_effort_board_compatible(device_path: str) -> Optional[str]:
    """Identification de la console (pour suggérer un nom de fichier «
    quand il est connu », §4.3), purement décorative : n'importe quel
    échec (montage impossible, pas de `.dtb`, carte défaillante...) est
    avalé silencieusement plutôt que de faire échouer l'estimation."""
    try:
        boot = locate_mounted(device_path, BOOT_LABEL)
        if not boot.mountpoint:
            return None
        result = identify_from_boot_directory(boot.mountpoint)
        unmount_forced(boot)
        return result.info.board_compatible if result.info is not None else None
    except Exception:
        return None


class SystemBackupEstimateRunner(QThread):
    """Étape préalable à la sauvegarde système sans les jeux (§4.3) : sur
    un thread séparé comme les autres runners de ce module, puisque lire
    la table de partitions et, en best-effort, monter le BOOT pour
    l'identification peut bloquer (`locate_mounted`, jusqu'à `MOUNT_WAIT_
    SECONDS`) -- un gel de l'interface pendant ce calcul se lirait comme
    un plantage (même piège que `WizardIdentifyRunner`/`WizardFingerprint
    Runner`).

    Utilise `estimate_system_backup_size_unprivileged` -- jamais un accès
    brut au périphérique, confirmé exiger les droits administrateur sur
    macOS (`[Errno 13] Permission denied: '/dev/diskN'`) pour ce qui n'est
    qu'un calcul d'estimation avant de lancer l'opération réelle (celle-ci
    reste élevée via le worker, §3, comme `backup`/`flash`). Émet
    `needs_elevation=True` plutôt que de tenter elle-même un accès brut
    quand cette estimation légère ne suffit pas -- c'est `MainWindow`
    (pas ce thread) qui relance alors un calcul élevé, en réutilisant la
    session d'autorisation déjà partagée avec `WorkerRunner`."""

    finished_estimate = Signal(object)  # SystemBackupEstimate

    def __init__(self, device_path: str, parent=None):
        super().__init__(parent)
        self._device_path = device_path

    def run(self) -> None:
        try:
            size_bytes = estimate_system_backup_size_unprivileged(self._device_path)
        except GamesPartitionNotFound as exc:
            self.finished_estimate.emit(SystemBackupEstimate(error="GAMES_PARTITION_NOT_FOUND", detail=str(exc)))
            return
        except (OSError, subprocess.CalledProcessError) as exc:
            self.finished_estimate.emit(SystemBackupEstimate(error="IO_ERROR", detail=str(exc)))
            return

        board_compatible = _best_effort_board_compatible(self._device_path)

        if size_bytes is None:
            self.finished_estimate.emit(SystemBackupEstimate(needs_elevation=True, board_compatible=board_compatible))
            return

        self.finished_estimate.emit(SystemBackupEstimate(size_bytes=size_bytes, board_compatible=board_compatible))


class OriginalScreenSaveRunner(QThread):
    """Avant un flash : met de côté les fichiers d'écran du BOOT de la carte
    (`partitions/screen_backup.py`). Ne bloque jamais le flash : tout échec
    est rapporté (`"failed"`) et le flash continue."""

    finished_save = Signal(object, str, str)  # dossier | None, "saved"/"already"/"none"/"failed", détail

    def __init__(self, device_path: str, backups_dir: Optional[Path] = None, parent=None):
        super().__init__(parent)
        self._device_path = device_path
        self._backups_dir = backups_dir or archives.default_archives_dir() / screen_backup.BACKUPS_DIR_NAME

    def run(self) -> None:
        try:
            boot = locate_mounted(self._device_path, BOOT_LABEL)
        except (PartitionNotFound, PartitionNotMounted):
            self.finished_save.emit(None, "none", "")  # carte vierge ou sans BOOT
            return
        except Exception as exc:  # jamais bloquer le flash
            self.finished_save.emit(None, "failed", str(exc))
            return
        try:
            fingerprint = fingerprint_of_boot_dir(boot.mountpoint)
            if fingerprint is None:
                self.finished_save.emit(None, "failed", f"BOOT illisible : {boot.mountpoint}")
                return
            saved = screen_backup.save_original_screen(boot.mountpoint, self._backups_dir, fingerprint)
            if saved is None:
                self.finished_save.emit(None, "none", "")
            else:
                folder, created = saved
                self.finished_save.emit(folder, "saved" if created else "already", str(folder))
        except Exception as exc:
            self.finished_save.emit(None, "failed", str(exc))
        finally:
            unmount_forced(boot)

