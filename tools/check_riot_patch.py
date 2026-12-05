#!/usr/bin/env python3
"""Detect a new official Wild Rift patch-notes article.

Usage: python3 tools/check_riot_patch.py [--patches patches.json]
Fetches https://wildrift.leagueoflegends.com/en-us/news/game-updates/ (fallback /en-us/news/), reads the
Next.js __NEXT_DATA__ JSON (regex on links as fallback), takes the newest "patch-notes-X-Y[z]" article and
compares its version with the newest version in patches.json (default: wr-patch root patches.json).
Prints JSON: {"new": bool, "patch": "7.3h", "url": "...", "title": "...", "publishDate": "...", "known": "7.3g"}
Exit 0 on success (new or not), 2 when the page could not be read/parsed (fail closed: treat as "no change")."""
import json, os, re, sys, urllib.request

BASE = "https://wildrift.leagueoflegends.com"
PAGES = [BASE + "/en-us/news/game-updates/", BASE + "/en-us/news/"]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
args = sys.argv[1:]
patches_path = args[args.index("--patches") + 1] if "--patches" in args else os.path.join(ROOT, "patches.json")
SLUG = re.compile(r"/news/game-updates/(?:wild-rift-)?patch-notes-(\d+)-(\d+)([a-z]?)/?$")


def key(v):
    m = re.fullmatch(r"(\d+)\.(\d+)([a-z]?)", v or "")
    return (int(m.group(1)), int(m.group(2)), m.group(3)) if m else (-1, -1, "")


def fetch(u):
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (wr-patch patch watch)"})
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")


def articles(html):
    out = []
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if m:
        def walk(o):
            if isinstance(o, dict):
                url = ((o.get("action") or {}).get("payload") or {}).get("url") if isinstance(o.get("action"), dict) else None
                if isinstance(url, str) and SLUG.search(url):
                    out.append({"url": url, "title": o.get("title", ""), "publishDate": (o.get("analytics") or {}).get("publishDate", "")})
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(json.loads(m.group(1)))
    if not out:
        out = [{"url": u, "title": "", "publishDate": ""} for u in re.findall(r'href="([^"]*/news/game-updates/[^"]*patch-notes-[^"]*)"', html)]
    for a in out:
        s = SLUG.search(a["url"].split("?")[0])
        a["patch"] = f"{s.group(1)}.{s.group(2)}{s.group(3)}" if s else ""
        if a["url"].startswith("/"):
            a["url"] = BASE + a["url"]
    return [a for a in out if a["patch"]]


found, last_err = [], None
for page in PAGES:
    try:
        found = articles(fetch(page))
        if found:
            break
    except Exception as e:  # noqa: BLE001
        last_err = str(e)
if not found:
    print(json.dumps({"new": False, "error": last_err or "no patch-notes article found"}))
    sys.exit(2)
newest = max(found, key=lambda a: key(a["patch"]))
known = ""
try:
    vs = [p.get("version", "") for p in json.load(open(patches_path, encoding="utf-8")).get("patches", [])]
    known = max(vs, key=key) if vs else ""
except Exception as e:  # noqa: BLE001
    print(json.dumps({"new": False, "error": f"cannot read {patches_path}: {e}"}))
    sys.exit(2)
print(json.dumps({"new": key(newest["patch"]) > key(known), "patch": newest["patch"], "url": newest["url"],
                  "title": newest["title"], "publishDate": newest["publishDate"], "known": known}, ensure_ascii=False))
