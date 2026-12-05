#!/usr/bin/env python3
"""Build + sign the WR-AI Studio OTA pack (PatchPackPayload + OtaReleaseManifest).

Inputs (read-only):
  --seed   WR-AI-studio- app/src/main/assets/patch_7_3f_seed.json  (structure + fallback values)
  --dw     Drakewise assets/data dir (WrTrueMeta-derived: meta.json tiers, builds.json, counters.json,
           draft.json stats (lolm.qq.com CN Diamond+), items.json)
  --wtm    wildrift-scraper-private (WrTrueMeta) data dir: wr_icons.json (Tencent CDN portraits),
           items.json (item stats/cost/passives for items missing from the seed)
  --key    P-256 private key PEM (never printed)
  --riot-champs  comma list of champion ids whose portrait (+ ability icons) come from the official
           Riot Wild Rift pages (wildrift.leagueoflegends.com/en-us/champions[/<id>/]); URLs are
           stored, never files. --riot-meta ids also take official roles + difficulty from the page.
Outputs in --out: patch_pack.json, manifest.json, report.json
Rule: never invent numbers. A field without a sourced value keeps the seed's value.
App verifier: SHA256withECDSA (Java, DER signature), X.509 SPKI public key, signs the raw pack bytes.
"""
import argparse, base64, hashlib, json, os, re, subprocess, sys, tempfile

ap = argparse.ArgumentParser()
ap.add_argument("--seed", required=True)
ap.add_argument("--dw", required=True)
ap.add_argument("--wtm", required=True)
ap.add_argument("--key", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--patch", default="7.3g")
ap.add_argument("--pack-version", type=int, required=True)
ap.add_argument("--date", required=True)
ap.add_argument("--patch-release-date", default="2026-11-25")
ap.add_argument("--patch-url-th", default="https://wildrift.leagueoflegends.com/th-th/news/game-updates/wild-rift-patch-notes-7-3g")
ap.add_argument("--riot-champs", default="reksai,chogath,hwei,skarner,yunara")
ap.add_argument("--riot-meta", default="reksai")
a = ap.parse_args()

J = lambda p: json.load(open(p, encoding="utf-8"))
seed = J(a.seed)
dw = lambda f: J(os.path.join(a.dw, f))
meta, builds, counters, draft, dwitems = dw("meta.json"), dw("builds.json"), dw("counters.json"), dw("draft.json"), dw("items.json")
dwpatches = dw("patches.json")
wr_icons = J(os.path.join(a.wtm, "wr_icons.json"))
wtm_items = J(os.path.join(a.wtm, "items.json"))

P = a.patch
champs = seed["champions"]
items = seed["items"]
item_by_id = {i["id"]: i for i in items}
rune_ids = {r["id"] for r in seed["runes"]}
champ_ids = {c["id"] for c in champs}
report = {"champions": {}, "items_added": [], "items_text_patched": [], "gaps": []}

# ---------- id mapping ----------
ITEM_ALIAS = {
    "blade_of_the_ruined_king": "botrk", "the_collector": "collector",
    "duskblade_of_draktharr": "duskblade_draktharr", "rylais_crystal_scepter": "rylais_scepter",
    "staff_of_flowing_waters": "staff_of_flowing_water", "ionian_boots_of_lucidity": "ionian_boots",
    "zhonyas_hourglass": "stasis_enchant", "gargoyle_stoneplate": "gargoyle_enchant",
    "locket_of_the_iron_solari": "locket_enchant", "quicksilver_sash": "quicksilver_enchant",
    "shurelyas_battlesong": "glory_enchant", "hextech_rocketbelt": "protobelt_enchant",
    "overlord_s_bloodmail": "overlords_bloodmail",
}
SKIP_BUILD_ITEMS = {"black_mist_scythe", "bulwark_of_the_mountain"}  # support-quest upgrades, not core
TIER3_TO_TIER2 = {"armored_advance": "plated_steelcaps", "chainlaced_crushers": "mercurys_treads",
                  "gunmetal_greaves": "berserkers_greaves", "spellslingers_shoes": "boots_of_mana",
                  "armorcrusher_boots": "boots_of_dynamism", "crimson_lucidity": "ionian_boots",
                  "immortal_treads": "gluttonous_greaves"}
RUNE_ALIAS = {"aery": "summon_aery", "grasp_of_the_undying": "grasp_undying"}
CHAMP_ICON_ALIAS = {"khazix": "kha_zix", "nunu_and_willump": "nunu"}
TIER = {"S+": "S_PLUS", "S": "S", "A": "A", "B": "B", "C": "B", "D": "B"}  # app enum has no C/D
norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())

def map_item(i):
    return ITEM_ALIAS.get(i, i)

# ---------- add items referenced by WrTrueMeta builds but absent from seed ----------
wtm_by_norm = {norm(i["name"]): i for i in wtm_items}
dw_by_id = {i["id"]: i for i in dwitems["items"]}
STAT_LABEL = {"ad": "AD", "ap": "AP", "hp": "HP", "armor": "Armor", "mr": "MR", "attackSpeed": "AS",
              "crit": "Crit", "abilityHaste": "AH", "moveSpeed": "MS", "mana": "Mana",
              "manaRegen": "Mana Regen", "lifesteal": "Lifesteal", "omnivamp": "Omnivamp",
              "physicalPen": "Armor Pen", "physicalPenFlat": "Armor Pen", "magicPen": "Magic Pen",
              "magicPenFlat": "Magic Pen", "healShieldPower": "Heal/Shield Power", "tenacity": "Tenacity",
              "hpRegen": "HP Regen"}
STAT_LABEL_TH = dict(STAT_LABEL, attackSpeed="ความเร็วโจมตี", abilityHaste="เร่งสกิล", moveSpeed="ความเร็วเคลื่อนที่",
                     mana="มานา", lifesteal="ดูดเลือด", armor="เกราะ", mr="ต้านเวท", crit="คริ",
                     healShieldPower="พลังฮีลและโล่", tenacity="ต้านทาน CC", manaRegen="ฟื้นมานา")
COUNTER_ENUM = {"ANTI_AP_BURST","ANTI_AD_ARMOR","ANTI_HEAL","ANTI_TANK_PCT_HP","ARMOR_PEN","MAGIC_PEN",
                "ANTI_ATTACK_SPEED","ANTI_CRIT","ANTI_CC_QSS","STASIS_SURVIVAL","TENACITY","BURST_SHIELD","ENGAGE_MOBILITY"}

def stats_text(stats, labels):
    out = []
    for k, v in stats.items():
        val = v["value"]; val = int(val) if float(val).is_integer() else val
        out.append(f"+{val}{'%' if v.get('percent') else ''} {labels.get(k, k)}")
    return ", ".join(out)

def url_ok(u):
    import urllib.request
    try:
        req = urllib.request.Request(u, method="HEAD", headers={"User-Agent": "wrai-pack-builder"})
        return urllib.request.urlopen(req, timeout=15).status == 200
    except Exception:
        return False

def build_new_item(raw_id):
    d = dw_by_id.get(raw_id)
    w = wtm_by_norm.get(norm(d["nameEn"])) if d else None
    if not d and not w:
        return None
    name = (w or {}).get("name") or d["nameEn"]
    cost = (w or {}).get("cost") or d["cost"]
    if w and w.get("stats"):
        se, st = stats_text(w["stats"], STAT_LABEL), stats_text(w["stats"], STAT_LABEL_TH)
    else:
        se = st = ", ".join(f"+{s['value']}{'%' if s['unit']=='percent' else ''} {s['stat'].replace('_',' ').title()}" for s in d["stats"])
    if w and w.get("passives"):
        p0 = w["passives"][0]; pn, _, pd = p0.partition(":")
        pdesc = re.sub(r"\[[a-zA-Z]+\]\s*", "", pd.strip() or p0)
    elif d and d.get("passives"):
        pn, pdesc = d["passives"][0]["nameEn"], d["passives"][0]["descEn"]
    else:
        pn, pdesc = "", ""
    cat = (d or {}).get("category", "CORE")
    if cat == "SUPPORT": cat = "CORE"
    aff = (d or {}).get("damageAffinity") or "ALL"
    tags = [t for t in (d or {}).get("counterTags", []) if t in COUNTER_ENUM]
    slug = (w or {}).get("slug") or raw_id.replace("_", "-")
    icon = f"https://wrtruemeta.com/items/{slug}.webp" if w else ""
    if icon and not url_ok(icon):
        report["gaps"].append(f"item {raw_id}: icon {icon} not reachable, left blank"); icon = ""
    return {"id": raw_id, "nameEn": name, "nameTh": name, "category": cat, "cost": int(cost),
            "statsSummaryEn": se, "statsSummaryTh": st, "passiveNameEn": pn.strip(), "passiveNameTh": pn.strip(),
            "passiveDescEn": pdesc, "passiveDescTh": pdesc, "counterTags": tags, "damageAffinity": aff,
            "patchVersion": P, "sourceType": "CUSTOM_USER_PACK", "iconUrl": icon}

needed = set()
for v in builds["builds"].values():
    for x in v["order"] + [i["id"] for i in v["items"]]:
        m = map_item(x)
        if m not in item_by_id and x not in SKIP_BUILD_ITEMS:
            needed.add(x)
for raw in sorted(needed):
    it = build_new_item(raw)
    if it:
        mid = map_item(raw); it["id"] = mid
        if mid not in item_by_id:
            items.append(it); item_by_id[mid] = it; report["items_added"].append(mid)
    else:
        report["gaps"].append(f"item {raw}: no source data, excluded from builds")

# ---------- 7.3g official item text patches (exact old-value replacements only) ----------
TEXT_PATCH = {
    "berserkers_greaves": [("+35% Attack Speed", "+30% Attack Speed"), ("+35% ความเร็วโจมตี", "+30% ความเร็วโจมตี"),
                           ("+10 HP On-Hit", "+5 HP On-Hit"), ("restore 10 Health", "restore 5 Health"), ("+10 HP", "+5 HP"), ("+10 หน่วย", "+5 หน่วย")],
    "gunmetal_greaves": [("+50% AS", "+45% AS"), ("+50% ตีไว", "+45% ตีไว"), ("restore 12 HP", "restore 5 HP"), ("+12 HP", "+5 HP")],
    "guinsoos_rageblade": [("+30% AS", "+25% AS"), ("+30% ความเร็วโจมตี", "+25% ความเร็วโจมตี")],
}
for iid, reps in TEXT_PATCH.items():
    it = item_by_id.get(iid)
    if not it: continue
    changed = False
    for f in ("statsSummaryEn", "statsSummaryTh", "passiveNameEn", "passiveNameTh", "passiveDescEn", "passiveDescTh"):
        for o, n in reps:
            if o in it[f]:
                it[f] = it[f].replace(o, n); changed = True
    if changed: report["items_text_patched"].append(iid)
report["gaps"].append("harmonic_echo / ardent_censer / immortal_shieldbow: seed stat text does not contain the pre-7.3g values (e.g. Harmonic Echo AP 40), so stat text kept from seed; change listed in patch notes")
for it in items:
    it["patchVersion"] = P

# ---------- champions ----------
tiers = {t["id"]: t for t in meta["tiers"]}
stats = draft["stats"]
icons = {}
for k, u in wr_icons.items():
    cid = k.replace("-", "_"); cid = CHAMP_ICON_ALIAS.get(cid, cid)
    icons[cid] = u
# ---------- official Riot Wild Rift pages (portraits, ability icons, roles/difficulty) ----------
RIOT_BASE = "https://wildrift.leagueoflegends.com/en-us/champions/"
def riot_next_data(url):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    return json.loads(m.group(1))["props"]["pageProps"]["page"]["blades"]
riot_ids = [x.strip() for x in a.riot_champs.split(",") if x.strip()]
riot_meta_ids = {x.strip() for x in a.riot_meta.split(",") if x.strip()}
riot_portraits, riot_pages = {}, {}
if riot_ids:
    try:
        grid = next(b for b in riot_next_data(RIOT_BASE) if b.get("type") == "characterCardGrid")
        for card in grid["items"]:
            slug = card["action"]["payload"]["url"].rstrip("/").split("/")[-1]
            u = card.get("media", {}).get("url", "")
            if slug in riot_ids and u.startswith("https://cmsassets.rgpub.io/") and url_ok(u):
                riot_portraits[slug] = u
    except Exception as e:
        report["gaps"].append(f"riot champion list page failed: {e}")
    for rid in riot_ids:
        try:
            blades = riot_next_data(RIOT_BASE + rid + "/")
            mast = next(b for b in blades if b.get("type") == "characterMasthead")
            tab = next(b for b in blades if b.get("type") == "iconTab")
            riot_pages[rid] = {"roles": [r["name"] for r in mast["role"]["roles"]],
                               "difficulty": mast["difficulty"].get("value"),
                               "abilities": [(g["content"].get("title", ""), g["thumbnail"]["url"]) for g in tab["groups"]]}
        except Exception as e:
            report["gaps"].append(f"riot page {rid} failed: {e}")
ROLE_ENUM = {"FIGHTER", "ASSASSIN", "MAGE", "MARKSMAN", "TANK", "SUPPORT"}
ab_norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower().replace("\u2019", "'"))
enchant_ids = {i["id"] for i in items if i["category"] == "ENCHANTMENT"}
boots_ids = {i["id"] for i in items if i["category"] == "BOOTS"}
starter_ids = {i["id"] for i in items if i["category"] == "STARTER"}
ABILITY_CD = {("smolder", "W"): "13-10s", ("smolder", "E"): "22-13s", ("irelia", "Q"): "8-5s"}

for c in champs:
    cid = c["id"]; upd = []
    t = tiers.get(cid)
    if t and t["tier"] in TIER:
        c["tierRank"] = TIER[t["tier"]]; upd.append("tierRank")
    s = stats.get(cid)
    if s:
        for f, k in (("winRatePct", "wr"), ("pickRatePct", "pick"), ("banRatePct", "ban")):
            if isinstance(s.get(k), (int, float)) and 0 <= s[k] <= 100:
                c[f] = round(float(s[k]), 2)
        upd.append("wr/pick/ban")
    if cid in riot_portraits:
        c["portraitUrl"] = riot_portraits[cid]; upd.append("portraitUrl(riot)")
    elif cid in icons:
        c["portraitUrl"] = icons[cid]; upd.append("portraitUrl")
    elif cid in riot_ids:
        report["gaps"].append(f"{cid}: no official Riot portrait found, kept seed portrait")
    rp = riot_pages.get(cid)
    if rp:
        slots = ["P", "Q", "W", "E", "R"]
        if len(rp["abilities"]) == 5:
            for slot, (title, icon) in zip(slots, rp["abilities"]):
                ab = next((x for x in c["abilities"] if x["slot"] == slot), None)
                if not ab: continue
                if icon.startswith("https://cmsassets.rgpub.io/") and url_ok(icon):
                    ab["iconUrl"] = icon
                if title and ab_norm(title) != ab_norm(ab["nameEn"]):
                    if cid in riot_meta_ids:
                        report["gaps"].append(f"{cid} {slot}: renamed '{ab['nameEn']}' -> Riot '{title}'")
                        ab["nameEn"] = title.title().replace("\u2019S", "'s").replace("\u2019", "'")
                    else:
                        report["gaps"].append(f"{cid} {slot}: Riot name '{title}' differs from '{ab['nameEn']}' (kept)")
            upd.append("abilityIcons(riot)")
        else:
            report["gaps"].append(f"{cid}: riot page has {len(rp['abilities'])} ability tabs, icons skipped")
        if cid in riot_meta_ids:
            roles = [r for r in rp["roles"] if r in ROLE_ENUM]
            if roles and roles != c["roles"]:
                c["roles"] = roles; upd.append("roles(riot)")
            if rp["difficulty"] in (1, 2, 3) and rp["difficulty"] != c["difficulty"]:
                c["difficulty"] = rp["difficulty"]; upd.append("difficulty(riot)")
        elif rp["roles"] != c["roles"] or rp["difficulty"] != c["difficulty"]:
            report["gaps"].append(f"{cid}: Riot lists roles {rp['roles']} difficulty {rp['difficulty']} vs pack {c['roles']} {c['difficulty']} (not applied; add to --riot-meta)")
    b = builds["builds"].get(cid)
    if b:
        order = [map_item(x) for x in b["order"] if x not in SKIP_BUILD_ITEMS]
        pop = [map_item(x["id"]) for x in sorted(b["items"], key=lambda x: -x["count"]) if x["id"] not in SKIP_BUILD_ITEMS]
        seq = [x for x in order + pop if x in item_by_id]
        boots = next((x for x in seq if x in boots_ids), None)
        if boots:
            c["defaultBootsId"] = TIER3_TO_TIER2.get(boots, boots); upd.append("boots")
        ench = next((x for x in order if x in enchant_ids), None)
        if ench:
            c["defaultEnchantId"] = ench; upd.append("enchant")
        core = []
        for x in seq:
            if x in boots_ids or x in starter_ids or x in enchant_ids or x in core: continue
            core.append(x)
            if len(core) == 4: break
        if len(core) >= 3:
            c["coreItemIds"] = core; upd.append("coreItems")
        if b.get("keystones"):
            k = b["keystones"][0]["id"].replace("-", "_"); k = RUNE_ALIAS.get(k, k)
            if k in rune_ids:
                c["defaultKeystoneId"] = k; upd.append("keystone")
            else:
                report["gaps"].append(f"{cid}: keystone {k} not in rune list, kept seed")
    co = counters["counters"].get(cid)
    if co:
        weak = [x["id"] for x in sorted(co.get("weak", []), key=lambda x: -x.get("confidence", 0)) if x["id"] in champ_ids and x["id"] != cid][:4]
        strong = [x["id"] for x in sorted(co.get("strong", []), key=lambda x: -x.get("confidence", 0)) if x["id"] in champ_ids and x["id"] != cid][:4]
        if weak: c["counterChampionIds"] = weak
        if strong: c["favorableAgainstIds"] = strong
        if weak or strong: upd.append("counters")
    for ab in c["abilities"]:
        if (cid, ab["slot"]) in ABILITY_CD and ab["cooldownNote"] != ABILITY_CD[(cid, ab["slot"])]:
            ab["cooldownNote"] = ABILITY_CD[(cid, ab["slot"])]; upd.append(f"cd_{ab['slot']}")
    c["patchVersion"] = P; c["lastUpdated"] = a.date
    report["champions"][cid] = upd

for r in seed["runes"]: r["patchVersion"] = P
for s_ in seed["spells"]: s_["patchVersion"] = P
for m in seed["matchupRules"]: m["patchVersion"] = P

# ---------- patch notes ----------
src = dwpatches["patches"][0]
assert src["version"] == P, "Drakewise patches.json is not for this patch"
note = {"version": P, "releaseDate": a.patch_release_date, "headlineEn": src["headlineEn"], "headlineTh": src["headlineTh"],
        "summaryEn": src["summaryEn"] + " Tiers, builds, counters and portraits from WrTrueMeta (wrtruemeta.com); win/pick/ban from lolm.qq.com CN Diamond+.",
        "summaryTh": src["summaryTh"] + " ข้อมูลเทียร์ บิลด์ เคาน์เตอร์ และไอคอนจาก WrTrueMeta (wrtruemeta.com) อัตราชนะ/เลือก/แบนจาก lolm.qq.com (เซิร์ฟเวอร์จีน Diamond+)",
        "sourceLabel": f"Official Wild Rift Patch {P} Notes ({a.patch_url_th}) + WrTrueMeta",
        "isActive": True,
        "changes": [{k: ch[k] for k in ("targetName", "changeType", "detailEn", "detailTh")} for ch in src["changes"]]}
for n in seed["patchNotes"]: n["isActive"] = False
patch_notes = [note] + seed["patchNotes"]

pack = {"packVersion": a.pack_version, "patchVersion": P, "lastUpdated": a.date,
        "sourceLabel": f"Wild Rift Patch {P} OTA Pack • data: WrTrueMeta (wrtruemeta.com) + official Riot patch notes",
        "champions": champs, "items": items, "runes": seed["runes"], "spells": seed["spells"],
        "matchupRules": seed["matchupRules"], "patchNotes": patch_notes}

# ---------- validator (replica of PatchDataValidator.kt with empty existing data) ----------
REQ_CHAMP = ["id","nameEn","nameTh","titleEn","titleTh","roles","lanes","damageType","difficulty","tierRank","earlyPower","midPower","latePower","burstRating","dpsRating","tankinessRating","ccRating","mobilityRating","sustainRating","abilities","strengthsEn","strengthsTh","weaknessesEn","weaknessesTh","threatTags","starterItemId","coreItemIds","defaultBootsId","defaultEnchantId","defaultKeystoneId","defaultMinorRuneIds","defaultSpellIds","skillOrder","counterChampionIds","favorableAgainstIds","earlyPlanEn","earlyPlanTh","midPlanEn","midPlanTh","latePlanEn","latePlanTh","patchVersion","lastUpdated","sourceType"]
REQ_ITEM = ["id","nameEn","nameTh","category","cost","statsSummaryEn","statsSummaryTh","passiveNameEn","passiveNameTh","passiveDescEn","passiveDescTh","counterTags","damageAffinity","patchVersion","sourceType"]
ENUMS = {"category": {"STARTER","CORE","BOOTS","ENCHANTMENT","DEFENSIVE","OFFENSIVE"}, "tierRank": {"S_PLUS","S","A","B"},
         "sourceType": {"OFFICIAL_PATCH_NOTES","CURATED_META_ESTIMATE","CUSTOM_USER_PACK"}}
def validate(p):
    E, W = [], []
    if not p["patchVersion"].strip(): E.append("patchVersion blank")
    I = {i["id"] for i in p["items"]}; R = {r["id"] for r in p["runes"]}; S = {s["id"] for s in p["spells"]}; C = {c["id"] for c in p["champions"]}
    for name, lst in (("champion", p["champions"]), ("item", p["items"]), ("rune", p["runes"]), ("spell", p["spells"])):
        ids = [x["id"] for x in lst]
        for d in {x for x in ids if ids.count(x) > 1}: E.append(f"Duplicate {name} id {d}")
    for it in p["items"]:
        for f in REQ_ITEM:
            if f not in it or it[f] is None: E.append(f"item {it['id']} missing {f}")
        if it.get("category") not in ENUMS["category"]: E.append(f"item {it['id']} bad category")
        if it.get("sourceType") not in ENUMS["sourceType"]: E.append(f"item {it['id']} bad sourceType")
        if any(t not in COUNTER_ENUM for t in it.get("counterTags", [])): E.append(f"item {it['id']} bad counterTag")
    for c in p["champions"]:
        for f in REQ_CHAMP:
            if f not in c or c[f] is None: E.append(f"champ {c['id']} missing {f}")
        if not c["id"] or not c["nameEn"]: E.append("champ missing id/nameEn")
        if not c["roles"] or not c["lanes"]: E.append(f"{c['id']} role/lane")
        if c["difficulty"] not in (1, 2, 3): E.append(f"{c['id']} difficulty")
        if c["tierRank"] not in ENUMS["tierRank"]: E.append(f"{c['id']} tierRank")
        for f in ("winRatePct", "pickRatePct", "banRatePct"):
            if not 0 <= c.get(f, 0) <= 100: E.append(f"{c['id']} {f}")
        for f in ("earlyPower","midPower","latePower","burstRating","dpsRating","tankinessRating","ccRating","mobilityRating","sustainRating"):
            if not 1 <= c[f] <= 10: E.append(f"{c['id']} {f}")
        for x in [c["starterItemId"], c["defaultBootsId"], c["defaultEnchantId"]] + c["coreItemIds"]:
            if x not in I: E.append(f"{c['id']} unknown item {x}")
        for x in [c["defaultKeystoneId"]] + c["defaultMinorRuneIds"]:
            if x not in R: E.append(f"{c['id']} unknown rune {x}")
        for x in c["defaultSpellIds"]:
            if x not in S: E.append(f"{c['id']} unknown spell {x}")
        for o in c.get("laneOverrides", []):
            for x in [o.get("starterItemId"), o.get("bootsId"), o.get("enchantId")] + o.get("coreItemIds", []):
                if x is not None and x not in I: E.append(f"{c['id']} override {o['lane']} unknown item {x}")
            for x in [o.get("keystoneId")] + o.get("minorRuneIds", []):
                if x is not None and x not in R: E.append(f"{c['id']} override unknown rune {x}")
            for x in o.get("spellIds", []):
                if x not in S: E.append(f"{c['id']} override unknown spell {x}")
        for x in c["counterChampionIds"] + c["favorableAgainstIds"]:
            if x not in C: W.append(f"{c['id']} ref {x} not in roster")
    for m in p["matchupRules"]:
        if m["champAId"] not in C or m["champBId"] not in C: E.append(f"matchup {m['id']} unknown champ")
        if not -5 <= m["advantageScore"] <= 5: E.append(f"matchup {m['id']} score")
    return E, W

errs, warns = validate(pack)
report["validator_errors"] = errs; report["validator_warnings"] = warns
if errs:
    print("VALIDATION FAILED", errs[:30]); sys.exit(1)

os.makedirs(a.out, exist_ok=True)
pack_bytes = json.dumps(pack, ensure_ascii=False, indent=1).encode("utf-8")
pack_path = os.path.join(a.out, "patch_pack.json")
open(pack_path, "wb").write(pack_bytes)
sha = hashlib.sha256(pack_bytes).hexdigest()

sig_path = os.path.join(a.out, ".pack.sig.der")
subprocess.run(["openssl", "dgst", "-sha256", "-sign", a.key, "-out", sig_path, pack_path], check=True)
sig_b64 = base64.b64encode(open(sig_path, "rb").read()).decode()
pub_der = subprocess.run(["openssl", "pkey", "-in", a.key, "-pubout", "-outform", "DER"], check=True, capture_output=True).stdout
pub_b64 = base64.b64encode(pub_der).decode()
pub_pem = os.path.join(a.out, "public_key.pem")
subprocess.run(["openssl", "pkey", "-in", a.key, "-pubout", "-out", pub_pem], check=True)
ver = subprocess.run(["openssl", "dgst", "-sha256", "-verify", pub_pem, "-signature", sig_path, pack_path], capture_output=True, text=True)
os.remove(sig_path)

upd_counts = {}
for v in report["champions"].values():
    for f in v: upd_counts[f] = upd_counts.get(f, 0) + 1
manifest = {"schemaVersion": 1, "patchVersion": P, "packVersion": a.pack_version, "releaseDate": a.date,
            "notesEn": f"Wild Rift {P}: official patch changes, WrTrueMeta tiers/builds/counters/portraits, {len(report['items_added'])} new items, CN win/pick/ban rates" + (f", official Riot portraits/ability icons for {len(riot_portraits)} champions" if riot_portraits else "") + ". Data credit: WrTrueMeta (wrtruemeta.com).",
            "notesTh": f"Wild Rift {P}: การเปลี่ยนแปลงแพตช์ทางการ เทียร์/บิลด์/เคาน์เตอร์/ไอคอนจาก WrTrueMeta เพิ่มไอเทมใหม่ {len(report['items_added'])} ชิ้น และอัตราชนะ/เลือก/แบนเซิร์ฟจีน" + (f" ไอคอนทางการจาก Riot {len(riot_portraits)} แชมเปียน" if riot_portraits else "") + " เครดิตข้อมูล: WrTrueMeta (wrtruemeta.com)",
            "packFileName": "patch_pack.json", "packSha256": sha, "packSignatureBase64": sig_b64}
open(os.path.join(a.out, "manifest.json"), "w", encoding="utf-8").write(json.dumps(manifest, ensure_ascii=False, indent=2))
report.update({"packSha256": sha, "publicKeyBase64": pub_b64, "opensslVerify": ver.stdout.strip() or ver.stderr.strip(),
               "counts": {"champions": len(champs), "items": len(items), "runes": len(seed["runes"]), "spells": len(seed["spells"]),
                          "matchupRules": len(seed["matchupRules"]), "patchNotes": len(patch_notes)},
               "champion_field_update_counts": upd_counts,
               "champions_untouched": [k for k, v in report["champions"].items() if not v]})
open(os.path.join(a.out, "report.json"), "w", encoding="utf-8").write(json.dumps(report, ensure_ascii=False, indent=1))
print(json.dumps({k: report[k] for k in ("packSha256", "opensslVerify", "counts", "champion_field_update_counts", "items_added", "items_text_patched", "champions_untouched")}, ensure_ascii=False))
print("warnings", len(warns), "gaps", len(report["gaps"]))
