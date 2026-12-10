# DeReel 에이전트 작업 가이드

DeReel은 크롤링 기반 재고·가격 감시 및 Telegram 알림 시스템입니다.
이 문서는 프로젝트에서 작업하는 모든 AI 코딩 에이전트의 공통 기준입니다.

---

## 1. 기술 스택 및 실행 환경

* **언어 / 런타임:** Python 3.13+
* **패키지 매니저:** `uv` (`uv.lock` 기반 의존성 고정)
* **주요 라이브러리:** `httpx`, `beautifulsoup4`, `playwright`, `pydantic` v2, `pydantic-settings`, `python-telegram-bot`, `loguru`, `pyyaml`
* **품질·테스트 도구:** `pytest`, `pytest-asyncio` (`asyncio_mode = "auto"`), `respx`, `ruff`, `mypy` (`strict = true`)
* **CI/CD:** GitHub Actions
  * [`.github/workflows/crawl.yml`](.github/workflows/crawl.yml): 매시간 크롤러 실행 및 `data/` 상태 파일 자동 커밋 (`[skip ci]`)
  * [`.github/workflows/ci.yml`](.github/workflows/ci.yml): `main` 브랜치 PR/Push 시 `ruff`, `mypy`, `pytest` 실행

---

## 2. 프로젝트 구조 및 아키텍처

```text
dereel/
├── run.py                  # 엔트리포인트, config/*.yaml 순회, CRAWLER_REGISTRY, interval_hours 제어
├── core/
│   ├── base_crawler.py     # BaseCrawler, StockCrawler(ABC), PriceCrawler(ABC)
│   ├── comparator.py       # 재고/가격 변동 비교, URL 스코프 상태 관리, 알림 조건 판별
│   ├── alert_history.py    # 24시간 중복 알림 쿨다운 (추가 가격 하락 시 우회)
│   ├── notifier.py         # Telegram 발송 (성공 여부 bool 반환, 4096자 제한 처리)
│   ├── base_storage.py     # Storage 추상 인터페이스
│   ├── storage.py          # JsonStorage 구현체 (data/*.json)
│   └── settings.py         # Pydantic Settings (SecretStr + get_settings() 지연 로드)
├── crawlers/
│   ├── apple_refurb.py     # StockCrawler — Apple 공식 리퍼비시 (Playwright + Bootstrap JSON)
│   ├── apple_tv.py         # PriceCrawler — Apple TV 한국 스토어 영화 구매가 (UTS v3 API)
│   ├── steam.py            # PriceCrawler — Steam App / Package / Bundle
│   ├── gog.py              # PriceCrawler — GOG REST API
│   └── epic.py             # PriceCrawler — Epic 무료 게임 프로모션 (전체 / watchlist)
└── models/
    ├── stock_result.py     # StockResult 모델
    └── price_result.py     # PriceResult 모델
config/
├── games.yaml              # Steam, GOG, Epic 감시 대상
├── movies.yaml             # Apple TV 감시 대상
├── stock.yaml              # Apple 리퍼비시 감시 대상
└── shopping.yaml           # Amazon, 쿠팡 (예정 / 비활성)
data/                       # 런타임 상태·알림·스케줄 JSON (GHA 봇 자동 관리)
tests/
├── core/                   # core 모듈 및 run.py 단위 테스트
├── crawlers/               # 사이트별 크롤러 단위 테스트 (Mock 기반)
└── scripts/                # 보조 유틸리티 스크립트 (find_gog_product_ids.py 등)
```

### 핵심 동작 흐름
1. [`dereel/run.py`](dereel/run.py)가 `config/*.yaml`(또는 `--config`로 지정된 파일)을 로드해 `enabled: true`이고 `interval_hours`가 경과한 타겟을 실행합니다.
2. `CRAWLER_REGISTRY`에서 크롤러를 생성해 타입별로 분기합니다.
   * `type: stock` → `StockCrawler.fetch(url)` → `Comparator.compare_stock(..., state_scope=url)`
   * `type: price` → `PriceCrawler.fetch_products(products, currency)` → `Comparator.compare_price(..., formatter=crawler.format_message)`
3. 알림 발송 조건이 충족되면 `AlertHistory.can_alert()` 확인 후 `Notifier.send()`를 호출하며, **실제 발송에 성공하고 `dry_run=False`인 경우에만** `AlertHistory.record()`에 기록합니다.

---

## 3. 개발 및 검증 명령어

모든 Python 명령은 `uv run`을 통해 실행합니다.

| 작업 | 명령어 | 비고 |
|---|---|---|
| 의존성 설치 | `uv sync` | 필요 시 `uv run playwright install chromium --with-deps` |
| 전체 테스트 | `uv run pytest -v` | `.env` 없이 동작해야 함 (Mock/tmp_path 사용) |
| 특정 테스트 | `uv run pytest <test_file_path> -v` | 예: `tests/crawlers/test_steam.py` |
| 린트 검사 | `uv run ruff check dereel/ tests/` | `pyproject.toml` 기준 (line-length 100) |
| 린트 자동 수정 | `uv run ruff check --fix dereel/ tests/` | 스타일/import 정리 |
| 타입 체크 | `uv run mypy dereel/` | `strict = true` (`tests/` 제외), 캐시 이상 시 `--no-incremental` |
| 전체 크롤러 실행 | `uv run python -m dereel.run` | `.env` 또는 `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` 필요 |
| 특정 설정 실행 | `uv run python -m dereel.run --config config/games.yaml` | 테스트 시 YAML 내 `dry_run: true` 권장 |

---

## 4. 코드·설정 작업 규칙

### 크롤러 추가 / 수정
1. `dereel/crawlers/{site_name}.py`에 `StockCrawler` 또는 `PriceCrawler`를 상속한 클래스를 구현하고 `site_name` 클래스 변수를 설정합니다.
2. [`dereel/run.py`](dereel/run.py)의 `CRAWLER_REGISTRY`에 등록하고 도메인에 맞는 `config/*.yaml`에 타겟을 추가합니다.
3. `tests/crawlers/test_{site_name}.py`에 Mock 기반 단위 테스트(파싱 성공/실패, `format_message`, `site_name`)를 작성합니다.
4. 변경 사항에 따라 [`README.md`](README.md) 및 `docs/` 관련 문서(`TARGETS_GUIDE.md`, `HOW_TO_ADD_CRAWLER.md`, `FEATURES.md`, `CHANGELOG.md`)를 함께 갱신합니다.

### 설정 및 상태 파일
* 감시 대상 추가·수정 시 `config/*.yaml`만 편집합니다.
* `data/*.json`은 GitHub Actions가 매시간 자동 갱신·커밋하므로 특별한 복구 목적이 없는 한 수동 편집하지 않습니다.
* `config/stock.yaml`처럼 동일 `site`에 여러 URL이 있는 재고 크롤러는 `Comparator.compare_stock(..., state_scope=url)`로 URL별 상태가 격리됩니다.

### 보안 규칙
* `.env` 파일, Bot Token, Chat ID 등 민감 정보는 절대 커밋하거나 로그에 평문 출력하지 않습니다.
* 환경변수는 [`dereel/core/settings.py`](dereel/core/settings.py)의 `get_settings()`를 통해 지연 로드하며, 토큰 필드는 `SecretStr`을 유지합니다.
* CI/운영 환경 시크릿은 GitHub Secrets(`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`)로 관리합니다.

---

## 5. 에이전트 작업 권한 및 Git 규칙

* **로컬 파일 작업:** 프로젝트 내 로컬 파일 생성·수정·삭제 및 `mkdir` 명령은 별도 승인 없이 진행할 수 있습니다.
* **읽기 전용 제한 명령:** `git` 쓰기 명령(`git commit`, `git push`, `git reset`, `git checkout` 등) 및 패키지 설치·변경 명령(`uv add`, `uv remove`, `pip install` 등)은 **읽기 전용만 허용**됩니다. 실행이 필요한 경우 반드시 사용자 승인을 얻거나 사용자가 직접 실행하도록 안내합니다.
* **커밋 메시지 제안:** 에이전트가 직접 커밋하지 않으며, 작업 완료 후 [Conventional Commits](https://www.conventionalcommits.org/) 형식(`{type}({scope}): {subject}`)으로 커밋 메시지를 제안합니다. `Co-Authored-By` 트레일러는 작성하지 않습니다.

---

## 6. 참고 문서 및 우선순위

* [제품 요구사항 (PRD.md)](docs/PRD.md) | [아키텍처 (ARCHITECTURE.md)](docs/ARCHITECTURE.md) | [데이터 스키마 (DATA_SCHEMA.md)](docs/DATA_SCHEMA.md)
* [타겟 설정 가이드 (TARGETS_GUIDE.md)](docs/TARGETS_GUIDE.md) | [크롤러 추가 가이드 (HOW_TO_ADD_CRAWLER.md)](docs/HOW_TO_ADD_CRAWLER.md)
* [코드 컨벤션 (CONVENTIONS.md)](docs/CONVENTIONS.md) | [운영 런북 (RUNBOOK.md)](docs/RUNBOOK.md) | [배포 가이드 (DEPLOYMENT.md)](docs/DEPLOYMENT.md)

> **주의:** `docs/` 내 일부 설계 문서(`PRD.md`, `ARCHITECTURE.md`, `FEATURES.md` 등)에는 초기 v0.1.0 설계 내용이나 Phase 2+ 계획이 포함되어 있습니다. 실제 동작과 차이가 있을 때는 **현재 코드(`dereel/`, `config/`, `pyproject.toml`)를 기준으로 우선 판단**합니다.
