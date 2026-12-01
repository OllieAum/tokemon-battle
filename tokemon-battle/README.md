# tokemon-battle

PokeTokenBar에서 모은 포켓몬으로 사내 동료와 턴제 대전을 하는 data-playground 앱. 같은 폴더의 `poke_battle.py`(LAN 버전)를 서버형으로 옮긴 것.

주소: https://data-playground.datahou.se/tokemon-battle/

## 사용법

1. 페이지에서 `PokeTokenBar 폴더 선택` -> 폴더 창에서 ⌘⇧G -> `~/Library/Application Support/PokeTokenBar` 선택.
   파일은 브라우저 안에서만 읽고, 대전에 내보낸 포켓몬 정보와 그림만 서버로 보낸다.
2. 출전할 포켓몬을 고르고 `방 만들기` -> 4자리 코드를 상대에게 알려 준다.
3. 상대는 코드를 입력하거나 `기다리는 방` 목록에서 들어온다.

## 대전 방식 (6마리 데려가서 3마리)

1. 방을 만들거나 들어갈 때 포켓몬을 6마리 데려간다 (6마리가 안 되면 가진 만큼, 최소 3마리).
2. 둘 다 들어오면 팀 공개: 서로 데려온 포켓몬을 본다. 상대 것은 이름·레벨·타입·그림만, 기술·개체값은 비공개.
3. 60초 안에 3마리를 순서대로 고른다 (`/api/choose`). 첫 번째가 선발. 시간이 지나면 데려온 순서대로 앞의 3마리.
4. 둘 다 고르면 3마리로 대전. 팀 공개 뒤에 나가면 기권패 (상대 팀 보고 도망가기 방지).
- 팀 공개 화면의 내 카드에는 상대 6마리 기준 `공격 유리`(내 기술로 효과가 굉장한 상대 수)와 `약점 노출`(상대 타입으로 나를 효과가 굉장하게 칠 수 있는 수)이 나온다.

## 내 포켓몬 목록: 정렬·필터·즐겨찾기·별칭

- 정렬: 기본(즐겨찾기 먼저) / 종족값 합계 / HP·공격·방어·특수공격·특수방어·스피드 / 레벨 / 이름 (높은 순). 고른 정렬은 브라우저에 기억.
- 필터 칩: 내 포켓몬의 특성별(여러 개 고르면 그중 하나라도), `★ 즐겨찾기만`, 이름·별칭 검색.
- 즐겨찾기: 카드 왼쪽 위 별. 별칭: 상세 창에서 최대 12자. 대전에 나가면 별칭이 포켓몬 이름으로 쓰여 상대·관전자에게도 보인다.
- 별칭·즐겨찾기는 이 브라우저(IndexedDB)에 저장한다. 포켓몬이 그 컴퓨터의 PokeTokenBar 폴더에서 오기 때문. 다른 브라우저에서는 보이지 않는다.

## 관전

- 준비 화면의 `지금 대전 중 · 관전하기` 목록에서 들어간다. 팀을 불러오지 않아도 볼 수 있다.
- 관전자는 공개 정보만 받는다 (`/api/watch`): 양쪽 체력은 %, 기술·PP·교체 대기 포켓몬 없음. 선수에게 정보를 흘릴 수 없게.
- 관전자는 5초마다 신호를 보내고, 선수 화면에 `관전 N명` 이 뜬다 (15초 안에 신호가 있는 사람만 센다).
- 관전을 그만둬도 방에는 영향이 없다.

## 전적

- 아이디는 사내 로그인 이메일(플랫폼이 확인한 값)이라 다른 사람 이름으로 대전할 수 없다.
- 끝난 대전은 한 판씩 `matches` 에 남고, 승패·상대전적·순위는 그 기록으로 계산한다.
- 대전 중에 나가면 기권패. 같은 계정끼리 한 대전은 남기지 않는다.
- 레이팅(Elo): 모두 1000점에서 시작, K=32. 같은 점수끼리면 이긴 쪽 +16 / 진 쪽 -16, 점수가 높은 상대를 이길수록 많이 오른다. 기록된 대전을 순서대로 다시 계산하므로 따로 저장하는 점수가 없다. 순위는 레이팅 순.
- 저장소: `PLAYDB_DATABASE_ID`·`PLAYDB_TOKEN` 이 있으면 playdb, 없으면 Redis(임시). playdb 테이블:
  - `players`: id BIGINT PK auto, uid VARCHAR(120) UNIQUE, name VARCHAR(24), updated_at DATETIME
  - `matches`: id BIGINT PK auto, created_at DATETIME, p1 VARCHAR(120), p2 VARCHAR(120), winner VARCHAR(120) NULL, size TINYINT, turns INT, reason VARCHAR(12)

## 파일 구성

```
tokemon-battle/
├── app/
│   ├── main.py      # FastAPI 라우트
│   ├── engine.py    # 배틀 규칙 (poke_battle.py 에서 옮김)
│   ├── store.py     # 방 저장 (운영 Redis, 로컬 메모리)
│   ├── records.py   # 전적 (playdb, 없으면 Redis)
│   ├── moves.json   # 기술 데이터 (PokeAPI CSV 에서 생성, 920개)
│   └── page.html    # 화면 (폴더 읽기 + 대전)
└── tests/
```

## Pages

| Method | Path | 설명 |
|--------|------|------|
| GET | `/` | 대전 화면 |

API: `/api/me`, `/api/profile`, `/api/h2h`, `/api/rooms`, `/api/create`, `/api/room`, `/api/join`, `/api/state`, `/api/action`, `/api/leave`, `/rs/{key}` (설명은 `app/main.py` 상단).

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
