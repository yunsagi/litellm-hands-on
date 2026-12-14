# 04-1 · 04-2 실습 기록: AI Gateway 구조와 자동 테스트

- 날짜: 2026-12-14
- 환경: macOS (Apple Silicon), Docker 29.10.1, LiteLLM Proxy 1.106.1 (`docker.litellm.ai/berriai/litellm:v1.106.1`), pytest 9.2.0
- 원문: 위키독스 LiteLLM 실습서 04-1(Proxy 구조와 config.yaml), 04-2(Gateway 자동 테스트)
- 키: Anthropic만 사용. `.env`는 `../ch01-setup/.env`를 가리키는 링크
- 시각 자료: [`gateway.html`](gateway.html)을 브라우저로 열면 요청이 Proxy 단계를 지나는 모습, config.yaml 구역, 옵션 표를 볼 수 있음

## 책과 다르게 한 부분

| 항목 | 책 | 이 실습 |
|---|---|---|
| `fast` | `openai/gpt-6-luna` | `anthropic/claude-haiku-5-5` |
| `smart` | `anthropic/claude-sonnet-5-5` | 같음 |
| 세 번째 별칭 | `gemini` → `openrouter/google/gemini-3.8-flash` | `deep` → `anthropic/claude-opus-5-5` |
| 와일드카드 | `openrouter/*` | `anthropic/*` |
| 테스트 기본 별칭 | `fast,smart,gemini` | `fast,smart,deep` |
| 폴더 | `ch04-proxy-gateway/` | `ch03-proxy-gateway/` |
| pytest 설치 | `uv pip install pytest` | `requirements.in`에 추가하고 lock 재생성 (고정 파일과 설치 상태를 맞추기 위해) |

## 파일

| 파일 | 내용 |
|---|---|
| `config.yaml` | Gateway 설정. 별칭 `fast`/`smart`/`deep`, 실험용 `summary`, 와일드카드 `anthropic/*` |
| `test_gateway.py` | 클라이언트 관점에서 Gateway의 약속 다섯 가지를 검사 |
| `gateway.html` | 04-1 동작과 옵션을 시각화한 페이지 (측정값 그대로 사용) |

## 04-1. Proxy 구조와 config.yaml

### 요청 하나가 거치는 단계

인증 → 모델 그룹 찾기 → 배포 선택 → 형식 변환·호출 → 재시도 → 응답 정리(비용 계산)

### config.yaml의 세 구역

| 구역 | 역할 | 이 실습의 값 |
|---|---|---|
| `model_list` | 클라이언트에 보여 줄 별칭과 실제 연결 대상 | 별칭 4개 + 와일드카드 1개 |
| `litellm_settings` | 모든 요청에 적용할 SDK 기본값 (3장에서 호출마다 넘기던 것) | `drop_params: true`, `num_retries: 2`, `request_timeout: 60` |
| `general_settings` | Proxy 서버 자체 | `master_key: os.environ/LITELLM_MASTER_KEY` |

### 실행 결과

- 2장 컨테이너를 지우고 새 설정으로 실행 → **8초** 만에 준비 (책 17초)
- 시작 로그 `Set models:`에 `fast`, `smart`, `deep`, `anthropic/*`

### 별칭 호출 (질문: "안녕을 영어로 한 단어로.")

| 요청 model | 응답 model | 비용 헤더 | 시간 |
|---|---|---|---|
| `fast` | `fast` | $0.000051 | 1,696ms |
| `smart` | `smart` | $0.000466 | 1,114ms |
| `deep` | `deep` | $0.001872 | 1,614ms |
| `anthropic/claude-haiku-5-5` (와일드카드) | 그대로 | $0.000073 | 1,365ms |
| `anthropic/claude-nope-9` (와일드카드) | **404** Anthropic `not_found_error` | — | — |

- **응답의 model은 별칭 그대로.** 클라이언트는 뒤의 모델을 모름 → 설정만 바꿔 모델을 교체해도 애플리케이션 코드는 그대로
- 실제 연결은 `x-litellm-response-cost` 헤더의 비용 차이로 확인 가능

### 설정 변경은 재시작해야 반영

1. 실행 중에 `summary` 별칭 추가 → 컨테이너 안 파일은 바로 바뀜(볼륨 연결)
2. `/v1/models`에는 그대로 없음 → **Proxy는 시작할 때 설정을 한 번만 읽음**
3. `docker restart` 약 8초 (이 동안 요청 실패) → `summary` 등장

`summary`는 실험 흔적으로 `config.yaml`에 남겨 둠(주석에 "실험용").

### 실행 옵션 (`litellm --help`)

| 옵션 | 의미 |
|---|---|
| `--config` | 설정 파일 경로 |
| `--port`, `--host` | 받을 포트와 주소 (기본 4000, 0.0.0.0) |
| `--num_workers` | 워커 프로세스 수 |
| `--detailed_debug` | 요청·응답 상세 로그 (운영에서는 끄기) |
| `--reload` | **책에 없음.** 설정 파일이 바뀌면 다시 읽음. 개발용이고 `--num_workers>1`과 함께 못 씀 |

### 자원

요청 없을 때 메모리 527MiB, CPU 0.20% (재시작 직후라 책의 695MiB와 같은 조건은 아님)

### 새로 알게 된 것

1. **와일드카드는 양쪽으로 느슨함.** `/v1/models`에 LiteLLM이 알고 있는 Anthropic 모델 24개가 펼쳐지지만 실제로 쓸 수 있다는 보장은 없음. 반대로 목록에 없는 이름도 Anthropic까지 전달되어 Proxy의 400 대신 제공자의 404가 남. 운영에서는 별칭만 열어 두는 편이 안전
2. **`--reload` 옵션**이 있지만 개발용

## 04-2. Gateway 자동 테스트 (`test_gateway.py`)

### 확인하는 약속

| 테스트 | 약속 |
|---|---|
| `test_aliases_are_listed` | 등록한 별칭이 모두 `/v1/models`에 보인다 |
| `test_alias_answers[별칭]` | 별칭마다 실제로 답한다 ("7"이 들어 있는지만 확인) |
| `test_tool_calling[별칭]` | Gateway를 거쳐도 도구 호출이 된다 (`get_weather`, `city="서울"`) |
| `test_rejects_wrong_key` | 틀린 키는 거부한다 |
| `test_rejects_unknown_model` | 없는 모델은 거부한다 |

LLM 응답은 매번 달라서 문장 전체가 아니라 흔들리지 않는 부분(숫자, 함수 이름, 인자)만 확인한다.

### 실행 결과

| 실행 | 결과 |
|---|---|
| 첫 버전 (틀린 키에 `AuthenticationError`(401) 기대) | **8 passed, 1 failed** · `400 No connected db.` |
| 400과 401 모두 허용하도록 수정 | **9 passed in 5.01s** |
| `ALIASES=fast pytest -v test_gateway.py` | **5 passed in 1.89s** |

### 실패에서 배운 것: 틀린 키의 응답은 Gateway 상태에 따라 다름

| 상황 | 응답 |
|---|---|
| 키 없음 | 401 `No api key passed in.` (02-4) |
| 틀린 키, DB 없는 Proxy (4000) | **400** `No connected db.` |
| 틀린 키, DB 있는 Proxy (4001, quickstart) | **401** `Invalid proxy server token passed … Unable to find token…` |

Proxy는 마스터 키가 아닌 키를 가상 키로 보고 DB에서 찾는다. DB가 없으면 "DB가 없다"(400), 있으면 "그런 키는 없다"(401).
책은 "7장에서 DB를 연결하면 401로 바뀐다"고 했는데, 02-3에서 띄운 quickstart(DB 포함)로 **미리 확인함**.
상태 코드 하나에 기대는 클라이언트 코드는 이런 차이에 깨지기 쉽다.

### 관찰

- 책은 72초와 11초로 들쭉날쭉했지만(OpenRouter 경유 Gemini), Anthropic만 쓴 이 실습은 5초 안팎으로 안정적
- 03-2의 SDK에서는 `mcp` 패키지가 없어 도구 호출이 실패했지만, Proxy의 공식 Docker 이미지에는 이미 들어 있어 문제없음
- 테스트는 어느 제공자가 답했는지 묻지 않으므로, 별칭 뒤의 모델을 바꿔도 테스트는 그대로 쓸 수 있음

## 정리

- Proxy는 인증, 별칭 해석, 형식 변환, 재시도, 비용 기록을 한곳에서 처리하는 Gateway
- `config.yaml`은 `model_list` / `litellm_settings` / `general_settings` 세 구역. 바꾸면 재시작
- 별칭은 뒤의 모델을 감추고, 테스트는 그 별칭이 지키는 약속만 확인한다 → 모델을 바꿔도 앱 코드와 테스트는 그대로
- 거부 방식(400/401/404)은 Gateway 상태와 설정(DB, 와일드카드)에 따라 달라진다

## 실행 중인 컨테이너

- `litellm-proxy` (4000): 이 폴더의 `config.yaml`
- `litellm-quickstart-*` (4001): DB 포함 구성 (02-3)
