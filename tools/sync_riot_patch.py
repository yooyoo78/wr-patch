#!/usr/bin/env python3
"""Sync Riot official patch info into Drakewise and wr-patch patches.json.

Usage:
  python3 tools/sync_riot_patch.py [--drakewise-data DIR] [--root-patches FILE] [--force-patch VERSION]

If a newer Riot patch is detected (or forced) that does not exist in patches.json,
it automatically adds a valid patch entry with bilingual headlines and Riot source link,
ensuring builds do not stall waiting for manual updates.
"""
import argparse, datetime, json, os, re, subprocess, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

ap = argparse.ArgumentParser()
ap.add_argument("--drakewise-data", default=os.path.join(ROOT, "_src", "Drakewise", "app", "src", "main", "assets", "data"))
ap.add_argument("--root-patches", default=os.path.join(ROOT, "patches.json"))
ap.add_argument("--force-patch", default=os.environ.get("FORCE_PATCH", ""))
args = ap.parse_args()


def load_json(p):
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return None


def save_json(p, doc):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")


def detect_riot_patch(known_patches_file):
    cmd = [sys.executable, os.path.join(HERE, "check_riot_patch.py"), "--patches", known_patches_file]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout.strip())
    except Exception:
        return None


def fetch_article_details(url, patch_ver):
    details = {
        "summaryEn": f"Official Wild Rift patch {patch_ver} notes and balance updates.",
        "summaryTh": f"อัปเดตสมดุลแชมเปียน ไอเทม และระบบเกมในแพตช์ {patch_ver} ตามประกาศทางการของ Riot Games",
        "headlineEn": f"Patch {patch_ver}: Official balance update",
        "headlineTh": f"แพตช์ {patch_ver}: อัปเดตสมดุลทางการจาก Riot Games",
        "changes": []
    }
    if not url:
        return details
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (wr-patch sync)"})
        html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "replace")
        m_desc = re.search(r'<meta\s+name=["\']description["\']\s+content=["\']([^"\']+)["\']', html, re.I)
        if m_desc and m_desc.group(1).strip():
            desc = m_desc.group(1).strip()
            details["summaryEn"] = desc
            first_clause = desc.split(".")[0].strip()
            if first_clause:
                details["headlineEn"] = f"Patch {patch_ver}: {first_clause}"
        champs_found = []
        for m in re.finditer(r'<h[234][^>]*>([A-Za-z0-9\'\s\.\-]+)</h[234]>', html):
            h = m.group(1).strip()
            if 2 < len(h) < 25 and h.isupper() and not any(w in h for w in [
                "GAME", "UPDATES", "PATCH", "NOTES", "CONTENT", "REMINDER", "SYSTEM", "SKIN", "TABLE", "RELATED", "SOCIAL"
            ]):
                cname = h.title()
                if cname not in champs_found:
                    champs_found.append(cname)
        if champs_found:
            details["changes"] = [
                {
                    "targetName": c,
                    "changeType": "ADJUST",
                    "detailEn": f"{c} balance adjustments in patch {patch_ver}.",
                    "detailTh": f"ปรับสมดุล {c} ในแพตช์ {patch_ver}"
                }
                for c in champs_found
            ]
    except Exception:
        pass
    return details


def main():
    dw_patches = os.path.join(args.drakewise_data, "patches.json")
    target_ref = dw_patches if os.path.isfile(dw_patches) else args.root_patches
    if not os.path.isfile(target_ref):
        print(f"Warning: Neither {dw_patches} nor {args.root_patches} exists. Skipping patch sync.")
        sys.exit(0)

    target_patch = args.force_patch.strip()
    riot_url = ""
    pub_date = ""

    if not target_patch:
        detected = detect_riot_patch(target_ref)
        if detected and detected.get("new"):
            target_patch = detected.get("patch", "")
            riot_url = detected.get("url", "")
            pub_date = (detected.get("publishDate") or "").split("T")[0]
        else:
            print("No newer Riot patch detected. Everything up to date.")
            sys.exit(0)

    if not target_patch:
        print("No patch to sync.")
        sys.exit(0)

    if not pub_date:
        pub_date = datetime.date.today().isoformat()
    if not riot_url:
        slug = target_patch.replace(".", "-")
        riot_url = f"https://wildrift.leagueoflegends.com/en-us/news/game-updates/wild-rift-patch-notes-{slug}"

    print(f"Syncing patch {target_patch} ({pub_date}) from {riot_url}...")
    details = fetch_article_details(riot_url, target_patch)

    entry = {
        "version": target_patch,
        "releaseDate": pub_date,
        "headlineEn": details["headlineEn"],
        "headlineTh": details["headlineTh"],
        "summaryEn": details["summaryEn"],
        "summaryTh": details["summaryTh"],
        "sourceLabel": f"Official Wild Rift Patch {target_patch} Notes (wildrift.leagueoflegends.com, {pub_date})",
        "changes": details["changes"],
        "sourceUrl": riot_url
    }

    modified_count = 0
    for path in (dw_patches, args.root_patches):
        if not os.path.isfile(path):
            continue
        doc = load_json(path)
        if not doc or not isinstance(doc.get("patches"), list):
            continue
        existing_versions = [p.get("version") for p in doc["patches"]]
        if target_patch in existing_versions:
            print(f"Patch {target_patch} already exists in {path}.")
            continue
        doc["patches"].insert(0, entry)
        save_json(path, doc)
        print(f"Successfully prepended patch {target_patch} into {path}")
        modified_count += 1

    print(f"Done syncing patch {target_patch}. Modified {modified_count} file(s).")


if __name__ == "__main__":
    main()
