# -*- mode: python ; coding: utf-8 -*-
"""Spec PyInstaller pour la construction Windows (§6/§7, phase 7).

Contrairement à macOS (`r36s_studio.spec`), l'élévation Windows passe par
`ShellExecuteW` (verbe `runas` -> invite UAC, voir `gui/elevate.py`) sur le
binaire lui-même (`sys.executable`, une fois `sys.frozen`) : aucune
identité de paquet particulière n'est nécessaire comme pour l'Accès
complet au disque macOS (§3) -- un simple exécutable onedir suffit.

Construction (locale ou CI, voir packaging/build_windows.ps1 et le
workflow `.github/workflows/build.yml`) :

    packaging/build_windows.ps1

Résultat : `dist/R36S Studio/R36S Studio.exe` (+ ses dépendances à côté,
onedir -- jamais onefile : PySide6 est sous LGPLv3, qui exige que les DLL
Qt restent des fichiers séparés et remplaçables plutôt que fusionnées dans
un binaire opaque, voir `packaging/README.md` §2 « Onedir, jamais onefile »
pour le détail. L'artefact est de toute façon distribué en `.zip`, §7)."""

import sys
from datetime import datetime
from pathlib import Path

block_cipher = None

# SPECPATH (fourni par PyInstaller) = dossier contenant ce fichier, donc
# packaging/ -- la racine du projet est son parent.
PACKAGING_DIR = Path(SPECPATH)
PROJECT_ROOT = PACKAGING_DIR.parent
ENTRY_SCRIPT = str(PACKAGING_DIR / "entry.py")

sys.path.insert(0, str(PROJECT_ROOT))

APP_NAME = "R36S Studio"

# Horodatage de construction (§5, gui/build_info.py), même principe que le
# spec macOS -- généré ici (à l'évaluation du .spec, donc à chaque
# construction) plutôt que committé : `build/` est déjà ignoré par Git.
# Heure locale de la machine de construction (celle de CI en pratique ici,
# donc UTC côté GitHub Actions -- sans conséquence, ce champ n'a jamais eu
# vocation à être comparé entre machines, seulement à distinguer deux
# constructions successives).
BUILD_TIMESTAMP_FILE = PROJECT_ROOT / "build" / "build_timestamp.txt"
BUILD_TIMESTAMP_FILE.parent.mkdir(parents=True, exist_ok=True)
BUILD_TIMESTAMP_FILE.write_text(datetime.now().strftime("%d/%m/%Y à %H:%M"), encoding="utf-8")

# Illustrations décoratives (§5, gui/asset_paths.py) : incluses seulement
# si présentes -- leur absence ne doit jamais empêcher la construction ni
# l'affichage de l'interface (§5).
ASSETS_DIR = PROJECT_ROOT / "r36s_studio" / "gui" / "assets"
EXTRA_DATAS = [
    (str(ASSETS_DIR / name), "assets")
    for name in ("console.png", "circuit.png")
    if (ASSETS_DIR / name).exists()
]

# Catalogue local des émulateurs Android (android/emulators.py, étape 1,
# docs/android-adb.md) -- même principe que les illustrations ci-dessus :
# un fichier de données ordinaire, jamais embarqué automatiquement dans le
# PYZ par PyInstaller. Destination alignée sur `android/emulators.py::
# _data_dir`.
ANDROID_DATA_DIR = PROJECT_ROOT / "r36s_studio" / "android" / "data"
EXTRA_DATAS += [
    (str(ANDROID_DATA_DIR / name), "android/data") for name in ("emulateurs.json",) if (ANDROID_DATA_DIR / name).exists()
]

# Liste des extensions de ROM (doublons/extensions.py) -- contrairement aux
# fichiers ci-dessus, *obligatoire* : lue a l'import du module, lui-meme
# importe par __main__.py au demarrage. Son absence faisait planter le
# binaire des le double-clic (FileNotFoundError). Jamais conditionnee a
# `.exists()` : un fichier manquant doit faire echouer la construction,
# pas produire un binaire qui plante. Destination alignee sur
# `Path(__file__).parent / "data"` (sys._MEIPASS/r36s_studio/doublons/data).
DOUBLONS_DATA_FILE = PROJECT_ROOT / "r36s_studio" / "doublons" / "data" / "extensions.json"
if not DOUBLONS_DATA_FILE.exists():
    raise SystemExit(f"Fichier de donnees obligatoire introuvable : {DOUBLONS_DATA_FILE}")
EXTRA_DATAS.append((str(DOUBLONS_DATA_FILE), "r36s_studio/doublons/data"))

# Tables du tri (tri/tables.py, docs/tri-roms.md) -- lues a l'ouverture de
# l'ecran « Ranger mes jeux ». Obligatoires, meme regle que ci-dessus.
for _tri_name in ("systems.json", "firmware_folders.json"):
    _tri_file = PROJECT_ROOT / "r36s_studio" / "tri" / "data" / _tri_name
    if not _tri_file.exists():
        raise SystemExit(f"Fichier de donnees obligatoire introuvable : {_tri_file}")
    EXTRA_DATAS.append((str(_tri_file), "r36s_studio/tri/data"))

# Fiches des ports (data/portmaster_ports.json et data/port_images/, dont
# ".gitkeep" pour que le dossier existe meme vide) : declarees pour que le
# paquet les contienne le jour ou un ecran les lit.
for _port_name in ("portmaster_ports.json",):
    _port_file = PROJECT_ROOT / "r36s_studio" / "data" / _port_name
    if not _port_file.exists():
        raise SystemExit(f"Fichier de donnees obligatoire introuvable : {_port_file}")
    EXTRA_DATAS.append((str(_port_file), "r36s_studio/data"))
for _port_image in (PROJECT_ROOT / "r36s_studio" / "data" / "port_images").glob("*"):
    # ".gitkeep" et les images du dossier
    if _port_image.is_file():
        EXTRA_DATAS.append((str(_port_image), "r36s_studio/data/port_images"))

a = Analysis(
    [ENTRY_SCRIPT],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    datas=[(str(BUILD_TIMESTAMP_FILE), ".")] + EXTRA_DATAS,
    hiddenimports=[],
    module_collection_mode={
        # LGPL v2.1 : modules en clair, remplaçables (THIRD_PARTY_NOTICES.txt).
        "py7zr": "py",
        "pyppmd": "py",
        "bcj": "py",  # paquet pybcj
        "inflate64": "py",
        "multivolumefile": "py",
    },
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    cipher=block_cipher,
)
# Modules Qt jamais utilisés (l'app n'importe que QtCore/QtGui/QtWidgets/
# QtNetwork) mais tirés par les plugins de PySide6. Qt Virtual Keyboard en
# particulier n'existe qu'en GPL v3 ou licence commerciale, jamais en LGPL :
# incompatible avec la licence de R36S Studio (THIRD_PARTY_NOTICES.txt).
_EXCLUDED_QT = ("virtualkeyboard", "qt6quick", "qtquick", "qt6qml", "qtqml", "qt6pdf", "qtpdf", "qpdf")
a.binaries = [entry for entry in a.binaries if not any(name in entry[0].lower() for name in _EXCLUDED_QT)]
a.datas = [entry for entry in a.datas if not any(name in entry[0].lower() for name in _EXCLUDED_QT)]
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # app graphique : jamais de fenêtre de terminal au double-clic
    icon=str(PACKAGING_DIR / "r36s_studio.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name=APP_NAME,
)
