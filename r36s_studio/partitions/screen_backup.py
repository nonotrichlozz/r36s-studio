# Copyright (c) 2026 Arétro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Fichiers d'écran de la carte d'origine, mis de côté avant un flash puis
reposés sur la carte flashée comme un jeu de « Choisir l'écran de la
console » (`boot_sets.py`) -- le seul jeu dont on sait qu'il faisait
démarrer cette console.

1. Avant le flash (`save_original_screen`, côté interface, sans élévation) :
   les `.dtb` et le `boot.ini` de la racine du BOOT sont copiés sur
   l'ordinateur, dans un dossier par carte avec `origine.json` (empreinte
   de la carte, `safety/card_fingerprint.py`). Une carte déjà sauvegardée
   (même empreinte) n'est jamais recopiée ni écrasée.
2. Après le flash (`install_original_screen`, dans le worker) : les `.dtb`
   sont posés dans `ecran-d-origine/` sur le BOOT de la carte flashée,
   **renommés** comme ceux du firmware écrit. Cas réel : dArkOSen attend
   `rg351mp-uboot.dtb` et `rk3326-r36s-linux.dtb`, une R36S d'usine a
   `rg351mp-kernel.dtb` et `rk3326-r35s-linux.dtb` (README de dArkOSen :
   « make copies of your original dtbs and rename them »). Le `boot.ini`
   d'origine n'y va pas : il désigne le noyau d'usine, l'appliquer sur un
   autre firmware empêcherait le démarrage -- il reste sur l'ordinateur.

3. Import depuis l'ordinateur (« Utiliser des fichiers d'écran de mon
   ordinateur… » dans « Choisir l'écran de la console ») : même pose que 2,
   à partir d'un dossier choisi -- cas fréquent d'un BOOT sauvegardé à la
   main un jour, puis la carte reflashée ou perdue.

Les doublons macOS (`._*`) sont ignorés."""

from __future__ import annotations

import json
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union

from . import dtb_graft
from .boot_sets import (
    KNULLI_UBOOT_DTB,
    ORIGINAL_SCREEN_DIR,
    ORIGINALS_DIR,
    SCREEN_FILE_SUFFIX,
    STATE_DIR,
    _copy_atomic,
    apply_set,
    is_kernel_screen_dtb,
    is_zyperos_boot,
    knulli_kernel_dtb,
)

PathLike = Union[str, Path]

BACKUPS_DIR_NAME = "Ecrans d'origine"  # sous ~/Documents/R36S Studio
INFO_FILE = "origine.json"
BOOT_INI = "boot.ini"


def _root_files(boot_root: PathLike) -> List[Path]:
    return sorted(
        (p for p in Path(boot_root).iterdir() if p.is_file() and not p.name.startswith("._")),
        key=lambda p: p.name.lower(),
    )


def _screen_files(boot_root: PathLike) -> List[Path]:
    return [p for p in _root_files(boot_root) if p.suffix.lower() == SCREEN_FILE_SUFFIX]


def _usable_screen_files(folder: PathLike) -> List[Path]:
    """`.dtb` lisibles, avec un `compatible` racine : un fichier abîmé (carte
    d'origine défaillante) n'est jamais posé sur la carte -- u-boot ou le
    noyau ne démarreraient pas avec."""
    usable = []
    for path in _screen_files(folder):
        try:
            if dtb_graft.root_compatible(path.read_bytes()) is not None:
                usable.append(path)
        except OSError:
            continue
    return usable


def _find_saved(backups_dir: Path, fingerprint: str) -> Optional[Path]:
    if not backups_dir.is_dir():
        return None
    for folder in sorted(backups_dir.iterdir()):
        try:
            info = json.loads((folder / INFO_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(info, dict) and info.get("fingerprint") == fingerprint:
            return folder
    return None


def save_original_screen(
    boot_root: PathLike, backups_dir: PathLike, fingerprint: str, now: Optional[datetime] = None
) -> Optional[Tuple[Path, bool]]:
    """(dossier de la sauvegarde, créée maintenant ?), `None` si le BOOT n'a
    aucun `.dtb` à sa racine. Lève `OSError` si le BOOT est illisible --
    à l'appelant de ne jamais bloquer le flash pour autant."""
    knulli = knulli_kernel_dtb(boot_root) is not None
    knulli_screen = _knulli_card_screen(boot_root) if knulli else None
    if knulli:
        # Carte déjà KNULLI : le .dtb d'u-boot de sa racine ne dit rien de
        # l'écran ; seul compte l'écran posé par l'app (cas réel 2026-11-14 :
        # KNULLI réinstallé sur la R36S noire, rien de mis de côté, écran noir).
        if knulli_screen is None:
            return None
        dtbs = [knulli_screen]
    else:
        dtbs = _screen_files(boot_root)
    if not dtbs:
        return None
    backups = Path(backups_dir)
    existing = _find_saved(backups, fingerprint)
    if existing is not None and knulli_donor(existing) is not None:
        return existing, False
    files = dtbs + ([] if knulli_screen is not None else [p for p in _root_files(boot_root) if p.name.lower() == BOOT_INI])
    stamp = (now or datetime.now()).strftime("%Y-%m-%d_%H-%M")
    dest = backups / f"{stamp}_{fingerprint[:12]}"
    tmp = dest.with_name(dest.name + ".partiel")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for path in files:
        shutil.copyfile(path, tmp / path.name)
    info = {"fingerprint": fingerprint, "date": stamp, "files": [p.name for p in files]}
    (tmp / INFO_FILE).write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    _rename_with_retry(tmp, dest)  # jamais une sauvegarde à moitié copiée sous son vrai nom
    return dest, True


def _knulli_card_screen(boot_root: PathLike) -> Optional[Path]:
    """Carte KNULLI R36S : le .dtb qui porte l'écran de cette console --
    celui de `ecran-d-origine/` (posé par l'app), sinon le .dtb noyau s'il a
    été modifié depuis l'installation (copie de KNULLI dans
    `r36s-studio/origine/`). `None` : KNULLI tel qu'installé, son écran à
    lui ne dit rien de la console."""
    root = Path(boot_root)
    kernel = knulli_kernel_dtb(root)
    if kernel is None:
        return None
    folder = root / ORIGINAL_SCREEN_DIR
    if folder.is_dir():
        placed = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == SCREEN_FILE_SUFFIX)
        if len(placed) == 1 and dtb_graft.has_panel(placed[0].read_bytes()):
            return placed[0]
    current = root / kernel
    original = root / STATE_DIR / ORIGINALS_DIR / kernel
    if original.is_file() and current.is_file() and current.read_bytes() != original.read_bytes():
        if dtb_graft.has_panel(current.read_bytes()):
            return current
    return None


def _rename_with_retry(tmp: Path, dest: Path, attempts: int = 20, delay: float = 0.25) -> None:
    """Windows : le renommage d'un dossier qu'on vient de remplir échoue
    (`PermissionError`) tant que l'indexeur ou l'antivirus y garde un
    fichier ouvert. Constaté le 2026-10-20 : trois sauvegardes sur quatre
    restées en `.partiel`, donc jamais proposées après le flash."""
    for attempt in range(attempts):
        try:
            tmp.rename(dest)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)


def _family(name: str) -> str:
    """`rg351mp-kernel.dtb` et `rg351mp-uboot.dtb` jouent le même rôle
    (lu par u-boot), `rk3326-r35s-linux.dtb` et `rk3326-r36s-linux.dtb`
    aussi (lu par le noyau)."""
    lower = name.lower()
    for prefix in ("rk3326", "rg351"):
        if lower.startswith(prefix):
            return prefix
    return lower


def _model(name: str) -> str:
    return name.lower().split("-", 1)[0]  # « rg351mp » de rg351mp-kernel.dtb


def target_names(saved: List[str], target: List[str], loaded: Sequence[str] = ()) -> Dict[str, str]:
    """Nom à donner à chaque `.dtb` sauvegardé sur la carte flashée : celui
    du `.dtb` de même rôle du firmware écrit, s'il y en a exactement un ;
    à plusieurs, celui du même modèle (dArkOSen a `rg351mp-uboot.dtb` pour
    les R36S **et** `rg351v-uboot.dtb` pour les clones, relevé le
    2026-10-14 sur une vraie carte), puis celui que charge le `boot.ini` de
    la carte (`loaded` : un BOOT ArkOS a `rk3326-r35s-linux.dtb` **et**
    `rk3326-rg351mp-linux.dtb`, un seul est lu). Sinon le nom d'origine
    (jamais deux fichiers vers le même nom)."""
    loaded_lower = {name.lower() for name in loaded}
    by_family: Dict[str, List[str]] = {}
    for name in target:
        by_family.setdefault(_family(name), []).append(name)
    saved_counts: Dict[str, int] = {}
    for name in saved:
        saved_counts[_family(name)] = saved_counts.get(_family(name), 0) + 1
    result = {}
    for name in saved:
        family = _family(name)
        candidates = by_family.get(family, [])
        if len(candidates) > 1:
            candidates = [c for c in candidates if _model(c) == _model(name)]
        if len(candidates) > 1:
            candidates = [c for c in candidates if c.lower() in loaded_lower]
        result[name] = candidates[0] if len(candidates) == 1 and saved_counts[family] == 1 else name
    return result


def has_screen_files(folder: PathLike) -> bool:
    """Le dossier choisi contient-il des `.dtb` utilisables à sa racine ? (import depuis
    l'ordinateur : refus clair plutôt qu'un jeu vide)."""
    try:
        return bool(_usable_screen_files(folder))
    except OSError:
        return False


def _boot_ini_mentions(folder: Path, names: List[str]) -> List[str]:
    """Noms parmi `names` que le `boot.ini` du dossier fait charger : nom
    écrit en toutes lettres hors commentaire (`load mmc 1:1 ${dtb_loadaddr}
    x.dtb`, ou `setenv` d'une variable lue ensuite). Un nom construit
    (`rk3326-${modele}-linux.dtb`) n'est pas reconnu : aucun nom deviné."""
    ini = next((p for p in _root_files(folder) if p.name.lower() == BOOT_INI), None)
    if ini is None:
        return []
    try:
        lines = ini.read_text(encoding="utf-8", errors="replace").lower().splitlines()
    except OSError:
        return []
    text = "\n".join(line for line in lines if not line.lstrip().startswith("#"))
    return [name for name in names if name.lower() in text]


def knulli_donor(folder: PathLike) -> Optional[str]:
    """Le .dtb du dossier dont l'écran sera greffé sur une carte KNULLI R36S
    (`boot_sets._apply_knulli_screen`), `None` si on ne peut pas trancher.
    1. les .dtb noyau (`rk3326-*-linux.dtb`) ; à défaut (clone : autres noms),
       tout .dtb qui décrit un écran, sauf celui d'u-boot de KNULLI ;
    2. à plusieurs, celui que charge le `boot.ini` du dossier (cas réel : un
       BOOT ArkOS d'usine a `rk3326-r35s-linux.dtb` **et**
       `rk3326-rg351mp-linux.dtb`, son `boot.ini` charge le premier)."""
    root = Path(folder)
    saved = [p.name for p in _usable_screen_files(root)]
    candidates = [name for name in saved if is_kernel_screen_dtb(name)]
    if not candidates:
        candidates = [
            name for name in saved if name.lower() != KNULLI_UBOOT_DTB and dtb_graft.has_panel((root / name).read_bytes())
        ]
    if len(candidates) > 1:
        candidates = _boot_ini_mentions(root, candidates)
    return candidates[0] if len(candidates) == 1 else None


def install_original_screen(saved_dir: PathLike, boot_root: PathLike) -> Optional[Dict[str, str]]:
    """Pose les `.dtb` sauvegardés dans `ecran-d-origine/` du BOOT flashé
    (carte ZyperOS : `install_zyperos_screen`, écran appliqué d'emblée).
    `None` si le firmware écrit n'a aucun `.dtb` à la racine de son BOOT
    (ROCKNIX : écran par overlay, rien à remplacer), ou pour une carte
    KNULLI R36S sans exactement un .dtb noyau sauvegardé. Renvoie
    {nom d'origine: nom posé}."""
    if is_zyperos_boot(boot_root):
        donor = install_zyperos_screen(saved_dir, boot_root)
        return None if donor is None else {donor: ZYPEROS_PANEL_OVERLAY}
    saved = [p.name for p in _usable_screen_files(saved_dir)]
    knulli = knulli_kernel_dtb(boot_root)
    if knulli is not None:
        # KNULLI R36S : seul le .dtb noyau d'origine est posé, sous le nom du
        # .dtb noyau de KNULLI (`boot_sets.py`) -- jamais celui d'u-boot.
        kernel = knulli_donor(saved_dir)
        if kernel is None:
            return None
        names = {kernel: Path(knulli).name}
    else:
        target = [p.name for p in _screen_files(boot_root)]
        if not target or not saved:
            return None
        names = target_names(saved, target, _boot_ini_mentions(Path(boot_root), target))
    folder = Path(boot_root) / ORIGINAL_SCREEN_DIR
    shutil.rmtree(folder, ignore_errors=True)  # un import précédent ne laisse aucun reste dans le jeu
    folder.mkdir()
    for original, placed in names.items():
        _copy_atomic(Path(saved_dir) / original, folder / placed)
    return names


def placement_lines(saved_dir: PathLike, names: Dict[str, str]) -> List[str]:
    """Journal d'une pose : fichier choisi, `compatible` lu, nom posé."""
    lines = []
    for original, placed in names.items():
        source = Path(saved_dir) / original
        try:
            compatible = dtb_graft.root_compatible(source.read_bytes())
        except OSError:
            compatible = None
        dest = placed if "/" in placed else f"{ORIGINAL_SCREEN_DIR}/{placed}"  # ZyperOS : overlays/mipi-panel.dtbo
        lines.append(f"{source} (compatible {compatible or '?'}) -> {dest}")
    return lines


def apply_knulli_screen_if_safe(boot_root: PathLike) -> bool:
    """Après le flash d'une carte KNULLI R36S : applique l'écran d'origine
    reposé (`ecran-d-origine/`) **seulement** si la greffe est possible
    (les deux .dtb décrivent un écran, `dtb_graft.py`). Jamais la copie du
    fichier entier en automatique : elle empêchait la R36S noire de
    démarrer (2026-10-20). `True` si l'écran a été appliqué."""
    root = Path(boot_root)
    kernel = knulli_kernel_dtb(root)
    if kernel is None:
        return False
    donor = root / ORIGINAL_SCREEN_DIR / Path(kernel).name
    if not donor.is_file() or dtb_graft.graft_panel((root / kernel).read_bytes(), donor.read_bytes()) is None:
        return False
    apply_set(root, ORIGINAL_SCREEN_DIR)
    return True


ZYPEROS_PANEL_OVERLAY = "overlays/mipi-panel.dtbo"


def install_zyperos_screen(saved_dir: PathLike, boot_root: PathLike) -> Optional[str]:
    """Carte ZyperOS : l'écran du .dtb d'origine écrit en
    `overlays/mipi-panel.dtbo`, que son `boot.scr` applique quand
    `r36s-boot.txt` ne nomme aucun `zy_panel` -- `r36s-boot.txt` n'est
    jamais modifié. Renvoie le .dtb d'origine utilisé, `None` si aucun ne
    décrit un écran lisible (rien n'est écrit : ZyperOS garde son panneau 4
    par défaut)."""
    donor = knulli_donor(saved_dir)
    if donor is None:
        return None
    overlay = dtb_graft.zyperos_panel_overlay((Path(saved_dir) / donor).read_bytes())
    if overlay is None:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "mipi-panel.dtbo"
        source.write_bytes(overlay)
        _copy_atomic(source, Path(boot_root) / ZYPEROS_PANEL_OVERLAY)
    return donor


__all__ = [
    "apply_knulli_screen_if_safe",
    "install_zyperos_screen",
    "ZYPEROS_PANEL_OVERLAY",
    "BACKUPS_DIR_NAME",
    "ORIGINAL_SCREEN_DIR",
    "has_screen_files",
    "install_original_screen",
    "knulli_donor",
    "placement_lines",
    "save_original_screen",
    "target_names",
]
