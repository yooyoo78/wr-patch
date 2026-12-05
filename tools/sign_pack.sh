#!/usr/bin/env bash
# Build a signed Drakewise data pack (manifest schema 2).
# Usage: tools/sign_pack.sh <private_key.pem> <packVersion> <dataVersion> [out_dir] [icons_dir]
# Copies the required files app/src/main/assets/data/{champions,patches,items}.json plus every
# extra that exists there ({champion_details,counters,spells,runes,meta,builds,movers,draft}.json)
# into out_dir (default: datapack/) and writes manifest.json signed with ECDSA P-256 / SHA-256.
# Icons: every icons_dir/<kind>/<name>.webp (default icons_dir: datapack-icons/) is copied to
# out_dir/icons/<kind>/<name>.webp and listed as key "icon:<kind>/<name>". Only icons that are NOT
# bundled in the APK belong there (the script fails if one is), max 256 KB each.
# Signed payload (v2), keep in sync with DataPackVerifier.payloadV2:
#   drakewise-pack-v2\n<packVersion>\n<dataVersion>\n<key>=<sha256>\n... (every file and icon, sorted by key, LC_ALL=C)
# Guides and gold values stay bundled in the APK and are not part of the pack.
# MIN_APP_VERSION=<versionCode> (env, optional): written as "minAppVersion" so apps >= v1.5.1 with a lower
# versionCode show "needs an app update" instead of installing. Advisory, not in the signed payload.
# Before signing, Riot official overrides are checked (tools/apply_riot_overrides.py --check).
# NEVER commit the private key. Keep it outside the repo.
set -euo pipefail
KEY="$1"; VER="$2"; DATAVER="$3"; OUT="${4:-datapack}"; ICONS="${5:-datapack-icons}"
MINAPP="${MIN_APP_VERSION:-0}"
[[ "$MINAPP" =~ ^[0-9]+$ ]] || { echo "MIN_APP_VERSION must be a number" >&2; exit 1; }
python3 "$(dirname "$0")/apply_riot_overrides.py" --check || { echo "Riot official overrides not applied: run tools/apply_riot_overrides.py" >&2; exit 1; }
SRC="app/src/main/assets/data"
BUNDLED_ICONS="app/src/main/assets/icons"
REQUIRED="champions patches items"
EXTRAS="champion_details counters spells runes meta builds movers draft"
mkdir -p "$OUT"
KEYS=""
for f in $REQUIRED; do cp "$SRC/$f.json" "$OUT/$f.json"; KEYS="$KEYS $f"; done
for f in $EXTRAS; do
  if [ -f "$SRC/$f.json" ]; then cp "$SRC/$f.json" "$OUT/$f.json"; KEYS="$KEYS $f"; else rm -f "$OUT/$f.json"; fi
done
rm -rf "$OUT/icons"
declare -A KPATH
for k in $KEYS; do KPATH[$k]="$k.json"; done
if [ -d "$ICONS" ]; then
  for kind in champions abilities items runes spells; do
    [ -d "$ICONS/$kind" ] || continue
    for f in "$ICONS/$kind"/*.webp; do
      [ -e "$f" ] || continue
      name=$(basename "$f" .webp)
      [[ "$name" =~ ^[a-z0-9_-]{1,64}$ ]] || { echo "bad icon name: $f" >&2; exit 1; }
      [ -e "$BUNDLED_ICONS/$kind/$name.webp" ] && { echo "already bundled in the APK, remove from $ICONS: $kind/$name" >&2; exit 1; }
      [ "$(stat -c %s "$f")" -le 262144 ] || { echo "icon over 256 KB: $f" >&2; exit 1; }
      mkdir -p "$OUT/icons/$kind"; cp "$f" "$OUT/icons/$kind/$name.webp"
      KEYS="$KEYS icon:$kind/$name"; KPATH["icon:$kind/$name"]="icons/$kind/$name.webp"
    done
  done
fi
sha() { sha256sum "$1" | cut -d' ' -f1; }
SORTED=$(printf '%s\n' $KEYS | LC_ALL=C sort)
PAYLOAD=$(printf 'drakewise-pack-v2\n%s\n%s' "$VER" "$DATAVER")
FILES_JSON=""
for k in $SORTED; do
  P="${KPATH[$k]}"
  H=$(sha "$OUT/$P")
  PAYLOAD="$PAYLOAD"$'\n'"$k=$H"
  [ -n "$FILES_JSON" ] && FILES_JSON="$FILES_JSON,"$'\n'
  FILES_JSON="$FILES_JSON    \"$k\": { \"path\": \"$P\", \"sha256\": \"$H\" }"
done
SIG=$(printf '%s' "$PAYLOAD" | openssl dgst -sha256 -sign "$KEY" | base64 -w0)
cat > "$OUT/manifest.json" <<JSON
{
  "schema": 2,
  "packVersion": $VER,
  "dataVersion": "$DATAVER",
  "minAppVersion": $MINAPP,
  "source": "Core: Drakewise (official Riot patch notes and champion pages). Extras: WrTrueMeta (community data). Pack icons: Riot Wild Rift champion pages. Riot official fields override community data.",
  "files": {
$FILES_JSON
  },
  "signature": "$SIG"
}
JSON
echo "Signed pack v$VER (schema 2, $(echo $SORTED | wc -w) entries incl. icons) -> $OUT/manifest.json"
