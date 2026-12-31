# Fateweave

Remote MCP server for marriage saju and couple compatibility reports.
결혼 사주 및 커플 궁합 리포트를 제공하는 원격 MCP 서버.

## Dev / 개발

```bash
uv sync                      # install deps / 의존성 설치
cp .env.example .env         # fill in values / 값 채우기
uv run pytest -q             # tests / 테스트
uv run ruff check .          # lint
uv run uvicorn fateweave.api:app --reload   # run app / 앱 실행
```

Env vars / 환경변수: `FATEWEAVE_DATABASE_URL`, `FATEWEAVE_MCP_KEY`, `FATEWEAVE_PUBLIC_HOST`.

## 계산 정책 manse-v2 / Calculation policy

- KST 표준 자오선 135°E. 출생지 경도 보정 `KST + (경도 − 135) × 4분` (서울 126.9784°E = −32.09분). 균시차는 적용하지 않는다(지방평균태양시).
- 야자시 분리 (`yaja_si_separated=True`): 23:00–24:00(보정 시각)은 당일 일주.
- 예: 1990-01-01 09:00 서울 → 08:27:55 → **壬辰시**. 서울의 辰/巳 경계는 09:32:05 KST(09:35 → 癸巳). korean-saju README 예제의 癸巳는 보정 전 값이다(라이브러리 0.3.0 코드는 보정을 적용함).
- **시주 경계 근접 (manse-v2):** 출생 시각을 알아도 입력 시각 ±15분 안에서 시주(자시 근처면 일주)가 바뀌면 `PARTIAL` + `HOUR_BOUNDARY_NEAR` 경고(경계까지 남은 분) + 대안 명식을 낸다. 기록된 출생 시각은 반올림된 경우가 많기 때문이다. 예: 서울 09:35 입력은 辰/巳 경계(09:32:05)에서 3분 → 壬辰이 대안.
- 출생시간 미상: `hour_pillar = null`이며 임의 시각을 확정 결과로 저장하지 않는다. 그 날짜 전체를 검토해 자정·절기 경계로 연·월·일주가 달라질 수 있으면 `PARTIAL` + 대안 명식 + `BOUNDARY_REVIEW_REQUIRED` 경고를 낸다.
- 독립 검증 근거와 출처: `tests/fixtures/verified_manse_cases.json`.

## 해석 규칙 rules-v6 / Interpretation rules

- 근거(evidence)의 `operands`는 한자(검증·ID용), `text_ko`는 한글. claim의 `computed_values`는 한자·한글 표기 모두 허용.
- 개인: 사주 네 기둥·십성·지장간·12운성(화토동법), 배우자궁·배우자성(남 재성, 여 관성), 표면/지장간 오행, 신강약 2개 관법(korean-saju 10점제 — 시 미상이면 아는 8점을 10점으로 환산; Fateweave `rooted_seasonal_v1` — 월령 왕상휴수사 30, 일지 통근 15, 연·시지 통근 각 10, 비겁·인성 천간 각 10, 지장간 본기 1.0·중기 0.6·여기 0.3, 인성 뿌리 ×0.8)과 종합 판정(판정이 갈리면 `divergent`, 억부·시기 단서는 통근·월령 판정을 따름), 외격 16종 판정(`SPECIAL_STRUCTURE`, 성립 없음 = 정격), 억부·조후 용신 *후보*, 지지 합충형파해·원진·귀문, 천간합충, 신살(도화·역마·화개·홍염·천을귀인·양인·고신·과숙·백호·괴강·고란·음양차착), 공망, 격국.
- 결혼 시기(`domain/timing/`, timing-score-v1): `DAEWOON_FLOW`(대운별 십성·원국 관계·단서), `YEAR_TIMING`(연도별 단서·주의·신호 점수·순위), `MONTH_TIMING`(상위 3개 연도의 월별 단서), `LIFE_TIMING`(20~50세 대운별 신호 상위 3개 연도). 단서는 배우자성, 일간합, 배우자궁 육합·삼합, 도화·홍염, 대운 배우자성, 세운-대운 합 등 전통 규칙에 이름을 붙인 것이며 예측이 아니다. 신호 점수 = 핵심 단서 +2, 보조 단서 +1, 배우자궁 충 −2, 그 밖의 주의(형·원진·경쟁 십성·세운-대운 충) −1. 순위는 이 점수 순서일 뿐 가능성이 아니다.
- 커플: 일간 오행 관계, 서로의 배우자성 여부, 오행 보완, `COUPLE_TIMING`(연도별 두 사람 신호·단서와 공통 후보 여부), 대운 겹침. 공통 유리 시기(`COUPLE_TIMING_OVERLAP`, `COUPLE_LIFE_TIMING`)는 두 사람 모두 핵심 단서가 있고 어느 쪽에도 배우자궁 충이 없는 해만 후보로 삼고, 낮은 쪽 신호 순으로 정렬한다(평균 아님). 후보가 없으면 없다고 반환하고 억지로 고르지 않는다.
- 궁합 지수(`domain/compatibility/`, `domain/assessments.py`, compat-score-v1): 커플 `prepare_analysis` 응답의 `assessments.compatibility`와 근거 `COMPAT_SCORE`·`COMPAT_COMPONENT`. 지수 = 0.20·일간 관계 + 0.35·배우자궁 + 0.30·오행 보완 + 0.15·전체 명식 조화(0~100, `score_type: interpretive_index`), 등급 85↑ 매우 조화 / 70~84 조화 / 55~69 보통 / 40~54 노력 필요 / 40 미만 긴장 큼. 규칙표·가중치는 Fateweave 설계 가설이며 실제 관계 결과로 보정한 값이 아니고 확률도 아니다. 시 미상은 0점이 아니라 `REDUCED_SCOPE`/`PARTIAL`, 대안 명식이 있으면 `score_range`. `assessments.timing_overlap`·`life_overlap`은 공통 후보 연도와 그 근거 ID. 사용한 정책 버전은 `scoring_versions`(compat_score, timing_score)로 스냅샷과 리포트에 기록된다.
- 종합 사주(`domain/general.py`, mode `general`): 결혼 리포트와 별도로 분석·저장한다(profile 1개). 섹션은 핵심 요약, 타고난 성향과 기질, 직업과 적성, 재물운, 건강 체질, 인간관계와 가족, 연애와 결혼(성향·매력·맞는 배우자·인연이 강해지는 10년 구간, 결혼 시기 연도는 결혼 리포트에서), 대운으로 본 인생 흐름, 올해와 가까운 몇 년 (성향·직업·관계는 최소 1,000자). 근거는 개인 규칙에서 결혼 시기 규칙을 뺀 것에 `TEN_GOD_DISTRIBUTION`(십성 무리별 겉·속 분포와 강약, 시 미상이면 기준을 5/7로 환산하고 '확인 불가'), `PALACES`(궁위), `KINSHIP`(성별 육친), `APTITUDE_CUES`(외격 → 격국+가장 강한 기운 → 가장 강한 기운 순의 전통 직업 분류), `LUCK_FLOW`·`YEAR_FLOW`(점수·순위 없는 흐름)를 더한다. 검증은 이 근거들의 인용, `caveats`(`MISSING_CAVEATS`), 건강 섹션의 진단 아님 문장(`HEALTH_DISCLAIMER_MISSING`)과 병명·약 표현(`HEALTH_MEDICAL_CLAIM`)을 본다.
- 신년운세(`domain/yearly.py`, mode `yearly`, year-luck-v1): 볼 연도(`target_year`, 올해−1~올해+5, 생략하면 10~12월엔 다음 해)를 정해 한 사람의 한 해를 본다. 달은 실제 절입 날짜로 나눈 12개월에 앞선 1월(전년도 기운)을 더한 13줄이고, 한 해와 달마다 재물·일·건강·연애를 기회(건강은 안정)·보통·주의로 표시한다(`YEAR_LUCK`, `MONTH_LUCK`, `assessments.year_luck`). 규칙표와 기준값은 설계 문서(`docs/superpowers/specs/2026-12-31-yearly-fortune-report-design.md` §5)에 있는 Fateweave 설계 가설이며 실제 결과로 보정한 값도 확률도 아니다. `SAMJAE`는 띠로 보는 삼재. 검증(`domain/month_marks.py`)은 본문이 서버 표시와 다르면 `MONTH_MARK_MISMATCH`, 열두 달 중 빠진 달이 있으면 `MONTHS_MISSING`으로 거절한다(문장 단위 최선 검사). 저장된 Markdown에는 서버가 월별 표를 붙인다.
- 고민 질문 답변(`domain/question.py`, mode `question`): 여덟 주제(`topic`)의 고민에 짧은 답(한 줄 답, 이유, 반대로 볼 점, 스스로 확인할 것)을 쓰고 저장한다. 저장된 리포트의 `report_id`를 주면 그 사람의 저장된 생년월일을 다시 쓰고, 두 사람 리포트에서는 `person`(A·B)으로 고른다. 새 해석 규칙은 없고 기존 근거를 주제에 맞게 고른다. 시기 주제는 묻는 날이 든 달부터 12개월만 준다(`assessments.month_luck`, year-luck-v1). 검증은 주제별 필수 인용, `MONTH_MARK_MISMATCH`(궁합은 `SCORE_MISMATCH`, `TIMING_NOT_CANDIDATE`), 한 줄 답의 단정 표현(`VERDICT_STATED`)을 본다. 설계: `docs/superpowers/specs/2026-12-31-question-answer-design.md`.
- 쉬운 말(`domain/plain.py`, rules-v6, 모든 리포트): 용어별 쉬운 풀이(`writing_guide.plain_terms`)를 내려주고, 섹션 300자당 명리 용어 1개를 넘으면 `JARGON_HEAVY`, 한자 1% 초과면 `HANJA_HEAVY`로 거절한다. 일상어와 겹치는 용어(인성, 지지, 관대 등)는 세지 않고, 결혼 리포트의 근거 설명 섹션은 용어 검사에서 뺀다. rules-v5 이하로 준비된 분석은 기존 규칙(한자 5%)으로 검증한다.
- 리포트(`domain/guide.py`): 섹션별 다룰 내용과 최소 분량을 `prepare_analysis` 응답의 `writing_guide`로 내려주고, 검증에서 `SECTION_TOO_SHORT`·`HANJA_HEAVY`(섹션 한자 5% 초과)·timing claim 누락을 거절한다. 커플은 `COMPAT_SCORE` 인용 claim이 필요하고, 본문의 궁합 지수·영역 점수가 서버 값과 다르면 `SCORE_MISMATCH`, 공통 유리 시기·최적의 해로 쓴 연도가 공통 후보가 아니면 `TIMING_NOT_CANDIDATE`로 거절한다(문장 단위 최선 검사). rules-v1로 준비된 분석은 기존 8개(커플 6개) 섹션 규칙을 그대로 쓴다.
- 신살표는 학파별 이견이 있는 경우 한국 만세력 앱에서 흔한 쪽을 쓰고 assumptions에 이견을 적는다 (예: 홍염 乙→午, 괴강에서 戊辰 제외). korean-saju 0.3.0의 신살 모듈은 원진·귀문을 같은 표로 계산하는 문제가 있어 쓰지 않는다.

## Running integration tests

Storage tests need a disposable PostgreSQL. They read `TEST_DATABASE_URL` only (never `FATEWEAVE_DATABASE_URL`) and skip when it is unset. Each session creates and drops its own `fateweave_test_<random>` database via Alembic.

```bash
docker run -d --rm --name fateweave-test-pg -e POSTGRES_PASSWORD=test \
  -p 127.0.0.1:55432:5432 postgres:16-alpine
export TEST_DATABASE_URL=postgresql+asyncpg://postgres:test@127.0.0.1:55432/postgres
uv run pytest tests/integration -v
docker stop fateweave-test-pg
```

Migrations: `FATEWEAVE_DATABASE_URL=postgresql+asyncpg://... uv run alembic upgrade head` (or `alembic -x url=...`).
URL precedence: a programmatic `config.attributes["url"]` (tests), then `-x url=...`, then `FATEWEAVE_DATABASE_URL`.
An explicit `-x url` always wins over an exported `FATEWEAVE_DATABASE_URL`, so `alembic -x url=<scratch> downgrade base`
never touches the database in your environment.

## Deployment (existing OCI VM) / 배포

Files live in `deploy/`; live acceptance checks are in `scripts/acceptance.md`. Fateweave runs as one
container (`fateweave-api`, compose project `fateweave`) next to existing services. It uses the
existing PostgreSQL instance (no Postgres service in compose) and publishes only `127.0.0.1:8080`.
**On the current VM, TLS is terminated by flight-friend's Caddy container**, which proxies
`fateweave.flight-friend.com` to `fateweave-api:8080`; compose joins `fateweave-api` to Caddy's
`my-flight-friend_frontend` network (`edge`, external; override with `FATEWEAVE_EDGE_NETWORK`).
Never attach it by hand with `docker network connect`: a manual attachment is lost whenever the
container is recreated (every deploy), and Caddy then answers 502. After a restart `deploy.sh`
reloads Caddy (`FATEWEAVE_EDGE_PROXY`, default `my-flight-friend-caddy-1`) and checks
`https://$FATEWEAVE_PUBLIC_HOST/healthz` through it. The Caddy site block's source of truth is
`deploy/caddy-fateweave.caddy` (copy it into `~/my-flight-friend/Caddyfile`); the Nginx vhost in
`deploy/` is the alternative for a host-level Nginx.

> **Claude connector authentication — the secret key is in the URL path.** The connector URL is
> `https://fateweave.flight-friend.com/mcp/<FATEWEAVE_MCP_KEY>` because Claude custom connectors
> cannot send the `X-Fateweave-Key` header. The key-in-path route must stay, the edge proxy must
> forward `/mcp/<key>`, and every deploy checks that URL end to end (MCP `initialize` must answer
> 200). Never put the key or the connector URL in code, logs, PRs or chat; read it on the VM with
> `sudo grep '^FATEWEAVE_MCP_KEY=' /etc/fateweave/fateweave.env | cut -d= -f2-`. See `CLAUDE.md`.

1. **Database (DBA, once):** `psql -X -v ON_ERROR_STOP=1 -v owner_pw=... -v app_pw=... -d postgres -f deploy/postgres-init.sql`
   creates `fateweave_owner` (migrations + admin purge) and `fateweave_app` (runtime, DML only; no DELETE,
   and no UPDATE on `report_versions`/`alternative_interpretations`). Run it again after the first migration.
   The immutability triggers can be bypassed by any role that can `SET fateweave.maintenance`, so the missing
   UPDATE/DELETE grants are what protect report records from the app role.
2. **Secrets:** create `/etc/fateweave/fateweave.env` (root:root, mode 600, never committed) with the names in
   `.env.example`. `FATEWEAVE_DATABASE_URL` uses the `fateweave_app` role; if PostgreSQL is on the VM host use
   `host.docker.internal` as its host (compose maps it with `host-gateway`). Set `FATEWEAVE_ENV_FILE` to use another path.
   Do not paste `docker compose config` output anywhere: it inlines the env file. Validate with `config -q`.
3. **Build and migrate** (migrations use the owner URL, passed from your shell environment, not argv):
   ```bash
   export FATEWEAVE_DATABASE_URL='postgresql+asyncpg://fateweave_owner:...@host.docker.internal:5432/fateweave'
   docker compose -p fateweave -f deploy/compose.fateweave.yaml build
   docker compose -p fateweave -f deploy/compose.fateweave.yaml run --rm -e FATEWEAVE_DATABASE_URL fateweave-api alembic upgrade head
   unset FATEWEAVE_DATABASE_URL
   docker compose -p fateweave -f deploy/compose.fateweave.yaml up -d
   ```
4. **Nginx:** render `deploy/nginx-fateweave.conf` with `envsubst '${FATEWEAVE_PUBLIC_HOST}'`, set real certificate paths
   (reuse an existing cert only if its SANs cover the host), `nginx -t && nginx -s reload`. The vhost logs without
   request headers, proxies exactly `/mcp` and `/healthz` (no `/mcp/` redirect), and 404s everything else. uvicorn trusts `X-Forwarded-*` only from
   `FATEWEAVE_FORWARDED_ALLOW_IPS` (compose sets the Docker bridge range; default outside Docker is `127.0.0.1`).
5. **Data retention:** report and profile data are kept until deleted via the admin CLI. `prepare_analysis`
   stores the birth input immediately, so a PREPARED (or VALIDATION_FAILED) run that is never finalized keeps its
   participants' birth data until you purge it. Run the CLI with the owner role (`ADMIN` below stands for
   `docker compose -p fateweave -f deploy/compose.fateweave.yaml run --rm -e FATEWEAVE_DATABASE_URL fateweave-api python -m fateweave.admin`):
   1. `ADMIN list-profiles [--limit N]` prints `id  alias  created_at  runs=N`, newest first (no birth data).
   2. `ADMIN purge-profile --profile-id UUID` (dry run: impact counts and any co-participant that would be orphaned),
      then add `--confirm`. Every run naming the profile (couples included) and those runs' reports and
      alternatives are deleted. Co-participant profiles left with no remaining runs are reported as "orphaned" and
      kept; add `--include-orphans` to purge them in the same transaction.
   3. To delete everything behind one report: `ADMIN purge-report --report-id UUID [--confirm] [--include-orphans]`
      resolves the report's run to its participant profiles and purges each of them (dry run without `--confirm`).
      A question answer points at the same person as the report it was asked from, so purging either one deletes
      that person and all of their reports and answers.
   Each purge writes a JSON audit line (`fateweave.audit`: action, ids, counts, timestamp; no birth data or aliases).
   **Clients without custom headers:** Claude custom connectors take only a URL (or OAuth), so `/mcp/<key>` (the same
   `FATEWEAVE_MCP_KEY` as the last path segment) is accepted as well; a wrong key there is a plain `404`. The URL is then
   the secret: keep it out of chats and tickets, and keep request paths out of proxy access logs (the Nginx vhost turns
   the access log off for that location; the Caddy site block has no `log` directive). The key is still never accepted
   from the query string. The edge proxy must forward `^/mcp/[A-Za-z0-9_-]{32,128}$` as well as `/mcp`.
6. **Backups:** `deploy/backup.sh` (needs `BACKUP_DIR`, optional `KEEP_DAYS`, default 14; credentials via `PGPASSFILE`/env)
   writes a `600` custom-format dump. It is not installed in cron; suggested daily entry:
   `15 3 * * * BACKUP_DIR=/var/backups/fateweave PGHOST=127.0.0.1 PGUSER=fateweave_owner PGPASSFILE=/etc/fateweave/pgpass /opt/fateweave/deploy/backup.sh`.
   Verify dumps with `deploy/restore-check.sh <dump>` (restores into a disposable DB, prints row counts only, drops it).
   `restore-check.sh` creates and drops a database, so run it as a role with CREATEDB (a DBA role or superuser),
   not `fateweave_owner` (which has no CREATEDB).
   **Encryption at rest** relies on OCI block-volume encryption (database files and dumps on the VM); Fateweave adds no
   column-level encryption. Copy backups off-host only to encrypted storage (e.g. an encrypted OCI Object Storage bucket
   or an encrypted volume), never to unencrypted media.
7. **MCP key rotation:** generate a new key, e.g. `python3 -c 'import secrets; print(secrets.token_urlsafe(32))'`
   (never put the key itself on a command line or in shell history); edit `/etc/fateweave/fateweave.env` (as root, keep mode
   600) and replace the `FATEWEAVE_MCP_KEY=` value; restart so the container reads the env file again:
   `docker compose -p fateweave -f deploy/compose.fateweave.yaml up -d --force-recreate`; then update the
   connector URL (`https://<host>/mcp/<key>`) or the `X-Fateweave-Key` header value in the client settings. The old key
   stops working as soon as the container is recreated; check with the no-key/old-key `401` and new-key `tools/list` items in `scripts/acceptance.md`.
8. **Rollback:** app only: `git checkout <previous-tag>`, rebuild and `up -d`. Failed deploy: `docker compose -p fateweave -f deploy/compose.fateweave.yaml down`
   (other services are untouched; remove the Nginx vhost and reload to unpublish). Schema: migrations are forward-compatible
   in 0001; to revert a bad migration, restore the pre-deploy dump (take `backup.sh` before every migration) rather than
   running `alembic downgrade` on live data.

## CI/CD

- **CI** (`.github/workflows/ci.yml`, every push and PR): `ruff check`, shellcheck on `deploy/*.sh`,
  unit tests, integration tests against a PostgreSQL 16 service container (`TEST_DATABASE_URL`),
  Docker image build + import smoke test, and `compose config -q` with a dummy env file.
- **CD** (`.github/workflows/deploy.yml`): after CI succeeds on a push to `master`, or by hand
  (Actions → Deploy → Run workflow, optional commit sha). It SSHes to the VM and runs
  `sudo /opt/fateweave/deploy/deploy.sh <sha>`, which refuses commits not on `origin/master`, builds,
  takes a backup, migrates with the owner URL, restarts, waits for a healthy container, and rebuilds
  the previous commit if the health check fails (schema is not rolled back).
- **One-time setup:**
  1. VM: the repo checked out at `/opt/fateweave` (a read-only deploy key if the repo is private); a
     deploy user allowed `sudo /opt/fateweave/deploy/deploy.sh *` without a password;
     `/etc/fateweave/deploy.env` (root, mode 600) with the owner `FATEWEAVE_DATABASE_URL` and the
     backup variables (`BACKUP_DIR`, `PGHOST`, `PGUSER`, `PGPASSFILE`). See the header of `deploy/deploy.sh`.
  2. GitHub: an environment named `production` (add required reviewers to approve each deploy) with
     secrets `OCI_SSH_HOST`, `OCI_SSH_USER`, `OCI_SSH_KEY`, `OCI_SSH_KNOWN_HOSTS`
     (`ssh-keyscan -t ed25519 <host>`, verified once by hand). Until they exist the deploy job is
     skipped with a notice.

## ChatGPT handoff

Reports are generated and saved from a Claude chat through the remote MCP connector. To continue in ChatGPT (or any other assistant), call `get_report` with `format='markdown'` and paste the whole Markdown into the other chat, then ask follow-up questions about it. The Markdown carries `report_id`/`version`, the rule/manse versions, the `structured_fact_validation` scope badge and an evidence appendix, so every cited evidence ID can be looked up in the same document. Only structured computed claims are machine-checked; interpretations are traditional myeongri readings, not verified probabilities. Pasting a report shares it with that service, so do it only for reports you are comfortable sharing. The manual end-to-end checklist (real Claude chat plus ChatGPT handoff) is section C of `scripts/acceptance.md` and is pending manual (R4).
