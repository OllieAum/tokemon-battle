"""트레이닝 모드 야생 포켓몬 데이터 생성 (PokeAPI 공개 CSV -> tokemon-battle/app/species.json).

사용: python3 tools/gen_species.py <csv 폴더> tokemon-battle/app/moves.json tokemon-battle/app/species.json

- 기본 모습만, 전설·환상 제외
- 종족값, 타입, 한국어 이름, 쓰러뜨렸을 때 주는 노력값(effort)
- 기술 4개: 가장 최근 세대의 레벨업 기술 중 엔진에서 제대로 동작하는 것
  (자속 공격기 우선 + 다른 타입 공격기 + 능력치·상태이상·회복 변화기 하나)
"""

import csv
import json
import os
import sys

d, moves_path, out = sys.argv[1], sys.argv[2], sys.argv[3]
MOVES = json.load(open(moves_path))


def rows(n):
    return list(csv.DictReader(open(os.path.join(d, n + ".csv"), encoding="utf-8")))


STAT = {"1": "hp", "2": "atk", "3": "def", "4": "spa", "5": "spd", "6": "spe"}
# 엔진이 제대로 처리하지 못하는 공격기 (2턴·반동 턴·고정 피해·상황 위력·일격필살)
SKIP = {
    "solar-beam", "solar-blade", "fly", "dig", "dive", "bounce", "sky-attack", "skull-bash", "razor-wind",
    "phantom-force", "shadow-force", "freeze-shock", "ice-burn", "geomancy", "meteor-beam", "electro-shot",
    "sky-drop", "blast-burn", "hydro-cannon", "frenzy-plant", "rock-wrecker", "roar-of-time", "eternabeam",
    "prismatic-laser", "meteor-assault", "seismic-toss", "night-shade", "dragon-rage", "sonic-boom",
    "super-fang", "endeavor", "final-gambit", "counter", "mirror-coat", "metal-burst", "bide", "low-kick",
    "grass-knot", "heavy-slam", "heat-crash", "electro-ball", "flail", "reversal", "eruption", "water-spout",
    "return", "frustration", "punishment", "stored-power", "power-trip", "magnitude", "present", "beat-up",
    "trump-card", "wring-out", "crush-grip", "weather-ball", "fling", "natural-gift", "spit-up", "rollout",
    "ice-ball", "fury-cutter", "self-destruct", "explosion", "misty-explosion", "memento", "outrage",
    "thrash", "petal-dance", "focus-punch", "dream-eater", "belch", "last-resort", "synchronoise",
    "steel-beam", "mind-blown", "dragon-energy", "fake-out", "first-impression", "snore", "sucker-punch",
}
STATUS_AIL = {"paralysis", "burn", "poison", "sleep", "confusion"}


def damaging(slug):
    m = MOVES.get(slug)
    return bool(m and m["cls"] != "status" and m["power"] and m["cat"] != "ohko" and slug not in SKIP)


def useful_status(slug):
    m = MOVES.get(slug)
    if not m or m["cls"] != "status":
        return False
    if m["sc"] or m["heal"] > 0:
        return True
    return m["ail"] in STATUS_AIL and m["cat"] == "ailment"


species = {r["id"]: r for r in rows("pokemon_species")}
poke = [r for r in rows("pokemon") if r["is_default"] == "1" and int(r["species_id"]) <= 1025]
stats, effort = {}, {}
for r in rows("pokemon_stats"):
    if r["stat_id"] in STAT:
        stats.setdefault(r["pokemon_id"], {})[STAT[r["stat_id"]]] = int(r["base_stat"])
        if int(r["effort"]):
            effort.setdefault(r["pokemon_id"], {})[STAT[r["stat_id"]]] = int(r["effort"])
type_name = {r["id"]: r["identifier"] for r in rows("types")}
ptypes = {}
for r in sorted(rows("pokemon_types"), key=lambda r: int(r["slot"])):
    ptypes.setdefault(r["pokemon_id"], []).append(type_name[r["type_id"]])
ko_species = {r["pokemon_species_id"]: r["name"] for r in rows("pokemon_species_names") if r["local_language_id"] == "3"}
move_slug = {r["id"]: r["identifier"] for r in rows("moves")}
ko_move = {r["move_id"]: r["name"] for r in rows("move_names") if r["local_language_id"] == "3"}
vg_order = {r["id"]: int(r["order"]) for r in rows("version_groups")}

learn = {}  # pokemon_id -> {version_group_id: set(move_id)}  (레벨업만)
for r in rows("pokemon_moves"):
    if r["pokemon_move_method_id"] == "1":
        learn.setdefault(r["pokemon_id"], {}).setdefault(r["version_group_id"], set()).add(r["move_id"])

out_list, skipped = [], []
for p in poke:
    pid, sp = p["id"], species[p["species_id"]]
    if sp["is_legendary"] == "1" or sp["is_mythical"] == "1":
        continue
    groups = learn.get(pid) or {}
    if not groups:
        skipped.append(p["identifier"])
        continue
    latest = max(groups, key=lambda g: vg_order.get(g, 0))
    slugs = sorted({move_slug[m] for m in groups[latest] if m in move_slug})
    types = ptypes[pid]
    dmg = [s for s in slugs if damaging(s)]
    if not dmg:
        skipped.append(p["identifier"])
        continue

    def score(s):
        m = MOVES[s]
        return m["power"] * (m["acc"] or 100) / 100 * (1.5 if m["type"] in types else 1)

    stab = sorted([s for s in dmg if MOVES[s]["type"] in types], key=score, reverse=True)
    other = sorted([s for s in dmg if MOVES[s]["type"] not in types], key=score, reverse=True)
    pick = stab[:2] + other[:1]
    for s in stab[2:] + other[1:]:  # 공격기가 3개가 안 되면 채운다
        if len(pick) >= 3:
            break
        pick.append(s)
    status = sorted([s for s in slugs if useful_status(s)], key=lambda s: (-len(MOVES[s]["sc"]), s))
    if status:
        pick.append(status[0])
    for s in sorted(dmg, key=score, reverse=True):
        if len(pick) >= 4:
            break
        if s not in pick:
            pick.append(s)
    mid = {v: k for k, v in move_slug.items()}
    out_list.append(
        {
            "id": int(pid),
            "name": ko_species.get(p["species_id"], p["identifier"]),
            "types": types,
            "baseStats": stats[pid],
            "ey": effort.get(pid, {}),
            "moves": [{"slug": s, "name": ko_move.get(mid.get(s, ""), s)} for s in pick[:4]],
        }
    )

json.dump(out_list, open(out, "w"), ensure_ascii=False, separators=(",", ":"))
by_type = {}
for m in out_list:
    for t in m["types"]:
        by_type[t] = by_type.get(t, 0) + 1
print(len(out_list), "species; skipped", len(skipped), skipped[:12])
print(dict(sorted(by_type.items(), key=lambda x: -x[1])))
