#!/usr/bin/env bash
# Build + sign the Drakewise data pack and copy it into the wr-patch root (or $OUT_DIR).
# Usage: tools/build_drakewise.sh <packVersion> <dataVersion>
# Env (all optional except the key):
#   PACK_SIGNING_KEY_FILE  path to the P-256 private key PEM (required; never commit it)
#   WRPATCH_DIR            wr-patch checkout (default: parent of this script)
#   SRC_DIR                where private/source repos are checked out (default: $WRPATCH_DIR/_src)
#   DRAKEWISE_DIR          default $SRC_DIR/Drakewise
#   SCRAPER_DIR            default $SRC_DIR/wildrift-scraper-private (WrTrueMeta data)
#   OUT_DIR                where the signed pack lands (default: $WRPATCH_DIR; files at root + icons/)
#   MIN_APP_VERSION        default: minAppVersion of the current $WRPATCH_DIR/manifest.json
# Steps: import_wrtruemeta.py (WrTrueMeta -> Drakewise assets; applies Riot overrides last)
#        -> apply_riot_overrides.py (again, explicit) -> sign_pack.sh (checks overrides, signs v2 payload).
set -euo pipefail
VER="${1:?packVersion}"; DATAVER="${2:?dataVersion}"
[[ "$VER" =~ ^[0-9]+$ ]] || { echo "packVersion must be an integer" >&2; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
WRPATCH_DIR="${WRPATCH_DIR:-$(dirname "$HERE")}"
SRC_DIR="${SRC_DIR:-$WRPATCH_DIR/_src}"
DRAKEWISE_DIR="$(cd "${DRAKEWISE_DIR:-$SRC_DIR/Drakewise}" && pwd)"
SCRAPER_DIR="$(cd "${SCRAPER_DIR:-$SRC_DIR/wildrift-scraper-private}" && pwd)"
OUT_DIR="${OUT_DIR:-$WRPATCH_DIR}"
KEY="${PACK_SIGNING_KEY_FILE:?set PACK_SIGNING_KEY_FILE}"
[ -s "$KEY" ] || { echo "signing key file missing/empty" >&2; exit 1; }
if [ -z "${MIN_APP_VERSION:-}" ] && [ -f "$WRPATCH_DIR/manifest.json" ]; then
  MIN_APP_VERSION=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("minAppVersion",0))' "$WRPATCH_DIR/manifest.json")
fi
export MIN_APP_VERSION="${MIN_APP_VERSION:-0}" DRAKEWISE_ROOT="$DRAKEWISE_DIR"
STAGE="$(mktemp -d)"; trap 'rm -rf "$STAGE"' EXIT
cd "$DRAKEWISE_DIR"
python3 "$HERE/import_wrtruemeta.py" "$SCRAPER_DIR"
python3 "$HERE/apply_riot_overrides.py"
bash "$HERE/sign_pack.sh" "$KEY" "$VER" "$DATAVER" "$STAGE/pack" "$DRAKEWISE_DIR/datapack-icons"
mkdir -p "$OUT_DIR"
rm -rf "$OUT_DIR/icons"
cp -r "$STAGE/pack/." "$OUT_DIR/"
echo "Drakewise pack #$VER ($DATAVER, minAppVersion $MIN_APP_VERSION) -> $OUT_DIR"
