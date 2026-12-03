"""연습 모드 - 오리지널 관장 8명과 대전하고 이기면 뱃지를 얻는다.

- 관장 데이터는 gyms.json (tools/gen_gyms.py 로 생성). 관장·체육관·뱃지 이름은 오리지널이고,
  포켓몬 종족값·타입·이름과 기술 이름은 PokeAPI 공개 CSV 에서 가져왔다.
- 연습에서는 양쪽 모두 Lv.50 으로 맞춘다. 단계가 올라갈수록 관장 포켓몬의 종족값·개체값과 AI 수준이 오른다.
- 연습 대전은 전적·레이팅에 남지 않고, 이기면 뱃지만 남는다. 턴 제한 시간도 없다.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from . import engine

GYMS = json.loads((Path(__file__).parent / "gyms.json").read_text(encoding="utf-8"))
SPECIES = json.loads((Path(__file__).parent / "species.json").read_text(encoding="utf-8"))  # tools/gen_species.py
PRACTICE_LEVEL = 50
BOT_SEAT = 1

# 트레이닝: 무작위 타입 야생 포켓몬과 싸우고, 이기면 나간 포켓몬이 노력값을 얻는다
TRAINING = "T"  # room.practice 값 (체육관은 번호)
TRAINING_ROSTER = 4
TRAINING_SMART = 0.6
EV_MULT = 4  # 원래 노력값(1~3)은 너무 작아 4배로 준다
TYPE_KO = {
    "normal": "노말",
    "fire": "불꽃",
    "water": "물",
    "electric": "전기",
    "grass": "풀",
    "ice": "얼음",
    "fighting": "격투",
    "poison": "독",
    "ground": "땅",
    "flying": "비행",
    "psychic": "에스퍼",
    "bug": "벌레",
    "rock": "바위",
    "ghost": "고스트",
    "dragon": "드래곤",
    "dark": "악",
    "steel": "강철",
    "fairy": "페어리",
}
BY_TYPE: dict[str, list] = {}
for _m in SPECIES:
    for _t in _m["types"]:
        BY_TYPE.setdefault(_t, []).append(_m)


def training_team(rng=random):
    """무작위 타입 하나를 골라 그 타입 야생 포켓몬 4마리 (Lv.50, 개체값·성격 무작위)."""
    t = rng.choice(sorted(k for k, v in BY_TYPE.items() if len(v) >= TRAINING_ROSTER))
    picks = rng.sample(BY_TYPE[t], TRAINING_ROSTER)
    natures = ["hardy", *engine.NATURES]
    team = [
        {
            "name": m["name"],
            "id": m["id"],
            "level": PRACTICE_LEVEL,
            "nature": rng.choice(natures),
            "ivs": {k: rng.randint(0, 31) for k in engine.STATS},
            "baseStats": m["baseStats"],
            "types": m["types"],
            "moves": m["moves"],
            "ey": m["ey"],
            "ability": "",
            "abilityName": "",
        }
        for m in picks
    ]
    return t, team


def ev_gains(bot_team) -> dict[str, int]:
    """쓰러뜨린 야생 포켓몬들이 주는 노력값 합 × EV_MULT"""
    out: dict[str, int] = {}
    for m in bot_team:
        if m["hp"] <= 0:
            for k, v in (m.get("ey") or {}).items():
                out[k] = out.get(k, 0) + v * EV_MULT
    return out


def gym(no):
    for g in GYMS:
        if g["no"] == no:
            return g
    return None


def boost_types(earned) -> list[str]:
    """얻은 뱃지로 위력이 오르는 타입들"""
    out = set()
    for g in GYMS:
        if g["no"] in earned:
            out.update(g.get("types", []))
    return sorted(out)


def unlocked(no, earned: set[int]) -> bool:
    """1번은 처음부터, 그다음은 바로 앞 체육관 뱃지가 있어야 도전할 수 있다."""
    return no == 1 or (no - 1) in earned


def bot_team(g):
    """build_mon 에 넣을 관장 포켓몬 원본 데이터"""
    iv = g["iv"]
    return [
        {
            "name": m["name"],
            "id": m["id"],
            "level": PRACTICE_LEVEL,
            "nature": "serious",
            "ivs": {k: iv for k in engine.STATS},
            "baseStats": m["baseStats"],
            "types": m["types"],
            "moves": m["moves"],
            "ability": "",
            "abilityName": "",
        }
        for m in g["roster"]
    ]


def at_practice_level(team):
    """연습에서는 내 포켓몬도 Lv.50 으로 맞춘다 (원본은 바꾸지 않는다)."""
    return [dict(r, level=PRACTICE_LEVEL, learnLevel=r.get("level")) if isinstance(r, dict) else r for r in team]


# ----------------------------------------------------------------------------
# AI
# ----------------------------------------------------------------------------
def _move_score(user, target, mv):
    """대략의 기대 피해 (위력 × 자속 × 상성 × 명중 × 공격/방어 비율). 변화 기술은 작은 값."""
    d = engine.move_data(mv["slug"])
    if mv["pp"] <= 0:
        return -1
    if d["cls"] == "status" or not d["power"]:
        if d["heal"] and user["hp"] < user["stats"]["hp"] * 0.45:
            return 80  # 체력이 낮으면 회복
        if d["sc"] and all(user["stages"].get(st, 0) < 2 for st, chg in d["sc"] if chg > 0):
            return 30  # 아직 안 올린 능력치 올리기
        if d["ail"] not in ("none", "unknown") and not target["status"]:
            return 25
        return 5
    eff = engine.type_eff(d["type"], engine.F(target, "types"))
    stab = 1.5 if d["type"] in engine.F(user, "types") else 1.0
    a_key, d_key = ("atk", "def") if d["cls"] == "physical" else ("spa", "spd")
    ratio = engine.F(user, "stats")[a_key] / max(1, engine.F(target, "stats")[d_key])
    acc = (d["acc"] or 100) / 100
    return d["power"] * stab * eff * acc * ratio


def _matchup(mine, theirs):
    """내 포켓몬이 상대에게 얼마나 유리한지: 내 기술 최대 상성 - 상대 타입이 나를 치는 최대 상성"""
    best_atk = max(
        (
            engine.type_eff(engine.move_data(mv["slug"])["type"], theirs["types"])
            for mv in mine["moves"]
            if engine.move_data(mv["slug"])["cls"] != "status"
        ),
        default=1.0,
    )
    worst_def = max((engine.type_eff(t, mine["types"]) for t in theirs["types"]), default=1.0)
    return best_atk - worst_def


def bot_step(room):
    """관장 차례면 대신 고른다. 고를 게 없어질 때까지 반복 (교체 후 바로 기술 등)."""
    smart = room.practice_smart
    for _ in range(6):
        need = room.need(BOT_SEAT)
        bot = room.players[BOT_SEAT]
        if need == "pick":
            roster, foes = bot["roster"], room.players[1 - BOT_SEAT]["roster"]
            n = min(engine.BATTLE_SIZE, len(roster))
            if random.random() < smart:  # 상대 팀 전체에 대한 상성이 좋은 순서
                order = sorted(range(len(roster)), key=lambda i: -sum(_matchup(roster[i], f) for f in foes))
            else:
                order = random.sample(range(len(roster)), len(roster))
            room.choose(bot["pid"], order[:n])
        elif need == "move":
            me, foe = room.act(BOT_SEAT), room.act(1 - BOT_SEAT)
            moves = engine.F(me, "moves")
            usable = [i for i, mv in enumerate(moves) if mv["pp"] > 0]
            if not usable:
                room.action(bot["pid"], "move", -1)
            elif random.random() < smart:
                room.action(bot["pid"], "move", max(usable, key=lambda i: _move_score(me, foe, moves[i])))
            else:
                room.action(bot["pid"], "move", random.choice(usable))
        elif need == "switch":
            foe = room.act(1 - BOT_SEAT)
            alive = [i for i, m in enumerate(bot["team"]) if m["hp"] > 0 and i != bot["active"]]
            if random.random() < smart:
                idx = max(alive, key=lambda i: _matchup(bot["team"][i], foe))
            else:
                idx = random.choice(alive)
            room.action(bot["pid"], "switch", idx)
        else:
            return
