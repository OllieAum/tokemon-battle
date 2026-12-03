"""토큰바 배틀 사용량 대시보드 (나만 보는 로컬 화면).

playdb 를 직접 읽어 localhost 에서 보여 준다. 새로고침할 때마다 다시 읽는다.
data-playground 에는 올리지 않는다. 사내 VPN 이 켜져 있어야 playdb 에 닿는다.

실행: sh tools/usage-dashboard.sh            (브라우저가 열린다, Ctrl+C 로 끔)
      sh tools/usage-dashboard.sh --once     (HTML 파일만 만들고 연다)

읽는 테이블
- events(created_at UTC, uid, kind, ref)  kind: visit / pvp / gym / training  (2026-12-03 부터 쌓임)
- matches(created_at, p1, p2, winner, ...)  끝난 일반 대전 (처음부터)
- players(uid, name)
"""

from __future__ import annotations

import datetime as dt
import html
import http.server
import os
import sys
import webbrowser
from collections import Counter, defaultdict

from modules.clients.playdb import create_playdb_client

DAYS = 30
PORT = int(os.environ.get("USAGE_PORT", "8765"))
KST = dt.timezone(dt.timedelta(hours=9))
KINDS = [("pvp", "일반 대전"), ("gym", "체육관"), ("training", "트레이닝")]


def _rows(pdb, sql_tail, params, cols):
    """1,000행씩 id 순서로 나눠 받는다."""
    out, last = [], 0
    while True:
        res = pdb.query(
            f"SELECT id, {cols} FROM {sql_tail} AND id > %s ORDER BY id LIMIT 1000",
            [*params, last],
        )
        out.extend(res.records)
        if not res.truncated or not res.records:
            return out
        last = res.records[-1]["id"]


def _parse(v):
    return (
        v
        if isinstance(v, dt.datetime)
        else dt.datetime.fromisoformat(str(v).replace(" ", "T"))
    )


def load():
    since_utc = dt.datetime.now(dt.UTC) - dt.timedelta(days=DAYS + 1)
    with create_playdb_client() as pdb:
        # matches.created_at 은 DB 기본값이라 DB 시간대를 따른다: DB 시각과 UTC 차이로 맞춘다
        db_now = _parse(pdb.query("SELECT NOW() AS n").records[0]["n"])
        db_off = (
            round(
                (db_now - dt.datetime.now(dt.UTC).replace(tzinfo=None)).total_seconds()
                / 900
            )
            * 900
        )
        try:
            events = _rows(
                pdb,
                "events WHERE created_at >= %s",
                [since_utc.strftime("%Y-%m-%d %H:%M:%S")],
                "created_at, uid, kind, ref",
            )
            events_ok = True
        except Exception:  # noqa: BLE001 - 아직 테이블이 없을 때
            events, events_ok = [], False
        matches = _rows(
            pdb, "matches WHERE 1 = 1", [], "created_at, p1, p2, winner, reason"
        )
        names = {
            r["uid"]: r["name"]
            for r in pdb.query("SELECT uid, name FROM players LIMIT 1000").records
        }

    def to_kst_ev(v):  # events.created_at 은 UTC 로 넣는다
        return _parse(v).replace(tzinfo=dt.UTC).astimezone(KST)

    def to_kst_m(v):
        return (
            (_parse(v) - dt.timedelta(seconds=db_off))
            .replace(tzinfo=dt.UTC)
            .astimezone(KST)
        )

    for e in events:
        e["t"] = to_kst_ev(e["created_at"])
    for m in matches:
        m["t"] = to_kst_m(m["created_at"])
    return events, events_ok, matches, names


def summarize(events, matches, names):
    today = dt.datetime.now(KST).date()
    days = [today - dt.timedelta(days=i) for i in range(DAYS - 1, -1, -1)]
    users = defaultdict(set)  # 날짜 -> 쓴 사람 (방문이나 대전)
    battles = defaultdict(Counter)  # 날짜 -> 종류별 대전 수
    seen_pvp = set()
    per_user = defaultdict(Counter)  # 최근 7일 사람별
    week0 = today - dt.timedelta(days=6)
    for e in events:
        d = e["t"].date()
        users[d].add(e["uid"])
        if e["kind"] == "visit":
            continue
        if e["kind"] == "pvp":  # 한 판에 두 사람 몫이 남으니 방 코드로 한 번만 센다
            key = (e["ref"], e["t"].strftime("%Y%m%d%H"))
            if key not in seen_pvp:
                seen_pvp.add(key)
                battles[d]["pvp"] += 1
        else:
            battles[d][e["kind"]] += 1
        if d >= week0:
            per_user[e["uid"]][e["kind"]] += 1
    finished = Counter(m["t"].date() for m in matches)
    mplayers = defaultdict(set)
    for m in matches:
        mplayers[m["t"].date()].update([m["p1"], m["p2"]])
    rows = [
        {
            "day": d.isoformat(),
            "dau": len(users[d]),
            **{k: battles[d][k] for k, _ in KINDS},
            "finished": finished[d],
            "mplayers": len(mplayers[d]),
        }
        for d in days
    ]
    top = sorted(per_user.items(), key=lambda kv: -sum(kv[1].values()))[:10]
    week_users = set().union(*(users[d] for d in days[-7:]))
    return {
        "rows": rows,
        "today": rows[-1],
        "yesterday": rows[-2],
        "wau": len(week_users),
        "total_players": len(names),
        "total_matches": len(matches),
        "top": [(names.get(u) or u.split("@")[0], dict(c)) for u, c in top],
    }


CSS = """
:root{color-scheme:light;--bg:#f6f6f4;--surface:#ffffff;--text:#191919;--text2:#666;--grid:#e6e6e3;--line:#d6d6d2;
--s1:#257de0;--s2:#f47230;--s3:#00b894}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;--bg:#111;--surface:#191919;--text:#efefef;--text2:#9c9c9c;--grid:#2b2b2b;--line:#333;
--s1:#338ced;--s2:#e76624;--s3:#00a888}}
:root[data-theme="dark"]{color-scheme:dark;--bg:#111;--surface:#191919;--text:#efefef;--text2:#9c9c9c;--grid:#2b2b2b;--line:#333;--s1:#338ced;--s2:#e76624;--s3:#00a888}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo",sans-serif}
main{max-width:1040px;margin:0 auto;padding:24px 16px 48px}
h1{font-size:22px;margin:0}h2{font-size:16px;margin:0 0 4px}.sub{color:var(--text2);font-size:13px;margin:2px 0 0}
header{display:flex;justify-content:space-between;align-items:flex-end;gap:12px;flex-wrap:wrap;margin-bottom:18px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:14px}
.tile,.card{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.tile .k{color:var(--text2);font-size:13px}.tile .v{font-size:30px;font-weight:700;font-variant-numeric:tabular-nums;line-height:1.2}
.tile .d{color:var(--text2);font-size:12px}
.card{margin-bottom:14px}.legend{display:flex;gap:14px;font-size:13px;color:var(--text2);margin:6px 0}
.legend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;vertical-align:-1px}
svg{display:block;width:100%;height:auto;overflow:visible}svg text{fill:var(--text2);font-size:11px}
.tip{position:fixed;pointer-events:none;background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:6px 10px;font-size:12px;
box-shadow:0 4px 14px rgba(0,0,0,.15);display:none;white-space:nowrap}
table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}th,td{padding:6px 8px;border-bottom:1px solid var(--grid);text-align:right}
th:first-child,td:first-child{text-align:left}th{color:var(--text2);font-weight:600}
details summary{cursor:pointer;color:var(--text2);font-size:13px}.warn{border-left:4px solid #f2a600;padding:8px 12px;background:var(--surface);margin-bottom:14px}
.wrap{overflow-x:auto}
"""

JS = """
const tip=document.querySelector('.tip');
document.querySelectorAll('[data-tip]').forEach(el=>{
  el.addEventListener('mousemove',e=>{tip.innerHTML=el.dataset.tip;tip.style.display='block';
    const x=Math.min(e.clientX+12,innerWidth-tip.offsetWidth-8);tip.style.left=x+'px';tip.style.top=(e.clientY+12)+'px';});
  el.addEventListener('mouseleave',()=>tip.style.display='none');});
"""


def _bars(rows, series, height=180):
    """세로 막대 (series 가 여럿이면 쌓기). 각 날짜 칸 전체가 마우스 영역."""
    w, left, bottom = 960, 28, 22
    n = len(rows)
    step = (w - left) / n
    bw = max(4, step * 0.62)
    top = max([sum(r[k] for k, _, _ in series) for r in rows] + [1])
    nice = max(1, int(-(-top // 4)))  # 눈금 4칸
    ymax = nice * 4
    sy = lambda v: (height - bottom) * v / ymax  # noqa: E731
    out = [f'<svg viewBox="0 -12 {w} {height + 12}" role="img" style="margin-top:8px">']
    for i in range(5):
        y = height - bottom - sy(nice * i)
        out.append(
            f'<line x1="{left}" x2="{w}" y1="{y:.1f}" y2="{y:.1f}" stroke="var(--grid)"/>'
        )
        out.append(
            f'<text x="{left - 6}" y="{y + 4:.1f}" text-anchor="end">{nice * i}</text>'
        )
    for i, r in enumerate(rows):
        x = left + i * step + (step - bw) / 2
        base = height - bottom
        segs = [(k, label, color, r[k]) for k, label, color in series if r[k]]
        for j, (_, _, color, v) in enumerate(segs):
            h = sy(v)
            gap = 2 if j else 0  # 쌓인 칸 사이 2px 틈
            rx = 3 if j == len(segs) - 1 else 0
            out.append(
                f'<rect x="{x:.1f}" y="{base - h + gap:.1f}" width="{bw:.1f}" height="{max(h - gap, 1):.1f}" rx="{rx}" fill="var({color})"/>'
            )
            base -= h
        day = r["day"][5:].replace("-", "/")
        if i % 3 == (n - 1) % 3:
            out.append(
                f'<text x="{x + bw / 2:.1f}" y="{height - 6}" text-anchor="middle">{day}</text>'
            )
        tipt = f"<b>{day}</b><br>" + "<br>".join(
            f"{label} {r[k]}" for k, label, _ in series
        )
        out.append(
            f'<rect x="{left + i * step:.1f}" y="0" width="{step:.1f}" height="{height - bottom}" fill="transparent" data-tip="{html.escape(tipt)}"/>'
        )
    out.append("</svg>")
    return "".join(out)


def render(events_ok, s, err=""):
    t, y = s["today"], s["yesterday"]
    tb = sum(t[k] for k, _ in KINDS)
    yb = sum(y[k] for k, _ in KINDS)
    tiles = [
        ("오늘 사용자", t["dau"], f"어제 {y['dau']}명"),
        (
            "오늘 대전",
            tb,
            f"어제 {yb}판 · 일반 {t['pvp']} · 체육관 {t['gym']} · 트레이닝 {t['training']}",
        ),
        ("오늘 끝난 일반 대전", t["finished"], f"어제 {y['finished']}판"),
        ("최근 7일 사용자", s["wau"], f"이름을 남긴 사람 전체 {s['total_players']}명"),
    ]
    series = [
        ("pvp", "일반 대전", "--s1"),
        ("gym", "체육관", "--s2"),
        ("training", "트레이닝", "--s3"),
    ]
    rows = s["rows"]
    table = "".join(
        f"<tr><td>{r['day']}</td><td>{r['dau']}</td><td>{r['pvp']}</td><td>{r['gym']}</td><td>{r['training']}</td>"
        f"<td>{r['finished']}</td><td>{r['mplayers']}</td></tr>"
        for r in reversed(rows)
    )
    top = (
        "".join(
            f"<tr><td>{html.escape(n)}</td><td>{c.get('pvp', 0)}</td><td>{c.get('gym', 0)}</td><td>{c.get('training', 0)}</td>"
            f"<td>{sum(c.values())}</td></tr>"
            for n, c in s["top"]
        )
        or '<tr><td colspan="5">아직 기록이 없어요</td></tr>'
    )
    warn = (
        ""
        if events_ok
        else '<p class="warn">playdb 에 events 테이블이 없어 방문·체육관·트레이닝은 0 으로 보여요. 끝난 일반 대전만 정확해요.</p>'
    )
    if err:
        warn += f'<p class="warn">{html.escape(err)}</p>'
    now = dt.datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>토큰바 배틀 사용량</title><style>{CSS}</style></head><body><main>
<header><div><h1>토큰바 배틀 사용량</h1><p class="sub">한국 시간 기준 · {now} 에 playdb 에서 읽음 · 새로고침하면 다시 읽어요</p></div></header>
{warn}
<div class="tiles">{"".join(f'<div class="tile"><div class="k">{k}</div><div class="v">{v}</div><div class="d">{html.escape(d)}</div></div>' for k, v, d in tiles)}</div>
<div class="card"><h2>하루 사용자</h2><p class="sub">그날 화면을 열었거나 대전한 사람 수 (최근 {DAYS}일)</p>{_bars(rows, [("dau", "사용자", "--s1")])}</div>
<div class="card"><h2>하루 대전 수</h2><p class="sub">시작한 대전 기준. 일반 대전은 두 사람이 한 판</p>
<div class="legend">{"".join(f'<span><i style="background:var({c})"></i>{label}</span>' for _, label, c in series)}</div>{_bars(rows, series)}</div>
<div class="card"><h2>최근 7일 많이 한 사람</h2><div class="wrap"><table><tr><th>이름</th><th>일반</th><th>체육관</th><th>트레이닝</th><th>합계</th></tr>{top}</table></div></div>
<div class="card"><details><summary>날짜별 표 보기</summary><div class="wrap"><table>
<tr><th>날짜</th><th>사용자</th><th>일반 대전</th><th>체육관</th><th>트레이닝</th><th>끝난 일반 대전</th><th>일반 대전 참가자</th></tr>{table}</table></div></details></div>
<p class="sub">방문·체육관·트레이닝 기록은 2026-12-03 배포부터 쌓여요. 그 전 날짜는 끝난 일반 대전(전적)만 있어요. 전체 전적 {s["total_matches"]}판.</p>
</main><div class="tip" role="tooltip"></div><script>{JS}</script></body></html>"""


def page():
    try:
        events, ok, matches, names = load()
        return render(ok, summarize(events, matches, names))
    except Exception as e:  # noqa: BLE001
        return f'<!doctype html><meta charset="utf-8"><body style="font:15px sans-serif;padding:24px"><h1>playdb 를 읽지 못했어요</h1><p>사내 VPN 이 켜져 있는지 확인하고 새로고침하세요.</p><pre>{html.escape(str(e))}</pre>'


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path not in ("/", "/index.html"):
            self.send_error(404)
            return
        body = page().encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def main():
    if "--once" in sys.argv:
        out = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", ".usage-dashboard.html"
        )
        with open(out, "w", encoding="utf-8") as f:
            f.write(page())
        webbrowser.open("file://" + os.path.abspath(out))
        return
    srv = http.server.ThreadingHTTPServer(
        ("127.0.0.1", PORT), Handler
    )  # 이 컴퓨터에서만 열린다
    url = f"http://127.0.0.1:{PORT}/"
    print(f"사용량 대시보드: {url}  (새로고침하면 다시 읽어요, Ctrl+C 로 끔)")
    webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
