# Copyright (c) 2026 Arétro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Installation de TreeFrogUI (dépôt tzubertowski/TreeFrogUI) sur la carte
SD d'une console HiChip au menu d'origine « cubegm », d'après `install.md`
du projet (relu le 2026-12-16) :

1. carte de base : la sauvegarde fournie pour le modèle, jamais le système
   d'usine (son, boutons, écran cassés sinon) -- formatage FAT32 puis
   contenu de la sauvegarde ;
2. `cubegm/`, `frogui/`, `roms/`, `MD/`, `ARCHIVE/` de la release copiés à la
   racine, en fusion (écrasement, rien d'autre supprimé) ;
3. contenu de `install_first/<modèle>/` à la racine, en écrasant : sans lui,
   la console ne démarre pas sur TreeFrogUI.

Mise à jour : `update.zip` copié tel quel à la racine, la console
l'applique (et le supprime) au démarrage.

Ni Qt ni élévation ici (règle d'isolation du paquet) : liste des cartes,
formatage et éjection sont fournis par `MainWindow` (`Services`). Réseau par
`opener` injectable : aucun test ne touche le réseau."""

from __future__ import annotations

import json
import os
import re
import shutil
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .procedures import telechargement as dl
from .telechargement import (
    API_RELEASE_LATEST,
    MAX_API_RESPONSE_BYTES,
    Opener,
    _default_opener,
    _sha256_depuis_digest,
    url_github_sure,
)

DEPOT = "tzubertowski/TreeFrogUI"
PAGE_INSTALLATION = "https://github.com/tzubertowski/TreeFrogUI/blob/main/install.md"
DOSSIERS_PAYLOAD = ("cubegm", "frogui", "roms", "MD", "ARCHIVE")
RACINE_ZIP = "release/"
MAX_ASSET_BYTES = 2 * 1024**3
_BLOC = 1024 * 1024
ATTENTE_MONTAGE_SECONDES = 60.0
# Fin de cluster perdue par fichier en FAT32 (~2 600 fichiers à 32 Kio).
MARGE_PLACE = 64 * 1024**2


class TreeFrogErreur(Exception):
    """`code` : reseau, release, empreinte, annule, url, place, format,
    carte, archive, copie, verification."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class Sauvegarde:
    """Carte de base exigée par install.md. Lien relevé dans l'étape 1
    d'install.md, jamais hébergé par nous : téléchargé à la source au
    moment de l'installation. Taille et SHA-256 mesurées sur le fichier
    téléchargé le 2026-12-16 (Google Drive ne publie aucune empreinte)."""

    nom: str
    url: str
    page: str
    taille: int
    sha256: str
    # `cubegm/xgame-logo.bmp` de cette sauvegarde : 1 228 856 octets, contre
    # 1 228 854 sur une vraie carte d'usine (relevé par l'utilisateur) --
    # seule différence connue qui sépare les deux sans tout relire.
    taille_logo: int


@dataclass(frozen=True)
class Modele:
    id: str
    nom: str
    install_first: str  # dossier `release/install_first/<…>/` du zip
    sauvegarde: Optional[Sauvegarde] = None  # None : modèle pas encore proposé

    @property
    def actif(self) -> bool:
        return self.sauvegarde is not None


_SAUVEGARDE_R36SX_V27 = Sauvegarde(
    nom="R36SX V2.7 Minimal Backup.7z",
    url="https://drive.usercontent.google.com/download?id=12G3CQAWkaRMWbrY_YmGH8nstGbs1hB-O&export=download&confirm=t",
    page="https://drive.google.com/file/d/12G3CQAWkaRMWbrY_YmGH8nstGbs1hB-O",
    taille=151_974_438,
    sha256="9c08e2af8f7e673ad537066dbef2b8f11b8cf2468cf1ca9d468766237f30f1ba",
    taille_logo=1_228_856,
)

# Modèles pris en charge par TreeFrogUI (install.md). Seule la R36SX v2.7 a
# sa sauvegarde relevée et vérifiée : les autres attendent la leur (liens de
# l'étape 1 d'install.md) avant d'avoir une fiche.
MODELES: Dict[str, Modele] = {
    m.id: m
    for m in (
        Modele("r36sx-v2.7", "R36SX v2.7", "r36sx", _SAUVEGARDE_R36SX_V27),
        # install.md (2026-12-16) dit d'appliquer install_first/r36sx à la
        # R36HD, alors que la release a aussi install_first/r36hd : à
        # trancher en activant ce modèle.
        Modele("r36hd", "R36HD", "r36hd"),
        Modele("gb350", "GB350", "gb350"),
        Modele("sf3000", "SF3000", "sf3000"),
        Modele("sf3000hd", "SF3000 HD", "sf3000hd"),
        Modele("sf3000hd_nohdmi", "SF3000HD sans HDMI", "sf3000hd_nohdmi"),
        Modele("sf3100", "SF3100", "sf3100"),
        Modele("sf3500", "SF3500", "sf3500"),
    )
}


def modele_actif(identifiant: object) -> Optional[Modele]:
    modele = MODELES.get(identifiant) if isinstance(identifiant, str) else None
    return modele if modele is not None and modele.actif else None


# Dossiers de jeux du menu d'origine (sauvegarde R36SX v2.7) -> dossier de
# `roms/` lu par TreeFrogUI, d'après le tableau « ROM folder setup » du
# README du projet. FAT32 ignore la casse : `roms/GB` et le `roms/gb` de la
# release sont le même dossier. ATARI (quelle Atari ?) et MAME (quel jeu de
# ROM ?) n'ont pas d'équivalent sûr : laissés en place.
JEUX_ORIGINE = {
    "FC": "FC",
    "GB": "gb",
    "GBA": "GBA",
    "GBC": "gbc",
    "GG": "GG",
    "MD": "MD",
    "NGPC": "ngpc",
    "PCE": "pce",
    "PS": "PS",
    "SFC": "SFC",
    "SMS": "SMS",
    "WSC": "wswan",
}
# Jamais déplacés : index du menu d'origine (`filelist.csv`) et, dans `MD/`,
# le faux jeu qui lance TreeFrogUI (`dummy.md` + `filelist.csv` de la
# release ; cas réel : déplacés, la console restait sur un écran noir).
_GARDES = {"filelist.csv", "dummy.md"}


@dataclass(frozen=True)
class Carte:
    """Carte proposée à l'utilisateur, fournie par `MainWindow` (cartes déjà
    filtrées par `safety`). `racine` : point de montage de son unique
    partition, `None` si illisible ou si elle a plusieurs partitions."""

    chemin: str
    nom: str
    taille: int
    racine: Optional[str] = None
    libre: Optional[int] = None


@dataclass(frozen=True)
class FichierRelease:
    nom: str
    url: str
    taille: int
    sha256: str


@dataclass(frozen=True)
class Release:
    version: str
    complet: FichierRelease
    maj: Optional[FichierRelease]


@dataclass(frozen=True)
class Deplacement:
    source: str  # dossier à la racine, ex. "GBA"
    destination: str  # "roms/GBA"
    fichiers: Tuple[str, ...]  # relatifs à `source`, "/" comme séparateur


@dataclass
class Plan:
    modele: Modele
    carte: Carte
    action: str  # "complete", "maj" ou "restaurer"
    deplacer_jeux: bool = False
    creer_log: bool = False


@dataclass
class Services:
    lister_cartes: Callable[[], List[Carte]]
    formater: Callable[[str], Tuple[bool, str]]  # périphérique -> (ok, code)
    ejecter: Callable[[str], Tuple[bool, str]]
    dossier_cache: Path
    opener: Opener = _default_opener
    telecharger: Callable[..., Path] = dl.telecharger
    attendre: Callable[[float], None] = time.sleep


@dataclass
class Resultat:
    version: str
    racine: str
    fichiers_verifies: int
    jeux_deplaces: int = 0
    jeux_laisses: List[str] = field(default_factory=list)
    ejectee: bool = False


# --- release GitHub ---------------------------------------------------------


def _fichier_release(asset: dict) -> Optional[FichierRelease]:
    nom, url, taille = asset.get("name"), asset.get("browser_download_url"), asset.get("size")
    sha256 = _sha256_depuis_digest(asset.get("digest"))
    if not (isinstance(nom, str) and isinstance(url, str) and url_github_sure(url)):
        return None
    if not isinstance(taille, int) or not 0 < taille <= MAX_ASSET_BYTES or sha256 is None:
        return None
    return FichierRelease(nom, url, taille, sha256)


def derniere_release(opener: Opener = _default_opener) -> Release:
    """Dernière release **stable** : `/releases/latest` de GitHub ignore déjà
    pré-versions et brouillons, revérifié ici. Un fichier sans `digest`
    SHA-256 n'est jamais retenu."""
    try:
        with opener(API_RELEASE_LATEST.format(depot=DEPOT)) as reponse:
            brut = reponse.read(MAX_API_RESPONSE_BYTES + 1)
    except OSError as exc:
        raise TreeFrogErreur("reseau", str(exc)) from exc
    try:
        donnees = json.loads(brut) if len(brut) <= MAX_API_RESPONSE_BYTES else None
    except ValueError:
        donnees = None
    if not isinstance(donnees, dict) or donnees.get("prerelease") or donnees.get("draft"):
        raise TreeFrogErreur("release", "réponse inattendue de GitHub")
    version = donnees.get("tag_name")
    assets = [a for a in donnees.get("assets") or [] if isinstance(a, dict)]
    complet = maj = None
    for asset in assets:
        nom = asset.get("name")
        if isinstance(nom, str) and re.fullmatch(r"TreeFrogUI_[A-Za-z0-9._-]+\.zip", nom):
            complet = complet or _fichier_release(asset)
        elif nom == "update.zip":
            maj = maj or _fichier_release(asset)
    if not isinstance(version, str) or complet is None:
        raise TreeFrogErreur("release", f"aucun TreeFrogUI_<version>.zip avec empreinte dans {version!r}")
    return Release(version, complet, maj)


# --- état de la carte -------------------------------------------------------


def etat_carte(racine: Optional[str], modele: Modele) -> str:
    """`treefrog` (TreeFrogUI déjà là), `sauvegarde` (carte remise dans
    l'état de la sauvegarde du modèle), `usine` (même allure mais pas le
    même logo : très probablement la carte d'usine), `autre`, `illisible`."""
    if not racine:
        return "illisible"
    dossier = Path(racine)
    try:
        if (dossier / "frogui").is_dir() or (dossier / ".treefrog-update").is_dir():
            return "treefrog"
        logo = dossier / "cubegm" / "xgame-logo.bmp"
        if (dossier / "cubegm").is_dir() and (dossier / "rootfs").is_dir() and logo.is_file():
            attendu = modele.sauvegarde.taille_logo if modele.sauvegarde else None
            return "sauvegarde" if logo.stat().st_size == attendu else "usine"
    except OSError:
        return "illisible"
    return "autre"


def plan_jeux(racine: str) -> List[Deplacement]:
    """Jeux des dossiers du menu d'origine à déplacer vers `roms/` (aperçu
    montré avant toute écriture)."""
    plan: List[Deplacement] = []
    try:
        noms = sorted(os.listdir(racine))
    except OSError:
        return plan
    for nom in noms:
        destination = JEUX_ORIGINE.get(nom)
        source = Path(racine) / nom
        if destination is None or not source.is_dir():
            continue
        fichiers = []
        for dossier, _, noms_fichiers in os.walk(source):
            for fichier in noms_fichiers:
                relatif = (Path(dossier) / fichier).relative_to(source).as_posix()
                if relatif.lower() not in _GARDES:
                    fichiers.append(relatif)
        if fichiers:
            plan.append(Deplacement(nom, f"roms/{destination}", tuple(sorted(fichiers))))
    return plan


def deplacer_jeux(racine: str, plan: List[Deplacement]) -> Tuple[int, List[str]]:
    """Déplace (même volume : simple renommage), ne supprime jamais rien. Un
    fichier qui existe déjà à l'arrivée reste à sa place."""
    deplaces, laisses = 0, []
    for deplacement in plan:
        for relatif in deplacement.fichiers:
            source = Path(racine) / deplacement.source / relatif
            arrivee = Path(racine) / deplacement.destination / relatif
            if arrivee.exists() or not source.is_file():
                laisses.append(f"{deplacement.source}/{relatif}")
                continue
            arrivee.parent.mkdir(parents=True, exist_ok=True)
            os.rename(source, arrivee)
            deplaces += 1
    return deplaces, laisses


# --- écriture sur la carte --------------------------------------------------


def _relatif_sur(relatif: str) -> str:
    parties = relatif.rstrip("/").split("/")
    if (
        not relatif
        or "\\" in relatif
        or ":" in relatif
        or relatif.startswith("/")
        or any(p in ("", ".", "..") for p in parties)
    ):
        raise TreeFrogErreur("archive", f"chemin refusé dans l'archive : {relatif!r}")
    return relatif


def _copier_flux(source, destination: Path, avancer: Callable[[int], None], annule: Callable[[], bool]) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with open(destination, "wb") as sortie:
        for bloc in iter(lambda: source.read(_BLOC), b""):
            if annule():
                raise TreeFrogErreur("annule")
            sortie.write(bloc)
            avancer(len(bloc))
        sortie.flush()
        os.fsync(sortie.fileno())


def membres_payload(archive: zipfile.ZipFile, install_first: str) -> List[Tuple[zipfile.ZipInfo, str]]:
    """(entrée du zip, chemin à la racine de la carte), dossiers compris :
    d'abord le payload commun, puis `install_first/<modèle>/` qui l'écrase."""
    commun, propre = [], []
    prefixe_modele = f"{RACINE_ZIP}install_first/{install_first}/"
    for info in archive.infolist():
        nom = info.filename
        if nom.startswith(prefixe_modele) and nom != prefixe_modele:
            propre.append((info, _relatif_sur(nom[len(prefixe_modele):])))
        elif nom.startswith(RACINE_ZIP) and nom[len(RACINE_ZIP):].split("/", 1)[0] in DOSSIERS_PAYLOAD:
            commun.append((info, _relatif_sur(nom[len(RACINE_ZIP):])))
    if not any(not info.is_dir() for info, _ in propre):
        raise TreeFrogErreur("archive", f"dossier install_first/{install_first}/ absent de la release")
    return commun + propre


def place_necessaire(racine: str, membres: List[Tuple[zipfile.ZipInfo, str]]) -> int:
    """Octets à ajouter : un fichier écrasé libère sa propre taille."""
    besoin = 0
    for info, relatif in membres:
        if info.is_dir():
            continue
        try:
            existant = (Path(racine) / relatif).stat().st_size
        except OSError:
            existant = 0
        besoin += max(0, info.file_size - existant)
    return besoin


def ecrire_payload(
    archive_zip: Path,
    racine: str,
    install_first: str,
    progression: Callable[[int, int], None],
    annule: Callable[[], bool],
) -> Dict[str, Tuple[str, int]]:
    """Fusion du payload puis d'`install_first/<modèle>/`. Renvoie les
    fichiers attendus (clé en minuscules : FAT32 ignore la casse)."""
    attendus: Dict[str, Tuple[str, int]] = {}
    try:
        archive = zipfile.ZipFile(archive_zip)
    except zipfile.BadZipFile as exc:
        raise TreeFrogErreur("archive", f"zip illisible : {exc}") from exc
    with archive:
        membres = membres_payload(archive, install_first)
        libre = shutil.disk_usage(racine).free
        besoin = place_necessaire(racine, membres) + MARGE_PLACE
        if besoin > libre:
            raise TreeFrogErreur("place", f"{besoin} octets nécessaires, {libre} libres")
        total = sum(info.file_size for info, _ in membres if not info.is_dir())
        fait = 0

        def avancer(n: int) -> None:
            nonlocal fait
            fait += n
            progression(fait, total)

        for info, relatif in membres:
            cible = Path(racine) / relatif
            if info.is_dir():
                cible.mkdir(parents=True, exist_ok=True)
                continue
            with archive.open(info) as source:
                _copier_flux(source, cible, avancer, annule)
            attendus[relatif.lower()] = (relatif, info.file_size)
    return attendus


def restaurer_sauvegarde(
    archive_7z: Path, racine: str, progression: Callable[[int, int], None], annule: Callable[[], bool]
) -> Dict[str, Tuple[str, int]]:
    """Contenu de la sauvegarde à la racine de la carte (fraîchement
    formatée), sans son dossier d'enveloppe (« R36SX V2.7 Minimal Backup/ »)
    ni `System Volume Information`. Décompression en flux (py7zr, CRC de
    chaque fichier contrôlée par py7zr), aucun fichier temporaire."""
    import py7zr  # import tardif, comme imaging/archive_7z.py
    from py7zr.io import Py7zIO, WriterFactory

    base = Path(racine).resolve()
    attendus: Dict[str, Tuple[str, int]] = {}
    try:
        sz = py7zr.SevenZipFile(archive_7z)
    except Exception as exc:  # en-tête illisible
        raise TreeFrogErreur("archive", f"sauvegarde illisible : {exc}") from exc
    with sz:
        infos = sz.list()
        noms = [i.filename.replace("\\", "/") for i in infos]
        tetes = {n.split("/", 1)[0] for n in noms}
        enveloppe = len(tetes) == 1 and any("/" in n for n in noms)

        def relatif_de(nom: str) -> Optional[str]:
            parties = nom.replace("\\", "/").split("/")[1 if enveloppe else 0:]
            if not parties or parties[0] == "" or parties[0] == "System Volume Information":
                return None
            return _relatif_sur("/".join(parties))

        total = 0
        for info, nom in zip(infos, noms):
            relatif = relatif_de(nom)
            if relatif is None:
                continue
            if info.is_directory:
                (base / relatif).mkdir(parents=True, exist_ok=True)
            else:
                attendus[relatif.lower()] = (relatif, int(info.uncompressed or 0))
                total += int(info.uncompressed or 0)
        fait = 0
        # py7zr crée les écrivains d'avance et remplit plusieurs fichiers en
        # parallèle (un thread par bloc) : chaque fichier est ouvert à son
        # premier octet et fermé dès qu'il a sa taille annoncée.
        ecrivains: List = []

        class _Ecrivain(Py7zIO):
            def __init__(self, cible: Optional[Path], taille: int) -> None:
                self.cible, self.taille, self.sortie, self._n = cible, taille, None, 0

            def fermer(self) -> None:
                if self.sortie is not None and not self.sortie.closed:
                    self.sortie.flush()
                    os.fsync(self.sortie.fileno())
                    self.sortie.close()

            def write(self, data) -> int:
                nonlocal fait
                if annule():
                    raise TreeFrogErreur("annule")
                if self.cible is not None:
                    if self.sortie is None:
                        self.cible.parent.mkdir(parents=True, exist_ok=True)
                        self.sortie = open(self.cible, "wb")
                    self.sortie.write(data)
                self._n += len(data)
                fait += len(data)
                progression(fait, total)
                if self._n >= self.taille:
                    self.fermer()
                return len(data)

            def read(self, size=None) -> bytes:
                return b""

            def seek(self, offset: int, whence: int = 0) -> int:
                return self._n

            def flush(self) -> None:
                if self.sortie is not None and not self.sortie.closed:
                    self.sortie.flush()

            def size(self) -> int:
                return self._n

        class _Fabrique(WriterFactory):
            def create(self, filename: str) -> Py7zIO:
                try:
                    nom = Path(filename).resolve().relative_to(base).as_posix()
                except ValueError as exc:
                    raise TreeFrogErreur("archive", f"chemin hors de la carte : {filename!r}") from exc
                relatif = relatif_de(nom)
                cible = base / relatif if relatif is not None else None
                taille = attendus[relatif.lower()][1] if relatif is not None else 0
                if cible is not None and taille == 0:  # fichier vide : aucun write() n'arrivera
                    cible.parent.mkdir(parents=True, exist_ok=True)
                    cible.write_bytes(b"")
                    cible = None
                ecrivain = _Ecrivain(cible, taille)
                ecrivains.append(ecrivain)
                return ecrivain

        try:
            sz.extract(path=base, factory=_Fabrique())
        except TreeFrogErreur:
            raise
        except OSError as exc:
            raise TreeFrogErreur("copie", str(exc)) from exc
        except Exception as exc:  # CRC fausse, données tronquées : py7zr/lzma lèvent les leurs
            raise TreeFrogErreur("archive", f"décompression impossible : {exc}") from exc
        finally:
            for ecrivain in ecrivains:  # taille non atteinte : `verifier` le signalera
                ecrivain.fermer()
    return attendus


def copier_maj(update_zip: Path, racine: str, annule: Callable[[], bool]) -> Dict[str, Tuple[str, int]]:
    """`update.zip` copié tel quel (jamais extrait) à la racine."""
    taille = update_zip.stat().st_size
    if taille > shutil.disk_usage(racine).free:
        raise TreeFrogErreur("place", f"{taille} octets nécessaires")
    with open(update_zip, "rb") as source:
        _copier_flux(source, Path(racine) / "update.zip", lambda n: None, annule)
    return {"update.zip": ("update.zip", taille)}


def verifier(racine: str, attendus: Dict[str, Tuple[str, int]]) -> List[str]:
    """Fichiers absents ou de mauvaise taille (vide = tout est là)."""
    problemes = []
    for relatif, taille in attendus.values():
        try:
            reelle = (Path(racine) / relatif).stat().st_size
        except OSError:
            problemes.append(f"absent : {relatif}")
            continue
        if reelle != taille:
            problemes.append(f"taille {reelle} au lieu de {taille} : {relatif}")
    return problemes


# --- enchaînement complet ---------------------------------------------------


def _telecharger(
    services: Services,
    url: str,
    destination: Path,
    sha256: str,
    progression: Callable[[str, int, int], None],
    annule: Callable[[], bool],
) -> Path:
    try:
        return services.telecharger(
            url,
            destination,
            sha256,
            progression=lambda fait, total: progression("telechargement", fait, total),
            annule=annule,
        )
    except dl.TelechargementErreur as exc:
        raise TreeFrogErreur(exc.code, exc.detail or destination.name) from exc
    except OSError as exc:  # disque de l'ordinateur plein ou refusé
        raise TreeFrogErreur("disque", str(exc)) from exc


def _attendre_montage(services: Services, chemin: str, annule: Callable[[], bool]) -> str:
    debut = time.monotonic()
    while time.monotonic() - debut < ATTENTE_MONTAGE_SECONDES:
        if annule():
            raise TreeFrogErreur("annule")
        carte = next((c for c in services.lister_cartes() if c.chemin == chemin and c.racine), None)
        if carte is not None:
            return carte.racine
        services.attendre(2.0)
    raise TreeFrogErreur("carte", "carte formatée mais introuvable sur l'ordinateur")


def executer(
    plan: Plan,
    services: Services,
    progression: Callable[[str, int, int], None],
    journal: Callable[[str], None],
    annule: Callable[[], bool] = lambda: False,
) -> Resultat:
    """Toute l'installation, dans le thread de l'appelant. Lève
    `TreeFrogErreur`. Rien n'est écrit sur la carte avant que tous les
    téléchargements soient vérifiés (SHA-256)."""
    try:
        return _executer(plan, services, progression, journal, annule)
    except OSError as exc:  # écriture sur la carte refusée, carte retirée
        raise TreeFrogErreur("copie", str(exc)) from exc


def _executer(plan, services, progression, journal, annule) -> Resultat:
    modele, carte = plan.modele, plan.carte
    journal("Recherche de la dernière version de TreeFrogUI…")
    release = derniere_release(services.opener)
    journal(f"Version stable la plus récente : {release.version}")
    cache = services.dossier_cache / "TreeFrogUI"

    sauvegarde_7z = None
    if plan.action == "restaurer":
        sauvegarde = modele.sauvegarde
        journal(f"Téléchargement de la sauvegarde {modele.nom} (source : {sauvegarde.page})")
        sauvegarde_7z = _telecharger(
            services, sauvegarde.url, cache / "sauvegardes" / sauvegarde.nom, sauvegarde.sha256, progression, annule
        )
        journal(f"Sauvegarde vérifiée (SHA-256) : {sauvegarde_7z}")
    if plan.action == "maj":
        if release.maj is None:
            raise TreeFrogErreur("release", f"pas de update.zip dans {release.version}")
        fichier = release.maj
    else:
        fichier = release.complet
    journal(f"Téléchargement de {fichier.nom} ({fichier.url})")
    paquet = _telecharger(services, fichier.url, cache / release.version / fichier.nom, fichier.sha256, progression, annule)
    journal(f"Fichier vérifié (SHA-256) : {paquet}")

    racine = carte.racine
    attendus: Dict[str, Tuple[str, int]] = {}
    if plan.action == "restaurer":
        journal(f"Formatage FAT32 de la carte {carte.nom} ({carte.chemin})…")
        progression("formatage", 0, 0)
        ok, code = services.formater(carte.chemin)
        if not ok:
            raise TreeFrogErreur("format", code)
        racine = _attendre_montage(services, carte.chemin, annule)
        journal(f"Carte formatée, disponible sous {racine}")
        journal("Copie de la sauvegarde sur la carte…")
        attendus.update(restaurer_sauvegarde(sauvegarde_7z, racine, lambda f, t: progression("sauvegarde", f, t), annule))
    if not racine:
        raise TreeFrogErreur("carte", "carte illisible")

    if plan.action == "maj":
        journal("Copie de update.zip à la racine (la console l'installera au prochain démarrage)…")
        progression("copie", 0, 0)
        attendus.update(copier_maj(paquet, racine, annule))
    else:
        journal(f"Copie de TreeFrogUI, puis du dossier install_first/{modele.install_first}/…")
        attendus.update(ecrire_payload(paquet, racine, modele.install_first, lambda f, t: progression("copie", f, t), annule))

    resultat = Resultat(release.version, racine, 0)
    if plan.deplacer_jeux and plan.action != "restaurer":
        resultat.jeux_deplaces, resultat.jeux_laisses = deplacer_jeux(racine, plan_jeux(racine))
        journal(f"Jeux déplacés vers roms/ : {resultat.jeux_deplaces}")
        for chemin in resultat.jeux_laisses:
            journal(f"Laissé en place (déjà présent à l'arrivée) : {chemin}")
    if plan.creer_log:
        log_txt = Path(racine) / "log.txt"
        if not log_txt.exists():
            log_txt.write_bytes(b"")
        journal("log.txt présent à la racine : la console notera son démarrage.")

    journal("Vérification des fichiers copiés…")
    progression("verification", 0, 0)
    problemes = verifier(racine, attendus)
    if problemes:
        for ligne in problemes[:20]:
            journal(ligne)
        raise TreeFrogErreur("verification", f"{len(problemes)} fichier(s) : {problemes[0]}")
    resultat.fichiers_verifies = len(attendus)
    journal(f"{len(attendus)} fichiers vérifiés (présents, bonne taille).")

    progression("ejection", 0, 0)
    ok, code = services.ejecter(carte.chemin)
    resultat.ejectee = ok
    journal("Carte éjectée." if ok else f"Éjection impossible ({code or 'inconnu'}) : éjecte-la depuis l'ordinateur.")
    return resultat


__all__ = [
    "Carte",
    "Deplacement",
    "JEUX_ORIGINE",
    "MODELES",
    "Modele",
    "PAGE_INSTALLATION",
    "Plan",
    "Release",
    "Resultat",
    "Sauvegarde",
    "Services",
    "TreeFrogErreur",
    "copier_maj",
    "derniere_release",
    "deplacer_jeux",
    "ecrire_payload",
    "etat_carte",
    "executer",
    "membres_payload",
    "modele_actif",
    "plan_jeux",
    "restaurer_sauvegarde",
    "verifier",
]
