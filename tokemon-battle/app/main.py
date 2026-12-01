"""tokemon-battle - PokeTokenBar 포켓몬으로 사내 동료와 턴제 대전.

화면 하나(page.html)가 내 PokeTokenBar 폴더를 브라우저에서 읽어 팀을 만들고,
이 서버의 방에 들어가 대전한다. 배틀 규칙은 engine.py, 방 저장은 store.py.

Routes:
    GET  /               대전 화면
    GET  /api/me         로그인한 사람 이름
    GET  /api/rooms      상대를 기다리는 방 목록
    POST /api/create     새 방 만들기 {size} -> {code}
    GET  /api/room       방 정보 ?code=
    POST /api/join       방에 들어가기 {code, name, team} -> {pid}
    GET  /api/state      대전 상태 ?code=&pid=&v=&l=
    POST /api/action     기술/교체 고르기 {code, pid, kind, index}
    POST /api/leave      방 비우고 나가기 {code, pid}
    GET  /rs/{key}       참가자가 보낸 스프라이트
"""

from __future__ import annotations

import json
import re
import secrets
import time
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from modules.app_factory import create_app
from starlette.concurrency import run_in_threadpool

from . import engine, store

app = create_app(title="tokemon-battle")

PAGE = (Path(__file__).parent / "page.html").read_text(encoding="utf-8")
CODE_RE = re.compile(r"^[A-Z0-9]{4}$")
PID_RE = re.compile(r"^[0-9a-f]{16}$")
CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 헷갈리는 0/O, 1/I 제외
MAX_BODY = 20_000_000


class Fail(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.status = code


@app.exception_handler(Fail)
async def _fail(_request: Request, exc: Fail) -> JSONResponse:
    return JSONResponse({"error": str(exc)}, status_code=exc.status)


def _code(v) -> str:
    code = str(v or "").strip().upper()
    if not CODE_RE.match(code):
        raise Fail("방 코드는 영문·숫자 4자리예요.")
    return code


async def _body(request: Request) -> dict:
    raw = await request.body()
    if len(raw) > MAX_BODY:
        raise Fail("보내는 데이터가 너무 커요.")
    try:
        body = json.loads(raw.decode("utf-8") or "{}")
    except Exception as e:
        raise Fail("잘못된 요청이에요.") from e
    if not isinstance(body, dict):
        raise Fail("잘못된 요청이에요.")
    return body


def _mutate(code: str, fn):
    """방을 잠그고 꺼내서 fn(room) 을 실행한 뒤 다시 넣는다."""
    with store.lock(code):
        room = store.load(code)
        if room is None:
            raise Fail("방을 찾지 못했어요. 코드를 확인하거나 새로 만들어 주세요.", 404)
        try:
            result = fn(room)
        except ValueError as e:
            raise Fail(str(e)) from e
        store.save(room)
        return result


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    return HTMLResponse(PAGE, headers={"Cache-Control": "no-store"})


@app.get("/api/me")
def me(request: Request) -> dict:
    user = getattr(request.state, "user", None)
    name = ""
    if user is not None:
        name = (getattr(user, "username", "") or getattr(user, "email", "").split("@")[0] or "").strip()
    return {"trainer": name[:12], "teamMax": engine.TEAM_MAX, "limit": engine.TURN_SECONDS}


@app.get("/api/rooms")
def rooms() -> dict:
    out = [
        {"code": m["code"], "size": m["size"], "host": (m.get("names") or [""])[0]}
        for m in store.list_rooms()
        if m.get("phase") == "waiting" and len(m.get("names") or []) == 1 and time.time() - m.get("ts", 0) < 3600
    ]
    return {"rooms": out[:30]}


@app.post("/api/create")
async def create(request: Request) -> dict:
    body = await _body(request)
    size = engine.clamp_int(body.get("size"), 1, engine.TEAM_MAX, 3)
    return await run_in_threadpool(_create_room, size)


def _create_room(size: int) -> dict:
    for _ in range(20):
        code = "".join(secrets.choice(CODE_CHARS) for _ in range(4))
        if store.reserve(code):
            break
    else:
        raise Fail("방 코드를 만들지 못했어요. 다시 시도해 주세요.", 503)
    with store.lock(code):
        store.save(engine.Room(code, size))
    return {"code": code}


@app.get("/api/room")
def room_info(code: str = "") -> dict:
    room = store.load(_code(code))
    if room is None:
        raise Fail("방을 찾지 못했어요. 코드를 확인해 주세요.", 404)
    return {"code": room.code, "phase": room.phase, "size": room.size, "names": [p["name"] for p in room.players]}


@app.post("/api/join")
async def join(request: Request) -> dict:
    body = await _body(request)
    code = _code(body.get("code"))
    pid = await run_in_threadpool(_mutate, code, lambda room: room.join(body.get("name"), body.get("team")))
    return {"pid": pid, "code": code}


@app.get("/api/state")
def state(code: str = "", pid: str = "", v: int = 0, l: int = -1) -> dict:  # noqa: E741
    code = _code(code)
    if not PID_RE.match(pid or ""):
        return {"gone": True}
    v = engine.clamp_int(v, 0, 10**9, 0)
    since = engine.clamp_int(l, -1, 10**9, -1)
    ver = store.version(code)
    if ver is None:
        return {"gone": True}
    deadline = ver.get("deadline")
    expired = bool(deadline) and time.time() >= deadline
    if ver.get("v") == v and not expired:
        # 바뀐 게 없으면 방을 꺼내지 않는다. 남은 시간만 알려 준다 (참가자 확인은 다음 변경 때 view 에서)
        return {"same": True, "v": v, "left": max(0.0, deadline - time.time()) if deadline else None}
    room = store.load(code)
    if room is None:
        return {"gone": True}
    if room.phase == "battle" and room.deadline and time.time() >= room.deadline:
        # 제한 시간이 지났으면 대신 골라 준다 (원본의 백그라운드 ticker 역할)
        def tick(r):
            r.tick()
            return r

        try:
            room = _mutate(code, tick)
        except Fail:
            pass
    return room.view(pid, v, since)


@app.post("/api/action")
async def action(request: Request) -> dict:
    body = await _body(request)
    code = _code(body.get("code"))
    await run_in_threadpool(
        _mutate, code, lambda room: room.action(body.get("pid"), body.get("kind"), body.get("index"))
    )
    return {"ok": True}


@app.post("/api/leave")
async def leave(request: Request) -> dict:
    body = await _body(request)
    code = _code(body.get("code"))
    await run_in_threadpool(_leave_room, code, body.get("pid"))
    return {"ok": True}


def _leave_room(code: str, pid) -> None:
    with store.lock(code):
        room = store.load(code)
        if room is not None and room.seat_of(pid) is not None:
            store.delete(code)


@app.get("/rs/{key}")
def sprite(key: str) -> Response:
    if not re.match(r"^[0-9a-f]{16}$", key):
        return Response(status_code=404)
    item = store.sprite(key)
    if not item:
        return Response(status_code=404)
    mime, raw = item
    return Response(raw, media_type=mime, headers={"Cache-Control": "private, max-age=3600"})
