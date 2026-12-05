#!/usr/bin/env python3
"""Fail-closed validation of the Drakewise and/or WR-AI packs before publishing.

Usage: python3 tools/validate_pack.py [--drakewise DIR] [--wrai DIR] [--baseline DIR] [--pubkey PEM]
  --drakewise DIR  dir with manifest.json (schema 2) + files + icons/   (e.g. the wr-patch root)
  --wrai DIR       dir with manifest.json + patch_pack.json              (e.g. <root>/wrai)
  --baseline DIR   previous published wr-patch root (e.g. a checkout of origin/main). Enables the
                   champion-count (<=30% drop) and packVersion (must increase) checks.
  --pubkey PEM     default tools/pack_public_key.pem
Checks: ECDSA P-256/SHA-256 signatures (openssl), every sha256, JSON validity, <=8 MB per file,
<=32 MB per pack, rates (wr/pick/ban, winRatePct/pickRatePct/banRatePct) within 0-100.
Exit 0 = OK, 1 = failed (do NOT publish)."""
import argparse, base64, hashlib, json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("--drakewise"); ap.add_argument("--wrai"); ap.add_argument("--baseline")
ap.add_argument("--pubkey", default=os.path.join(HERE, "pack_public_key.pem"))
a = ap.parse_args()
if not (a.drakewise or a.wrai):
    sys.exit(__doc__)
FILE_MAX, PACK_MAX = 8 * 1024 * 1024, 32 * 1024 * 1024
errors = []
err = errors.append


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def load(p):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        err(f"invalid JSON {p}: {e}")
        return None


def verify(data: bytes, sig_b64: str) -> bool:
    with tempfile.TemporaryDirectory() as t:
        d, s = os.path.join(t, "d"), os.path.join(t, "s")
        open(d, "wb").write(data)
        try:
            open(s, "wb").write(base64.b64decode(sig_b64, validate=True))
        except Exception:  # noqa: BLE001
            return False
        r = subprocess.run(["openssl", "dgst", "-sha256", "-verify", a.pubkey, "-signature", s, d], capture_output=True)
        return r.returncode == 0


def rates(obj, where):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("wr", "pick", "ban", "winRatePct", "pickRatePct", "banRatePct", "oldWr", "newWr", "pickRate", "winRate", "banRate") \
                    and isinstance(v, (int, float)) and not 0 <= v <= 100:
                err(f"{where}: {k}={v} outside 0-100")
            else:
                rates(v, where)
    elif isinstance(obj, list):
        for v in obj:
            rates(v, where)


def size(p, total):
    s = os.path.getsize(p)
    if s > FILE_MAX:
        err(f"{p} is {s} bytes (> 8 MB)")
    return total + s


def drakewise(root):
    m = load(os.path.join(root, "manifest.json"))
    if not m:
        return None
    if m.get("schema") != 2:
        err("drakewise: manifest schema != 2")
    for f in ("packVersion", "dataVersion", "files", "signature"):
        if f not in m:
            err(f"drakewise: manifest missing {f}")
    if errors:
        return None
    total, lines = 0, ["drakewise-pack-v2", str(m["packVersion"]), m["dataVersion"]]
    for k in sorted(m["files"], key=lambda s: s.encode()):
        e = m["files"][k]
        p = os.path.join(root, e["path"])
        if not os.path.isfile(p):
            err(f"drakewise: missing {e['path']}"); continue
        total = size(p, total)
        if sha(p) != e["sha256"]:
            err(f"drakewise: sha256 mismatch {e['path']}")
        if p.endswith(".json"):
            doc = load(p)
            if doc is not None:
                rates(doc, f"drakewise/{e['path']}")
        lines.append(f"{k}={e['sha256']}")
    for req in ("champions", "patches", "items"):
        if req not in m["files"]:
            err(f"drakewise: required file {req} not in manifest")
    if total > PACK_MAX:
        err(f"drakewise: pack {total} bytes (> 32 MB)")
    if not verify("\n".join(lines).encode(), m["signature"]):
        err("drakewise: SIGNATURE INVALID")
    champs = load(os.path.join(root, "champions.json")) or {}
    return m, len(champs.get("champions", []))


def wrai(d):
    m = load(os.path.join(d, "manifest.json"))
    if not m:
        return None
    pf = os.path.join(d, m.get("packFileName", "patch_pack.json"))
    if not os.path.isfile(pf):
        err("wrai: pack file missing"); return None
    data = open(pf, "rb").read()
    size(pf, 0)
    if hashlib.sha256(data).hexdigest() != m.get("packSha256"):
        err("wrai: packSha256 mismatch")
    if not verify(data, m.get("packSignatureBase64", "")):
        err("wrai: SIGNATURE INVALID")
    pack = load(pf) or {}
    if pack.get("packVersion") not in (None, m.get("packVersion")):
        err(f"wrai: pack packVersion {pack.get('packVersion')} != manifest {m.get('packVersion')}")
    rates(pack, "wrai/patch_pack.json")
    return m, len(pack.get("champions", []))


def compare(name, new, old):
    if not new or not old:
        return
    (nm, nc), (om, oc) = new, old
    if int(nm["packVersion"]) <= int(om["packVersion"]):
        err(f"{name}: packVersion {nm['packVersion']} not greater than published {om['packVersion']}")
    if oc and nc < oc * 0.7:
        err(f"{name}: champion count dropped {oc} -> {nc} (>30%)")


summary = {}
saved = list(errors)
if a.drakewise:
    r = drakewise(a.drakewise)
    summary["drakewise"] = r and {"packVersion": r[0]["packVersion"], "dataVersion": r[0]["dataVersion"], "champions": r[1], "files": len(r[0]["files"])}
    if a.baseline and os.path.exists(os.path.join(a.baseline, "manifest.json")):
        e0 = len(errors); b = drakewise(a.baseline); del errors[e0:]  # baseline problems are not ours
        compare("drakewise", r, b)
if a.wrai:
    r = wrai(a.wrai)
    summary["wrai"] = r and {"packVersion": r[0]["packVersion"], "patchVersion": r[0].get("patchVersion"), "champions": r[1]}
    if a.baseline and os.path.exists(os.path.join(a.baseline, "wrai", "manifest.json")):
        e0 = len(errors); b = wrai(os.path.join(a.baseline, "wrai")); del errors[e0:]
        compare("wrai", r, b)
print(json.dumps({"ok": not errors, "summary": summary, "errors": errors[:50]}, ensure_ascii=False, indent=1))
sys.exit(1 if errors else 0)
