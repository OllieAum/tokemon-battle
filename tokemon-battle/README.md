# tokemon-battle

PokeTokenBar에서 모은 포켓몬으로 사내 동료와 턴제 대전을 하는 data-playground 앱. 같은 폴더의 `poke_battle.py`(LAN 버전)를 서버형으로 옮긴 것.

주소: https://data-playground.datahou.se/tokemon-battle/

## 사용법

1. 페이지에서 `PokeTokenBar 폴더 선택` -> 폴더 창에서 ⌘⇧G -> `~/Library/Application Support/PokeTokenBar` 선택.
   파일은 브라우저 안에서만 읽고, 대전에 내보낸 포켓몬 정보와 그림만 서버로 보낸다.
2. 출전할 포켓몬을 고르고 `방 만들기` -> 4자리 코드를 상대에게 알려 준다.
3. 상대는 코드를 입력하거나 `기다리는 방` 목록에서 들어온다.

## 파일 구성

```
tokemon-battle/
├── app/
│   ├── main.py      # FastAPI 라우트
│   ├── engine.py    # 배틀 규칙 (poke_battle.py 에서 옮김)
│   ├── store.py     # 방 저장 (운영 Redis, 로컬 메모리)
│   ├── moves.json   # 기술 데이터 (PokeAPI CSV 에서 생성, 920개)
│   └── page.html    # 화면 (폴더 읽기 + 대전)
└── tests/
```

## Pages

| Method | Path | 설명 |
|--------|------|------|
| GET | `/` | 대전 화면 |

API: `/api/me`, `/api/rooms`, `/api/create`, `/api/room`, `/api/join`, `/api/state`, `/api/action`, `/api/leave`, `/rs/{key}` (설명은 `app/main.py` 상단).

## 설계 메모

- 운영 앱은 프로세스·Pod 가 여러 개라 방을 pickle 해서 Redis 에 두고, 바꿀 때 Redis 락을 건다.
- 0.7초마다 오는 상태 조회는 작은 버전 키만 읽고, 바뀌었을 때만 방 전체를 꺼낸다.
- 제한 시간 자동 선택은 원본의 백그라운드 스레드 대신 상태 조회 때 처리한다.
- 방은 마지막 변경 후 6시간 지나면 사라진다.

## 로컬 실행 / 배포

```bash
dataplay preview   # http://localhost:8801
dataplay test
dataplay publish . --no-group --yes
```
