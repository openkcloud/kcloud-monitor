# Quick Start Guide (v2)

KCloud Monitor v2의 빠른 시작 가이드입니다.

> `/api/v2` 아래 155개 라우트가 실제 데이터소스(Prometheus, Loki, PostgreSQL, OpenStack API)로 동작합니다.
> `PROMETHEUS_URL` 은 필수입니다. 나머지 데이터소스를 설정하지 않은 영역은 503을 반환하거나, `NOT_CONFIGURED` 경고와 함께 빈 데이터를 반환합니다. 영역별 조건은 [API_GUIDE.md](./API_GUIDE.md)를 참고하세요.

## 설치 및 실행

```bash
# 1. 가상환경 및 의존성
python3.12 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. 환경 변수
cp .env.example .env
# .env 에서 최소한 아래 값을 수정
#   PROMETHEUS_URL       메트릭 조회 대상 (필수, 비워 두면 서버가 기동하지 않음)
#   API_AUTH_USERNAME    로그인 계정 (필수)
#   API_AUTH_PASSWORD    로그인 비밀번호 (필수, 15자 이상)
#   JWT_SECRET_KEY       JWT 서명 키 (필수, 32바이트 이상)
#   APP_ENV              로컬 개발이면 dev (API 문서 켜짐, 서명키를 비우면 임시 키)
# 위 값이 비었거나 예시값, 짧은 값이면 서버가 기동하지 않음. 생성 명령은 .env.example 주석 참고
# 필요한 영역만 추가로 설정
#   LOKI_URL             로그 API
#   DATABASE_URL         알람·미터링·장애·복구 저장소 (PostgreSQL)
#   OPENSTACK_*          OpenStack API

# 3. 서버 실행
python run.py --port 8000
# 또는: uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

## 기본 사용법

### 1) 헬스체크 (공개)

```bash
curl http://localhost:8000/api/v2/system/health
```

```json
{"status": "healthy", "backends": {"prometheus": "connected"}, "observed_at": "..."}
```

Prometheus 에 닿지 않으면 `status` 가 `degraded`, `backends.prometheus` 가 `unreachable` 입니다.

### 2) 로그인 → JWT

`.env` 의 `API_AUTH_USERNAME` / `API_AUTH_PASSWORD` 로 로그인합니다.

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/v2/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"<API_AUTH_PASSWORD>"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
```

### 3) API 호출

```bash
# 클러스터 목록
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v2/clusters

# 노드 가속기 목록 (계층형 canonical 경로)
curl -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/api/v2/clusters/mgmt/nodes/w1/accelerators?limit=10"

# 전력 요약 [P8]
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v2/monitoring/power/summary
```

### 4) SSE 스트림 (15초마다 heartbeat + 데이터 이벤트, 연결을 끊을 때까지 계속)

```bash
curl -N -H "Authorization: Bearer $TOKEN" \
  http://localhost:8000/api/v2/monitoring/stream/power
```

## API 문서

`APP_ENV=dev` 일 때만 열립니다. 운영(`APP_ENV` 미지정 포함)에서는 아래 경로가 404입니다.

- Swagger UI: http://localhost:8000/docs — 영역별 태그, 한국어 설명 포함
- ReDoc: http://localhost:8000/redoc
- 전체 라우트 표: [API_GUIDE.md](./API_GUIDE.md)

## Docker

`docker-compose.yml` 은 API(`api`)와 PostgreSQL(`db`) 두 서비스를 띄웁니다. 아래 값이 비어 있으면 compose 가 기동을 거부하므로 `.env` 에 먼저 채워야 합니다.

- `API_AUTH_USERNAME`, `API_AUTH_PASSWORD`, `JWT_SECRET_KEY`
- `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` (`db` 서비스 관리 계정. 외부 PostgreSQL 을 쓰려면 `.env` 에 `DATABASE_URL` 을 추가하면 API 는 그쪽에 연결)
- `APP_DB_USER`, `APP_DB_PASSWORD` (API 가 접속할 앱 전용 역할. `db` 가 처음 뜰 때 `deploy/postgres/initdb` 가 만듦)

```bash
cp .env.example .env
# .env 수정 후
docker-compose up -d
curl http://localhost:8000/api/v2/system/health
```

API 포트는 기본으로 `127.0.0.1` 에만 열립니다. 다른 PC 에서 접속해야 하면 방화벽과 TLS 프록시를 확인한 뒤 `.env` 에 `BIND_ADDR=0.0.0.0` 을 넣습니다. PostgreSQL 포트는 열지 않습니다.

API 는 DB 에 superuser, `CREATEROLE`, `BYPASSRLS` 역할로 접속하면 DB 기능(알람, 미터링, 후속 조치 정책, 수집 정책)을 끄고 503 을 돌려줍니다. 외부 PostgreSQL 도 앱 전용 역할을 만들어 `DATABASE_URL` 에 씁니다.

### 기존 DB 를 앱 전용 역할로 바꾸기

`pgdata` 볼륨이 이미 있으면 초기화 스크립트가 돌지 않습니다. 관리 계정으로 한 번 아래를 실행한 뒤 `.env` 에 `APP_DB_USER`, `APP_DB_PASSWORD` 를 넣고 다시 띄웁니다. `kcloud_app` 과 비밀번호는 `.env` 값으로 바꿉니다.

```bash
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
CREATE ROLE kcloud_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD '<APP_DB_PASSWORD>';
GRANT USAGE, CREATE ON SCHEMA public TO kcloud_app;
-- 앱이 만들었던 테이블의 소유자를 옮김(시퀀스와 인덱스는 테이블을 따라감)
DO $$DECLARE t record; BEGIN
  FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
    EXECUTE format('ALTER TABLE public.%I OWNER TO kcloud_app', t.tablename);
  END LOOP;
END$$;
SQL
docker compose up -d
```

알람 웹훅은 `https` 이면서 공인 IP 로 해석되는 주소만 등록됩니다. 사내 수신처(내부 주소, `http`)를 쓰려면 `.env` 의 `ALERT_WEBHOOK_ALLOWED_HOSTS` 에 호스트 이름을 넣습니다. 이 값을 넣으면 목록의 호스트만 허용됩니다.

## 감사 로그

API 는 표준 출력에 JSON 로그를 한 줄씩 씁니다. `logger` 가 `audit` 인 줄이 감사 로그이며 `LOG_LEVEL` 과 무관하게 남습니다.

- 남기는 요청: 쓰기 요청(POST, PUT, PATCH, DELETE, 로그인 포함), 401, 403, 429 응답, 로그 조회와 내보내기(`/logs/*`, `/export/*`, 쿼리 문자열 포함)
- 필드: `user`(토큰의 계정, `api_key`, 로그인 시도 계정), `client_ip`, `method`, `path`, `route`, `target`(경로 변수), `query`, `status`, `duration_ms`, 그리고 줄 공통의 `timestamp`, `request_id`
- 요청 본문과 헤더는 남기지 않습니다(비밀번호, 토큰, 웹훅 자격이 들어 있을 수 있음)
- 중앙 수집(Loki 등)과 수집 중단 경보는 배포 환경에서 설정합니다. 프록시 뒤라면 `client_ip` 가 원래 IP 가 되도록 uvicorn `--forwarded-allow-ips` 에 프록시 주소를 지정합니다

## 문제 해결

| 증상 | 원인/해결 |
|------|----------|
| 401 Unauthorized | 토큰 누락/만료 — `/auth/login` 재발급, 또는 `X-API-Key` 헤더(.env `API_KEY` 설정 시) |
| 로그인 실패 | `.env` 의 `API_AUTH_USERNAME` / `API_AUTH_PASSWORD` 값으로 로그인했는지 확인 |
| 로그인이 429 `LOGIN_RATE_LIMITED` | 같은 IP 에서 실패가 `LOGIN_MAX_FAILURES`(기본 10)회를 넘음. `Retry-After` 초만큼 기다림. 프록시 뒤에서 모두가 함께 막히면 `--forwarded-allow-ips` 확인 |
| `/system/health` 가 `degraded` | `PROMETHEUS_URL` 이 맞는지, 서버에서 접근 가능한지 확인 |
| `/logs/*` 가 503 | `LOKI_URL` 미설정. `LOG_SCOPE_UNAVAILABLE` 이면 클러스터 발견 실패로 조회 범위를 못 정함, `.env` 에 `LOG_ALLOWED_CLUSTERS` 지정 |
| `/logs/*` 가 400 `LOG_QUERY_ONLY`, `UNKNOWN_CLUSTER` | 쿼리가 `{...}` 로 시작하지 않음(메트릭 쿼리 불가), 또는 허용하지 않은 클러스터 |
| 시계열 API 가 422 | `step` 은 숫자와 단위 하나(`30s`, `5m`, `1h`, `1d`, `1w`)만 허용 |
| `/alerts/*` 가 503 `ALERT_STORE_NOT_CONFIGURED` | `DATABASE_URL`(또는 compose 의 `APP_DB_*`) 미설정. 기동 로그에 `superuser, createrole, bypassrls` 문구가 있으면 특권 역할로 접속한 것이라 앱 전용 역할로 바꿈(위 「기존 DB 를 앱 전용 역할로 바꾸기」) |
| `docker-compose up` 이 변수 오류로 중단 | `.env` 의 `API_AUTH_*`, `JWT_SECRET_KEY`, `POSTGRES_*`, `APP_DB_*` 가 비어 있음 |
| 기동 때 `API_AUTH_PASSWORD: ...` 또는 `JWT_SECRET_KEY: ...` 오류로 종료 | 값이 비었거나 짧거나 예시값. 오류 문구의 생성 명령으로 새 값을 만들어 `.env` 에 넣음 |
| `/docs` 가 404 | 운영 모드. 로컬 개발이면 `.env` 에 `APP_ENV=dev` |
| 응답이 `not_implemented` | `/openstack/vms/{vm_id}/gpu-passthrough` 는 아직 미구현 |
