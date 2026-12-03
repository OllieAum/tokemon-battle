"""팀 공개 때 고를 수 있는 기술 후보 (PokeAPI 공개 CSV -> tokemon-battle/app/learnsets.json).

사용: python3 tools/gen_learnsets.py <csv 폴더> tokemon-battle/app/moves.json tokemon-battle/app/learnsets.json

- 포켓몬 번호(pokemon id, 다른 모습 포함)마다 레벨업으로 배우는 기술과 그 레벨
- 모든 세대를 합치고, 같은 기술은 가장 낮은 레벨 (0 은 진화할 때 배우는 기술 -> 1 로)
- 앱에 기술 데이터(moves.json)가 있는 기술만
- 형식: {"names": {기술: 한국어 이름}, "mons": {"번호": "기술:레벨 기술:레벨 ..."}} (파일을 작게)
"""

import csv
import json
import os
import sys

d, moves_path, out = sys.argv[1], sys.argv[2], sys.argv[3]
MOVES = json.load(open(moves_path))
move_slug = {
    r["id"]: r["identifier"]
    for r in csv.DictReader(open(os.path.join(d, "moves.csv"), encoding="utf-8"))
}
learn = {}
for r in csv.DictReader(open(os.path.join(d, "pokemon_moves.csv"), encoding="utf-8")):
    if r["pokemon_move_method_id"] != "1":
        continue
    slug = move_slug.get(r["move_id"])
    if slug not in MOVES:
        continue
    lv = max(1, int(r["level"] or 1))
    cur = learn.setdefault(int(r["pokemon_id"]), {})
    cur[slug] = min(lv, cur.get(slug, 101))
ko = {
    move_slug[r["move_id"]]: r["name"]
    for r in csv.DictReader(open(os.path.join(d, "move_names.csv"), encoding="utf-8"))
    if r["local_language_id"] == "3" and r["move_id"] in move_slug
}
mons = {
    str(pid): " ".join(
        "%s:%d" % (s, lv) for s, lv in sorted(ms.items(), key=lambda x: (x[1], x[0]))
    )
    for pid, ms in sorted(learn.items())
}
used = set(MOVES)  # 지금 든 기술 이름도 한국어로 쓰도록 앱의 모든 기술
res = {"names": {s: ko.get(s, s) for s in sorted(used)}, "mons": mons}
json.dump(res, open(out, "w"), separators=(",", ":"))
print(len(mons), "pokemon,", os.path.getsize(out) // 1024, "KB")
