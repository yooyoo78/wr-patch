#!/usr/bin/env python3
"""Import icons + reference data from the WrTrueMeta repo (yooyoo78/wildrift-scraper-private).

Usage: python3 tools/import_wrtruemeta.py <path-to-wildrift-scraper-private>
Writes app/src/main/assets/icons/** (WebP, downscaled) and app/src/main/assets/data/{champion_details,counters,spells,runes}.json,
and merges missing completed items into items.json. Re-run after the source repo updates, then re-sign the data pack.
Riot official fields (tools/overrides/riot_official.json) are applied LAST, so an import never reverts them.
"""
import json, os, re, sys
from PIL import Image

SRC = sys.argv[1]
W = os.path.join(SRC, "web-next/src/data")
PUB = os.path.join(SRC, "web-next/public")
ASSETS = "app/src/main/assets"
DATA = os.path.join(ASSETS, "data")
ICONS = os.path.join(ASSETS, "icons")
n = lambda s: re.sub("[^a-z]", "", (s or "").lower())

def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)

def save(p, obj):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))

def icon(src_rel, kind, name, size):
    src = os.path.join(PUB, src_rel.lstrip("/"))
    if not os.path.exists(src):
        return None
    os.makedirs(os.path.join(ICONS, kind), exist_ok=True)
    im = Image.open(src).convert("RGBA")
    im.thumbnail((size, size), Image.LANCZOS)
    im.save(os.path.join(ICONS, kind, name + ".webp"), "WEBP", quality=82, method=6)
    return name

champs = load(os.path.join(DATA, "champions.json"))["champions"]
by_name = {n(c["nameEn"]): c["id"] for c in champs}
by_id = {n(c["id"]): c["id"] for c in champs}
ALIAS = {"nunuandwillump": "nunu", "nunuwillump": "nunu"}

def cid(slug, name=None):
    k = n(slug)
    return by_id.get(k) or by_name.get(n(name)) or by_name.get(k) or by_id.get(ALIAS.get(k, "")) or by_name.get(ALIAS.get(k, ""))

# ---- champions: portraits, base stats, abilities ----
details = load(os.path.join(W, "champion_details.json"))
roster = {v["slug"]: v for v in load(os.path.join(W, "roster.json")).values()}
out_details, portraits, ab_icons = {}, 0, 0
for slug, d in details.items():
    if slug == "kayn-rhaast":
        continue
    c = cid(slug, d.get("name"))
    if not c:
        continue
    r = roster.get(slug, {})
    if icon(r.get("iconLocal") or f"/champions/{slug}.png", "champions", c, 96):
        portraits += 1
    abilities = []
    for a in d.get("abilities", []):
        key = a.get("key", "")
        ic = None
        if a.get("icon"):
            ic = icon(a["icon"], "abilities", f"{c}_{key.lower()}", 64)
            ab_icons += 1 if ic else 0
        abilities.append({
            "key": key, "name": a.get("name", ""), "text": a.get("text", ""),
            "cooldowns": a.get("cooldowns") or [], "damageTypes": a.get("damageTypes") or [], "icon": ic,
        })
    bs = {k: {"base": v.get("base"), "perLevel": v.get("perLevel"), "lvl15": v.get("lvl15")} for k, v in (d.get("baseStats") or {}).items()}
    out_details[c] = {"baseStats": bs, "abilities": abilities, "skillPriority": d.get("skillPriority") or []}
save(os.path.join(DATA, "champion_details.json"), {"schema": 1, "source": "WrTrueMeta (wrtruemeta.com), captured from the game client", "champions": out_details})

# ---- counters with reasons ----
counters = {}
for slug, v in load(os.path.join(W, "counters.json")).items():
    c = cid(slug)
    if not c:
        continue
    def conv(lst):
        res = []
        for e in lst or []:
            o = cid(e.get("slug", ""))
            if o:
                res.append({"id": o, "reason": e.get("reason", ""), "confidence": e.get("confidence")})
        return res
    counters[c] = {"strong": conv(v.get("strong")), "weak": conv(v.get("weak"))}
save(os.path.join(DATA, "counters.json"), {"schema": 1, "source": "WrTrueMeta counters (editorial, with confidence 0-100)", "counters": counters})

# ---- summoner spells ----
spells = []
for s in load(os.path.join(W, "spells.json")):
    spells.append({"id": s["slug"], "name": s["name"], "cooldown": s.get("cooldown"), "description": s.get("description", ""),
                   "use": s.get("use", ""), "icon": icon(s.get("icon", ""), "spells", s["slug"], 64)})
save(os.path.join(DATA, "spells.json"), {"schema": 1, "spells": spells})

# ---- runes ----
rune_icons = load(os.path.join(W, "rune_icons.json"))
runes = []
for r in load(os.path.join(SRC, "data/runes.json")):
    ic = rune_icons.get(r["name"]) or f"/items/{r['slug']}.webp"
    runes.append({"id": r["slug"], "name": r["name"], "type": r.get("type", ""), "tree": r.get("tree", ""),
                  "description": re.sub(r"\s+", " ", r.get("description", "")).strip(), "icon": icon(ic, "runes", r["slug"], 64)})
save(os.path.join(DATA, "runes.json"), {"schema": 1, "runes": runes})

# ---- items: icons + merge completed items missing from items.json ----
STAT = {"ad": "ATTACK_DAMAGE", "ap": "ABILITY_POWER", "attackSpeed": "ATTACK_SPEED", "crit": "CRIT_CHANCE", "hp": "HEALTH",
        "mana": "MANA", "armor": "ARMOR", "mr": "MAGIC_RESIST", "abilityHaste": "ABILITY_HASTE", "moveSpeed": "MOVE_SPEED",
        "lifesteal": "LIFESTEAL", "omnivamp": "OMNIVAMP", "physicalPen": "ARMOR_PEN", "physicalPenFlat": "ARMOR_PEN",
        "magicPen": "MAGIC_PEN", "magicPenFlat": "MAGIC_PEN", "hpRegen": "HEALTH_REGEN", "manaRegen": "MANA_REGEN",
        "tenacity": "TENACITY", "healShieldPower": "HEAL_SHIELD_POWER"}
CAT = {"Physical": "OFFENSIVE", "Magic": "OFFENSIVE", "Defense": "DEFENSIVE", "Support": "SUPPORT", "Boots": "BOOTS", "Active": "ENCHANTMENT"}
AFF = {"Physical": "AD", "Magic": "AP", "Defense": "TANK", "Support": "SUPPORT"}
items_doc = load(os.path.join(DATA, "items.json"))
items = items_doc["items"]
alias = {"atwitsend": "witsend", "lorddominiksregard": "lorddominiksregards", "staffofflowingwater": "staffofflowingwaters"}
by_item = {n(i["nameEn"]): i for i in items}
wr_items = load(os.path.join(W, "items.json"))
added = []
for w in wr_items:
    key = n(w["name"])
    it = by_item.get(key) or by_item.get(alias.get(key, ""))
    if it is None:
        cats = w.get("categories") or [w.get("category")]
        it = {
            "id": re.sub("[^a-z0-9]+", "_", w["name"].lower()).strip("_"), "nameEn": w["name"], "nameTh": None,
            "category": next((CAT[c] for c in cats if c in CAT), "OFFENSIVE"), "cost": w.get("cost"),
            "stats": [{"stat": STAT.get(k, k.upper()), "value": v.get("value"), "unit": "percent" if v.get("percent") else "flat"}
                      for k, v in (w.get("stats") or {}).items()],
            "passives": [{"nameEn": p.split(":", 1)[0] if ":" in p[:40] else "", "descEn": p.split(":", 1)[1].strip() if ":" in p[:40] else p}
                         for p in w.get("passives") or []],
            "active": None, "buildsFrom": [], "damageAffinity": next((AFF[c] for c in cats if c in AFF), "ALL"),
            "counterTags": [], "lastChangedPatch": None, "sourceUrl": "https://wrtruemeta.com/items", "confidence": "WRTRUEMETA",
        }
        items.append(it)
        by_item[key] = it
        added.append(w["name"])
    elif it.get("cost") is None and w.get("cost"):
        it["cost"] = w["cost"]
        it["confidence"] = "WRTRUEMETA" if it.get("confidence") != "OFFICIAL" else it["confidence"]
    if key == "atwitsend":
        it["nameEn"] = w["name"]
    if w.get("icon"):
        it["icon"] = icon(w["icon"], "items", it["id"], 64)
# components: icons by file name when present
files = {n(os.path.splitext(f)[0]): f for f in os.listdir(os.path.join(PUB, "items"))}
for it in items:
    if not it.get("icon") and n(it["nameEn"]) in files:
        it["icon"] = icon("/items/" + files[n(it["nameEn"])], "items", it["id"], 64)
save(os.path.join(DATA, "items.json"), items_doc)

print(f"portraits={portraits} abilityIcons={ab_icons} counters={len(counters)} spells={len(spells)} runes={len(runes)} "
      f"itemsAdded={added} itemIcons={sum(1 for i in items if i.get('icon'))}/{len(items)}")

# ---- v0.6: tier list, ladder builds, patch movers ----
TIER = {"GOD": "S+", "S": "S", "A": "A", "B": "B", "C": "C", "Ass": "D"}
site = load(os.path.join(W, "site.json"))
tiers = []
for ch in site.get("champions", []):
    c = cid(ch.get("slug", ""), ch.get("name"))
    if not c:
        continue
    tiers.append({
        "id": c, "role": ch.get("role", ""), "tier": TIER.get(ch.get("tier"), ch.get("tier")),
        "prevTier": TIER.get(ch.get("prevTier"), ch.get("prevTier")), "wr": ch.get("wr"), "wrDelta": ch.get("wrDelta"),
        "nPlayers": ch.get("nPlayers"), "totalGames": ch.get("totalGames"), "topPlayer": ch.get("topPlayer"),
    })
save(os.path.join(DATA, "meta.json"), {
    "schema": 1, "source": "WrTrueMeta: win rates of each champion's top leaderboard players, captured in-game",
    "server": site.get("server"), "collectedOn": site.get("collectedOn"), "movementSince": site.get("movementSince"),
    "nPlayers": site.get("nPlayers"), "tiers": tiers,
})

item_by = {}
for it in items:
    item_by[n(it["id"])] = it["id"]
    item_by[n(it["nameEn"])] = it["id"]
rune_by = {n(r["name"]): r["id"] for r in runes}
ladder = load(os.path.join(W, "ladder_builds.json"))
builds = {}
for name, b in ladder.items():
    c = cid(name, name)
    if not c:
        continue
    def iid(slug):
        return item_by.get(n(slug)) or item_by.get(n(alias.get(n(slug), "")))
    builds[c] = {
        "items": [{"id": iid(x["slug"]), "count": x.get("count"), "of": x.get("of")} for x in b.get("items", []) if iid(x["slug"])],
        "order": [iid(s) for s in b.get("order", []) if iid(s)],
        "keystones": [{"id": rune_by.get(n(k["name"])), "name": k["name"], "count": k.get("count")} for k in b.get("keystones", [])],
        "minors": [{"id": rune_by.get(n(k["name"])), "name": k["name"], "count": k.get("count")} for k in b.get("minors", [])],
    }
save(os.path.join(DATA, "builds.json"), {"schema": 1, "source": "WrTrueMeta ladder builds (top 30 leaderboard players per champion)", "builds": builds})

mv = load(os.path.join(W, "cn_movers.json"))
movers = []
for m in mv.get("champions", []):
    c = cid(m.get("slug", ""), m.get("name"))
    if c:
        movers.append({"id": c, "oldWr": m.get("oldWr"), "newWr": m.get("newWr"), "delta": m.get("delta"), "pickRate": m.get("pickRate")})
save(os.path.join(DATA, "movers.json"), {
    "schema": 1, "source": "WrTrueMeta patch movers", "patch": mv.get("patch"), "scope": mv.get("scope"),
    "beforeDate": mv.get("beforeDate"), "afterDate": mv.get("afterDate"), "postPatchDays": mv.get("postPatchDays"), "champions": movers,
})
missing_items = sorted({x["slug"] for b in ladder.values() for x in b.get("items", []) if not (item_by.get(n(x["slug"])))})
print(f"tiers={len(tiers)} builds={len(builds)} movers={len(movers)} unmappedBuildItems={missing_items}")

# ---- v0.7: draft data (CN official rates, lane-pair synergy, draft kits) ----
cn = load(os.path.join(W, "cn.json"))
stats = {}
for ch in cn.get("champions", []):
    c = cid(ch.get("slug", ""), ch.get("name"))
    b = (ch.get("byBracket") or {}).get("1")
    if c and b:
        stats[c] = {"wr": b.get("winRate"), "pick": b.get("pickRate"), "ban": b.get("banRate"), "position": b.get("position")}
partners = load(os.path.join(W, "cn_partners.json"))
solo = next((q for q in partners.get("queues", []) if q.get("id") == "solo"), (partners.get("queues") or [{}])[0])
LANE = {"baron": "BARON", "jungle": "JUNGLE", "mid": "MID", "dragon": "DRAGON", "support": "SUPPORT"}
synergy = []
for p in solo.get("pairs", []):
    a, b = cid(p.get("a", "")), cid(p.get("b", ""))
    if a and b:
        synergy.append({"a": a, "aLane": LANE.get(p.get("aLane"), ""), "b": b, "bLane": LANE.get(p.get("bLane"), ""),
                        "wr": p.get("winRate"), "pick": p.get("pickRate")})
kits = {}
for v in load(os.path.join(W, "roster.json")).values():
    c = cid(v.get("slug", ""), v.get("name"))
    if c and v.get("draftKit"):
        kits[c] = {"kit": v["draftKit"], "archetypes": v.get("archetypes") or []}
save(os.path.join(DATA, "draft.json"), {
    "schema": 1,
    "statsSource": f"{cn.get('source')} • Diamond+ • {cn.get('date')}",
    "synergySource": f"{partners.get('source')} • {solo.get('label')} • {solo.get('capturedAt', '')[:10]}",
    "stats": stats, "synergy": synergy, "kits": kits,
})
print(f"draftStats={len(stats)} synergyPairs={len(synergy)} kits={len(kits)}")

# ---- v0.8: fill missing item stats from wildriftmeta item list; gold value per stat ----
WSTAT = {"ad": "ATTACK_DAMAGE", "ap": "ABILITY_POWER", "attackSpeed": "ATTACK_SPEED", "crit": "CRIT_CHANCE", "hp": "HEALTH",
         "mana": "MANA", "armor": "ARMOR", "mr": "MAGIC_RESIST", "abilityHaste": "ABILITY_HASTE", "moveSpeed": "MOVE_SPEED",
         "manaRegen": "MANA_REGEN", "magicPen": "MAGIC_PEN", "physicalPen": "ARMOR_PEN", "physicalVamp": "PHYSICAL_VAMP",
         "hpRegen": "HEALTH_REGEN", "tenacity": "TENACITY", "healShieldPower": "HEAL_SHIELD_POWER"}
wm = load(os.path.join(SRC, "data/wrmeta_items.json"))
wm_by = {n(x["name"]): x for x in wm}
filled = []
for it in items:
    w = wm_by.get(n(it["nameEn"]))
    if w and not it.get("stats") and w.get("stats"):
        it["stats"] = [{"stat": WSTAT.get(s["stat"], s["stat"].upper()), "value": s["value"], "unit": "percent" if s.get("percent") else "flat"} for s in w["stats"]]
        filled.append(it["id"])
save(os.path.join(DATA, "items.json"), items_doc)

def basic(name):
    return wm_by.get(n(name))
per = {}
for name, stat in [("Long Sword", "ad"), ("Amplifying Tome", "ap"), ("Ruby Crystal", "hp"), ("Cloth Armor", "armor"),
                   ("Null-Magic Mantle", "mr"), ("Dagger", "attackSpeed"), ("Brawler's Gloves", "crit"), ("Ring of Revelation", "abilityHaste")]:
    b = basic(name)
    v = next((s["value"] for s in (b or {}).get("stats", []) if s["stat"] == stat), None)
    if b and v:
        per[WSTAT[stat]] = round(b["cost"] / v, 3)
tear = basic("Tear of the Goddess")
if tear and "ABILITY_HASTE" in per:
    st = {s["stat"]: s["value"] for s in tear["stats"]}
    if st.get("mana"):
        per["MANA"] = round((tear["cost"] - st.get("abilityHaste", 0) * per["ABILITY_HASTE"]) / st["mana"], 3)
save(os.path.join(DATA, "gold_values.json"), {"schema": 1, "source": "Basic item prices (wildriftmeta.com item list via WrTrueMeta)", "goldPerUnit": per})
print(f"statsFilled={len(filled)} goldPerUnit={per}")

# ---- Riot official overrides win: always applied last ----
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import apply_riot_overrides  # noqa: E402
apply_riot_overrides.apply()
