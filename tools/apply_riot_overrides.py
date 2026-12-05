#!/usr/bin/env python3
"""Apply Riot official fields from tools/overrides/riot_official.json onto the bundled data.

Usage: python3 tools/apply_riot_overrides.py [--check]
Touches only the fields an override lists, in app/src/main/assets/data/champions.json (roles, difficulty,
ability nameEn by slot, officialSource) and champion_details.json (ability names by key, when that champion
has details). Run it last after any import (tools/import_wrtruemeta.py calls it itself), then re-sign the pack.
--check changes nothing and exits 1 when a file disagrees with an override (CI / pre-sign check).
Riot official data wins over community data (WrTrueMeta).
"""
import json, os, sys

# wr-patch copy: ROOT is the Drakewise checkout (env DRAKEWISE_ROOT, else the current dir when it has app/,
# else this script's parent). Overrides: env RIOT_OVERRIDES, else <ROOT>/tools/overrides/riot_official.json
# (canonical, in the Drakewise repo), else the copy next to this script (tools/overrides/riot_official.json).
_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("DRAKEWISE_ROOT") or (os.getcwd() if os.path.isdir(os.path.join(os.getcwd(), "app")) else os.path.dirname(_HERE))
OVERRIDES = os.environ.get("RIOT_OVERRIDES") or next((p for p in (os.path.join(ROOT, "tools", "overrides", "riot_official.json"),
                                                                 os.path.join(_HERE, "overrides", "riot_official.json")) if os.path.exists(p)))
DATA = os.path.join(ROOT, "app", "src", "main", "assets", "data")
KEY = {"P": "PASSIVE", "PASSIVE": "PASSIVE"}


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def save(p, obj, compact):
    with open(p, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.write("\n")


def is_compact(p):
    with open(p, encoding="utf-8") as f:
        head = f.read(64)
    return "\n" not in head.strip()


def apply(check=False):
    ov = load(OVERRIDES)["champions"]
    diffs = []
    cp = os.path.join(DATA, "champions.json")
    champs_doc = load(cp)
    by_id = {c["id"]: c for c in champs_doc["champions"]}
    for cid, o in ov.items():
        c = by_id.get(cid)
        if c is None:
            diffs.append(f"{cid}: not in champions.json")
            continue
        for field in ("roles", "difficulty", "officialSource"):
            if field in o and c.get(field) != o[field]:
                diffs.append(f"{cid}.{field}: {c.get(field)!r} -> {o[field]!r}")
                c[field] = o[field]
        for a in c.get("abilities") or []:
            want = (o.get("abilities") or {}).get(a.get("slot"))
            if want and a.get("nameEn") != want:
                diffs.append(f"{cid}.abilities[{a.get('slot')}].nameEn: {a.get('nameEn')!r} -> {want!r}")
                if a.get("nameTh") in (None, "", a.get("nameEn")):
                    a["nameTh"] = want
                a["nameEn"] = want
    dp = os.path.join(DATA, "champion_details.json")
    details_doc = load(dp) if os.path.exists(dp) else None
    if details_doc:
        for cid, o in ov.items():
            d = (details_doc.get("champions") or {}).get(cid)
            if not d:
                continue
            names = o.get("abilities") or {}
            for a in d.get("abilities") or []:
                k = (a.get("key") or "").upper()
                want = names.get(k) or names.get("P" if k == "PASSIVE" else "")
                if want and a.get("name") != want:
                    diffs.append(f"details {cid}.{k}.name: {a.get('name')!r} -> {want!r}")
                    a["name"] = want
    if check:
        for d in diffs:
            print("DIFF", d)
        print(f"riot overrides: {len(ov)} champion(s), {len(diffs)} difference(s)")
        return 1 if diffs else 0
    if diffs:
        save(cp, champs_doc, is_compact(cp))
        if details_doc:
            save(dp, details_doc, is_compact(dp))
    for d in diffs:
        print("applied", d)
    print(f"riot overrides applied: {len(ov)} champion(s), {len(diffs)} change(s)")
    return 0


if __name__ == "__main__":
    sys.exit(apply(check="--check" in sys.argv[1:]))
