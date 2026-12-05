# wr-patch automation

## สรุปภาษาไทย

- repo นี้ (สาธารณะ) เก็บแพ็กข้อมูล OTA ที่เซ็นแล้วของ 2 แอป: **Drakewise** (ไฟล์ที่ root + `icons/`) และ **WR-AI Studio** (`wrai/`)
- โฟลเดอร์ `tools/` มีสคริปต์ครบสำหรับสร้าง เซ็น ตรวจ และเช็กแพตช์ใหม่ บน GitHub runner ได้เลย ไม่ต้องใช้ Hark
- งาน GitHub Actions ที่ติดตั้งแล้ว:
  1. **อัปเดตสถิติรายวัน (`.github/workflows/daily-stats.yml`)** เวลา 14:00 น. เวลาไทย (`cron: "0 7 * * *"`, หลังแหล่งสถิติอัปเดตตอน 06:00 UTC): ดึงข้อมูล WrTrueMeta → สร้างแพ็ก Drakewise → สร้างแพ็ก WR-AI → ตรวจ → push (เพิ่ม `packVersion` +1 เฉพาะเมื่อข้อมูลจริงเปลี่ยน)
  2. **เฝ้าแพตช์ (`.github/workflows/patch-watch.yml`)** วันพุธและพฤหัส 08:00 น. เวลาไทย (`cron: "0 1 * * 3,4"`): รัน `tools/check_riot_patch.py` ถ้าเจอแพตช์ใหม่ให้เปิด Issue แจ้งเตือน (ไม่สร้างหรือเซ็นแพ็กอัตโนมัติ)
- **วิธีสั่งรันด้วยตนเอง (Manual Run):** ไปที่แท็บ **Actions** ของ repo `yooyoo78/wr-patch` → เลือก workflow ที่ต้องการ (**Daily Stats Pack** หรือ **Patch Watch**) → กด **Run workflow** → เลือก branch `main` → กด **Run workflow**
- **ความหมายของแต่ละ Issue ที่ระบบเปิดอัตโนมัติ:**
  - `Daily stats pack failed validation`: แพ็กที่สร้างใหม่ไม่ผ่านการตรวจ `tools/validate_pack.py` (เช่น ลายเซ็นไม่ตรง, sha256 ไม่ตรง, ไฟล์ใหญ่เกิน, ค่า rate นอกช่วง 0–100, จำนวนแชมเปียนลดลง >30%, หรือ `packVersion` ไม่เพิ่มขึ้น) ระบบจะ **หยุดทันทีและไม่ push** — ให้เปิดดู log ท้าย Issue เพื่อแก้ไขต้นเหตุก่อนรันใหม่
  - `New Wild Rift patch <patch> detected`: พบแพตช์ทางการใหม่บนเว็บ Riot ที่ยังไม่มีใน `patches.json` — ให้มนุษย์อัปเดต `patches.json` และ `tools/overrides/riot_official.json` ใน repo `yooyoo78/Drakewise` แล้วค่อยสั่งรัน **Daily Stats Pack** ด้วยตนเอง
- Secrets ที่ต้องเพิ่มใน repo นี้: `PACK_SIGNING_KEY_PEM` (วางไฟล์ PEM คีย์ส่วนตัวทั้งไฟล์) และ `DATA_REPOS_TOKEN` (fine-grained PAT อ่านอย่างเดียว ของ Drakewise + wildrift-scraper-private)
- กฎ: ห้ามแตะ `secret.txt` • ถ้าขั้นใดล้มเหลวให้หยุด ไม่ push (fail closed) • ห้ามใช้ข้อมูล wrmeta.net • ข้อมูลทางการของ Riot ทับข้อมูลชุมชนเสมอ (ทำเป็นขั้นสุดท้าย) • ให้เครดิต WrTrueMeta • ห้าม commit คีย์ส่วนตัว/โทเคน

---

## 1. Architecture

```
yooyoo78/wildrift-scraper-private (private, WrTrueMeta data; own daily scrape-cn.yml 06:00 UTC)
        │  web-next/src/data/*.json, data/wr_icons.json, data/items.json, web-next/public/** (icons)
        ▼
tools/import_wrtruemeta.py  ──runs inside──►  yooyoo78/Drakewise (private) app/src/main/assets/{data,icons}
tools/apply_riot_overrides.py (Riot official fields, ALWAYS LAST; canonical file Drakewise tools/overrides/riot_official.json)
tools/sign_pack.sh  ──► Drakewise pack (manifest schema 2, signed payload v2)  ──► wr-patch root + icons/
        │
        ▼  (reads the freshly imported Drakewise assets/data)
tools/build_wrai_pack.py  + yooyoo78/WR-AI-studio- (public) seed app/src/main/assets/patch_7_3f_seed.json
        ──► wr-patch/wrai/manifest.json + wrai/patch_pack.json
tools/validate_pack.py  ──► fail closed before any commit
```

Apps read:
- Drakewise: `https://raw.githubusercontent.com/yooyoo78/wr-patch/main/manifest.json` (+ files listed in it).
  Signed payload: `drakewise-pack-v2\n<packVersion>\n<dataVersion>\n<key>=<sha256>\n...` (keys sorted, LC_ALL=C), ECDSA P-256/SHA-256, base64 DER. `minAppVersion` is advisory (not signed).
- WR-AI Studio: `https://raw.githubusercontent.com/yooyoo78/wr-patch/main/wrai/manifest.json` then `wrai/patch_pack.json`. Signature = SHA256withECDSA over the raw `patch_pack.json` bytes.
- Both use the same key. Public key: `tools/pack_public_key.pem` (Base64 SPKI `MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEYohwBMz5erKdlvdQ+mq72dfcb7VnhkEiZcmIE+olcaw7fmc/aD2QwkAQyd6Y+9EkA+Q+ZJ4XMbmh6xs73rOTyA==`).

Config with every slug, path, schedule and secret name: `automation/config.json`.

## 2. Runner layout

```
$GITHUB_WORKSPACE/                     = wr-patch checkout (actions/checkout, default token, fetch-depth 0)
$GITHUB_WORKSPACE/_src/Drakewise                  yooyoo78/Drakewise                (token: DATA_REPOS_TOKEN)
$GITHUB_WORKSPACE/_src/wildrift-scraper-private   yooyoo78/wildrift-scraper-private (token: DATA_REPOS_TOKEN)
$GITHUB_WORKSPACE/_src/WR-AI-studio-              yooyoo78/WR-AI-studio-            (public, no token)
```

`_src/` must never be committed (add it to `.gitignore` or `git add` only pack paths). All scripts take these env overrides:
`WRPATCH_DIR` (default: parent of tools/), `SRC_DIR` (default `$WRPATCH_DIR/_src`), `DRAKEWISE_DIR`, `SCRAPER_DIR`, `WRAI_STUDIO_DIR`, `OUT_DIR` (default `$WRPATCH_DIR`), `PACK_SIGNING_KEY_FILE` (required), `MIN_APP_VERSION` (default: value in current `manifest.json`), `WRAI_PATCH`, `WRAI_PATCH_RELEASE_DATE`, `WRAI_PATCH_URL_TH`, `WRAI_RIOT_CHAMPS`, `WRAI_RIOT_META`, `WRAI_REPORT_OUT`.

Tools needed on the runner: python3 (3.10+), `pip install -r tools/requirements.txt` (Pillow), openssl, bash, git (all present on `ubuntu-latest`).

## 3. Workflow A: daily stats update (tier / win / pick / ban / builds, both apps)

Schedule `cron: "0 7 * * *"` (UTC) = 14:00 Asia/Bangkok. Also allow `workflow_dispatch`.
`permissions: contents: write`. `concurrency: { group: wr-patch-publish, cancel-in-progress: false }`.

Commands in order (bash, `set -euo pipefail`, working dir = wr-patch checkout):

```bash
# 1. checkout (actions/checkout@v4) wr-patch; then the three sources into _src/ (see layout above)
pip install -r tools/requirements.txt

# 2. key -> temp file (never echo it)
umask 077; KEYF="$RUNNER_TEMP/pack_key.pem"
printf '%s\n' "$PACK_SIGNING_KEY_PEM" > "$KEYF"        # env: PACK_SIGNING_KEY_PEM: ${{ secrets.PACK_SIGNING_KEY_PEM }}
openssl pkey -in "$KEYF" -pubout | diff - tools/pack_public_key.pem   # wrong key -> fail
export PACK_SIGNING_KEY_FILE="$KEYF"

# 3. baseline = what is published now (for regression checks)
git worktree add "$RUNNER_TEMP/baseline" HEAD

# 4. versions
DW_VER=$(python3 tools/next_pack_version.py drakewise)
WRAI_VER=$(python3 tools/next_pack_version.py wrai)
DATE=$(TZ=Asia/Bangkok date +%F)                 # 2026-12-06
DATAVER=$(TZ=Asia/Bangkok date +%Y.%m.%d)        # 2026.12.06 (if already published today use 2026.12.06b)

# 5. build (Drakewise first: WR-AI reads its imported data)
bash tools/build_drakewise.sh "$DW_VER" "$DATAVER"
bash tools/build_wrai.sh "$WRAI_VER" "$DATE"

# 6. validate (exit 1 = stop, publish nothing)
python3 tools/validate_pack.py --drakewise . --wrai wrai --baseline "$RUNNER_TEMP/baseline"

# 7. publish only pack paths; skip if the data did not change
git add manifest.json ./*.json icons wrai/manifest.json wrai/patch_pack.json   # never _src/, never secret.txt
git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
    commit -m "Daily data packs: Drakewise #$DW_VER ($DATAVER), WR-AI #$WRAI_VER ($DATE)"
git pull --rebase origin main && git push origin HEAD:main
rm -f "$KEYF"
```

"No change" rule (recommended): before step 4, compare the data the packs would get (e.g. run the builds into `OUT_DIR=$RUNNER_TEMP/try` and `cmp` every JSON except `manifest.json`, and `wrai/patch_pack.json` minus its `lastUpdated`/`packVersion` fields) with the published ones; if identical, exit 0 without committing, so `packVersion` only rises on a real change. Every publish must be exactly +1 over the published manifest (`next_pack_version.py`); never reuse or skip numbers.

Note: `git add ./*.json` at root also matches `patches.json` etc. — that is intended (they are pack files). `sign_pack.sh` only signs files that exist in Drakewise `assets/data`; anything else at root is ignored by the app.

## 4. Workflow B: patch watch (Wed + Thu 08:00 Bangkok)

Schedule `cron: "0 1 * * 3,4"` (UTC) = Wed and Thu 08:00 Asia/Bangkok (Wild Rift patches usually go live Wednesday ~16:00–17:00 Bangkok, so Thursday catches same-day releases). Also `workflow_dispatch`. `permissions: contents: read, issues: write`.

```bash
OUT=$(python3 tools/check_riot_patch.py) || { echo "patch page unreadable: $OUT"; exit 0; }  # exit 2 = fail closed, no action
echo "$OUT"
# {"new": true|false, "patch": "7.3h", "url": "...", "title": "...", "publishDate": "...", "known": "7.3g"}
```

When `new` is true: open one GitHub issue (skip if an open issue with the same title exists), title `New Wild Rift patch <patch> detected`, body with url/title/publishDate and the checklist below. Do NOT publish a pack that claims the new patch automatically: official patch-note content lives in Drakewise `app/src/main/assets/data/patches.json` (curated from the Riot article, bilingual) and the Riot overrides in Drakewise `tools/overrides/riot_official.json`. Once those are updated in the Drakewise repo, the next daily run (or a manual dispatch of workflow A) picks them up; `build_wrai.sh` takes the newest version from that patches.json (`WRAI_PATCH` to override). It may also trigger workflow A once (`gh workflow run`) to refresh stats.

`check_riot_patch.py` compares against `patches.json` at the wr-patch root (the published Drakewise pack); pass `--patches <file>` to use another. It reads `https://wildrift.leagueoflegends.com/en-us/news/game-updates/` (fallback `/en-us/news/`) via the page's `__NEXT_DATA__` JSON; article slugs look like `/en-us/news/game-updates/wild-rift-patch-notes-7-3g`.

## 5. Secrets (Settings → Secrets and variables → Actions → New repository secret, in yooyoo78/wr-patch)

1. `PACK_SIGNING_KEY_PEM` — open the ECDSA P-256 private key file (`-----BEGIN PRIVATE KEY-----` / `EC PRIVATE KEY` … `-----END …-----`) and paste the whole text as-is, including the BEGIN/END lines. Same key for both apps. Its public half must equal `tools/pack_public_key.pem` (workflow step 2 checks this).
2. `DATA_REPOS_TOKEN` — fine-grained personal access token:
   GitHub → Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token →
   Resource owner `yooyoo78` → Repository access "Only select repositories": `yooyoo78/Drakewise`, `yooyoo78/wildrift-scraper-private` →
   Permissions → Repository permissions → **Contents: Read-only** (Metadata: Read-only is added automatically) → expiry (e.g. 1 year; renew before it lapses) → Generate → copy → save as the secret.
   Use it only as `token:` for the two private `actions/checkout` steps. Pushing to wr-patch uses the built-in `GITHUB_TOKEN` (`permissions: contents: write`).

## 6. Safety rules (fail closed)

- Never read, print, modify or delete `secret.txt` (if it exists). Never commit private keys, keystores (`*.p12`, `*.pem` other than `tools/pack_public_key.pem`), tokens, or `_src/`.
- Any failing step stops the job before `git commit`; never publish a partially built or unvalidated pack. `validate_pack.py` must pass (signatures, sha256s, JSON, ≤8 MB/file, ≤32 MB/pack, champion count not dropping >30 %, rates 0–100, packVersion increasing).
- No data from wrmeta.net (its ToS forbids scraping/republishing). Community data source is WrTrueMeta (permission given); keep the credit lines ("Data credit: WrTrueMeta (wrtruemeta.com)") in manifests/notes.
- Riot official overrides are applied last (`import_wrtruemeta.py` calls them, `build_drakewise.sh` applies again, `sign_pack.sh` refuses to sign if any differ).
- `packVersion` +1 on every publish, per app, read from the published manifest.
- One publisher at a time: `concurrency: wr-patch-publish` on every workflow that pushes; always `git pull --rebase` before `git push`; never force-push.
- Never print the key (`set +x` around key handling; GitHub masks secrets but files are not masked).

## 7. Run locally (same as a runner)

```bash
git clone https://github.com/yooyoo78/wr-patch.git && cd wr-patch
mkdir _src
git clone https://github.com/yooyoo78/Drakewise.git _src/Drakewise                       # private
git clone https://github.com/yooyoo78/wildrift-scraper-private.git _src/wildrift-scraper-private   # private
git clone https://github.com/yooyoo78/WR-AI-studio-.git _src/WR-AI-studio-
pip install -r tools/requirements.txt
export PACK_SIGNING_KEY_FILE=/path/outside/repo/pack_signing.pem
export OUT_DIR=/tmp/wrpatch-out            # omit to write into the repo root (real publish)
bash tools/build_drakewise.sh "$(python3 tools/next_pack_version.py drakewise)" "$(TZ=Asia/Bangkok date +%Y.%m.%d)"
bash tools/build_wrai.sh "$(python3 tools/next_pack_version.py wrai)" "$(TZ=Asia/Bangkok date +%F)"
python3 tools/validate_pack.py --drakewise "$OUT_DIR" --wrai "$OUT_DIR/wrai" --baseline .
python3 tools/check_riot_patch.py
```

## 8. Files in tools/

| file | purpose |
|---|---|
| `import_wrtruemeta.py` | WrTrueMeta → Drakewise assets (copy of Drakewise `tools/`; run with cwd = Drakewise checkout, arg = scraper checkout) |
| `apply_riot_overrides.py` | Riot official fields; ROOT = `$DRAKEWISE_ROOT` / cwd; overrides = `$RIOT_OVERRIDES` → Drakewise `tools/overrides/riot_official.json` → `tools/overrides/riot_official.json` |
| `sign_pack.sh` | signs the Drakewise pack (schema 2), unchanged copy |
| `build_wrai_pack.py` | builds + signs the WR-AI pack (`--seed --dw --wtm --key --out --patch --pack-version --date --patch-release-date --patch-url-th --riot-champs --riot-meta`); fetches official Riot champion pages |
| `build_drakewise.sh <packVersion> <dataVersion>` | import → overrides → sign → copy to `$OUT_DIR` (root files + `icons/`), keeps minAppVersion |
| `build_wrai.sh <packVersion> <date>` | writes `$OUT_DIR/wrai/manifest.json` + `patch_pack.json` |
| `next_pack_version.py drakewise\|wrai` | prints published packVersion + 1 |
| `validate_pack.py` | fail-closed checks (see §6) |
| `check_riot_patch.py` | newest official patch-notes article vs `patches.json` |
| `pack_public_key.pem` | public verification key (safe to publish) |

When the Drakewise copies change upstream (`tools/import_wrtruemeta.py`, `apply_riot_overrides.py`, `sign_pack.sh` in yooyoo78/Drakewise), re-copy them here (keep the ROOT/OVERRIDES block of `apply_riot_overrides.py`).
