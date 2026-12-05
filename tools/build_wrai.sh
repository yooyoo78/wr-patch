#!/usr/bin/env bash
# Build + sign the WR-AI Studio OTA pack -> $OUT_DIR/wrai/{manifest.json,patch_pack.json}.
# Usage: tools/build_wrai.sh <packVersion> <date YYYY-MM-DD>
# Run AFTER tools/build_drakewise.sh: it reads the freshly imported Drakewise assets/data.
# Env: PACK_SIGNING_KEY_FILE (required), WRPATCH_DIR, SRC_DIR, DRAKEWISE_DIR, SCRAPER_DIR, OUT_DIR (as build_drakewise.sh),
#   WRAI_STUDIO_DIR     default $SRC_DIR/WR-AI-studio- (public repo yooyoo78/WR-AI-studio-)
#   WRAI_SEED           default $WRAI_STUDIO_DIR/app/src/main/assets/patch_7_3f_seed.json
#   WRAI_PATCH          default: newest version in Drakewise assets/data/patches.json (e.g. 7.3g)
#   WRAI_PATCH_RELEASE_DATE  default: that patch's releaseDate
#   WRAI_PATCH_URL_TH   default: https://wildrift.leagueoflegends.com/th-th/news/game-updates/wild-rift-patch-notes-<x-y-z>
#   WRAI_RIOT_CHAMPS / WRAI_RIOT_META  passed to --riot-champs / --riot-meta when set (builder defaults otherwise)
# build_wrai_pack.py fetches official Riot champion pages (network needed).
set -euo pipefail
VER="${1:?packVersion}"; DATE="${2:?date YYYY-MM-DD}"
[[ "$VER" =~ ^[0-9]+$ ]] || { echo "packVersion must be an integer" >&2; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
WRPATCH_DIR="${WRPATCH_DIR:-$(dirname "$HERE")}"
SRC_DIR="${SRC_DIR:-$WRPATCH_DIR/_src}"
DRAKEWISE_DIR="${DRAKEWISE_DIR:-$SRC_DIR/Drakewise}"
SCRAPER_DIR="${SCRAPER_DIR:-$SRC_DIR/wildrift-scraper-private}"
WRAI_STUDIO_DIR="${WRAI_STUDIO_DIR:-$SRC_DIR/WR-AI-studio-}"
WRAI_SEED="${WRAI_SEED:-$WRAI_STUDIO_DIR/app/src/main/assets/patch_7_3f_seed.json}"
OUT_DIR="${OUT_DIR:-$WRPATCH_DIR}"
KEY="${PACK_SIGNING_KEY_FILE:?set PACK_SIGNING_KEY_FILE}"
DW_DATA="$DRAKEWISE_DIR/app/src/main/assets/data"
read -r P_DEF R_DEF < <(python3 -c 'import json,sys;p=json.load(open(sys.argv[1]))["patches"][0];print(p["version"],p.get("releaseDate",""))' "$DW_DATA/patches.json")
PATCH="${WRAI_PATCH:-$P_DEF}"; REL="${WRAI_PATCH_RELEASE_DATE:-$R_DEF}"
URL_TH="${WRAI_PATCH_URL_TH:-https://wildrift.leagueoflegends.com/th-th/news/game-updates/wild-rift-patch-notes-${PATCH//./-}}"
EXTRA=()
[ -n "${WRAI_RIOT_CHAMPS:-}" ] && EXTRA+=(--riot-champs "$WRAI_RIOT_CHAMPS")
[ -n "${WRAI_RIOT_META:-}" ] && EXTRA+=(--riot-meta "$WRAI_RIOT_META")
STAGE="$(mktemp -d)"; trap 'rm -rf "$STAGE"' EXIT
python3 "$HERE/build_wrai_pack.py" --seed "$WRAI_SEED" --dw "$DW_DATA" --wtm "$SCRAPER_DIR/data" --key "$KEY" \
  --out "$STAGE" --patch "$PATCH" --pack-version "$VER" --date "$DATE" --patch-release-date "$REL" --patch-url-th "$URL_TH" "${EXTRA[@]}"
mkdir -p "$OUT_DIR/wrai"
cp "$STAGE/patch_pack.json" "$STAGE/manifest.json" "$OUT_DIR/wrai/"
[ -n "${WRAI_REPORT_OUT:-}" ] && cp "$STAGE/report.json" "$WRAI_REPORT_OUT"
echo "WR-AI pack #$VER ($PATCH, $DATE) -> $OUT_DIR/wrai"
