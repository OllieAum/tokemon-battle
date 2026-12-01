"""연습 모드 체육관 데이터 생성. 관장·뱃지는 오리지널. 포켓몬 종족값·타입·이름은 PokeAPI 공개 CSV."""
import csv, json, os, sys
d, moves_path, out = sys.argv[1], sys.argv[2], sys.argv[3]
MOVES = json.load(open(moves_path))
def rows(n): return list(csv.DictReader(open(os.path.join(d, n + ".csv"), encoding="utf-8")))
poke = {r["identifier"]: r for r in rows("pokemon")}
stat_ids = {"1": "hp", "2": "atk", "3": "def", "4": "spa", "5": "spd", "6": "spe"}
stats = {}
for r in rows("pokemon_stats"):
    if r["stat_id"] in stat_ids: stats.setdefault(r["pokemon_id"], {})[stat_ids[r["stat_id"]]] = int(r["base_stat"])
types_by_id = {r["id"]: r["identifier"] for r in rows("types")}
ptypes = {}
for r in sorted(rows("pokemon_types"), key=lambda r: int(r["slot"])): ptypes.setdefault(r["pokemon_id"], []).append(types_by_id[r["type_id"]])
ko_species = {r["pokemon_species_id"]: r["name"] for r in rows("pokemon_species_names") if r["local_language_id"] == "3"}
move_id = {r["identifier"]: r["id"] for r in rows("moves")}
ko_move = {r["move_id"]: r["name"] for r in rows("move_names") if r["local_language_id"] == "3"}

# (관장, 체육관, 타입 설명, 뱃지, 개체값, AI 수준, 인사, 패배 대사, [(포켓몬, [기술 4개])...])
GYMS = [
 ("솔잎", "새싹 체육관", "풀", "새싹 배지", 6, 0.35, "천천히 자라는 게 제일 단단해. 한번 붙어 보자!", "새싹이 꺾였네. 이 배지를 가져가!",
  [("oddish", ["mega-drain", "acid", "sleep-powder", "tackle"]), ("bellsprout", ["razor-leaf", "poison-powder", "slam", "growth"]),
   ("chikorita", ["razor-leaf", "tackle", "growl", "body-slam"]), ("hoppip", ["bullet-seed", "tackle", "stun-spore", "synthesis"])]),
 ("윤슬", "물결 체육관", "물", "물결 배지", 10, 0.45, "물은 막으면 돌아서 흘러. 너는 어떻게 막을래?", "파도가 잦아들었어. 물결 배지야.",
  [("psyduck", ["water-gun", "confusion", "scratch", "tail-whip"]), ("staryu", ["water-gun", "rapid-spin", "swift", "recover"]),
   ("poliwhirl", ["bubble-beam", "hypnosis", "body-slam", "double-slap"]), ("corsola", ["bubble-beam", "rock-blast", "recover", "harden"])]),
 ("화린", "불씨 체육관", "불꽃", "불씨 배지", 14, 0.55, "작은 불씨도 바람을 만나면 커져!", "불이 꺼졌다… 불씨 배지를 줄게.",
  [("growlithe", ["flame-wheel", "bite", "leer", "take-down"]), ("ponyta", ["flame-charge", "stomp", "agility", "fire-spin"]),
   ("vulpix", ["flamethrower", "quick-attack", "confuse-ray", "will-o-wisp"]), ("magmar", ["fire-punch", "smog", "thunder-punch", "confuse-ray"])]),
 ("벼리", "번개 체육관", "전기", "번개 배지", 18, 0.65, "생각보다 빨라야 이길 수 있어. 따라올 수 있어?", "번쩍했는데 졌네. 번개 배지야.",
  [("magnemite", ["thunderbolt", "spark", "thunder-wave", "flash-cannon"]), ("flaaffy", ["thunder-punch", "cotton-guard", "take-down", "power-gem"]),
   ("electabuzz", ["thunderbolt", "ice-punch", "quick-attack", "thunder-wave"]), ("raichu", ["thunderbolt", "quick-attack", "slam", "thunder-wave"])]),
 ("단단", "바위 체육관", "바위·땅", "바위 배지", 22, 0.75, "흔들리지 않는 게 제일 강한 거야.", "바위에 금이 갔네. 바위 배지!",
  [("graveler", ["rock-slide", "earthquake", "defense-curl", "rock-throw"]), ("rhydon", ["stone-edge", "earthquake", "megahorn", "scary-face"]),
   ("sandslash", ["earthquake", "slash", "rock-slide", "swords-dance"]), ("omastar", ["ancient-power", "surf", "ice-beam", "shell-smash"])]),
 ("새벽", "마음 체육관", "에스퍼·고스트", "새벽 배지", 26, 0.85, "다음 수가 이미 보여. 그래도 해 볼래?", "보이는데도 졌어. 새벽 배지야.",
  [("alakazam", ["psychic", "shadow-ball", "calm-mind", "recover"]), ("gengar", ["shadow-ball", "sludge-bomb", "hypnosis", "thunderbolt"]),
   ("espeon", ["psychic", "dazzling-gleam", "calm-mind", "quick-attack"]), ("mismagius", ["shadow-ball", "psybeam", "confuse-ray", "magical-leaf"])]),
 ("무쇠", "강철 체육관", "강철", "무쇠 배지", 29, 0.95, "단련은 거짓말을 안 해.", "단련이 부족했나 봐. 무쇠 배지를 받아.",
  [("scizor", ["bullet-punch", "x-scissor", "swords-dance", "aerial-ace"]), ("skarmory", ["steel-wing", "drill-peck", "roost", "agility"]),
   ("steelix", ["iron-tail", "earthquake", "stone-edge", "iron-defense"]), ("metagross", ["meteor-mash", "zen-headbutt", "earthquake", "bullet-punch"])]),
 ("하늘", "용 체육관", "드래곤", "하늘 배지", 31, 1.0, "여기까지 온 걸 인정할게. 전력으로 간다!", "하늘 끝까지 왔네. 마지막 배지야. 축하해!",
  [("dragonite", ["dragon-claw", "extreme-speed", "fire-punch", "dragon-dance"]), ("garchomp", ["dragon-claw", "earthquake", "stone-edge", "swords-dance"]),
   ("salamence", ["dragon-claw", "flamethrower", "aerial-ace", "dragon-dance"]), ("flygon", ["dragon-claw", "earthquake", "u-turn", "fire-punch"])]),
]
# 뱃지를 얻으면 위력이 오르는 타입 (체육관 타입)
BOOST = {1: ["grass"], 2: ["water"], 3: ["fire"], 4: ["electric"], 5: ["rock", "ground"], 6: ["psychic", "ghost"], 7: ["steel"], 8: ["dragon"]}
out_gyms, problems = [], []
for no, (leader, gym, tdesc, badge, iv, smart, hello, lose, team) in enumerate(GYMS, 1):
    roster = []
    for ident, mvs in team:
        p = poke.get(ident)
        if not p: problems.append(f"no species {ident}"); continue
        pid = p["id"]; sid = p["species_id"]
        mv_out = []
        for slug in mvs:
            if slug not in MOVES: problems.append(f"{ident}: move {slug} not in moves.json"); continue
            mv_out.append({"slug": slug, "name": ko_move.get(move_id.get(slug, ""), slug)})
        roster.append({"id": int(pid), "species": ident, "name": ko_species.get(sid, ident), "types": ptypes[pid], "baseStats": stats[pid], "moves": mv_out})
    out_gyms.append({"no": no, "leader": leader, "gym": gym, "typeText": tdesc, "types": BOOST[no], "badge": badge, "iv": iv, "smart": smart, "hello": hello, "lose": lose, "roster": roster})
json.dump(out_gyms, open(out, "w"), ensure_ascii=False, indent=1)
print("problems:", problems)
for g in out_gyms: print(g["no"], g["leader"], g["badge"], [(m["name"], sum(m["baseStats"].values()), "/".join(x["name"] for x in m["moves"])) for m in g["roster"]])
