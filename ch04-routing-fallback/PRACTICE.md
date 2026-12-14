# 06장 실습 기록: 라우팅, 재시도·타임아웃·Fallback, 쿨다운, 난이도 라우터

- 날짜: 2026-12-14
- 환경: macOS (Apple Silicon), Docker 29.10.1, LiteLLM Proxy 1.106.1, FastAPI 0.168.0
- 원문: 위키독스 LiteLLM 실습서 06-1(Router와 분산 전략), 06-2(Retry·Timeout·Fallback), 06-3(429·500 재현과 쿨다운), 06-4(질문 내용으로 그룹 고르기)
- 모델: 06-1~06-3은 진짜 모델 대신 **Mock 서버**만 사용 → API 비용 없음. 06-4는 Anthropic 실제 호출(약 $0.09)
- `.env`는 `../ch01-setup/.env`를 가리키는 링크 (마스터 키만 사용)

## 구성

```
route_experiment.py ─┐
fallback_experiment.py ─┼─▶ litellm-router (Proxy, :4002) ─▶ mock_llm.py (:8901, 127.0.0.1)
experiments.py ─┘        config.*.yaml을 바꿔 가며 재시작       host.docker.internal로 접근
```

- 04장 Gateway(:4000)는 그대로 두고 실험용 Proxy를 4002번에 따로 띄움
- Mock 서버는 `127.0.0.1`에만 열어 같은 네트워크의 다른 기기에서 접근 불가

```bash
uvicorn mock_llm:app --host 127.0.0.1 --port 8901
docker run -d --name litellm-router -v "$(pwd)/config.shuffle.yaml:/app/config.yaml" \
  --env-file .env -e MOCK_API_BASE=http://host.docker.internal:8901/v1 \
  -p 4002:4000 docker.litellm.ai/berriai/litellm:v1.106.1 --config /app/config.yaml
```

## 파일

| 파일 | 내용 |
|---|---|
| `mock_llm.py` | 모델 이름으로 동작을 정하는 가짜 OpenAI 호환 서버. `/stats`, `/reset` |
| `route_experiment.py` | 그룹에 N회 × R번 요청하고 Mock 카운터로 분산 비율 측정 (06-1) |
| `fallback_experiment.py` | 그룹별 1회 요청, 시간·헤더·Mock 호출 수 출력 (06-2) |
| `experiments.py` | `retry`(429·500 재현), `cooldown`(쿨다운 관찰) (06-3) |
| `config.shuffle.yaml` | simple-shuffle + 가중치 3:1 |
| `config.latency.yaml` | latency-based-routing |
| `config.latency-buffer.yaml` | latency-based + `lowest_latency_buffer: 10` (책에 없음) |
| `config.fallback.yaml` | 재시도 2회 + Fallback (`limited` 그룹은 책 표 재현용으로 추가) |
| `config.retry-policy.yaml` | 위 설정 + 오류 유형별 `retry_policy` |
| `config.cooldown.yaml` | `always-429`, `always-500`, `mixed` + `allowed_fails`/`cooldown_time` |
| `config.auto.yaml` | 내장 난이도 라우터 `auto` → `fast`/`smart`/`deep` (06-4) |
| `complexity_probe.py` | 12문항 × 한국어·영어를 `auto`와 `smart`로 보내 판정·비용 비교 (06-4) |
| `complexity_probe.json` | 위 실행 결과 (질문별 판정·점수·모델·출력 토큰·비용. 응답 본문은 저장 안 함) |

### Mock 서버 동작

| 모델 이름 | 동작 |
|---|---|
| `ok` | 바로 정상 응답 |
| `ok-d500` | 500ms 뒤 정상 응답 (`-d` 뒤 숫자 = 지연 ms) |
| `e429` | 항상 429 |
| `e500` | 항상 500 |
| `flaky50` | 50% 확률로 500 |
| `hang` | 응답 없음 |

책은 코드를 싣지 않아 표대로 직접 작성함. `e500-mixed`, `ok-mixed`처럼 뒤에 이름을 붙여도 앞부분으로 동작이 정해짐.

## 06-1. Router와 분산 전략

**배포(deployment)** = `model_list` 항목 하나. 같은 `model_name`을 가진 배포들이 **모델 그룹**이 되고, Router가 그중 하나를 고름.
시작 로그 `Set models:`에 `pool`이 두 번 찍힘 = 배포 2개.

### 결과 (`pool` = 50ms 배포 + 500ms 배포)

| 전략 | 요청 | 50ms | 500ms | 100회 시간 |
|---|---|---|---|---|
| simple-shuffle, 가중치 3:1 | 100 × 4 | 71 / 77 / 75 / 77 | 29 / 23 / 25 / 23 | 17~21초 |
| └ 합계 400회 | | **300 (75.0%)** | **100 (25.0%)** | |
| latency-based (기본) | 100 × 3 | 99 / 100 / 100 | **1** / 0 / 0 | **7~8초** |
| latency-based + `lowest_latency_buffer: 10` | 100 × 2 | 45 / 45 | 55 / 55 | 32초 |

책: shuffle 100회 단위 72~87%, 400회 71.5% · latency-based 95:5

### 배운 것

- simple-shuffle은 적은 요청에서 흔들림(71~77%). 400회 합계가 정확히 75%인 것은 우연에 가까움. **몇 번만 보고 "가중치가 안 먹는다"고 판단하지 말 것**
- **latency-based는 책과 다름.** 책은 "느린 배포에도 5%는 상태 확인을 위해 계속 보낸다"고 했지만, 이 실습에서는 처음 1회 이후 느린 배포로 **한 번도** 가지 않음
- 컨테이너 안 소스(`litellm/router_strategy/lowest_latency.py`) 확인 결과:
  - 배포별 최근 응답 시간 10개(`max_latency_list_size`)의 평균이 가장 낮은 배포를 고름
  - `lowest_latency_buffer` 기본값 **0** → 가장 빠른 것만 후보. 다시 확인하러 가는 동작 없음
  - 기록은 `ttl` 1시간 유지 → **한 번 느렸던 배포는 빨라져도 최대 1시간 동안 선택받지 못할 수 있음**
  - 책의 5%는 기록이 쌓이기 전 초기 요청이나 측정 환경 차이로 보이지만 확인 못 함
- `lowest_latency_buffer: 10`(가장 빠른 것의 11배까지 후보)을 주면 두 배포가 모두 후보가 되어 거의 반반. 대신 속도 이점이 사라짐(7초 → 32초)
- 전략은 **같은 그룹 안에서** 배포를 고르는 방법. 어느 그룹(fast/smart)으로 보낼지는 다른 문제(06-4)

## 06-2. Retry · Timeout · Fallback

### 결과

| 상황 | 기본 (재시도 2회) | `retry_policy` 적용 | 책 (기본 → 정책) |
|---|---|---|---|
| 서버 오류(`primary`) → Fallback | **5.22초**, `e500` 3회 호출 | **0.01~0.68초**, 1회 | 4.59초 → 0.04~1.17초 |
| 응답 없음(`slow`, timeout 3) → Fallback | **14.15초**, 3회 대기 | **3.04초**, 1회 | 13.96초 → 3.04초 |
| 속도 제한(`limited`, Fallback 없음) | 4.15초 뒤 429, 3회 | 4.80초 뒤 429, 3회 (의도대로 유지) | 3회 시도 후 429 |

적용한 정책:

```yaml
router_settings:
  num_retries: 2
  retry_policy:
    InternalServerErrorRetries: 0   # 서버 오류는 바로 Fallback
    TimeoutErrorRetries: 0          # 타임아웃도 바로 Fallback
    RateLimitErrorRetries: 2        # 속도 제한은 잠시 뒤 다시 시도
```

### 배운 것

- **Fallback은 재시도가 모두 끝난 뒤에 일어남.** 실제 대기 ≈ `timeout × (1 + num_retries) + 재시도 사이 대기` → 3초 타임아웃이 14초가 됨 (02-4에서 SDK 5초가 16초였던 것과 같은 원리)
- 서버 오류·타임아웃은 같은 곳에 다시 보내 봐야 소용없으니 바로 넘기고, 429만 재시도
- Fallback이 일어나도 클라이언트는 **200**. 흔적은 헤더에만: `x-litellm-attempted-fallbacks=1`, `x-litellm-model-id`=backup의 ID

### 책에 없는 관찰

- **`x-litellm-attempted-retries`는 믿기 어려움.** Mock은 `e500`을 3번 받았는데 헤더는 `retries=0`. 최종 응답한 배포의 재시도만 세는 것으로 보임 → 실제 시도 횟수는 뒤쪽 서버 기록이나 Proxy 로그로 확인
- **배포 ID가 재시작해도 그대로.** 설정 파일을 바꿔 새로 띄워도 `backup`의 ID는 `534f928f`. 설정 내용으로 ID가 정해지는 것으로 보임(소스로 확인하지는 않음)

## 06-3. 429·500 재현과 쿨다운

### 429와 500 (Fallback 없음, 재시도 2회)

| 그룹 | 결과 | Mock 호출 |
|---|---|---|
| `always-429` | 5.65초 뒤 HTTP 429 | 3회 |
| `always-500` | 4.48초 뒤 HTTP 500 | 3회 |

실패한 응답에는 `x-litellm-attempted-retries` 헤더가 없음(`None`). 성공한 응답에서도 정확하지 않았으니(06-2), 이 헤더로는 시도 횟수를 알 수 없음.

속도 제한을 근본적으로 줄이려면 재시도가 아니라 배포를 늘려야 함(다른 키·지역을 같은 그룹에). 배포마다 한도가 있으면 `rpm`/`tpm` + `usage-based-routing-v2`(공식 문서 기준, 미실측).

### 쿨다운 (`mixed` = `e500-mixed` + `ok-mixed`, `allowed_fails: 1`, `cooldown_time: 30`)

| 회차 | 성공 / 실패 | 고장 배포 호출 |
|---|---|---|
| 1차 (20회) | 20 / 0 | 2회 |
| 2차 (20회) | 20 / 0 | **0회** (쿨다운 중) |
| 3차, 35초 뒤 (20회) | 20 / 0 | 2회 (돌아왔다가 다시 제외) |
| 쿨다운 해제 상태에서 5회 × 6번 | **30회 중 3회 실패** | 2~4회 |

책: 1차 19/1 (고장 배포 4회), 2차 20/0 (2회)

### 배운 것

- **쿨다운은 효과가 큼.** 고장 배포가 두어 번 실패하면 30초 동안 제외, 그동안 요청은 모두 정상 배포로
- 30초가 지나면 고장 배포가 다시 후보로 돌아와 한두 번 시험받고 또 제외됨(책에 없는 3차 확인)
- **첫 몇 요청의 실패는 못 막음.** 처음엔 운 좋게 실패가 없었지만 반복하자 10% 실패. 6번째 반복 중 5번째 시도에서는 고장 배포 호출 3회가 모두 실패한 마지막 요청 하나에 몰림 → **처음 시도와 재시도 2번이 전부 같은 고장 배포로 감.** 재시도가 다른 배포로 간다는 보장이 없고, 한 요청의 재시도 사이에는 쿨다운도 바로 적용되지 않음
- 실패를 허용할 수 없는 경로라면 **Fallback을 함께** 걸어야 함

## 06-4. 질문 내용으로 그룹 고르기 (내장 난이도 라우터)

06-1~06-3이 **같은 그룹 안에서** 배포를 고르는 문제였다면, 06-4는 질문을 보고 **어느 그룹으로** 보낼지 정하는 문제.

### 로컬 LLM 없이 한 것과 못 한 것

| 내용 | 진행 |
|---|---|
| 내장 난이도 라우터 `auto_router/complexity_router` (베타) | 실습함. 등급 대상을 Anthropic 세 등급으로 바꿈 |
| 판정 정확도 (12문항, 한국어·영어) | 실습함 + 책에 없는 비용 비교 추가 |
| `model_info` 함정 (로컬 모델) | 해당 없음. Anthropic 모델은 LiteLLM 가격표에 있음 |
| 정책 엔진 (민감정보 → `local-private`) | 개념만 정리. 보낼 로컬 모델이 없음 |

### 설정 (`config.auto.yaml`, 4002번 `litellm-auto`)

```yaml
  - model_name: auto
    litellm_params:
      model: auto_router/complexity_router
      complexity_router_config:
        tiers:
          SIMPLE: fast        # Haiku   (책: local)
          MEDIUM: fast        # Haiku   (책: fast)
          COMPLEX: smart      # Sonnet
          REASONING: deep     # Opus    (책: smart)
      complexity_router_default_model: fast
```

응답 헤더에 판정이 실려 옴 (책과 같음, 공식 문서에는 없음):

```
x-litellm-complexity-router-tier: SIMPLE
x-litellm-complexity-router-cause: heuristic_scorer
x-litellm-complexity-router-score: -0.1
```

### 판정 정확도

| 기대 등급 | 한국어 | 영어 | 책 (한국어 / 영어) |
|---|---|---|---|
| SIMPLE (3) | SIMPLE 3 | SIMPLE 3 | SIMPLE 3 / SIMPLE 3 |
| MEDIUM (3) | SIMPLE 3 | SIMPLE 3 | SIMPLE 3 / SIMPLE 3 |
| COMPLEX (3) | MEDIUM 1, SIMPLE 2 | MEDIUM 2, SIMPLE 1 | MEDIUM 1, SIMPLE 2 / MEDIUM 3 |
| REASONING (3) | SIMPLE 3 | MEDIUM 1, SIMPLE 2 | SIMPLE 3 / MEDIUM 2, SIMPLE 1 |
| **일치** | **3/12** | **3/12** | 3/12 / 3/12 |

- 한국어는 대부분 점수 -0.10 → 판정 근거가 될 표현을 거의 못 찾음
- "단계별로 생각해서 증명해 주세요"는 SIMPLE, "Think step by step and prove"는 MEDIUM(+0.17). 책과 점수까지 같음
- COMPLEX·REASONING 판정이 하나도 없어 **24개 모두 `fast`(Haiku)로 감**
- 기본값 그대로 한국어 서비스에 쓰기는 어려움. 등급 경계·가중치를 조정하거나 LLM 분류기를 쓰는 방식은 문서에 있음(미실측). 12문항은 판단하기에 작은 표본

### 비용 비교 (책에 없음)

같은 24개 질문, 양쪽 모두 `max_tokens: 400`

| | 총비용 | 비율 |
|---|---|---|
| 전부 `smart` (Sonnet) | $0.0726 | 100% |
| `auto` (결과적으로 전부 Haiku) | **$0.0162** | **22%** |

78% 절감. 다만 어려운 질문 6개까지 Haiku가 받았으므로 품질을 희생한 절감.

### 책에 없는 함정: 라우터를 거치면 `max_tokens`가 무시됨

- `smart`로 직접 보낸 요청: 모두 400토큰에서 잘림 (비용이 약 $0.004에서 멈춤)
- `auto`로 보낸 요청: **24개 중 14개가 400토큰 초과**, 최대 **8,970토큰** (고가용성 PostgreSQL 설계)
- 그 한 질문은 Haiku 비용($0.0045)이 400토큰에서 잘린 Sonnet($0.0041)보다 **비쌌음**
- 첫 확인 요청에서도 `max_tokens: 16`인데 출력 69토큰
- 책에서 로컬 모델에 16,384토큰이 요청되어 400 오류가 난 것과 같은 원인으로 보임. 라우터가 요청을 넘길 때 `max_tokens` 대신 모델의 최대 출력값을 씀. 로컬 모델은 컨텍스트 한도를 넘어 오류, Anthropic은 한도 안이라 **조용히 길게 답함**
- **출력 길이로 비용을 묶어 둘 수 없음.** 배포의 `litellm_params`에 `max_tokens`를 고정하면 막을 수 있는지는 미확인

### 어느 모델이 답했는지 확인하기

- 라우터를 거친 응답의 `model`과 `x-litellm-model-group`은 모두 `auto`
- 실제 모델은 `x-litellm-model-id`로만 구분. Haiku의 ID `fa787e22`가 04-1의 `fast` ID와 같음 → 06-2에서 추측한 **"배포 ID는 설정 내용으로 정해진다"가 확인됨** (다른 Proxy, 다른 설정 파일에서도 같은 ID)
- `complexity_probe.py`는 `/model/info`로 ID와 별칭의 대응표를 만들어 씀

### 정책 엔진 (개념만)

- 난이도로 표현할 수 없는 규칙: 데이터 민감도, 사용자·팀 등급, 기능 요구(도구 호출), 비용 상한
- **민감정보와 Fallback이 부딪힘.** 로컬 모델이 멈추면 06-2의 Fallback이 외부 API로 넘김 → 민감한 요청이 밖으로 나갈 수 있음
- 그래서 Gateway 앞에 정책 엔진을 두고, 민감정보(주민등록번호·휴대전화·이메일 형식)가 보이면 어떤 Fallback에도 넣지 않은 `local-private` 별칭으로 보냄. 로컬이 멈추면 외부로 넘어가지 않고 실패
- 정책 엔진은 시작할 때 Gateway에 `local-private`이 있는지 확인하고 없으면 멈춤
- 실습은 로컬 LLM 환경이 생기면 06-4-1에서

## 정리

| 장치 | 범위 | 하는 일 | 주의 |
|---|---|---|---|
| 라우팅 전략 | 그룹 안 | 어느 배포로 보낼지 | shuffle은 적은 요청에서 흔들림, latency는 느린 배포를 다시 보지 않음(버퍼 0) |
| 재시도 | 같은 그룹 | 실패하면 다시 | 같은 배포로 다시 갈 수 있음. 시간은 곱해짐 |
| `retry_policy` | 오류 유형별 | 재시도 횟수를 나눔 | 500·타임아웃 0, 429만 재시도 → Fallback 3초 |
| 쿨다운 | 그룹 안 | 고장 배포를 잠시 제외 | 첫 몇 요청 실패는 못 막음 |
| Fallback | 그룹 간 | 다른 그룹으로 넘김 | 재시도가 끝난 뒤에야 일어남. 클라이언트는 200만 봄 |
| 난이도 라우터 | 그룹 선택 | 질문 난이도로 별칭을 고름 | 기본값은 한국어 판정이 약함(3/12). `max_tokens`를 무시함 |

## 실행 중인 것

- Mock 서버: 06-4를 시작하며 정리함 (`uvicorn mock_llm:app --host 127.0.0.1 --port 8901`로 다시 띄움)
- `litellm-auto` (4002): 06-4 난이도 라우터 (06-3의 `litellm-router`는 정리함)
- `litellm-proxy` (4000): 04장 Gateway
- `litellm-quickstart-*` (4001): DB 포함 구성 (02-3)
