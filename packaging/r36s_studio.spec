# -*- mode: python ; coding: utf-8 -*-
"""Spec PyInstaller pour la construction macOS (locale ou CI).

Produit une vraie `.app` avec un `Info.plist` correct (identifiant de
bundle stable, nom, version) : c'est cette identité de bundle qui permet à
macOS de proposer l'app dans Réglages Système -> Confidentialité et
sécurité -> Accès complet au disque, contrairement à un interpréteur
`python3` nu relancé par `osascript` (§3 -- le blocage TCC sur
`/dev/rdiskN` documenté depuis la phase 4). Construction :

    packaging/build_macos.sh

Voir `packaging/README.md` pour la procédure complète, y compris comment
vérifier si ce blocage disparaît une fois l'app autorisée. CI : build.yml
(chaque push) et release.yml (un .dmg par puce, joint à la Release)."""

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
from r36s_studio import __version__ as APP_VERSION  # noqa: E402

APP_NAME = "R36S Studio"

# Identifiant de bundle stable : c'est lui, pas le nom affiché, que macOS
# retient pour l'autorisation Accès complet au disque. Fixé avant la
# première diffusion publique (2026-12-11, domaine GitHub Pages du dépôt) :
# ne plus jamais le changer, chaque utilisateur devrait réautoriser l'app.
BUNDLE_IDENTIFIER = "io.github.nonotrichlozz.r36sstudio"
BUNDLE_VERSION = APP_VERSION

# Horodatage de construction (§5, gui/build_info.py) : sans repère visible
# dans l'interface, impossible de savoir si le binaire testé contient les
# derniers correctifs -- vécu directement en développement (plusieurs
# reconstructions locales de suite, indiscernables une fois lancées).
# Heure locale de la machine de construction, pas UTC : cette machine est
# aussi celle sur laquelle le binaire est testé juste après -- l'UTC
# n'apporterait qu'une conversion mentale à chaque vérification, sans
# gain (aucune diffusion multi-fuseaux à ce stade, §7). Généré ici (à
# l'évaluation du .spec, donc à chaque construction) plutôt que committé :
# `build/` est déjà ignoré par Git (voir .gitignore).
BUILD_TIMESTAMP_FILE = PROJECT_ROOT / "build" / "build_timestamp.txt"
BUILD_TIMESTAMP_FILE.parent.mkdir(parents=True, exist_ok=True)
BUILD_TIMESTAMP_FILE.write_text(datetime.now().strftime("%d/%m/%Y à %H:%M"))

# Illustrations décoratives (§5, gui/asset_paths.py) : incluses seulement
# si présentes -- leur absence ne doit jamais empêcher la construction ni
# l'affichage de l'interface (§5). `"assets"` comme destination doit
# correspondre à ce qu'`asset_paths.assets_dir()` attend de trouver sous
# `sys._MEIPASS` une fois l'app empaquetée.
ASSETS_DIR = PROJECT_ROOT / "r36s_studio" / "gui" / "assets"
EXTRA_DATAS = [
    (str(ASSETS_DIR / name), "assets")
    for name in ("console.png", "circuit.png")
    if (ASSETS_DIR / name).exists()
]

# Catalogue local des émulateurs Android (android/emulators.py, étape 1,
# docs/android-adb.md) -- un fichier de données ordinaire (JSON), jamais
# embarqué automatiquement dans le PYZ par PyInstaller contrairement au
# code Python (même raison que les illustrations ci-dessus). Destination
# ("android/data") alignée sur ce qu'`android/emulators.py::_data_dir`
# attend de trouver sous `sys._MEIPASS`.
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

app = BUNDLE(
    coll,
    name=f"{APP_NAME}.app",
    icon=str(PACKAGING_DIR / "r36s_studio.icns"),  # même image que r36s_studio.ico
    bundle_identifier=BUNDLE_IDENTIFIER,
    info_plist={
        "CFBundleName": APP_NAME,
        "CFBundleDisplayName": APP_NAME,
        "CFBundleIdentifier": BUNDLE_IDENTIFIER,
        "CFBundleVersion": BUNDLE_VERSION,
        "CFBundleShortVersionString": BUNDLE_VERSION,
        "CFBundlePackageType": "APPL",
        # Qt 6.9 (packaging/macos-constraints.txt) : macOS 12 au minimum.
        "LSMinimumSystemVersion": "12.0",
        "NSHighResolutionCapable": True,
        "NSRequiresAquaSystemAppearance": False,
        # Accès disque amovible : l'app lit/écrit des cartes SD explicitement
        # choisies par l'utilisateur (règle §2), jamais en arrière-plan.
        "NSRemovableVolumesUsageDescription": (
            "R36S Studio a besoin d'accéder à la carte SD que tu choisis "
            "pour la sauvegarder, la préparer ou y copier des jeux."
        ),
    },
)
