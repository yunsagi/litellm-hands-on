# 02-3 · 02-4 실습 기록: LiteLLM Proxy 띄우기와 오류 재현

- 날짜: 2026-12-14
- 환경: macOS (Apple Silicon), Docker 29.10.1, LiteLLM 1.106.1 (SDK와 Docker 이미지), openai 2.54.0
- 원문: 위키독스 LiteLLM 실습서 02-3(Proxy 실행), 02-4(실습: 점검과 오류 재현)

## 책과 다르게 한 부분

| 항목 | 책 | 이 실습 | 이유 |
|---|---|---|---|
| 모델 | `openai/gpt-6-luna`, `openai/gpt-6.1-sol` | `anthropic/claude-haiku-5-5`, `claude-sonnet-5-5`, `claude-opus-5-5` | Anthropic 키만 있음 |
| 키 변수 | `OPENAI_API_KEY` | `ANTHROPIC_API_KEY` | 같은 이유 |
| 폴더 | `ch02-setup/` | `ch01-setup/` | 앞 절의 `.env`와 같은 폴더에서 진행 |
| `sed -i` | GNU 문법 | `sed -i ''` | macOS(BSD sed) |
| `.env`에 마스터 키 추가 | `echo ... >> .env` | 먼저 줄바꿈 추가 | 파일 끝에 줄바꿈이 없으면 기존 키와 한 줄로 붙음 |

## 02-3. Proxy 실행

1. 이미지를 릴리스 태그로 고정해 받음: `docker.litellm.ai/berriai/litellm:v1.106.1`
   - digest `sha256:1acf80698f7eb47021b0bf5aed01ba9e80098cf74cdb3e588515bdd48a129fa6` (책과 같음)
2. `config.yaml`에 모델 목록 작성. 키는 `os.environ/ANTHROPIC_API_KEY`로 환경변수에서 읽음
3. `LITELLM_MASTER_KEY=sk-$(openssl rand -hex 32)`를 `.env`에 추가. 1.106부터는 마스터 키가 없거나 `sk-1234`이면 Proxy가 시작하지 않음
4. `docker run ... --env-file .env -p 4000:4000 ... --config /app/config.yaml`
   - macOS 함정: `~/Documents` 아래 파일을 마운트하면 Docker Desktop의 폴더 접근 권한 창을 허용할 때까지 컨테이너가 `created` 상태에 머묾
5. 결과

| 확인 | 결과 |
|---|---|
| `/health/liveliness` | `"I'm alive!"` |
| `/health/readiness` | `{"status":"healthy","db":"Not connected"}` (DB 없이 띄웠으므로 정상) |
| `/v1/models` | 설정한 모델 이름이 보임 |
| curl 채팅 | "안녕하세요, 만나서 정말 반갑습니다!" 약 1.5초 |
| `proxy_call.py` | OpenAI SDK의 `base_url`만 `http://localhost:4000`으로 바꿔 호출 성공 (`/v1` 없이도 동작) |

### 공식 quickstart (DB 포함)

`../litellm-quickstart/`에서 진행. 책대로 두 가지를 고쳐 실행함.

- 받은 Compose 파일의 이미지 태그를 `v1.106.1`로 고정
- `set -o noclobber`로 기존 `.env`를 덮어쓰지 않게 함

4001번 포트에서 약 11초 만에 `{"status":"healthy","db":"connected"}`. 서비스는 `litellm`과 `postgres:16`.
`LITELLM_SALT_KEY`는 DB에 저장된 공급자 키를 암호화하므로 잃어버리면 안 됨.

## 02-4. 점검과 오류 재현

### 실습 1: 정상 경로

| 단계 | 결과 |
|---|---|
| (1) 버전 | `1.106.1` |
| (2) `first_call.py` | 응답, 토큰 31+108, 비용 $0.0000571 |
| (3) readiness | `healthy` / `Not connected` |
| (4) `proxy_call.py` | `claude-sonnet-5-5 \| ...` |
| `docker stats` (요청 없음) | 메모리 617.8MiB, CPU 0.24% → 8장 성능 비교의 기준값 |

### 실습 2: SDK 오류 (`error_cases.py`)

| 사례 | 책 (OpenAI) | 이 실습 (Anthropic) |
|---|---|---|
| 틀린 API 키 | `AuthenticationError` 401, 1.1s | `AuthenticationError` 401, 0.4s, `invalid x-api-key` |
| 닫힌 포트 | `InternalServerError` 500, `Connection error` | `InternalServerError` 500, `[Errno 61] Connection refused` |
| 없는 호스트 | `InternalServerError` 500, `Connection error` | `InternalServerError` 500, `[Errno 8] nodename nor servname provided` |
| 응답 없는 주소 + `timeout=5` | `Timeout` 408, **16.4s** | `Timeout` 408, **5.0s** |
| 접두사 없는 모르는 모델 | `BadRequestError` 400 | `BadRequestError` 400, `LLM Provider NOT provided` |
| 키 없음 | `InternalServerError` **500** | `AuthenticationError` **401**, `Missing Anthropic API Key` |

배운 점

- 책에서 연결 오류 두 가지는 메시지가 같았지만, Anthropic 경로에서는 OS 오류가 그대로 보여 구분할 수 있었음
- 책의 16.4초는 OpenAI 클라이언트에 내장된 재시도 때문. Anthropic 경로는 기본 재시도가 없어 정확히 5초에 끝남
- "키 없음"의 상태 코드가 제공자마다 다름(500과 401). **상태 코드가 아니라 LiteLLM 예외 타입으로 분기해야 안전함**

### 실습 3: Proxy 오류

| 요청 | 응답 |
|---|---|
| 키 없이 | `{"error":{"message":"Authentication Error, No api key passed in.","type":"auth_error","code":"401"}}` |
| 없는 모델 (`claude-haiku-5-6`) | 400 `Invalid model name passed in ... Call /v1/models to view available models for your key.` |

Proxy는 오류도 OpenAI와 같은 `{"error":{...}}` 형식으로 돌려줌. 서버 로그(`docker logs litellm-proxy`)에는 요청한 곳의 IP, traceback, 상태 코드가 남음.

### 실습 4: 환경변수 함정

| 함정 | 재현 결과 | 대응 |
|---|---|---|
| ① `. ./.env`만 하고 export 안 함 | 현재 셸에는 값이 있지만 자식 프로세스는 빈 값 | `set -a; . ./.env; set +a` 또는 `--env-file .env` |
| ② 셸 변수가 Compose `.env`보다 우선 | 옛 키를 export하면 `docker compose config`에 옛 키가 들어감 | `docker exec ... printenv KEY \| tail -c 5`로 끝 몇 글자만 비교 |
| ③ LiteLLM의 `.env` 자동 로드 | 환경변수를 지우고 실행해도 `import litellm` 뒤에 키가 다시 생김 | 키 제거 실험은 import 이후에 할 것 |

### 더 해 보기

- config에 `claude-opus-5-5` 추가 → 재시작 약 6초 → `/v1/models`에 세 모델이 보임
- `docker logs`로 실습 3의 오류가 서버에 어떻게 기록되는지 확인
- `num_retries=2`: **`tenacity` 패키지가 없으면 재시도 없이 일반 `Exception`이 발생**함(`tenacity import failed`). `litellm.Timeout`만 잡는 코드는 이 오류를 놓침. 재시도 시간 비교는 `tenacity`를 설치한 뒤 다시 해 볼 것

## 정리 명령

```bash
docker rm -f litellm-proxy
docker compose -f ../litellm-quickstart/docker-compose.quickstart.yml down
```
