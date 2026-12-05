#!/usr/bin/env python3
"""Print the next packVersion (current + 1).
Usage: python3 tools/next_pack_version.py drakewise|wrai [--root <wr-patch dir>]
drakewise reads <root>/manifest.json, wrai reads <root>/wrai/manifest.json."""
import json, os, sys
args = sys.argv[1:]
if not args or args[0] not in ("drakewise", "wrai"):
    sys.exit(__doc__)
root = args[args.index("--root") + 1] if "--root" in args else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
path = os.path.join(root, "manifest.json" if args[0] == "drakewise" else "wrai/manifest.json")
print(int(json.load(open(path, encoding="utf-8"))["packVersion"]) + 1)
