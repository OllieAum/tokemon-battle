#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
토큰바 배틀 - PokeTokenBar 데이터로 같은 네트워크 사람과 턴제 대전.

실행:  python3 poke_battle.py
옵션:  --port 4141   --data "<PokeTokenBar 데이터 폴더>"   --no-open

대전하는 사람 모두 자기 컴퓨터에서 이 파일을 실행합니다.
한 명이 '방 만들기', 다른 한 명이 그 사람 주소로 '들어가기'.
외부 패키지 없이 파이썬 3 표준 라이브러리만 씁니다.
"""
import argparse
import base64
import getpass
import json
import math
import os
import random
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DEFAULT_DATA = os.path.expanduser("~/Library/Application Support/PokeTokenBar")
CACHE_PATH = os.environ.get("POKE_BATTLE_CACHE", os.path.expanduser("~/.poke_battle_moves.json"))
MOVE_API = os.environ.get("POKE_BATTLE_API", "https://pokeapi.co/api/v2/move/")
TEAM_MAX = 6
TURN_SECONDS = float(os.environ.get("POKE_BATTLE_TURN", "20"))  # 한 번 고르는 데 주는 시간

CFG = {"data": DEFAULT_DATA, "port": 4141, "lan": "127.0.0.1", "server": None}

STATS = ["hp", "atk", "def", "spa", "spd", "spe"]
IV_KEYS = {"hp": "hp", "attack": "atk", "defense": "def", "specialAttack": "spa",
           "specialDefense": "spd", "speed": "spe"}
BASE_KEYS = {"hp": "hp", "attack": "atk", "defense": "def", "special-attack": "spa",
             "special-defense": "spd", "speed": "spe"}
API_STAT = {"attack": "atk", "defense": "def", "special-attack": "spa", "special-defense": "spd",
            "speed": "spe", "accuracy": "acc", "evasion": "eva"}
STAT_KO = {"atk": "공격", "def": "방어", "spa": "특수공격", "spd": "특수방어", "spe": "스피드",
           "acc": "명중률", "eva": "회피율"}
STATUS_KO = {"par": "마비", "brn": "화상", "psn": "독", "tox": "맹독", "slp": "잠듦", "frz": "얼음"}

NATURES = {  # 성격: (올라가는 능력치, 내려가는 능력치)
    "lonely": ("atk", "def"), "brave": ("atk", "spe"), "adamant": ("atk", "spa"), "naughty": ("atk", "spd"),
    "bold": ("def", "atk"), "relaxed": ("def", "spe"), "impish": ("def", "spa"), "lax": ("def", "spd"),
    "timid": ("spe", "atk"), "hasty": ("spe", "def"), "jolly": ("spe", "spa"), "naive": ("spe", "spd"),
    "modest": ("spa", "atk"), "mild": ("spa", "def"), "quiet": ("spa", "spe"), "rash": ("spa", "spd"),
    "calm": ("spd", "atk"), "gentle": ("spd", "def"), "sassy": ("spd", "spe"), "careful": ("spd", "spa"),
}

TYPES = ["normal", "fire", "water", "electric", "grass", "ice", "fighting", "poison", "ground", "flying",
         "psychic", "bug", "rock", "ghost", "dragon", "dark", "steel", "fairy"]
CHART = {  # 공격 타입 -> {방어 타입: 배율}
    "normal": {"rock": .5, "ghost": 0, "steel": .5},
    "fire": {"fire": .5, "water": .5, "grass": 2, "ice": 2, "bug": 2, "rock": .5, "dragon": .5, "steel": 2},
    "water": {"fire": 2, "water": .5, "grass": .5, "ground": 2, "rock": 2, "dragon": .5},
    "electric": {"water": 2, "electric": .5, "grass": .5, "ground": 0, "flying": 2, "dragon": .5},
    "grass": {"fire": .5, "water": 2, "grass": .5, "poison": .5, "ground": 2, "flying": .5, "bug": .5,
              "rock": 2, "dragon": .5, "steel": .5},
    "ice": {"fire": .5, "water": .5, "grass": 2, "ice": .5, "ground": 2, "flying": 2, "dragon": 2, "steel": .5},
    "fighting": {"normal": 2, "ice": 2, "poison": .5, "flying": .5, "psychic": .5, "bug": .5, "rock": 2,
                 "ghost": 0, "dark": 2, "steel": 2, "fairy": .5},
    "poison": {"grass": 2, "poison": .5, "ground": .5, "rock": .5, "ghost": .5, "steel": 0, "fairy": 2},
    "ground": {"fire": 2, "electric": 2, "grass": .5, "poison": 2, "flying": 0, "bug": .5, "rock": 2, "steel": 2},
    "flying": {"electric": .5, "grass": 2, "fighting": 2, "bug": 2, "rock": .5, "steel": .5},
    "psychic": {"fighting": 2, "poison": 2, "psychic": .5, "dark": 0, "steel": .5},
    "bug": {"fire": .5, "grass": 2, "fighting": .5, "poison": .5, "flying": .5, "psychic": 2, "ghost": .5,
            "dark": 2, "steel": .5, "fairy": .5},
    "rock": {"fire": 2, "ice": 2, "fighting": .5, "ground": .5, "flying": 2, "bug": 2, "steel": .5},
    "ghost": {"normal": 0, "psychic": 2, "ghost": 2, "dark": .5},
    "dragon": {"dragon": 2, "steel": .5, "fairy": 0},
    "dark": {"fighting": .5, "psychic": 2, "ghost": 2, "dark": .5, "fairy": .5},
    "steel": {"fire": .5, "water": .5, "electric": .5, "ice": 2, "rock": 2, "steel": .5, "fairy": 2},
    "fairy": {"fire": .5, "fighting": 2, "poison": .5, "dragon": 2, "dark": 2, "steel": .5},
}
SELF_TARGETS = {"user", "users-field", "user-and-allies", "user-or-ally", "ally"}
RECHARGE_MOVES = {"hyper-beam", "giga-impact"}
SLUG_RE = re.compile(r"^[a-z0-9-]{1,40}$")
FILE_RE = re.compile(r"^[A-Za-z0-9._-]{1,60}$")
ORIGIN_RE = re.compile(r"^https?://[A-Za-z0-9.\-\[\]:]{1,80}$")


# ----------------------------------------------------------------------------
# 내 PokeTokenBar 데이터 읽기
# ----------------------------------------------------------------------------
def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def local_name(kind, slug, lang):
    j = read_json(os.path.join(CFG["data"], "pokemon-names-v1", "%s-%s.json" % (kind, slug)))
    names = (j or {}).get("names") or {}
    return names.get(lang) or names.get("en") or slug.replace("-", " ")


def pick_sprite(prefixes, suffixes):
    for p in prefixes:
        for suf in suffixes:
            name = "%s-%s" % (p, suf)
            if os.path.isfile(os.path.join(CFG["data"], "sprites", name)):
                return name
    return None


def load_my_team():
    state = read_json(os.path.join(CFG["data"], "companion-state.json"))
    if not state:
        return {"error": "PokeTokenBar 데이터를 찾지 못했어요: %s" % CFG["data"], "mons": []}
    lang = state.get("language") or "ko"
    mons = []
    for e in state.get("dex", []):
        if "releasedAt" in e:  # 놓아준 포켓몬은 제외
            continue
        fid = e.get("finalID")
        det = (read_json(os.path.join(CFG["data"], "pokemon-details-v1", "%s.json" % fid)) or {}).get("details")
        prof = e.get("profile") or {}
        if not det or not prof:
            continue
        names = (e.get("names") or {}).get(str(fid)) or {}
        form = e.get("form")
        prefixes = (["%s-%s" % (fid, form)] if form else []) + [str(fid)]
        shiny = bool(e.get("isShiny"))
        front = pick_sprite(prefixes, (["sha.gif", "shs.png"] if shiny else []) + ["a.gif", "s.png"])
        back = pick_sprite(prefixes, ["back-a.gif", "back-s.png"])
        mons.append({
            "uid": e.get("id"), "id": fid,
            "name": names.get(lang) or names.get("en") or det.get("name") or str(fid),
            "level": prof.get("level", 1), "nature": e.get("nature", "hardy"),
            "ivs": {IV_KEYS[k]: v for k, v in (prof.get("ivs") or {}).items() if k in IV_KEYS},
            "baseStats": {BASE_KEYS[k]: v for k, v in (det.get("baseStats") or {}).items() if k in BASE_KEYS},
            "types": det.get("types") or ["normal"],
            "ability": prof.get("abilityName") or "",
            "abilityName": local_name("ability", prof.get("abilityName") or "", lang),
            "gender": prof.get("gender"), "shiny": shiny, "rarity": e.get("rarity"),
            "moves": [{"slug": m["name"], "name": local_name("move", m["name"], lang)}
                      for m in (prof.get("moves") or [])[:4]],
            "front": front, "back": back,
        })
    mons.sort(key=lambda m: (-m["level"], m["name"]))
    try:
        trainer = getpass.getuser()
    except Exception:
        trainer = "트레이너"
    return {"trainer": trainer, "mons": mons, "lan": "%s:%s" % (CFG["lan"], CFG["port"]),
            "origin": "http://%s:%s" % (CFG["lan"], CFG["port"]), "teamMax": TEAM_MAX}


# ----------------------------------------------------------------------------
# 기술 데이터 (PokeAPI에서 받아 캐시)
# ----------------------------------------------------------------------------
MOVES = {}
MOVES_LOCK = threading.Lock()
FALLBACK = {"type": "normal", "cls": "physical", "power": 60, "acc": 100, "pp": 15, "prio": 0,
            "target": "selected-pokemon", "sc": [], "scChance": 0, "ail": "none", "ailChance": 0,
            "cat": "damage", "drain": 0, "heal": 0, "flinch": 0, "crit": 0, "minHits": None,
            "maxHits": None, "fallback": True}


def load_cache():
    j = read_json(CACHE_PATH)
    if isinstance(j, dict):
        MOVES.update(j)


def save_cache():
    try:
        with MOVES_LOCK:
            data = {k: v for k, v in MOVES.items() if not v.get("fallback")}
        with open(CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass


def fetch_json(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "tokenbar-battle/1.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        pass
    try:  # 파이썬 인증서 문제 등으로 실패하면 curl로 한 번 더
        out = subprocess.run(["curl", "-sL", "--max-time", "10", url], capture_output=True, timeout=15).stdout
        return json.loads(out.decode("utf-8"))
    except Exception:
        return None


def normalize_move(j):
    meta = j.get("meta") or {}
    sc = []
    for c in j.get("stat_changes") or []:
        st = API_STAT.get((c.get("stat") or {}).get("name"))
        if st and c.get("change"):
            sc.append([st, int(c["change"])])
    return {
        "type": (j.get("type") or {}).get("name", "normal"),
        "cls": (j.get("damage_class") or {}).get("name", "physical"),
        "power": j.get("power"), "acc": j.get("accuracy"), "pp": j.get("pp") or 5,
        "prio": j.get("priority") or 0,
        "target": (j.get("target") or {}).get("name", "selected-pokemon"),
        "sc": sc, "scChance": meta.get("stat_chance") or 0,
        "ail": (meta.get("ailment") or {}).get("name", "none"), "ailChance": meta.get("ailment_chance") or 0,
        "cat": (meta.get("category") or {}).get("name", ""),
        "drain": meta.get("drain") or 0, "heal": meta.get("healing") or 0,
        "flinch": meta.get("flinch_chance") or 0, "crit": meta.get("crit_rate") or 0,
        "minHits": meta.get("min_hits"), "maxHits": meta.get("max_hits"),
    }


def ensure_move(slug):
    with MOVES_LOCK:
        if slug in MOVES and not MOVES[slug].get("fallback"):
            return True
    j = fetch_json(MOVE_API + slug) if SLUG_RE.match(slug) else None
    ok = bool(j and j.get("type"))
    try:
        data = normalize_move(j) if ok else dict(FALLBACK)
    except Exception:
        ok, data = False, dict(FALLBACK)
    with MOVES_LOCK:
        MOVES[slug] = data
    return ok


def move_data(slug):
    return MOVES.get(slug) or FALLBACK


# ----------------------------------------------------------------------------
# 배틀 엔진
# ----------------------------------------------------------------------------
def josa(word, with_final, without_final):
    """한글 받침에 맞춰 조사 붙이기: josa('램펄드','은','는') -> '램펄드는'"""
    c = word[-1] if word else ""
    if "가" <= c <= "힣":
        return word + (with_final if (ord(c) - 0xAC00) % 28 else without_final)
    return "%s%s(%s)" % (word, with_final, without_final)


def clamp_int(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(v)))
    except Exception:
        return default


def calc_stats(base, ivs, level, nature):
    up, down = NATURES.get(nature, (None, None))
    out = {}
    for k in STATS:
        core = (2 * base[k] + ivs[k]) * level // 100
        if k == "hp":
            out[k] = core + level + 10
        else:
            v = core + 5
            if k == up:
                v = v * 11 // 10
            elif k == down:
                v = v * 9 // 10
            out[k] = max(1, v)
    return out


def stage_mult(n):
    return (2 + n) / 2 if n >= 0 else 2 / (2 - n)


def acc_mult(n):
    n = max(-6, min(6, n))
    return (3 + n) / 3 if n >= 0 else 3 / (3 - n)


def type_eff(mtype, def_types):
    m = 1.0
    for t in def_types:
        m *= CHART.get(mtype, {}).get(t, 1)
    return m


def fresh_volatile(m):
    m["stages"] = {k: 0 for k in ["atk", "def", "spa", "spd", "spe", "acc", "eva"]}
    m["conf"] = 0
    m["flinch"] = False
    m["protect"] = False
    m["protectCount"] = 0
    m["recharge"] = False
    m["tf"] = None
    if m.get("status") == "tox":
        m["toxN"] = 1


def F(m, key):
    """변신 중이면 변신한 값, 아니면 원래 값"""
    tf = m.get("tf")
    return tf[key] if tf and key in tf else m[key]


def build_mon(raw, store):
    def sprite(data):
        return store(data) if isinstance(data, str) and data else None
    level = clamp_int(raw.get("level"), 1, 100, 50)
    base = {k: clamp_int((raw.get("baseStats") or {}).get(k), 1, 255, 50) for k in STATS}
    ivs = {k: clamp_int((raw.get("ivs") or {}).get(k), 0, 31, 0) for k in STATS}
    types = [t for t in (raw.get("types") or []) if t in TYPES][:2] or ["normal"]
    moves = []
    for mv in (raw.get("moves") or [])[:4]:
        slug = str(mv.get("slug", ""))
        if SLUG_RE.match(slug):
            moves.append({"slug": slug, "name": str(mv.get("name") or slug)[:24], "pp": 0, "maxpp": 0})
    stats = calc_stats(base, ivs, level, str(raw.get("nature", "")))
    m = {
        "name": str(raw.get("name") or "???")[:24], "id": clamp_int(raw.get("id"), 0, 99999, 0),
        "level": level, "types": types, "stats": stats, "hp": stats["hp"],
        "status": None, "stTurns": 0, "toxN": 1, "moves": moves,
        "ability": str(raw.get("ability") or "")[:40], "abilityName": str(raw.get("abilityName") or "")[:24],
        "gender": raw.get("gender") if raw.get("gender") in ("male", "female", "genderless") else None,
        "shiny": bool(raw.get("shiny")), "front": sprite(raw.get("frontData")), "back": sprite(raw.get("backData")),
        "faintLogged": False,
    }
    fresh_volatile(m)
    return m


class Room:
    def __init__(self):
        self.lock = threading.RLock()
        self.reset()

    def reset(self, size=None):
        self.size = clamp_int(size, 1, TEAM_MAX, getattr(self, "size", 3))  # 몇 마리 대전인지
        self.players = []
        self.deadline = None     # 이 시각까지 안 고르면 자동 선택
        self.dl_key = None
        self.arm_seq = 0
        self.sprites = {}        # 참가자가 보낸 스프라이트: 키 -> (mime, bytes)
        self.seq = 0
        self.phase = "waiting"   # waiting -> loading -> battle -> ended
        self.log = []
        self.v = 1
        self.turn = 0
        self.choices = {}
        self.pending = set()
        self.winner = None       # 0, 1, 또는 'draw'
        self.gen = getattr(self, "gen", 0) + 1

    # -- 기록 --
    def snap(self):
        """지금 필드에 나와 있는 두 포켓몬의 모습. 기록 한 줄마다 붙여서 화면 연출과 맞춘다."""
        if len(self.players) < 2 or self.phase not in ("battle", "ended"):
            return None
        out = []
        for p in self.players:
            m = p["team"][p["active"]]
            out.append({
                "name": m["name"], "level": m["level"], "hp": m["hp"], "max": m["stats"]["hp"],
                "pct": math.ceil(m["hp"] * 100 / m["stats"]["hp"]), "status": m["status"], "conf": m["conf"] > 0,
                "types": list(F(m, "types")), "front": F(m, "front"), "back": F(m, "back"),
                "gender": m["gender"], "stages": dict(m["stages"]), "ability": F(m, "abilityName"),
                "ft": m["hp"] <= 0, "trainer": p["name"], "bench": [x["hp"] <= 0 for x in p["team"]],
            })
        return out

    def say(self, text, kind="", fx=None):
        self.seq += 1
        self.log.append({"i": self.seq, "t": text, "k": kind, "fx": fx, "snap": self.snap()})
        if len(self.log) > 400:
            self.log = self.log[-300:]

    def store_sprite(self, data):
        try:
            raw = base64.b64decode(data, validate=True)
        except Exception:
            return None
        if len(raw) > 1_500_000:
            return None
        mime = "image/gif" if raw[:4] == b"GIF8" else "image/png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else None
        if not mime:
            return None
        key = secrets.token_hex(8)
        self.sprites[key] = (mime, raw)
        return "/rs/" + key

    def nm(self, seat):
        p = self.players[seat]
        return "%s의 %s" % (p["name"], p["team"][p["active"]]["name"])

    def act(self, seat):
        p = self.players[seat]
        return p["team"][p["active"]]

    # -- 입장 --
    def join(self, name, team):
        with self.lock:
            if self.phase != "waiting" or len(self.players) >= 2:
                raise ValueError("이미 대전 중인 방이에요. 끝난 뒤 '방 비우기'를 눌러 주세요.")
            if not isinstance(team, list) or len(team) != self.size:
                raise ValueError("이 방은 %d마리 대전이에요. %d마리를 골라 주세요." % (self.size, self.size))
            mons = [build_mon(r, self.store_sprite) for r in team if isinstance(r, dict)]
            if not mons or any(not m["moves"] for m in mons):
                raise ValueError("기술이 없는 포켓몬은 출전할 수 없어요.")
            name = (str(name or "").strip() or "트레이너")[:12]
            if self.players and self.players[0]["name"] == name:
                name = (name[:10] + " 2")
            pid = secrets.token_hex(8)
            self.players.append({"pid": pid, "name": name, "team": mons, "active": 0})
            self.v += 1
            if len(self.players) == 2:
                self.phase = "loading"
                threading.Thread(target=self._load_and_start, args=(self.gen,), daemon=True).start()
            return pid

    def _load_and_start(self, gen):
        slugs = sorted({mv["slug"] for p in self.players for m in p["team"] for mv in m["moves"]})
        with ThreadPoolExecutor(max_workers=8) as ex:
            results = list(ex.map(ensure_move, slugs))
        save_cache()
        with self.lock:
            if gen != self.gen:
                return
            for p in self.players:
                for m in p["team"]:
                    for mv in m["moves"]:
                        mv["pp"] = mv["maxpp"] = move_data(mv["slug"])["pp"]
            self.phase = "battle"
            self.turn = 1
            self.say("%s vs %s" % (self.players[0]["name"], self.players[1]["name"]), "head")
            missing = len(results) - sum(results)
            if missing:
                self.say("기술 %d개의 데이터를 받지 못해 위력 60 노말 기술로 처리합니다. (인터넷 연결 확인)" % missing, "warn")
            for s in (0, 1):
                self.say("%s 나왔다!" % josa(self.nm(s), "이", "가"), fx={"k": "in", "s": s})
            self._arm()
            self.v += 1

    # -- 제한 시간 --
    def _arm(self):
        """고를 차례가 새로 오면 제한 시간을 다시 건다. 방금 생긴 기록만큼 연출 시간을 더 준다."""
        if self.phase != "battle":
            self.deadline = None
            return
        key = (self.turn, bool(self.pending))
        if key != self.dl_key:
            self.dl_key = key
            grace = min(10.0, 0.7 * (self.seq - self.arm_seq))
            self.arm_seq = self.seq
            self.deadline = time.time() + TURN_SECONDS + grace

    def tick(self):
        """제한 시간이 지났으면 아직 안 고른 사람 대신 골라 준다."""
        with self.lock:
            if self.phase != "battle" or not self.deadline or time.time() < self.deadline:
                return
            for seat in (0, 1):
                if self.phase != "battle":
                    break
                need = self.need(seat)
                if need not in ("move", "switch"):
                    continue
                p = self.players[seat]
                self.say("%s 시간 초과! 자동으로 골랐어요" % p["name"], "warn")
                if need == "switch":
                    kind = "switch"
                    idx = next(i for i, m in enumerate(p["team"]) if m["hp"] > 0 and i != p["active"])
                else:
                    kind = "move"
                    usable = [i for i, mv in enumerate(F(self.act(seat), "moves")) if mv["pp"] > 0]
                    idx = random.choice(usable) if usable else -1
                self.action(p["pid"], kind, idx)

    def left(self):
        if self.phase != "battle" or not self.deadline:
            return None
        return max(0.0, self.deadline - time.time())

    # -- 행동 접수 --
    def seat_of(self, pid):
        for i, p in enumerate(self.players):
            if p["pid"] == pid:
                return i
        return None

    def need(self, seat):
        if self.phase != "battle":
            return None
        if self.pending:
            return "switch" if seat in self.pending else "wait"
        return "wait" if seat in self.choices else "move"

    def action(self, pid, kind, idx):
        with self.lock:
            seat = self.seat_of(pid)
            if seat is None:
                raise ValueError("이 방의 참가자가 아니에요.")
            need = self.need(seat)
            if need not in ("move", "switch"):
                raise ValueError("지금은 고를 수 없어요.")
            p = self.players[seat]
            idx = clamp_int(idx, -1, 9, -2)
            if kind == "switch":
                if not (0 <= idx < len(p["team"])) or idx == p["active"] or p["team"][idx]["hp"] <= 0:
                    raise ValueError("그 포켓몬은 내보낼 수 없어요.")
            elif kind == "move" and need == "move":
                moves = F(self.act(seat), "moves")
                if idx == -1:
                    if any(mv["pp"] > 0 for mv in moves):
                        raise ValueError("아직 쓸 수 있는 기술이 있어요.")
                elif not (0 <= idx < len(moves)) or moves[idx]["pp"] <= 0:
                    raise ValueError("그 기술은 쓸 수 없어요.")
            else:
                raise ValueError("교체할 포켓몬을 골라 주세요.")

            if need == "switch":
                self._switch_in(seat, idx)
                self.pending.discard(seat)
                if not self.pending:
                    self.turn += 1
            else:
                self.choices[seat] = (kind, idx)
                if len(self.choices) == 2:
                    self._resolve()
            self._arm()
            self.v += 1

    # -- 턴 진행 --
    def _switch_in(self, seat, idx):
        p = self.players[seat]
        old = p["team"][p["active"]]
        if old["hp"] > 0:
            self.say("%s, 돌아와!" % self.nm(seat), fx={"k": "out", "s": seat})
        fresh_volatile(old)
        p["active"] = idx
        fresh_volatile(p["team"][idx])
        self.say("%s 나왔다!" % josa(self.nm(seat), "이", "가"), fx={"k": "in", "s": seat})

    def _speed(self, seat):
        m = self.act(seat)
        v = F(m, "stats")["spe"] * stage_mult(m["stages"]["spe"])
        return v * (0.5 if m["status"] == "par" else 1)

    def _resolve(self):
        self.say("%d턴" % self.turn, "turn")
        ch = self.choices
        self.choices = {}
        tie = {0: random.random(), 1: random.random()}
        for s in sorted((s for s in ch if ch[s][0] == "switch"), key=lambda s: (-self._speed(s), tie[s])):
            self._switch_in(s, ch[s][1])

        def prio(s):
            idx = ch[s][1]
            moves = F(self.act(s), "moves")
            p = move_data(moves[idx]["slug"])["prio"] if 0 <= idx < len(moves) else 0
            return (-p, -self._speed(s), tie[s])

        for s in sorted((s for s in ch if ch[s][0] == "move"), key=prio):
            self._use_move(s, ch[s][1])
            self._log_faints()

        # 턴 끝: 상태이상 피해
        for s in (0, 1):
            m = self.act(s)
            if m["hp"] > 0 and m["status"] in ("brn", "psn", "tox"):
                mx = m["stats"]["hp"]
                if m["status"] == "brn":
                    d, why = mx // 16, "화상"
                elif m["status"] == "psn":
                    d, why = mx // 8, "독"
                else:
                    d, why = mx * m["toxN"] // 16, "맹독"
                    m["toxN"] = min(15, m["toxN"] + 1)
                code = m["status"]
                m["hp"] = max(0, m["hp"] - max(1, d))
                self.say("%s %s 데미지를 입었다" % (josa(self.nm(s), "은", "는"), why), fx={"k": "dot", "s": s, "c": code})
            m["flinch"] = False
            m["protect"] = False
        self._log_faints()

        alive = [any(m["hp"] > 0 for m in p["team"]) for p in self.players]
        if not all(alive):
            self.phase = "ended"
            self.winner = "draw" if not any(alive) else (0 if alive[0] else 1)
            self.say("무승부!" if self.winner == "draw" else "%s의 승리!" % self.players[self.winner]["name"], "head")
            return
        self.pending = {s for s in (0, 1) if self.act(s)["hp"] <= 0}
        if not self.pending:
            self.turn += 1

    def _log_faints(self):
        for s in (0, 1):
            m = self.act(s)
            if m["hp"] <= 0 and not m["faintLogged"]:
                m["faintLogged"] = True
                m["status"] = None
                self.say("%s 쓰러졌다!" % josa(self.nm(s), "은", "는"), "faint", fx={"k": "faint", "s": s})

    def _stage(self, seat, stat, change):
        m = self.act(seat)
        cur = m["stages"][stat]
        new = max(-6, min(6, cur + change))
        who = self.nm(seat)
        if new == cur:
            self.say("%s의 %s 더 %s 않는다" % (who, josa(STAT_KO[stat], "은", "는"), "오르지" if change > 0 else "내려가지"))
            return False
        m["stages"][stat] = new
        word = ("크게 " if abs(change) >= 2 else "") + ("올라갔다" if change > 0 else "떨어졌다")
        self.say("%s의 %s %s" % (who, josa(STAT_KO[stat], "이", "가"), word),
                 fx={"k": "stage", "s": seat, "d": 1 if change > 0 else -1})
        return True

    def _ailment(self, seat, ail):
        m = self.act(seat)
        who = self.nm(seat)
        types = F(m, "types")
        if ail == "confusion":
            if m["conf"] > 0:
                return False
            m["conf"] = random.randint(2, 5)
            self.say("%s 혼란에 빠졌다" % josa(who, "은", "는"), fx={"k": "status", "s": seat, "c": "conf"})
            return True
        code = {"paralysis": "par", "burn": "brn", "poison": "psn", "tox": "tox", "sleep": "slp", "freeze": "frz"}.get(ail)
        if not code or m["status"]:
            return False
        immune = {"par": ["electric"], "brn": ["fire"], "psn": ["poison", "steel"], "tox": ["poison", "steel"],
                  "frz": ["ice"]}.get(code, [])
        if any(t in types for t in immune) or (code == "par" and F(m, "ability") == "limber"):
            self.say("%s에게는 효과가 없는 것 같다" % who)
            return False
        m["status"] = code
        m["stTurns"] = random.randint(2, 4) if code == "slp" else 0
        m["toxN"] = 1
        self.say("%s %s 상태가 되었다" % (josa(who, "은", "는"), STATUS_KO[code]), fx={"k": "status", "s": seat, "c": code})
        return True

    def _damage(self, u, t, d, power, mtype, eff):
        cls = d["cls"]
        a_key, d_key = ("atk", "def") if cls == "physical" else ("spa", "spd")
        atk = F(u, "stats")[a_key] * stage_mult(u["stages"][a_key])
        dfn = F(t, "stats")[d_key] * stage_mult(t["stages"][d_key])
        crit = random.random() < [1 / 24, 1 / 8, 1 / 2, 1][min(3, d.get("crit") or 0)]
        dmg = ((2 * u["level"] / 5 + 2) * power * atk / max(1, dfn)) / 50 + 2
        if mtype and mtype in F(u, "types"):
            dmg *= 1.5
        dmg *= eff * (1.5 if crit else 1) * random.uniform(0.85, 1.0)
        if u["status"] == "brn" and cls == "physical":
            dmg *= 0.5
        return max(1, int(dmg)), crit

    def _use_move(self, seat, idx):
        u, t = self.act(seat), self.act(1 - seat)
        if u["hp"] <= 0:
            return
        who, foe = self.nm(seat), self.nm(1 - seat)
        whoT = josa(who, "은", "는")
        # 행동 전 확인
        if u["recharge"]:
            u["recharge"] = False
            self.say("%s 반동으로 움직일 수 없다" % whoT)
            return
        if u["flinch"]:
            self.say("%s 풀이 죽어 기술을 쓸 수 없다" % whoT)
            return
        if u["status"] == "slp":
            u["stTurns"] -= 1
            if u["stTurns"] > 0:
                self.say("%s 쿨쿨 잠들어 있다" % whoT, fx={"k": "status", "s": seat, "c": "slp"})
                return
            u["status"] = None
            self.say("%s 눈을 떴다" % whoT)
        if u["status"] == "frz":
            if random.random() < 0.2:
                u["status"] = None
                self.say("%s의 얼음이 녹았다" % who)
            else:
                self.say("%s 얼어서 움직일 수 없다" % whoT, fx={"k": "status", "s": seat, "c": "frz"})
                return
        if u["status"] == "par" and random.random() < 0.25:
            self.say("%s 몸이 저려서 움직일 수 없다" % whoT, fx={"k": "status", "s": seat, "c": "par"})
            return
        if u["conf"] > 0:
            u["conf"] -= 1
            if u["conf"] == 0:
                self.say("%s의 혼란이 풀렸다" % who)
            else:
                self.say("%s 혼란해 있다" % whoT, fx={"k": "status", "s": seat, "c": "conf"})
                if random.random() < 1 / 3:
                    dmg, _ = self._damage(u, u, {"cls": "physical", "crit": 0}, 40, None, 1)
                    u["hp"] = max(0, u["hp"] - dmg)
                    self.say("영문도 모른 채 자신을 공격했다", fx={"k": "hit", "s": seat, "t": "normal", "eff": 1})
                    return

        # 기술 고르기
        if idx == -1:
            mv = {"slug": "struggle", "name": "발버둥"}
            d = dict(FALLBACK, power=50, acc=None, type=None, fallback=False)
        else:
            mv = F(u, "moves")[idx]
            mv["pp"] = max(0, mv["pp"] - 1)
            d = move_data(mv["slug"])
        slug = mv["slug"]
        self.say("%s의 %s!" % (who, mv["name"]), "move",
                 fx={"k": "move", "s": seat, "t": d["type"] or "normal", "c": d["cls"],
                     "self": d["target"] in SELF_TARGETS or slug in ("protect", "rest")})
        if slug != "protect":
            u["protectCount"] = 0

        # 따로 처리하는 기술
        if slug == "protect":
            if random.random() < 0.5 ** u["protectCount"]:
                u["protect"] = True
                u["protectCount"] += 1
                self.say("%s 방어 태세에 들어갔다" % whoT, fx={"k": "protect", "s": seat})
            else:
                u["protectCount"] = 0
                self.say("그러나 실패했다")
            return
        if slug == "rest":
            if u["hp"] >= u["stats"]["hp"]:
                self.say("그러나 실패했다")
                return
            u["hp"] = u["stats"]["hp"]
            u["status"], u["stTurns"] = "slp", 3
            self.say("%s 잠들어서 체력을 회복했다" % whoT, fx={"k": "heal", "s": seat})
            return
        if slug == "transform":
            if t["hp"] <= 0 or u["tf"] or t["tf"] or t["protect"]:
                self.say("그러나 실패했다")
                return
            u["tf"] = {
                "types": list(t["types"]), "stats": dict(t["stats"], hp=u["stats"]["hp"]),
                "moves": [{"slug": m["slug"], "name": m["name"], "pp": 5, "maxpp": 5} for m in t["moves"]],
                "front": t["front"], "back": t["back"], "ability": t["ability"],
                "abilityName": t["abilityName"], "look": t["name"],
            }
            u["stages"] = dict(t["stages"])
            self.say("%s %s 변신했다" % (whoT, josa(t["name"], "으로", "로")), fx={"k": "transform", "s": seat})
            return

        self_target = d["target"] in SELF_TARGETS
        status_move = d["cls"] == "status"
        mtype = d["type"]

        if not self_target:
            if t["hp"] <= 0:
                self.say("그러나 상대가 없다")
                return
            if t["protect"]:
                self.say("%s 공격으로부터 몸을 지켰다" % josa(foe, "은", "는"), fx={"k": "protect", "s": 1 - seat})
                return
            ohko = d["cat"] == "ohko"
            if ohko:
                hit = u["level"] >= t["level"] and random.random() * 100 < 30 + u["level"] - t["level"]
            elif d["acc"] is None:
                hit = True
            else:
                hit = random.random() * 100 < d["acc"] * acc_mult(u["stages"]["acc"] - t["stages"]["eva"])
            if not hit:
                self.say("그러나 %s에게는 맞지 않았다" % foe, fx={"k": "miss", "s": 1 - seat})
                return

        if not status_move:
            eff = type_eff(mtype, F(t, "types")) if mtype else 1.0
            if mtype == "ground" and F(t, "ability") == "levitate" and F(u, "ability") != "mold-breaker":
                eff = 0
            if eff == 0:
                self.say("%s에게는 효과가 없는 것 같다" % foe)
                return
            before = t["hp"]
            hits, any_crit = 1, False
            if d["cat"] == "ohko":
                t["hp"] = 0
            elif slug == "psywave":
                t["hp"] = max(0, t["hp"] - max(1, u["level"] * random.randint(50, 150) // 100))
            else:
                power = d["power"]
                if slug == "gyro-ball":
                    my_spe = F(u, "stats")["spe"] * stage_mult(u["stages"]["spe"])
                    foe_spe = F(t, "stats")["spe"] * stage_mult(t["stages"]["spe"])
                    power = min(150, int(25 * foe_spe / max(1, my_spe)) + 1)
                power = power or 60
                n = random.randint(d["minHits"], d["maxHits"]) if d.get("minHits") and d.get("maxHits") else 1
                hits = 0
                for _ in range(n):
                    dmg, crit = self._damage(u, t, d, power, mtype, eff)
                    any_crit = any_crit or crit
                    t["hp"] = max(0, t["hp"] - dmg)
                    hits += 1
                    if t["hp"] <= 0:
                        break
            dealt = before - t["hp"]
            self.say("%s의 체력 -%d%%" % (foe, math.ceil(dealt * 100 / t["stats"]["hp"])), "dmg",
                     fx={"k": "hit", "s": 1 - seat, "t": mtype or "normal", "eff": eff, "crit": any_crit,
                         "ohko": d["cat"] == "ohko"})
            if d["cat"] == "ohko":
                self.say("일격필살!", "eff")
            if any_crit:
                self.say("급소에 맞았다!", "eff")
            if eff > 1:
                self.say("효과가 굉장했다!", "eff")
            elif eff < 1:
                self.say("효과가 별로인 듯하다", "eff")
            if hits > 1:
                self.say("%d번 맞았다" % hits)

            if slug == "struggle":
                u["hp"] = max(0, u["hp"] - max(1, u["stats"]["hp"] // 4))
                self.say("%s 반동 데미지를 입었다" % whoT, fx={"k": "recoil", "s": seat})
            elif d["drain"] > 0 and dealt:
                u["hp"] = min(u["stats"]["hp"], u["hp"] + max(1, dealt * d["drain"] // 100))
                self.say("%s 체력을 흡수했다" % whoT, fx={"k": "heal", "s": seat})
            elif d["drain"] < 0 and dealt:
                u["hp"] = max(0, u["hp"] - max(1, dealt * -d["drain"] // 100))
                self.say("%s 반동 데미지를 입었다" % whoT, fx={"k": "recoil", "s": seat})

            # 추가 효과
            if d["sc"] and random.random() * 100 < (d["scChance"] or 100):
                to = seat if d["cat"] == "damage+raise" else 1 - seat
                if self.act(to)["hp"] > 0:
                    for st, chg in d["sc"]:
                        self._stage(to, st, chg)
            if t["hp"] > 0:
                if d["ail"] not in ("none", "unknown") and random.random() * 100 < (d["ailChance"] or 100):
                    self._ailment(1 - seat, d["ail"])
                if d["flinch"] and random.random() * 100 < d["flinch"]:
                    t["flinch"] = True
            if slug in RECHARGE_MOVES and u["hp"] > 0:
                u["recharge"] = True
            return

        # 변화 기술
        done = False
        to = seat if self_target else 1 - seat
        if not self_target and slug == "thunder-wave" and type_eff("electric", F(t, "types")) == 0:
            self.say("%s에게는 효과가 없는 것 같다" % foe)
            return
        for st, chg in d["sc"]:
            self._stage(to, st, chg)
            done = True
        if d["ail"] not in ("none", "unknown") and not self_target:
            ail = "tox" if slug == "toxic" else d["ail"]
            if ail in ("paralysis", "burn", "poison", "tox", "sleep", "freeze", "confusion"):
                if not self._ailment(1 - seat, ail):
                    self.say("그러나 실패했다")
                done = True
        if d["heal"] > 0:
            m = self.act(to)
            if m["hp"] >= m["stats"]["hp"]:
                self.say("그러나 체력이 가득 차 있다")
            else:
                m["hp"] = min(m["stats"]["hp"], m["hp"] + max(1, m["stats"]["hp"] * d["heal"] // 100))
                self.say("%s 체력을 회복했다" % josa(self.nm(to), "은", "는"), fx={"k": "heal", "s": to})
            done = True
        if not done:
            self.say("그러나 아무 일도 일어나지 않았다 (이 기술의 효과는 아직 구현되지 않았어요)")

    # -- 화면에 보낼 상태 --
    def view(self, pid, known_v, since=-1):
        with self.lock:
            seat = self.seat_of(pid)
            if seat is None:
                return {"gone": True}
            if known_v == self.v:
                return {"same": True, "v": self.v, "left": self.left()}
            out = {"v": self.v, "phase": self.phase, "turn": self.turn, "seat": seat, "size": self.size,
                   "names": [p["name"] for p in self.players], "need": self.need(seat),
                   "winner": None, "left": self.left(), "limit": TURN_SECONDS}

            def mine_only(snap):  # 상대의 정확한 체력 숫자는 보내지 않는다
                if not snap:
                    return snap
                s2 = [dict(x) for x in snap]
                s2[1 - seat].pop("hp", None)
                s2[1 - seat].pop("max", None)
                return s2
            new = [e for e in self.log if e["i"] > since]
            new = new[-60:] if since < 0 else new[-200:]
            out["log"] = [dict(e, snap=mine_only(e["snap"])) for e in new]
            out["snap"] = mine_only(self.snap())
            if self.winner is not None:
                out["winner"] = "draw" if self.winner == "draw" else ("you" if self.winner == seat else "opp")
            me = self.players[seat]

            def own(m):
                return {
                    "name": m["name"], "look": (m["tf"] or {}).get("look"), "level": m["level"],
                    "hp": m["hp"], "maxhp": m["stats"]["hp"], "status": m["status"], "conf": m["conf"] > 0,
                    "types": F(m, "types"), "front": F(m, "front"), "back": F(m, "back"),
                    "abilityName": F(m, "abilityName"), "stages": m["stages"], "gender": m["gender"],
                    "moves": [dict(slug=mv["slug"], name=mv["name"], pp=mv["pp"], maxpp=mv["maxpp"],
                                   type=move_data(mv["slug"])["type"], cls=move_data(mv["slug"])["cls"],
                                   power=move_data(mv["slug"])["power"], acc=move_data(mv["slug"])["acc"])
                              for mv in F(m, "moves")],
                }
            out["you"] = {"active": me["active"], "team": [own(m) for m in me["team"]]}
            if len(self.players) == 2:
                op = self.players[1 - seat]
                a = op["team"][op["active"]]
                out["opp"] = {
                    "name": op["name"],
                    "bench": [{"fainted": m["hp"] <= 0, "active": i == op["active"]} for i, m in enumerate(op["team"])],
                    "active": {
                        "name": a["name"], "look": (a["tf"] or {}).get("look"), "level": a["level"],
                        "hpPct": math.ceil(a["hp"] * 100 / a["stats"]["hp"]), "status": a["status"],
                        "conf": a["conf"] > 0, "types": F(a, "types"), "front": F(a, "front"),
                        "stages": a["stages"], "gender": a["gender"],
                    },
                }
            return out


ROOM = Room()


def ticker():
    while True:
        time.sleep(0.4)
        try:
            ROOM.tick()
        except Exception:
            pass


# ----------------------------------------------------------------------------
# HTTP 서버
# ----------------------------------------------------------------------------
MIME = {".gif": "image/gif", ".png": "image/png"}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", cache=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", cache or "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path in ("/", "/index.html"):
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if u.path == "/api/me":
            data = load_my_team()
            data["remote"] = self.client_address[0] not in ("127.0.0.1", "::1", CFG["lan"])
            return self._send(200, data)
        if u.path == "/api/ping":
            return self._send(200, {"ok": True})
        if u.path == "/api/room":
            with ROOM.lock:
                return self._send(200, {"phase": ROOM.phase, "size": ROOM.size,
                                        "names": [p["name"] for p in ROOM.players]})
        if u.path == "/api/state":
            pid = (q.get("pid") or [""])[0]
            v = clamp_int((q.get("v") or ["0"])[0], 0, 10 ** 9, 0)
            since = clamp_int((q.get("l") or ["-1"])[0], -1, 10 ** 9, -1)
            return self._send(200, ROOM.view(pid, v, since))
        if u.path.startswith("/rs/"):
            item = ROOM.sprites.get(u.path[len("/rs/"):])
            if item:
                return self._send(200, item[1], item[0], cache="max-age=3600")
        if u.path.startswith("/sprites/"):
            name = u.path[len("/sprites/"):]
            path = os.path.join(CFG["data"], "sprites", name)
            ext = os.path.splitext(name)[1].lower()
            if FILE_RE.match(name) and ext in MIME and os.path.isfile(path):
                with open(path, "rb") as f:
                    return self._send(200, f.read(), MIME[ext], cache="max-age=3600")
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        u = urlparse(self.path)
        try:
            n = clamp_int(self.headers.get("Content-Length"), 0, 30_000_000, 0)
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}") if n else {}
            if not isinstance(body, dict):
                raise ValueError("잘못된 요청이에요.")
            if u.path == "/api/join":
                pid = ROOM.join(body.get("name"), body.get("team"))
                return self._send(200, {"pid": pid})
            if u.path == "/api/action":
                ROOM.action(body.get("pid"), body.get("kind"), body.get("index"))
                return self._send(200, {"ok": True})
            if u.path == "/api/reset":
                with ROOM.lock:
                    ROOM.reset(body.get("size"))
                return self._send(200, {"ok": True})
            if u.path == "/api/quit":  # 이 컴퓨터에서 연 화면에서만 끌 수 있다
                if self.client_address[0] not in ("127.0.0.1", "::1"):
                    raise ValueError("이 컴퓨터에서만 끌 수 있어요.")
                self._send(200, {"ok": True})
                threading.Thread(target=CFG["server"].shutdown, daemon=True).start()
                return
        except ValueError as e:
            return self._send(400, {"error": str(e)})
        except Exception as e:  # 예기치 못한 오류도 화면에 이유를 보여 준다
            return self._send(500, {"error": "서버 오류: %s" % e})
        return self._send(404, {"error": "not found"})


# ----------------------------------------------------------------------------
# 웹 클라이언트
# ----------------------------------------------------------------------------
PAGE = r'''<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>토큰바 배틀</title>
<style>
:root{
  --paper:#eef1e6; --panel:#fbfcf7; --ink:#1d2a24; --soft:#5d6b62; --line:#1d2a24;
  --field:#cfe0c3; --field2:#b9d0ae; --hp:#2f9a5b; --hp-mid:#d49a12; --hp-low:#c7432e;
  --accent:#27567a; --accent-ink:#ffffff; --hair:#c9d1c2;
}
@media (prefers-color-scheme: dark){
  :root{ color-scheme:dark;
    --paper:#131a16; --panel:#1b2520; --ink:#e4ecdf; --soft:#9aaa9f; --line:#e4ecdf;
    --field:#243a2f; --field2:#1d3027; --hp:#4fc27f; --hp-mid:#e3b341; --hp-low:#ef6b55;
    --accent:#8fc3ea; --accent-ink:#10202c; --hair:#34423a;
  }
}
*{box-sizing:border-box}
html,body{margin:0}
body{word-break:keep-all;background:var(--paper);color:var(--ink);font:16px/1.5 "Apple SD Gothic Neo","Pretendard","Noto Sans KR",system-ui,sans-serif;
  font-variant-numeric:tabular-nums}
main{max-width:920px;margin:0 auto;padding:28px 20px 60px}
h1{font-size:34px;line-height:1.1;margin:0 0 6px;font-weight:800;letter-spacing:-.02em}
h2{font-size:17px;margin:0 0 8px;font-weight:700}
p{margin:0 0 10px}
.sub{color:var(--soft);max-width:60ch}
button,input{font:inherit;color:inherit}
button{border:2px solid var(--line);background:var(--panel);border-radius:10px;padding:10px 14px;cursor:pointer;font-weight:700}
button:hover:not(:disabled){transform:translateY(-1px)}
button:disabled{opacity:.4;cursor:not-allowed}
button.primary{background:var(--accent);color:var(--accent-ink);border-color:var(--accent)}
button:focus-visible,input:focus-visible,.card:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
input{border:2px solid var(--line);background:var(--panel);border-radius:10px;padding:9px 12px;min-width:0}
.block{margin-top:26px}
.namerow{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
.card{position:relative;border:2px solid var(--hair);background:var(--panel);border-radius:12px;padding:10px;text-align:left;font-weight:400;display:block;width:100%}
.card.on{border-color:var(--line);box-shadow:4px 4px 0 var(--line)}
.card .ord{position:absolute;top:8px;right:8px;width:24px;height:24px;border-radius:50%;background:var(--ink);color:var(--paper);
  display:grid;place-items:center;font-size:13px;font-weight:800}
.card img{height:64px;display:block;margin:2px auto 6px;image-rendering:pixelated}
.card .nm{font-weight:700}
.card .lv{color:var(--soft);font-size:13px}
.chips{display:flex;gap:4px;flex-wrap:wrap;margin-top:4px}
.chip{font-size:11px;font-weight:700;border-radius:99px;padding:1px 8px;color:#fff;background:var(--c,#777)}
.rar{font-size:11px;font-weight:800;border-radius:6px;padding:0 6px;border:1.5px solid var(--rc,var(--soft));color:var(--rc,var(--soft))}
.rar.r-uncommon{--rc:#2f8f4e} .rar.r-rare{--rc:#2f6fc0} .rar.r-epic{--rc:#8a4fc8}
.rar.r-legendary{--rc:#b07a00;background:#ffe9a8;color:#5a3d00} .rar.r-mythical{--rc:#c0408a;background:#ffd6ec;color:#6a1040}
.rar.r-shiny{--rc:#b07a00}
@media (prefers-color-scheme: dark){.rar.r-uncommon{--rc:#6fd08e} .rar.r-rare{--rc:#7fb4ff} .rar.r-epic{--rc:#c79aff} .rar.r-shiny{--rc:#e3b341}}
.timer{display:flex;align-items:center;gap:10px;margin:0 0 10px;font-weight:800}
.timer .tbar{flex:1;height:10px;border:2px solid var(--line);border-radius:6px;overflow:hidden;background:var(--paper)}
.timer .tbar i{display:block;height:100%;background:var(--accent);transition:width .25s linear}
.timer span{min-width:8.5em;text-align:right}
.timer.low{color:var(--hp-low)} .timer.low .tbar i{background:var(--hp-low)}
.alert{border:3px solid var(--hp-low);border-radius:12px;padding:10px 14px;margin:0 0 10px;font-weight:800;background:var(--panel);animation:pulse 1s ease-in-out 3}
.alert small{display:block;font-weight:600;color:var(--soft)}
@keyframes pulse{50%{box-shadow:0 0 0 6px color-mix(in srgb,var(--hp-low) 35%,transparent)}}
.bn.pickme{border-color:var(--hp-low);border-width:3px}
.seg{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px}
.seg button{padding:7px 14px}
.seg button.on{background:var(--ink);color:var(--paper)}
.foot{margin-top:28px}
.foot button{font-size:13px;padding:6px 10px;border-width:1.5px;font-weight:600}
.two{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.box{border:2px solid var(--line);border-radius:14px;background:var(--panel);padding:16px}
.box .inrow{display:flex;gap:8px}
.box .inrow input{flex:1}
.addr{font-weight:800;font-size:20px;letter-spacing:.01em}
.err{color:var(--hp-low);font-weight:700;min-height:1.5em;margin-top:12px}
.busy{display:none;align-items:center;gap:10px;font-weight:800;margin-top:14px;border:2px solid var(--line);border-radius:12px;padding:12px 14px;background:var(--panel)}
.busy.on{display:flex}
.spin{width:18px;height:18px;border:3px solid var(--hair);border-top-color:var(--accent);border-radius:50%;animation:spin .8s linear infinite;flex:none}
@keyframes spin{to{transform:rotate(360deg)}}
.note{border-left:4px solid var(--hp-mid);padding:6px 12px;background:var(--panel);margin-top:14px}

/* 대전 화면 */
.bar{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:12px}
.bar .t{font-weight:800;font-size:18px}
.bar button{padding:6px 10px;font-size:13px;border-width:1.5px}
.field{position:relative;border:3px solid var(--line);border-radius:18px;height:340px;overflow:hidden;
  background:linear-gradient(var(--field) 0 58%,var(--field2) 58% 100%)}
.spot{position:absolute;display:flex;flex-direction:column;align-items:center}
.spot.opp{right:9%;top:26px}
.spot.you{left:9%;bottom:18px}
.spr{position:relative;z-index:1;min-width:60px;min-height:60px;display:grid;place-items:end center}
.spr img{height:112px;image-rendering:pixelated;display:block}
.spot.you .spr img{height:136px}
.spr img.mirror{transform:scaleX(-1)}
.spot::after{content:"";width:150px;height:26px;border-radius:50%;background:rgba(0,0,0,.16);margin-top:-16px}
.fx,.flash{position:absolute;inset:0;pointer-events:none}
.fx{z-index:3}
.flash{z-index:2;opacity:0;background:#fff}
.pt{position:absolute;pointer-events:none;will-change:transform,opacity}
.pt.round{border-radius:50%;box-shadow:0 0 8px currentColor}
.pt.square{border-radius:2px}
.pt.diamond{clip-path:polygon(50% 0,100% 50%,50% 100%,0 50%)}
.pt.star{clip-path:polygon(50% 0,61% 35%,98% 35%,68% 57%,79% 91%,50% 70%,21% 91%,32% 57%,2% 35%,39% 35%)}
.pt.leaf{border-radius:0 100% 0 100%}
.pt.drop{border-radius:50% 50% 50% 0}
.pt.plus{clip-path:polygon(35% 0,65% 0,65% 35%,100% 35%,100% 65%,65% 65%,65% 100%,35% 100%,35% 65%,0 65%,0 35%,35% 35%)}
.pt.ring{background:none!important;border:4px solid;border-radius:50%}
.pt.line{border-radius:99px;box-shadow:0 0 6px currentColor}
.pt.zz{background:none!important;font-weight:800;font-size:22px;line-height:1;width:auto!important;height:auto!important}
.fx svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
.plate{position:absolute;z-index:4;background:var(--panel);border:2px solid var(--line);border-radius:12px;padding:8px 12px;width:min(46%,300px);
  box-shadow:4px 4px 0 var(--line)}
.plate.opp{left:16px;top:16px}
.plate.you{right:16px;bottom:16px}
.plate .who{display:flex;justify-content:space-between;gap:8px;font-weight:800}
.plate .who span:last-child{font-weight:600;color:var(--soft);white-space:nowrap}
.hpbar{height:12px;border:2px solid var(--line);border-radius:6px;margin:6px 0 4px;overflow:hidden;background:var(--paper)}
.hpbar i{display:block;height:100%;background:var(--hp);transition:width .6s ease, background-color .3s}
.hpbar i.mid{background:var(--hp-mid)} .hpbar i.low{background:var(--hp-low)}
.meta{display:flex;justify-content:space-between;align-items:center;font-size:13px;gap:6px;flex-wrap:wrap}
.tag{font-size:11px;font-weight:800;border:1.5px solid var(--line);border-radius:6px;padding:0 6px}
.dots{display:flex;gap:5px}
.dots b{width:11px;height:11px;border-radius:50%;border:2px solid var(--line);background:var(--hp)}
.dots b.x{background:transparent;opacity:.45}
.cols{display:grid;grid-template-columns:1.25fr 1fr;gap:14px;margin-top:14px}
.prompt{font-weight:800;margin:0 0 8px}
.moves{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.mv{text-align:left;border-left-width:10px;border-left-color:var(--c,var(--line))}
.mv small{display:block;font-weight:500;color:var(--soft);font-size:12px}
.bench{display:grid;gap:8px;margin-top:12px}
.bn{display:flex;align-items:center;gap:10px;text-align:left;font-weight:600;padding:6px 10px}
.bn img{height:36px;image-rendering:pixelated}
.bn .hpbar{flex:1;margin:0;height:8px}
.log{border:2px solid var(--line);border-radius:14px;background:var(--panel);padding:10px 14px;height:330px;overflow:auto;font-size:14px}
.log div{padding:1px 0}
.log .turn{margin-top:8px;font-weight:800;border-bottom:1.5px solid var(--hair)}
.log .head{font-weight:800;font-size:16px}
.log .move{font-weight:700}
.log .eff{color:var(--accent);font-weight:700}
.log .dmg,.log .warn{color:var(--soft)}
.log .faint{color:var(--hp-low);font-weight:700}
.wait{border:2px dashed var(--line);border-radius:14px;padding:28px;text-align:center}
.wait .spin{display:inline-block;vertical-align:-3px;margin-right:8px}
.result{font-size:28px;font-weight:800;margin:0 0 10px}
@media (max-width:700px){.two,.cols{grid-template-columns:1fr}.field{height:300px}.spr img{height:88px}.spot.you .spr img{height:104px}}
@media (prefers-reduced-motion:reduce){*{transition:none!important}button:hover:not(:disabled){transform:none}.spin{animation-duration:2.4s}}
</style>
</head>
<body>
<main id="app"></main>
<script>
const app = document.getElementById('app');
const TYPE = {normal:['노말','#8a8a78'],fire:['불꽃','#d8612c'],water:['물','#3f7fd0'],electric:['전기','#c79a10'],grass:['풀','#4f9a3c'],
  ice:['얼음','#3fa7a7'],fighting:['격투','#b23a32'],poison:['독','#8f459a'],ground:['땅','#b08a3a'],flying:['비행','#7a7fd6'],
  psychic:['에스퍼','#d8497a'],bug:['벌레','#8a9a1f'],rock:['바위','#9a8540'],ghost:['고스트','#62549a'],dragon:['드래곤','#5a48d8'],
  dark:['악','#5c4a40'],steel:['강철','#6f7f93'],fairy:['페어리','#c9679a']};
const STATUS = {par:'마비',brn:'화상',psn:'독',tox:'맹독',slp:'잠듦',frz:'얼음'};
const CLS = {physical:'물리',special:'특수',status:'변화'};
const iga = w => { const c = w.charCodeAt(w.length - 1); return c >= 0xAC00 && c <= 0xD7A3 ? w + ((c - 0xAC00) % 28 ? '이' : '가') : w + '이(가)'; };
const RARITY = {common:'노말', uncommon:'고급', rare:'희귀', epic:'영웅', legendary:'전설', mythical:'환상'};
const rarityTag = m => (m.rarity ? `<span class="rar r-${esc(m.rarity)}">${esc(RARITY[m.rarity] || m.rarity)}</span>` : '')
  + (m.shiny ? `<span class="rar r-shiny">색이 다른</span>` : '');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const chip = t => `<span class="chip" style="--c:${(TYPE[t]||[])[1]||'#777'}">${esc((TYPE[t]||[t])[0])}</span>`;

let me = null, size = 3, picks = [], trainer = '', addr = '', host = null, pid = null, st = null, timer = null, busy = false;
let lastLog = -1, queue = [], playing = false, built = false, entering = false, sawLobby = false;

async function call(base, path, body, ms){
  let res;
  const ctl = new AbortController();
  const to = setTimeout(() => ctl.abort(), ms || 8000);
  try{
    res = await fetch(base + path, Object.assign({signal: ctl.signal},
      body ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : {}));
  }catch(e){ throw new Error('연결하지 못했어요. 주소가 맞는지, 상대가 프로그램을 켰는지, 같은 와이파이인지 확인해 주세요.'); }
  finally{ clearTimeout(to); }
  const j = await res.json().catch(() => ({}));
  if(!res.ok) throw new Error(j.error || '요청이 실패했어요.');
  return j;
}
function save(){ try{ sessionStorage.setItem('tbb', JSON.stringify({host, pid})); }catch(e){} }
function forget(){ try{ sessionStorage.removeItem('tbb'); }catch(e){} }
function setErr(msg){ const el = document.getElementById('err'); if(el) el.textContent = msg || ''; }
function setBusy(msg){
  entering = !!msg;
  const el = document.getElementById('busy');
  if(el){ el.classList.toggle('on', !!msg); el.querySelector('span').textContent = msg || ''; }
  app.querySelectorAll('#host,#join,.card,.seg button').forEach(b => b.disabled = !!msg);
}

/* ---------- 준비 화면 ---------- */
function renderSetup(){
  const max = size, limit = Math.min(me.teamMax || 6, me.mons.length);
  const cards = me.mons.map((m, i) => {
    const ord = picks.indexOf(i);
    return `<button class="card ${ord >= 0 ? 'on' : ''}" data-i="${i}" aria-pressed="${ord >= 0}">
      ${ord >= 0 ? `<span class="ord">${ord + 1}</span>` : ''}
      ${m.front ? `<img src="/sprites/${esc(m.front)}" alt="">` : ''}
      <div class="nm">${esc(m.name)}</div><div class="lv">Lv.${m.level}</div>
      <div class="chips">${rarityTag(m)}${m.types.map(chip).join('')}</div></button>`;
  }).join('');
  app.innerHTML = `
    <h1>토큰바 배틀</h1>
    <p class="sub">PokeTokenBar에서 모은 포켓몬으로 같은 네트워크에 있는 사람과 턴제 대전을 합니다.</p>
    ${me.error ? `<p class="note">${esc(me.error)}</p>` : ''}
    ${me.remote ? `<p class="note">다른 사람 컴퓨터의 화면을 열었어요. 여기 보이는 건 그 사람의 포켓몬입니다. 내 포켓몬으로 하려면 내 컴퓨터에서 프로그램을 실행하세요.</p>` : ''}
    <div class="block namerow"><label for="nm"><b>트레이너 이름</b></label><input id="nm" maxlength="12" value="${esc(trainer)}"></div>
    <div class="block">
      <h2>몇 마리로 싸울까</h2>
      <div class="seg" role="group" aria-label="대전 마릿수">${Array.from({length: limit}, (_, k) =>
        `<button data-n="${k + 1}" class="${k + 1 === size ? 'on' : ''}" aria-pressed="${k + 1 === size}">${k + 1}마리</button>`).join('')}</div>
      <p class="sub">방을 만드는 사람이 정합니다. 들어가는 사람은 방에 맞춰 골라야 해요.</p>
    </div>
    <div class="block">
      <h2>출전할 포켓몬 ${picks.length}/${max}</h2>
      <p class="sub">누른 순서대로 나갑니다. 첫 번째가 선발이에요.</p>
      ${me.mons.length ? `<div class="grid">${cards}</div>` : `<p class="note">출전할 수 있는 포켓몬이 없어요. PokeTokenBar에서 먼저 포켓몬을 모아 주세요.</p>`}
    </div>
    <div class="block two">
      <div class="box"><h2>방 만들기</h2>
        <p class="sub">내 컴퓨터가 방이 됩니다. 상대에게 이 주소를 알려 주세요.</p>
        <p class="addr">${esc(me.lan || '')}</p>
        <button id="host" class="primary">방 만들기</button></div>
      <div class="box"><h2>방에 들어가기</h2>
        <p class="sub">방을 만든 사람의 주소를 입력하세요.</p>
        <div class="inrow"><input id="addr" placeholder="192.168.0.12:4141" value="${esc(addr)}" aria-label="방 주소"><button id="join">들어가기</button></div></div>
    </div>
    <div id="busy" class="busy" role="status"><i class="spin"></i><span></span></div>
    <p id="err" class="err" role="alert"></p>
    ${me.remote ? '' : `<p class="foot"><button id="off">프로그램 끄기</button></p>`}`;
  app.querySelectorAll('.seg button').forEach(b => b.onclick = () => { size = +b.dataset.n; picks = picks.slice(0, size); renderSetup(); });
  const off = document.getElementById('off');
  if(off) off.onclick = async () => {
    try{ await call('', '/api/quit', {}); }catch(e){}
    app.innerHTML = `<h1>토큰바 배틀</h1><p class="note">프로그램을 껐어요. 이 창은 닫아도 됩니다.</p>`;
  };
  document.getElementById('nm').oninput = e => trainer = e.target.value;
  document.getElementById('addr').oninput = e => addr = e.target.value;
  document.getElementById('addr').onkeydown = e => { if(e.key === 'Enter') enter(false); };
  app.querySelectorAll('.card').forEach(b => b.onclick = () => {
    const i = +b.dataset.i, at = picks.indexOf(i);
    if(at >= 0) picks.splice(at, 1); else if(picks.length < max) picks.push(i);
    renderSetup();
  });
  document.getElementById('host').onclick = () => enter(true);
  document.getElementById('join').onclick = () => enter(false);
}

/* 내 스프라이트를 방으로 함께 보낸다. 상대는 방에서 받아 보므로 내 컴퓨터에 직접 접속하지 않아도 된다. */
async function pack(name){
  if(!name) return null;
  try{
    const r = await fetch('/sprites/' + encodeURIComponent(name));
    if(!r.ok) return null;
    const blob = await r.blob();
    return await new Promise(res => {
      const fr = new FileReader();
      fr.onload = () => res(String(fr.result).split(',')[1] || null);
      fr.onerror = () => res(null);
      fr.readAsDataURL(blob);
    });
  }catch(e){ return null; }
}

async function enter(asHost){
  if(entering) return;
  setErr('');
  if(asHost && picks.length !== size) return setErr(`${size}마리를 골라 주세요. 지금은 ${picks.length}마리예요.`);
  if(!picks.length) return setErr('출전할 포켓몬을 한 마리 이상 골라 주세요.');
  let base = location.origin;
  if(!asHost){
    let a = addr.trim().replace(/\/+$/, '');
    if(!a) return setErr('방을 만든 사람의 주소를 입력해 주세요.');
    if(!/^https?:\/\//.test(a)) a = 'http://' + a;
    if(!/:\d+$/.test(a)) a += ':' + (location.port || 4141);
    base = a;
  }
  setBusy(asHost ? '방을 만드는 중입니다…' : `${base.replace(/^https?:\/\//, '')} 방에 접속 중입니다…`);
  try{
    if(asHost) await call(base, '/api/reset', {size});
    else{
      const room = await call(base, '/api/room');
      if(room.size !== picks.length){
        setBusy('');
        if(room.size > me.mons.length) return setErr(`이 방은 ${room.size}마리 대전인데 내 포켓몬은 ${me.mons.length}마리뿐이에요.`);
        size = room.size; picks = picks.slice(0, size); renderSetup();
        return setErr(`방에는 연결됐어요. 이 방은 ${room.size}마리 대전이니 ${room.size}마리를 맞춰 고른 뒤 다시 들어가 주세요.`);
      }
    }
    setBusy('포켓몬 데이터를 보내는 중입니다…');
    const team = await Promise.all(picks.map(async i => {
      const m = me.mons[i];
      const [frontData, backData] = await Promise.all([pack(m.front), pack(m.back)]);
      return Object.assign({}, m, {frontData, backData});
    }));
    const r = await call(base, '/api/join', {name: trainer, team}, 20000);
    host = base; pid = r.pid; save(); entering = false; startPolling();
  }catch(e){ setBusy(''); setErr(e.message); }
}

/* ---------- 대전: 상태 받기 ---------- */
function startPolling(){
  st = null; lastLog = -1; queue = []; playing = false; built = false; sawLobby = false;
  clearInterval(timer);
  timer = setInterval(poll, 700);
  poll();
}
let polling = false, deadlineAt = null, notified = null, baseTitle = document.title;
function setLeft(left){ deadlineAt = left == null ? null : performance.now() + left * 1000; }
function updateTimer(){
  const el = document.getElementById('timer'); if(!el || !st) return;
  const show = st.phase === 'battle' && !playing && deadlineAt != null;
  el.style.visibility = show ? 'visible' : 'hidden';
  if(!show) return;
  const limit = st.limit || 20, ms = Math.max(0, Math.min(limit * 1000, deadlineAt - performance.now())), sec = Math.ceil(ms / 1000);
  const mine = st.need === 'move' || st.need === 'switch';
  el.classList.toggle('low', mine && sec <= 5);
  el.querySelector('i').style.width = (ms / (limit * 10)) + '%';
  el.querySelector('span').textContent = sec <= 0 ? '시간 초과, 자동 선택 중' : (mine ? `남은 시간 ${sec}초` : `상대 남은 시간 ${sec}초`);
}
setInterval(updateTimer, 200);
function beep(){
  try{
    const AC = window.AudioContext || window.webkitAudioContext, ac = new AC();
    [0, .18].forEach((t, i) => {
      const o = ac.createOscillator(), g = ac.createGain();
      o.frequency.value = i ? 660 : 880; g.gain.value = .08;
      o.connect(g); g.connect(ac.destination); o.start(ac.currentTime + t); o.stop(ac.currentTime + t + .12);
    });
    setTimeout(() => ac.close(), 800);
  }catch(e){}
}
document.addEventListener('visibilitychange', () => { if(!document.hidden) document.title = baseTitle; });
/* 내 포켓몬이 쓰러져 다음 포켓몬을 골라야 할 때 한 번 알린다 */
function notifySwitch(){
  if(!st || st.need !== 'switch') return;
  const key = st.turn + ':' + st.you.active;
  if(notified === key) return;
  notified = key;
  beep();
  if(document.hidden) document.title = '다음 포켓몬을 골라 주세요 - ' + baseTitle;
  const ctl = document.getElementById('ctl'); if(ctl && ctl.scrollIntoView) ctl.scrollIntoView({block: 'nearest', behavior: 'smooth'});
}
async function poll(){
  if(!pid || polling) return;
  polling = true;
  try{
    const r = await call(host, `/api/state?pid=${encodeURIComponent(pid)}&v=${st ? st.v : 0}&l=${lastLog}`);
    if(r.gone){ leave('방이 비워졌어요. 다시 방을 만들거나 들어가 주세요.'); return; }
    if(r.same){ setLeft(r.left); return; }
    st = r; setLeft(r.left);
    for(const e of r.log) if(e.i > lastLog){ lastLog = e.i; queue.push(e); }
    if(st.phase === 'waiting' || st.phase === 'loading'){ sawLobby = true; built = false; queue = []; renderLobby(); return; }
    if(!built){ buildBattle(); if(!sawLobby) flush(); }
    pump();
  }catch(e){ /* 잠깐 끊긴 건 다음 번에 다시 시도 */ }
  finally{ polling = false; }
}
function leave(msg){
  clearInterval(timer); pid = null; host = null; st = null; queue = []; built = false; playing = false; forget();
  renderSetup(); setErr(msg || '');
}
async function send(kind, index){
  if(busy || playing) return; busy = true;
  setErr('');
  try{ await call(host, '/api/action', {pid, kind, index}); renderControls(true); await poll(); }
  catch(e){ setErr(e.message); }
  busy = false;
}
async function quit(){
  if(st && st.phase === 'battle' && !confirm('대전이 끝나지 않았어요. 방을 비우면 상대도 함께 나가게 됩니다. 나갈까요?')) return;
  try{ await call(host, '/api/reset', {}); }catch(e){}
  leave('');
}
function renderLobby(){
  const s = st;
  app.innerHTML = `<div class="bar"><span class="t">토큰바 배틀</span><button id="quit">방 비우고 나가기</button></div>
    <div class="wait">${s.phase === 'waiting'
      ? `<h2><i class="spin"></i>방에 들어왔어요. ${s.size}마리 대전, 상대를 기다리는 중</h2>
         <p class="sub" style="margin:0 auto">상대가 자기 컴퓨터에서 프로그램을 켜고 아래 주소로 들어오면 시작합니다.</p>
         <p class="addr" style="margin-top:12px">${esc(host === location.origin ? (me.lan || '') : host.replace(/^https?:\/\//, ''))}</p>`
      : `<h2><i class="spin"></i>상대와 연결됐어요. 기술 정보를 불러오는 중</h2><p class="sub" style="margin:0 auto">처음 쓰는 기술은 인터넷에서 한 번 받아 옵니다.</p>`}
    </div><p id="err" class="err" role="alert"></p>`;
  document.getElementById('quit').onclick = quit;
}

/* ---------- 대전: 화면 뼈대 ---------- */
const img = p => p ? host + p : '';
const sideOf = seat => seat === st.seat ? 'you' : 'opp';
const spr = side => document.getElementById('sp-' + side);
function buildBattle(){
  built = true;
  const plate = side => `<div class="plate ${side}" id="pl-${side}">
    <div class="who"><span data-f="name"></span><span data-f="lv"></span></div>
    <div class="hpbar"><i style="width:100%"></i></div>
    <div class="meta"><span data-f="hp"></span><span class="chips" data-f="types"></span></div>
    <div class="meta" data-f="stages"></div><div class="meta" data-f="extra"></div></div>`;
  app.innerHTML = `<div class="bar"><span class="t" id="turn">토큰바 배틀</span><button id="quit">방 비우고 나가기</button></div>
    <div class="field" id="field">
      ${plate('opp')}
      <div class="spot opp"><div class="spr" id="sp-opp" style="opacity:0"><img alt=""></div></div>
      <div class="spot you"><div class="spr" id="sp-you" style="opacity:0"><img alt=""></div></div>
      ${plate('you')}
      <div class="flash" id="flash"></div><div class="fx" id="fx"></div>
    </div>
    <div class="cols"><div><div id="ctl"></div><p id="err" class="err" role="alert"></p></div>
      <div class="log" id="log" aria-live="polite"></div></div>`;
  document.getElementById('quit').onclick = quit;
}
function hpClass(p){ return p <= 20 ? 'low' : p <= 50 ? 'mid' : ''; }
function stageText(s){
  const names = {atk:'공격',def:'방어',spa:'특공',spd:'특방',spe:'스피드',acc:'명중',eva:'회피'};
  return Object.keys(s).filter(k => s[k]).map(k => `${names[k]}${s[k] > 0 ? '+' : ''}${s[k]}`).join(' ');
}
function applySnap(snap, instant){
  if(!snap) return;
  snap.forEach((m, seat) => {
    const side = sideOf(seat), pl = document.getElementById('pl-' + side);
    const f = k => pl.querySelector(`[data-f="${k}"]`);
    const g = m.gender === 'male' ? ' ♂' : m.gender === 'female' ? ' ♀' : '';
    f('name').textContent = m.name + g;
    f('lv').textContent = 'Lv.' + m.level;
    const bar = pl.querySelector('.hpbar i');
    bar.style.width = m.pct + '%'; bar.className = hpClass(m.pct);
    const flags = [m.status ? STATUS[m.status] : '', m.conf ? '혼란' : ''].filter(Boolean).map(x => `<span class="tag">${x}</span>`).join(' ');
    f('hp').innerHTML = (side === 'you' && m.max ? `${m.hp} / ${m.max}` : m.pct + '%') + ' ' + flags;
    f('types').innerHTML = m.types.map(chip).join('');
    f('stages').innerHTML = stageText(m.stages) ? `<span>${stageText(m.stages)}</span>` : '';
    f('extra').innerHTML = side === 'opp'
      ? `<span>${esc(m.trainer)}</span><div class="dots" aria-label="상대 남은 포켓몬">${m.bench.map(x => `<b class="${x ? 'x' : ''}"></b>`).join('')}</div>`
      : `<span>특성 ${esc(m.ability)}</span>`;
    const el = spr(side), im = el.querySelector('img');
    const src = side === 'you' ? img(m.back || m.front) : img(m.front);
    if(im.dataset.src !== src){ im.dataset.src = src; if(src) im.src = src; else im.removeAttribute('src'); }
    im.alt = m.name;
    im.classList.toggle('mirror', side === 'you' && !m.back);
    if(instant) el.style.opacity = m.ft ? 0 : 1;
  });
}
function addLog(e){
  const lg = document.getElementById('log'); if(!lg) return;
  const d = document.createElement('div'); d.className = e.k || ''; d.textContent = e.t;
  lg.appendChild(d);
  while(lg.children.length > 200) lg.firstChild.remove();
  lg.scrollTop = lg.scrollHeight;
  if(e.k === 'turn'){ const t = document.getElementById('turn'); if(t) t.textContent = e.t; }
}
function flush(){  /* 애니메이션 없이 한꺼번에 반영 (다시 들어왔을 때) */
  for(const e of queue) addLog(e);
  queue = [];
  applySnap(st.snap, true);
}
function renderControls(waiting){
  const el = document.getElementById('ctl'); if(!el || !st) return;
  const s = st, you = s.you, mine = you.team[you.active];
  if(s.phase === 'ended' && !playing){
    const text = s.winner === 'you' ? '이겼다!' : s.winner === 'opp' ? '졌다…' : '무승부';
    el.innerHTML = `<p class="result">${text}</p><button id="again" class="primary">방 비우고 다시 하기</button>`;
    document.getElementById('again').onclick = quit;
    return;
  }
  const need = (playing || waiting) ? 'wait' : s.need;
  const canMove = need === 'move';
  const noPP = mine.moves.every(m => m.pp <= 0);
  const prompt = playing ? '…' : need === 'move' ? `${mine.name}에게 무엇을 시킬까?`
    : need === 'switch' ? '다음에 내보낼 포켓몬을 골라 주세요.' : '상대가 고르는 중…';
  const moves = noPP
    ? `<button class="mv" data-m="-1" ${canMove ? '' : 'disabled'}>발버둥<small>쓸 수 있는 기술이 없어요</small></button>`
    : mine.moves.map((m, i) => `<button class="mv" data-m="${i}" style="--c:${(TYPE[m.type]||[])[1]||'#777'}" ${canMove && m.pp > 0 ? '' : 'disabled'}>
        ${esc(m.name)}<small>${esc((TYPE[m.type]||[m.type])[0])} ${CLS[m.cls]||''} ${m.power ? '위력 ' + m.power : ''} PP ${m.pp}/${m.maxpp}</small></button>`).join('');
  const bench = you.team.map((m, i) => {
    if(i === you.active) return '';
    const p = Math.ceil(m.hp * 100 / m.maxhp);
    const ok = m.hp > 0 && (need === 'move' || need === 'switch');
    return `<button class="bn" data-s="${i}" ${ok ? '' : 'disabled'}>${m.front ? `<img src="${esc(img(m.front))}" alt="">` : ''}
      <span>${esc(m.name)} Lv.${m.level}${m.status ? ' ' + STATUS[m.status] : ''}${m.hp <= 0 ? ' 기절' : ''}</span>
      <span class="hpbar"><i class="${hpClass(p)}" style="width:${p}%"></i></span><span>교체</span></button>`;
  }).join('');
  const mustSwitch = need === 'switch';
  const alertBox = mustSwitch ? `<div class="alert" role="alert">${esc(iga(mine.name))} 쓰러졌어요! 다음에 내보낼 포켓몬을 골라 주세요.
    <small>제한 시간 안에 고르지 않으면 자동으로 나갑니다.</small></div>` : '';
  el.innerHTML = `<div class="timer" id="timer"><div class="tbar"><i></i></div><span></span></div>
    ${alertBox}${mustSwitch ? '' : `<p class="prompt">${esc(prompt)}</p>`}
    ${mustSwitch ? '' : `<div class="moves">${moves}</div>`}<div class="bench">${mustSwitch ? bench.replaceAll('class="bn"', 'class="bn pickme"') : bench}</div>`;
  updateTimer();
  if(mustSwitch) notifySwitch();
  el.querySelectorAll('[data-m]').forEach(b => b.onclick = () => send('move', +b.dataset.m));
  el.querySelectorAll('[data-s]').forEach(b => b.onclick = () => send('switch', +b.dataset.s));
}

/* ---------- 대전: 연출 ---------- */
const RM = matchMedia('(prefers-reduced-motion: reduce)').matches;
const wait = ms => new Promise(r => setTimeout(r, RM ? Math.min(ms, 140) : ms));
const rnd = (a, b) => a + Math.random() * (b - a);
const pick = a => a[Math.floor(Math.random() * a.length)];
const T = (dx, dy, extra) => `translate(calc(-50% + ${dx}px), calc(-50% + ${dy}px)) ${extra || ''}`;
function anim(el, frames, opts){
  if(!el || RM) return Promise.resolve();
  return el.animate(frames, opts).finished.catch(() => {});
}
function pos(side){
  const f = document.getElementById('field').getBoundingClientRect(), r = spr(side).getBoundingClientRect();
  return {x: r.left - f.left + r.width / 2, y: r.top - f.top + r.height / 2, w: Math.max(60, r.width), h: Math.max(60, r.height)};
}
function part(x, y, shape, color, w, h){
  const d = document.createElement('i');
  d.className = 'pt ' + shape;
  d.style.cssText = `left:${x}px;top:${y}px;width:${w}px;height:${h || w}px;background:${color};color:${color};border-color:${color};transform:${T(0, 0)}`;
  document.getElementById('fx').appendChild(d);
  return d;
}
function fly(d, frames, ms, delay, easing){
  if(RM){ d.remove(); return Promise.resolve(); }
  return d.animate(frames, {duration: ms, delay: delay || 0, easing: easing || 'ease-out', fill: 'both'}).finished
    .then(() => d.remove(), () => d.remove());
}
/* 타입별 이펙트: 색, 입자 모양, 움직임 */
const FX = {
  normal:{c:['#ffffff','#efe8c8'],shape:'star',mo:'burst'},
  fire:{c:['#ff7a1a','#ffc531','#e0341a'],shape:'round',mo:'rise'},
  water:{c:['#4aa3ff','#9ad4ff','#2468d8'],shape:'drop',mo:'splash'},
  electric:{c:['#ffe23a','#fff7b0'],shape:'diamond',mo:'bolt'},
  grass:{c:['#5cc24a','#2f8f3a','#b6e36a'],shape:'leaf',mo:'swirl'},
  ice:{c:['#bff3ff','#7fd6f0','#ffffff'],shape:'diamond',mo:'burst'},
  fighting:{c:['#ff5a3c','#ffffff','#ffb03a'],shape:'star',mo:'burst'},
  poison:{c:['#b25ad1','#7a2f9a','#d9a0f0'],shape:'round',mo:'rise'},
  ground:{c:['#c79a4a','#8a6a2a','#e0c080'],shape:'square',mo:'erupt'},
  flying:{c:['#dfe6ff','#ffffff'],shape:'line',mo:'slash'},
  psychic:{c:['#ff5fa2','#ffc0dd','#c040ff'],shape:'ring',mo:'ring'},
  bug:{c:['#a8c020','#6f8a10','#d8e860'],shape:'round',mo:'burst'},
  rock:{c:['#b09a5a','#7a6a3a','#d0c090'],shape:'square',mo:'fall'},
  ghost:{c:['#7a5fd0','#2a1f4a','#b9a0ff'],shape:'round',mo:'swirl',dim:true},
  dragon:{c:['#6a4cff','#ff7a3a','#a08cff'],shape:'round',mo:'rise'},
  dark:{c:['#2a2030','#8a6a9a'],shape:'line',mo:'slash',dim:true},
  steel:{c:['#e8eef6','#8a9ab0'],shape:'diamond',mo:'burst'},
  fairy:{c:['#ff9ad5','#fff0fa','#ffd0f0'],shape:'star',mo:'rise'},
  heal:{c:['#58d68d','#b8f5c8'],shape:'plus',mo:'rise'},
};
function motion(cfg, p, power){
  if(RM) return Promise.resolve();
  const jobs = [], n = Math.round(14 * power);
  const mo = cfg.mo;
  if(mo === 'burst' || mo === 'splash'){
    for(let i = 0; i < n; i++){
      const a = mo === 'splash' ? rnd(Math.PI * 1.1, Math.PI * 1.9) : rnd(0, Math.PI * 2), dist = rnd(40, 95) * power;
      const dx = Math.cos(a) * dist, dy = Math.sin(a) * dist, d = part(p.x, p.y, cfg.shape, pick(cfg.c), rnd(7, 16));
      jobs.push(fly(d, mo === 'splash'
        ? [{transform:T(0,0,'scale(.4)'),opacity:1},{transform:T(dx,dy,'scale(1)'),opacity:1,offset:.45},{transform:T(dx*1.5,dy+70,'scale(.5)'),opacity:0}]
        : [{transform:T(0,0,'scale(.3)'),opacity:1},{transform:T(dx,dy,'scale(1) rotate(160deg)'),opacity:1,offset:.7},{transform:T(dx*1.2,dy*1.2+8,'scale(.2) rotate(220deg)'),opacity:0}],
        mo === 'splash' ? 620 : 480, i * 10));
    }
  }else if(mo === 'rise'){
    for(let i = 0; i < n; i++){
      const d = part(p.x + rnd(-.45, .45) * p.w, p.y + p.h * .35, cfg.shape, pick(cfg.c), rnd(8, 18)), up = rnd(70, 130), sway = rnd(-22, 22);
      jobs.push(fly(d, [{transform:T(0,0,'scale(.5)'),opacity:0},{transform:T(sway*.5,-up*.4,'scale(1.1)'),opacity:1,offset:.3},{transform:T(sway,-up,'scale(.3)'),opacity:0}], 620, i * 28));
    }
  }else if(mo === 'fall' || mo === 'erupt'){
    for(let i = 0; i < n; i++){
      const x = p.x + rnd(-.6, .6) * p.w, s = rnd(10, 22), side = rnd(-40, 40);
      if(mo === 'fall'){
        const d = part(x, p.y - 190, cfg.shape, pick(cfg.c), s);
        jobs.push(fly(d, [{transform:T(0,0,'rotate(0)'),opacity:1},{transform:T(0,190+p.h*.2,'rotate(200deg)'),opacity:1,offset:.6},{transform:T(side,150,'rotate(300deg) scale(.5)'),opacity:0}], 640, i * 30, 'ease-in'));
      }else{
        const d = part(x, p.y + p.h * .45, cfg.shape, pick(cfg.c), s), up = rnd(60, 130);
        jobs.push(fly(d, [{transform:T(0,0,'rotate(0)'),opacity:1},{transform:T(side*.6,-up,'rotate(140deg)'),opacity:1,offset:.45},{transform:T(side*1.3,20,'rotate(300deg) scale(.5)'),opacity:0}], 640, i * 18));
      }
    }
    jobs.push(shake(document.getElementById('field'), 5, 420));
  }else if(mo === 'swirl'){
    for(let i = 0; i < n; i++){
      const a0 = rnd(0, Math.PI * 2), R = rnd(40, 80) * power, d = part(p.x, p.y, cfg.shape, pick(cfg.c), rnd(8, 16)), fr = [];
      for(let k = 0; k <= 8; k++){
        const a = a0 + k * 0.85, r = R * (1 - k / 11);
        fr.push({transform:T(Math.cos(a) * r, Math.sin(a) * r * .6, `rotate(${k * 60}deg)`), opacity: k === 0 || k === 8 ? 0 : 1});
      }
      jobs.push(fly(d, fr, 700, i * 18, 'linear'));
    }
  }else if(mo === 'ring'){
    for(let i = 0; i < 3; i++){
      const d = part(p.x, p.y, 'ring', pick(cfg.c), 60);
      jobs.push(fly(d, [{transform:T(0,0,'scale(.2)'),opacity:1},{transform:T(0,0,`scale(${2.4 * power})`),opacity:0}], 560, i * 130));
    }
    for(let i = 0; i < 6; i++){
      const a = rnd(0, Math.PI * 2), d = part(p.x, p.y, 'star', pick(cfg.c), rnd(8, 14));
      jobs.push(fly(d, [{transform:T(0,0),opacity:1},{transform:T(Math.cos(a)*70,Math.sin(a)*70,'rotate(180deg)'),opacity:0}], 520, i * 30));
    }
  }else if(mo === 'bolt'){
    const fxEl = document.getElementById('fx'), ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg');
    for(let b = 0; b < 2; b++){
      let x = p.x + rnd(-50, 50), y = -10; const pts = [[x, y]], steps = 6;
      for(let k = 1; k <= steps; k++){ y = -10 + (p.y + 10) * k / steps; x = k === steps ? p.x : x + rnd(-34, 34); pts.push([x, y]); }
      for(const [w, col] of [[9, cfg.c[0]], [3, '#ffffff']]){
        const pl = document.createElementNS(ns, 'polyline');
        pl.setAttribute('points', pts.map(q => q.join(',')).join(' '));
        pl.setAttribute('fill', 'none'); pl.setAttribute('stroke', col); pl.setAttribute('stroke-width', w); pl.setAttribute('stroke-linejoin', 'round');
        svg.appendChild(pl);
      }
    }
    fxEl.appendChild(svg);
    jobs.push(svg.animate([{opacity:0},{opacity:1,offset:.1},{opacity:.1,offset:.35},{opacity:1,offset:.5},{opacity:0}], {duration: 460}).finished.then(() => svg.remove(), () => svg.remove()));
    jobs.push(flash(cfg.c[1], 300, .5));
    jobs.push(motion({c:cfg.c, shape:'diamond', mo:'burst'}, p, power * .6));
  }else if(mo === 'slash'){
    const k = Math.max(2, Math.round(3 * power));
    for(let i = 0; i < k; i++){
      const ang = (i % 2 ? 38 : -38) + rnd(-8, 8), d = part(p.x + rnd(-14, 14), p.y + rnd(-14, 14), 'line', pick(cfg.c), 170, 7);
      jobs.push(fly(d, [{transform:T(0,0,`rotate(${ang}deg) scaleX(0)`),opacity:1},{transform:T(0,0,`rotate(${ang}deg) scaleX(1)`),opacity:1,offset:.5},{transform:T(0,0,`rotate(${ang}deg) scaleX(1.1) scaleY(.2)`),opacity:0}], 300, i * 110));
    }
  }
  return Promise.all(jobs);
}
function flash(color, ms, peak){
  const el = document.getElementById('flash'); if(!el || RM) return Promise.resolve();
  el.style.background = color;
  return el.animate([{opacity:0},{opacity:peak || .6,offset:.25},{opacity:0}], {duration: ms}).finished.catch(() => {});
}
function shake(el, amp, ms){
  const fr = [{transform:'translateX(0)'}];
  for(let i = 1; i < 7; i++) fr.push({transform:`translateX(${(i % 2 ? amp : -amp) * (1 - i / 8)}px)`});
  fr.push({transform:'translateX(0)'});
  return anim(el, fr, {duration: ms});
}
function blink(el, n){
  const fr = [];
  for(let i = 0; i < (n || 3); i++) fr.push({opacity:.1}, {opacity:1});
  return anim(el, fr, {duration: 110 * (n || 3), easing: 'steps(1,end)'});
}
function towards(side, amt){ return side === 'you' ? [amt, -amt * .65] : [-amt, amt * .65]; }

async function playFx(fx, apply){
  const side = sideOf(fx.s), el = spr(side), other = side === 'you' ? 'opp' : 'you';
  const cfg = FX[fx.t] || FX.normal;
  switch(fx.k){
    case 'in': {
      apply(); el.style.opacity = 1;
      const p = pos(side);
      await Promise.all([
        anim(el, [{transform:'scale(.05)',filter:'brightness(5)'},{transform:'scale(1.1)',filter:'brightness(2.5)',offset:.7},{transform:'scale(1)',filter:'brightness(1)'}], {duration: 400}),
        motion({c:['#ffffff','#ffe9a0'], shape:'star', mo:'burst'}, p, .6)]);
      break;
    }
    case 'out':
      await anim(el, [{transform:'scale(1)',opacity:1,filter:'brightness(1)'},{transform:'scale(.05)',opacity:0,filter:'brightness(5)'}], {duration: 280});
      el.style.opacity = 0; break;
    case 'faint':
      await anim(el, [{transform:'translateY(0)',opacity:1},{transform:'translateY(80px)',opacity:0}], {duration: 560, easing: 'ease-in'});
      el.style.opacity = 0; break;
    case 'move': {
      const a = pos(side), b = pos(other);
      if(fx.c === 'physical'){
        const [dx, dy] = towards(side, 60);
        await anim(el, [{transform:'translate(0,0)'},{transform:`translate(${-dx*.25}px,${-dy*.25}px)`,offset:.25},{transform:`translate(${dx}px,${dy}px)`,offset:.6},{transform:'translate(0,0)'}], {duration: 340, easing: 'ease-in-out'});
      }else if(fx.c === 'special'){
        const glow = part(a.x, a.y, 'ring', cfg.c[0], 70);
        await Promise.all([
          fly(glow, [{transform:T(0,0,'scale(1.6)'),opacity:0},{transform:T(0,0,'scale(.3)'),opacity:1}], 260, 0, 'ease-in'),
          anim(el, [{filter:'brightness(1)'},{filter:'brightness(1.9)'},{filter:'brightness(1)'}], {duration: 260})]);
        const jobs = [];
        for(let i = 0; i < 5; i++){
          const s = i === 0 ? 28 : rnd(10, 18), d = part(a.x, a.y, cfg.shape === 'ring' || cfg.shape === 'line' ? 'round' : cfg.shape, pick(cfg.c), s);
          jobs.push(fly(d, [{transform:T(0,0,'scale(.6)'),opacity:1},{transform:T(b.x-a.x+rnd(-8,8),b.y-a.y+rnd(-8,8),'scale(1.1) rotate(300deg)'),opacity:1,offset:.9},{transform:T(b.x-a.x,b.y-a.y,'scale(1.8)'),opacity:0}], 330, i * 45, 'ease-in'));
        }
        await Promise.all(jobs);
      }else{
        const target = fx.self ? a : b;
        if(!fx.self){
          const jobs = [];
          for(let i = 0; i < 6; i++){
            const d = part(a.x, a.y, 'round', pick(cfg.c), rnd(6, 11));
            jobs.push(fly(d, [{transform:T(0,0),opacity:.9},{transform:T(b.x-a.x+rnd(-20,20),b.y-a.y+rnd(-20,20)),opacity:0}], 380, i * 40));
          }
          await Promise.all(jobs);
        }
        const jobs2 = [];
        for(let i = 0; i < 2; i++){
          const d = part(target.x, target.y, 'ring', cfg.c[i % cfg.c.length], 70);
          jobs2.push(fly(d, [{transform:T(0,0,'scale(.3)'),opacity:1},{transform:T(0,0,'scale(1.9)'),opacity:0}], 460, i * 140));
        }
        await Promise.all(jobs2);
      }
      break;
    }
    case 'hit': {
      const p = pos(side), strong = fx.eff > 1, weak = fx.eff < 1, big = strong || fx.crit || fx.ohko;
      const jobs = [motion(cfg, p, strong ? 1.5 : weak ? .6 : 1), motion({c:['#ffffff'], shape:'star', mo:'burst'}, p, .35)];
      if(cfg.dim) jobs.push(flash('#1a1030', 420, .45));
      if(big){ jobs.push(flash('#ffffff', 240, fx.ohko ? .9 : .6), shake(document.getElementById('field'), fx.ohko ? 12 : 7, 360)); }
      jobs.push(shake(el, strong ? 12 : weak ? 4 : 8, 360));
      await Promise.all(jobs);
      apply();
      await blink(el, big ? 4 : 3);
      break;
    }
    case 'miss': {
      const d = side === 'you' ? -40 : 40;
      await anim(el, [{transform:'translateX(0)'},{transform:`translateX(${d}px)`,offset:.35},{transform:`translateX(${d}px)`,offset:.6},{transform:'translateX(0)'}], {duration: 420});
      break;
    }
    case 'stage': {
      const p = pos(side), up = fx.d > 0, col = up ? ['#ff9a2e','#ffd27a'] : ['#4a90e2','#9ac6ff'], jobs = [];
      if(!RM) for(let i = 0; i < 8; i++){
        const d = part(p.x + (i - 3.5) * p.w / 8, p.y + (up ? p.h * .4 : -p.h * .4), 'line', pick(col), 5, 34);
        jobs.push(fly(d, [{transform:T(0,0),opacity:0},{transform:T(0,(up ? -1 : 1) * p.h * .4),opacity:1,offset:.4},{transform:T(0,(up ? -1 : 1) * p.h * .9),opacity:0}], 520, i * 35, 'linear'));
      }
      jobs.push(anim(el, [{filter:'brightness(1)'},{filter:up ? 'brightness(1.6) saturate(1.4)' : 'brightness(.6)'},{filter:'brightness(1)'}], {duration: 520}));
      await Promise.all(jobs);
      break;
    }
    case 'status': case 'dot': {
      const p = pos(side), c = fx.c, jobs = [];
      const map = {par:'electric', brn:'fire', psn:'poison', tox:'poison', frz:'ice'};
      if(c === 'slp'){
        if(!RM) for(let i = 0; i < 3; i++){
          const d = part(p.x + 20, p.y - p.h * .3, 'zz', '#8fb4ff', 10); d.textContent = 'Z';
          jobs.push(fly(d, [{transform:T(0,0,'scale(.5)'),opacity:0},{transform:T(18,-26,'scale(1)'),opacity:1,offset:.4},{transform:T(40,-70,'scale(1.5)'),opacity:0}], 800, i * 200));
        }
      }else if(c === 'conf'){
        jobs.push(motion({c:['#ffe23a','#ffffff'], shape:'star', mo:'swirl'}, {x:p.x, y:p.y - p.h * .35, w:p.w, h:p.h}, .6));
      }else if(c === 'par'){
        jobs.push(motion({c:FX.electric.c, shape:'diamond', mo:'burst'}, p, .6), shake(el, 5, 380));
      }else if(map[c]){
        jobs.push(motion(Object.assign({}, FX[map[c]], c === 'frz' ? {mo:'burst'} : {mo:'rise'}), p, .8));
      }
      if(fx.k === 'dot'){ apply(); jobs.push(blink(el, 2)); }
      await Promise.all(jobs);
      break;
    }
    case 'heal': {
      const p = pos(side);
      apply();
      await Promise.all([motion(FX.heal, p, .9), anim(el, [{filter:'brightness(1)'},{filter:'brightness(1.5) saturate(1.3)'},{filter:'brightness(1)'}], {duration: 560})]);
      break;
    }
    case 'recoil':
      apply();
      await Promise.all([shake(el, 7, 300), blink(el, 2)]);
      break;
    case 'protect': {
      const p = pos(side), d = part(p.x, p.y, 'ring', '#3fd0c0', Math.max(p.w, p.h) + 30);
      await fly(d, [{transform:T(0,0,'scale(.6)'),opacity:0},{transform:T(0,0,'scale(1)'),opacity:1,offset:.3},{transform:T(0,0,'scale(1)'),opacity:1,offset:.7},{transform:T(0,0,'scale(1.15)'),opacity:0}], 560);
      break;
    }
    case 'transform':
      await anim(el, [{filter:'brightness(1) blur(0)',transform:'scale(1)'},{filter:'brightness(4) blur(5px)',transform:'scale(.6)'}], {duration: 280});
      apply();
      await anim(el, [{filter:'brightness(4) blur(5px)',transform:'scale(.6)'},{filter:'brightness(1) blur(0)',transform:'scale(1)'}], {duration: 280});
      break;
  }
}
async function playEntry(e){
  let applied = false;
  const apply = () => { if(!applied){ applied = true; applySnap(e.snap); } };
  addLog(e);
  if(e.fx){
    try{ await playFx(e.fx, apply); }catch(err){ /* 연출이 실패해도 진행은 계속 */ }
  }
  apply();
  await wait(e.fx ? (e.fx.k === 'hit' || e.fx.k === 'heal' || e.fx.k === 'dot' || e.fx.k === 'recoil' ? 520 : 200) : (e.k === 'turn' ? 200 : 420));
}
async function pump(){
  if(playing) return;
  if(!queue.length){ applySnap(st.snap, true); renderControls(); return; }
  playing = true;
  renderControls();
  while(queue.length && built){
    if(queue.length > 45){ while(queue.length > 12) addLog(queue.shift()); applySnap(queue[0].snap, true); }
    await playEntry(queue.shift());
  }
  playing = false;
  if(st && built){ applySnap(st.snap, true); renderControls(); }
}

/* ---------- 시작 ---------- */
(async function init(){
  try{ me = await call('', '/api/me'); }
  catch(e){ app.innerHTML = `<h1>토큰바 배틀</h1><p class="note">${esc(e.message)}</p>`; return; }
  trainer = me.trainer || '';
  size = Math.max(1, Math.min(3, me.mons.length));
  picks = me.mons.slice(0, size).map((_, i) => i);
  try{
    const s = JSON.parse(sessionStorage.getItem('tbb') || 'null');
    if(s && s.pid){ host = s.host; pid = s.pid; startPolling(); return; }
  }catch(e){}
  renderSetup();
})();
</script>
</body>
</html>
'''


def main():
    ap = argparse.ArgumentParser(description="토큰바 배틀 - PokeTokenBar LAN 대전")
    ap.add_argument("--port", type=int, default=4141)
    ap.add_argument("--data", default=DEFAULT_DATA, help="PokeTokenBar 데이터 폴더")
    ap.add_argument("--no-open", action="store_true", help="브라우저를 자동으로 열지 않음")
    a = ap.parse_args()
    CFG.update(data=os.path.expanduser(a.data), port=a.port, lan=lan_ip())
    load_cache()
    if not os.path.isfile(os.path.join(CFG["data"], "companion-state.json")):
        print("! PokeTokenBar 데이터를 찾지 못했어요: %s" % CFG["data"])
        print("  다른 위치라면 --data 로 폴더를 알려 주세요.")
    try:
        srv = ThreadingHTTPServer(("0.0.0.0", a.port), Handler)
    except OSError as e:
        sys.exit("포트 %d 를 열 수 없어요 (%s). --port 로 다른 번호를 써 보세요." % (a.port, e))
    srv.daemon_threads = True
    CFG["server"] = srv
    threading.Thread(target=ticker, daemon=True).start()
    print("토큰바 배틀 실행 중  (끄려면 Ctrl+C)")
    print("  내 화면          http://localhost:%d" % a.port)
    print("  상대에게 줄 주소  %s:%d" % (CFG["lan"], a.port))
    if not a.no_open:
        threading.Timer(0.6, lambda: webbrowser.open("http://localhost:%d" % a.port)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    print("\n종료합니다.")


if __name__ == "__main__":
    main()
