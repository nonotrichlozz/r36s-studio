#!/bin/sh
# Construction macOS de R36S Studio (locale ou CI) -- packaging/README.md.
#
# Cibles :
#   packaging/build_macos.sh          construit seulement dist/R36S Studio.app
#   packaging/build_macos.sh dmg      construit, vérifie l'app, puis produit
#                                      dist/R36S-Studio-macOS-<puce>.dmg
#                                      (AppleSilicon ou Intel, la puce de la
#                                      machine qui construit), le contrôle à
#                                      son tour (montée, --version) -- utilisé
#                                      tel quel par la CI (build.yml,
#                                      release.yml).
#
# Une image par puce plutôt qu'une app universal2 : cryptography >= 49, cffi,
# psutil et backports.zstd ne publient pas de roue universal2 (vérifié sur
# PyPI le 2026-12-11).
set -eu

cd "$(dirname "$0")/.."

TARGET="${1:-app}"
APP="dist/R36S Studio.app"

case "$(uname -m)" in
    arm64) CHIP=AppleSilicon ;;
    x86_64) CHIP=Intel ;;
    *) echo "Puce inconnue : $(uname -m)" >&2; exit 1 ;;
esac

if [ ! -d .venv ]; then
    echo "Aucun .venv trouvé -- création (voir packaging/README.md)." >&2
    python3 -m venv .venv
fi

# shellcheck disable=SC1091
. .venv/bin/activate

# macos-constraints.txt : versions qui tournent dès macOS 12, Intel compris.
pip install --upgrade pip -q
pip install -r requirements.txt -r requirements-dev.txt -c packaging/macos-constraints.txt -q
pip install --upgrade pyinstaller -q

pyinstaller --noconfirm packaging/r36s_studio.spec

# Signature ad hoc de tout le bundle (sans certificat) : sur Apple Silicon,
# un binaire non signé ne se lance pas du tout. Developer ID et notarisation :
# packaging/README.md.
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"

# Test de fumée : la bonne puce, et l'app démarre (--version quitte aussitôt).
BINARY="$APP/Contents/MacOS/R36S Studio"
lipo -archs "$BINARY" | grep -qw "$(uname -m)"
"$BINARY" --version

echo
echo "Construite et vérifiée : $APP ($CHIP)"

if [ "$TARGET" != "dmg" ]; then
    echo "Prochaine étape : packaging/README.md, section \"Vérifier l'accès disque\"."
    exit 0
fi

# Dossier de mise en scène : seuls l'app, LISEZ-MOI.txt, LICENSE et
# THIRD_PARTY_NOTICES.txt entrent dans l'image, copiés un par un. `ditto`
# préserve la structure et les attributs étendus d'un bundle .app.
DMG="dist/R36S-Studio-macOS-$CHIP.dmg"
STAGING_ROOT="$(mktemp -d)"
STAGING_DIR="$STAGING_ROOT/R36S Studio"
mkdir -p "$STAGING_DIR"
ditto "$APP" "$STAGING_DIR/R36S Studio.app"
cp packaging/LISEZ-MOI.txt "$STAGING_DIR/LISEZ-MOI.txt"
cp LICENSE "$STAGING_DIR/LICENSE.txt"
cp THIRD_PARTY_NOTICES.txt "$STAGING_DIR/THIRD_PARTY_NOTICES.txt"
# Raccourci Applications : glisser-déposer l'app dessus pour l'installer.
ln -s /Applications "$STAGING_DIR/Applications"

rm -f "$DMG"
# hdiutil échoue parfois au premier essai (« Resource busy ») sur les Mac
# de la CI : jusqu'à trois essais.
for attempt in 1 2 3; do
    if hdiutil create -volname "R36S Studio" -srcfolder "$STAGING_DIR" -ov -format UDZO "$DMG"; then
        break
    fi
    [ "$attempt" = 3 ] && exit 1
    sleep 5
done
rm -rf "$STAGING_ROOT"

# Contrôle de l'image telle qu'un utilisateur la reçoit : montée en lecture
# seule, l'app qu'elle contient démarre.
MOUNT="$(mktemp -d)"
hdiutil attach -nobrowse -readonly -mountpoint "$MOUNT" "$DMG" >/dev/null
"$MOUNT/R36S Studio.app/Contents/MacOS/R36S Studio" --version
codesign --verify --deep --strict "$MOUNT/R36S Studio.app"
hdiutil detach "$MOUNT" >/dev/null

echo "Image prête à distribuer : $DMG"
