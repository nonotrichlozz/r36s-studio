# Copyright (c) 2026 Arétro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Mise à jour hors ligne d'une carte Arch R (« ArcherOS ») déjà installée.

Arch R publie, en plus de ses images, des **fichiers de mise à jour hors
ligne** signés (arch-r.io/update/, relevé le 2026-12-18) : un `.tar` non
compressé à copier dans `roms/update/` sur la partition de jeux
(`ARCHR_ROMS`, exFAT, montée `/storage/roms` sur la console), puis
Paramètres › Système › Mises à jour › « Mettre à jour depuis la carte » sur
la console. La console vérifie elle-même la signature (refus sans rien
changer si le fichier est abîmé), choisit le plus récent s'il y en a
plusieurs, et supprime le fichier une fois installé
(`archr-update`, dépôt `archr-linux/Arch-R`, `offline`).

Fichiers hébergés comme assets de la release `offline` du dépôt
`archr-linux/archr-repo` :
- complet : `archr-update-<AAAAMMJJ>.<n>.tar` (~670 Mo), s'installe depuis
  n'importe quelle version ;
- delta : `archr-update-<id>-from-<base>.tar`, seulement pour une console
  exactement sur `<base>` -- jamais pris ici : la version installée vit sur
  la partition `STORAGE` (ext4), illisible depuis Windows/macOS, donc
  impossible de savoir si un delta conviendrait.

SHA-256 : `digest` GitHub de l'asset ; repli (API injoignable) sur le
fichier complet `20261218.1` dont la somme est publiée sur arch-r.io/update/
et a été recalculée sur le fichier téléchargé. Jamais de fichier sans somme.

Limites connues (arch-r.io/update/) : une console en 3.0 ou 3.0.1 qui ne
s'est jamais mise à jour par le réseau doit d'abord être reflashée en 3.0.2
(la console refuse alors le fichier, `offline-incomplete`, sans rien
casser) ; la console a besoin de place libre pour décompresser.

Aucune écriture sur le périphérique brut ici : une simple copie de fichier
sur une partition déjà montée (pas d'élévation, pas de fenêtre rouge,
§5 « Confirmation »)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, List, Optional, Tuple
from urllib.parse import urlparse

from r36s_studio import __version__

ARCHR_UPDATE_REPO = "archr-linux/archr-repo"
ARCHR_UPDATE_TAG = "offline"
ARCHR_UPDATE_PAGE_URL = "https://arch-r.io/update/"
API_RELEASE_BY_TAG = "https://api.github.com/repos/{repo}/releases/tags/{tag}"
API_RELEASE_ASSETS = "https://api.github.com/repos/{repo}/releases/{release_id}/assets?per_page=100&page={page}"
MAX_ASSET_PAGES = 10
REQUEST_TIMEOUT_SECONDS = 30
MAX_API_RESPONSE_BYTES = 4 * 1024 * 1024
# Fichier complet de 20261218.1 : 673 Mo. Large marge, mais pas de quoi
# remplir une carte avec un fichier qui ne serait pas une mise à jour.
MAX_UPDATE_BYTES = 4 * 1024**3

# Dossier lu par la console (`ARCHR_UPDATE_OFFLINE_DIR=/storage/roms/update`).
UPDATE_FOLDER = "update"
# Nom temporaire pendant la copie : la console ne lit que `archr-update*.tar`,
# un fichier à moitié copié n'est donc jamais proposé.
PARTIAL_SUFFIX = ".partiel"

_FULL_UPDATE_NAME = re.compile(r"^archr-update-(?P<date>\d{8})\.(?P<n>\d+)\.tar$")
_ANY_UPDATE_NAME = re.compile(r"^archr-update.*\.tar$", re.IGNORECASE)
_ALLOWED_HOST = "github.com"

FALLBACK_UPDATE_NAME = "archr-update-20261218.1.tar"
FALLBACK_UPDATE_SHA256 = "4edf33fdd0ed91d5841cc6a57e5479ccf84a7179dde35530742b6f10f86e1179"
FALLBACK_UPDATE_URL = (
    f"https://github.com/{ARCHR_UPDATE_REPO}/releases/download/{ARCHR_UPDATE_TAG}/{FALLBACK_UPDATE_NAME}"
)

Opener = Callable[[str], Any]
ProgressCallback = Callable[[int, int, float], None]
CancelCheck = Callable[[], bool]

BLOCK_SIZE = 4 * 1024 * 1024
# Place gardée libre en plus du fichier sur la partition de jeux.
FREE_SPACE_MARGIN = 16 * 1024 * 1024


class ArchrUpdateError(Exception):
    """Aucune mise à jour hors ligne utilisable trouvée."""


class ArchrUpdateNoSpace(Exception):
    def __init__(self, needed: int, free: int):
        super().__init__(f"{needed} octets nécessaires, {free} libres sur la partition de jeux")
        self.needed = needed
        self.free = free


class ArchrUpdateCopyMismatch(Exception):
    """Le fichier relu sur la carte ne correspond pas à celui téléchargé."""


class ArchrUpdateCancelled(Exception):
    pass


@dataclass(frozen=True)
class ArchrUpdate:
    name: str
    url: str
    size: int
    sha256: str
    update_id: str  # « 20261218.1 »
    from_latest: bool  # trouvé par l'API (sinon repli figé)


def update_id_of(name: str) -> Optional[Tuple[int, int]]:
    """(AAAAMMJJ, n) d'un fichier **complet**, `None` pour un delta ou un
    autre nom."""
    match = _FULL_UPDATE_NAME.match(name or "")
    if not match:
        return None
    return int(match.group("date")), int(match.group("n"))


def _default_opener(url: str):
    request = urllib.request.Request(
        url, headers={"User-Agent": f"R36S-Studio/{__version__}", "Accept": "application/vnd.github+json"}
    )
    return urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS)


def _get_json(url: str, opener: Opener) -> Any:
    with opener(url) as response:
        raw = response.read(MAX_API_RESPONSE_BYTES + 1)
    if len(raw) > MAX_API_RESPONSE_BYTES:
        raise ValueError("réponse de l'API trop grande")
    return json.loads(raw)


def _sha256_from_digest(digest: Any) -> Optional[str]:
    if isinstance(digest, str) and digest.lower().startswith("sha256:"):
        value = digest.split(":", 1)[1].strip().lower()
        if re.fullmatch(r"[0-9a-f]{64}", value):
            return value
    return None


def _safe_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme == "https" and parsed.hostname == _ALLOWED_HOST


def _release_assets(opener: Opener) -> List[dict]:
    release = _get_json(API_RELEASE_BY_TAG.format(repo=ARCHR_UPDATE_REPO, tag=ARCHR_UPDATE_TAG), opener)
    if not isinstance(release, dict):
        return []
    assets = [a for a in release.get("assets") or [] if isinstance(a, dict)]
    release_id = release.get("id")
    # La release `offline` accumule les fichiers de chaque version (complets
    # et deltas) : la liste incluse dans la release peut être tronquée, on
    # parcourt donc les pages d'assets quand l'identifiant est connu.
    if isinstance(release_id, int):
        paged: List[dict] = []
        for page in range(1, MAX_ASSET_PAGES + 1):
            batch = _get_json(
                API_RELEASE_ASSETS.format(repo=ARCHR_UPDATE_REPO, release_id=release_id, page=page), opener
            )
            if not isinstance(batch, list) or not batch:
                break
            paged.extend(a for a in batch if isinstance(a, dict))
            if len(batch) < 100:
                break
        if paged:
            assets = paged
    return assets


def _latest_from_api(opener: Opener) -> Optional[ArchrUpdate]:
    best: Optional[Tuple[Tuple[int, int], ArchrUpdate]] = None
    for asset in _release_assets(opener):
        name = asset.get("name")
        url = asset.get("browser_download_url")
        size = asset.get("size")
        if not (isinstance(name, str) and isinstance(url, str) and isinstance(size, int)):
            continue
        key = update_id_of(name)
        sha256 = _sha256_from_digest(asset.get("digest"))
        if name == FALLBACK_UPDATE_NAME and sha256 is None:
            sha256 = FALLBACK_UPDATE_SHA256
        if key is None or sha256 is None or not _safe_url(url) or not 0 < size <= MAX_UPDATE_BYTES:
            continue
        candidate = ArchrUpdate(
            name=name, url=url, size=size, sha256=sha256, update_id=f"{key[0]}.{key[1]}", from_latest=True
        )
        if best is None or key > best[0]:
            best = (key, candidate)
    return best[1] if best else None


def resolve_latest_update(*, opener: Opener = _default_opener) -> ArchrUpdate:
    """Fichier de mise à jour complet le plus récent (API GitHub), sinon le
    fichier figé `FALLBACK_UPDATE_NAME`. Toujours avec une SHA-256."""
    try:
        found = _latest_from_api(opener)
    except (OSError, ValueError):
        found = None
    if found is not None:
        return found
    key = update_id_of(FALLBACK_UPDATE_NAME)
    assert key is not None
    return ArchrUpdate(
        name=FALLBACK_UPDATE_NAME,
        url=FALLBACK_UPDATE_URL,
        size=0,
        sha256=FALLBACK_UPDATE_SHA256,
        update_id=f"{key[0]}.{key[1]}",
        from_latest=False,
    )


def updates_already_on_card(games_mountpoint: str) -> List[str]:
    """Fichiers de mise à jour déjà présents dans `roms/update/` (journal)."""
    folder = Path(games_mountpoint) / UPDATE_FOLDER
    try:
        return sorted(p.name for p in folder.iterdir() if p.is_file() and _ANY_UPDATE_NAME.match(p.name))
    except OSError:
        return []


def copy_update_to_card(
    source: Path,
    games_mountpoint: str,
    *,
    expected_sha256: str,
    on_progress: Optional[ProgressCallback] = None,
    should_cancel: Optional[CancelCheck] = None,
    clock: Callable[[], float] = time.monotonic,
) -> Path:
    """Copie `source` dans `<partition de jeux>/update/`, puis relit la copie
    et compare sa SHA-256 à `expected_sha256`. Copie d'abord sous un nom
    que la console ignore (`.partiel`), renommée seulement une fois
    relue et conforme ; en cas d'échec, la copie partielle est supprimée
    (jamais le fichier d'origine ni les autres fichiers de la carte).
    Progression : écriture puis relecture, sur un total de 2 × la taille."""
    size = source.stat().st_size
    folder = Path(games_mountpoint) / UPDATE_FOLDER
    folder.mkdir(exist_ok=True)
    free = shutil.disk_usage(folder).free
    needed = size + FREE_SPACE_MARGIN
    final = folder / source.name
    if final.exists():
        free += final.stat().st_size
    if free < needed:
        raise ArchrUpdateNoSpace(needed, free)

    partial = folder / (source.name + PARTIAL_SUFFIX)
    total = 2 * size
    start = clock()
    done = 0

    def tick(n: int) -> None:
        nonlocal done
        done += n
        if on_progress is not None:
            elapsed = clock() - start
            on_progress(done, total, done / elapsed if elapsed > 0 else 0.0)

    def check_cancel() -> None:
        if should_cancel is not None and should_cancel():
            raise ArchrUpdateCancelled(source.name)

    try:
        with open(source, "rb") as src, open(partial, "wb") as dst:
            while True:
                check_cancel()
                block = src.read(BLOCK_SIZE)
                if not block:
                    break
                dst.write(block)
                tick(len(block))
            dst.flush()
            os.fsync(dst.fileno())
        digest = hashlib.sha256()
        with open(partial, "rb") as copy:
            while True:
                check_cancel()
                block = copy.read(BLOCK_SIZE)
                if not block:
                    break
                digest.update(block)
                tick(len(block))
        if digest.hexdigest() != expected_sha256.lower():
            raise ArchrUpdateCopyMismatch(source.name)
        os.replace(partial, final)
    except BaseException:
        try:
            partial.unlink()
        except OSError:
            pass
        raise
    return final


__all__ = [
    "ARCHR_UPDATE_PAGE_URL",
    "ARCHR_UPDATE_REPO",
    "ArchrUpdate",
    "ArchrUpdateCancelled",
    "ArchrUpdateCopyMismatch",
    "ArchrUpdateError",
    "ArchrUpdateNoSpace",
    "FALLBACK_UPDATE_NAME",
    "FALLBACK_UPDATE_SHA256",
    "UPDATE_FOLDER",
    "copy_update_to_card",
    "resolve_latest_update",
    "update_id_of",
    "updates_already_on_card",
]
