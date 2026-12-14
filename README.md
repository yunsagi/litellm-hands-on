# LiteLLM 실습 기록

위키독스의 LiteLLM 실습서를 장별로 직접 돌려 보고, 결과를 책과 비교해 기록한 저장소입니다.

- 책의 예제를 그대로 따르기보다, **우리 환경에서 실제로 측정한 값**을 남겼습니다.
- 책과 다르게 나온 결과와 책에 없는 발견은 각 장의 `PRACTICE.md`에 따로 표시했습니다.
- 공급자는 **Anthropic만** 사용했습니다(03장에서만 Gemini 무료 등급을 함께 씀). 비용이 들지 않도록 Mock 서버로 대신한 실험이 많습니다. 대부분의 절은 1센트 미만이었고, 가장 많이 든 06-4(난이도 라우터)가 약 $0.09였습니다.

## 환경

| 항목 | 버전 |
|---|---|
| OS | macOS (Apple Silicon) |
| LiteLLM | 1.106.1 (SDK `litellm[mcp]`, Proxy 이미지 `docker.litellm.ai/berriai/litellm:v1.106.1`) |
| Docker | Docker Desktop, Compose |
| DB | PostgreSQL 16 (07장부터) |
| 리버스 프록시 | Caddy 2.10.2 (09장) |
| 모델 별칭 | `fast` = Claude Haiku 5.5 · `smart` = Claude Sonnet 5.5 · `deep` = Claude Opus 5.5 |

## 장별 목차

폴더 번호는 이 저장소에서 진행한 순서이고, 책의 장 번호와는 다릅니다.

| 폴더 | 책 | 주제 | 핵심 파일 |
|---|---|---|---|
| [`ch01-setup`](ch01-setup/PRACTICE.md) | 02-2 ~ 02-4 | SDK 첫 호출·스트리밍, Proxy 실행, 오류 재현 | `first_call.py`, `stream_call.py`, `proxy_call.py`, `error_cases.py` |
| [`ch02-cloud-providers`](ch02-cloud-providers/PRACTICE.md) | 03-1 ~ 03-2 | 여러 공급자를 같은 요청 형식으로, 기능 호환성 | `providers.py`, `compat_check.py`, `params_check.py` |
| [`ch03-proxy-gateway`](ch03-proxy-gateway/PRACTICE.md) | 04-1 ~ 04-2 | Gateway 구조, `config.yaml`, 자동 테스트, 시각화 | `test_gateway.py`, `gateway.html` |
| [`ch04-routing-fallback`](ch04-routing-fallback/PRACTICE.md) | 06-1 ~ 06-4 | 라우팅 전략, 재시도·타임아웃·Fallback, 쿨다운, 난이도 라우터 | `mock_llm.py`, `experiments.py`, `config.*.yaml` |
| [`ch05-keys-budgets`](ch05-keys-budgets/PRACTICE.md) | 07-1 ~ 07-4 | 가상 키, 키·팀 제한, 비용 계산, 예산 검증 | `limits_check.py`, `cost_check.py`, `keys_lab.py` |
| [`ch06-security-operations`](ch06-security-operations/PRACTICE.md) | 09-1 ~ 09-2 | 운영용 Gateway(TLS, 경로 제한, 내부망), 비밀 관리·키 교체 | `make_certs.sh`, `gateway_check.py`, `key_ops.py` |
| `litellm-quickstart` | 02-3 | LiteLLM 공식 quickstart Compose 파일 (DB 포함) | `docker-compose.quickstart.yml` |

05장(로컬 추론 서버)과 08장(관측)은 진행하지 않았습니다. 로컬 LLM 환경이 없어서 로컬 모델이 필요한 실습도 건너뛰었습니다.

## 장별로 배운 것 (요약)

| 장 | 기억할 것 |
|---|---|
| ch01 | 셸에 export한 환경변수가 `.env`보다 우선합니다. Compose는 `env -u`로 비우고 실행합니다 |
| ch02 | 공급자가 달라도 요청·응답 형식은 하나입니다. 지원하지 않는 옵션은 `drop_params`로 버리고, `finish_reason`으로 잘림을 처리합니다. Haiku는 `max_tokens`가 작으면 추론에 다 써서 답이 빕니다 |
| ch03 | 설정을 바꾸면 Proxy를 재시작해야 반영됩니다. 틀린 키의 응답 코드는 DB 연결 여부에 따라 401 또는 400으로 달라집니다 |
| ch04 | 지연 시간 기반 라우팅은 한번 느렸던 배포를 다시 시험하지 않습니다. 쿨다운은 배포마다 거는 서킷 브레이커입니다. 난이도 라우터를 거치면 `max_tokens`가 무시됩니다 |
| ch05 | TPM과 예산은 요청 전에 `max_tokens`만큼 **미리 예약**합니다. 그래서 너무 빨리 막히거나, 추정이 틀리면 예산을 넘깁니다. 키와 팀 제한은 둘 다 통과해야 합니다. 일일 예산은 UTC 자정(한국 오전 9시)에 초기화됩니다 |
| ch06 | 남겨 둔 실습 컨테이너가 그대로 보안 구멍이 됩니다. 마스터 키는 `restart`가 아니라 `up -d`로 재생성해야 바뀝니다. 링크된 `.env`를 GNU `sed -i`로 고치면 링크가 조용히 깨집니다 |

## 시작하기

### 1. Python 환경

의존성은 해시로 잠근 `requirements.txt`를 씁니다([uv](https://docs.astral.sh/uv/) 필요).

```bash
uv venv .venv
uv pip sync requirements.txt --python .venv/bin/python
source .venv/bin/activate
```

의존성을 바꿀 때는 `requirements.in`을 고친 뒤 잠금 파일을 다시 만듭니다.

```bash
uv pip compile requirements.in --generate-hashes -o requirements.txt
```

### 2. 비밀 값 (`.env`)

비밀 값은 `ch01-setup/.env` **한 곳**에만 두고, 다른 장은 링크로 가리킵니다. `.env`와 링크는 Git에 들어가지 않으므로, 새로 받은 저장소에서는 직접 만들어야 합니다.

```bash
cd ch01-setup
cat > .env <<EOF
ANTHROPIC_API_KEY=<Anthropic 콘솔에서 발급>
LITELLM_MASTER_KEY=sk-$(openssl rand -hex 32)
LITELLM_SALT_KEY=sk-$(openssl rand -hex 32)
POSTGRES_PASSWORD=$(openssl rand -hex 16)
# GEMINI_API_KEY=<선택: ch02에서만 사용>
EOF
chmod 600 .env
cd ..
for d in ch02-cloud-providers ch03-proxy-gateway ch04-routing-fallback ch05-keys-budgets ch06-security-operations; do
  ln -sf ../ch01-setup/.env "$d/.env"
done
```

| 값 | 용도 | 주의 |
|---|---|---|
| `ANTHROPIC_API_KEY` | 실제 모델 호출 | 유출되면 내 계정으로 직접 과금됩니다 |
| `LITELLM_MASTER_KEY` | Proxy 관리 권한 | 교체 방법은 ch06의 `key_ops.py rotate` |
| `LITELLM_SALT_KEY` | DB에 저장하는 자격 증명 암호화 | **한번 정하면 바꾸지 않습니다** |
| `POSTGRES_PASSWORD` | ch05, ch06의 PostgreSQL | — |

### 3. 장별 실행

각 장의 `PRACTICE.md` 맨 위에 실행 명령이 있습니다. 공통으로 알아 둘 것은 다음과 같습니다.

- **Mock 서버:** ch04와 ch05 일부는 가짜 모델 서버가 필요합니다. API 비용이 들지 않습니다.
  ```bash
  cd ch04-routing-fallback && uvicorn mock_llm:app --host 127.0.0.1 --port 8901
  ```
- **Compose:** 셸에 남은 환경변수가 `.env`를 덮어쓰지 않도록 비우고 실행합니다.
  ```bash
  env -u LITELLM_MASTER_KEY -u POSTGRES_PASSWORD docker compose up -d
  ```
- **실험 스크립트**는 실험 이름을 띄어 써서 골라 실행합니다. 이름을 생략하면 전부 실행합니다.
  ```bash
  python keys_lab.py budget team
  ```
- **포트 충돌:** ch03, ch05, ch01의 Proxy는 모두 4000번을 씁니다. 한 번에 하나만 띄우고, 다 쓴 스택은 멈춥니다(ch06에서 본 것처럼 남은 스택이 그대로 구멍이 됩니다).

## 보안 규칙

이 저장소에서 지킨 규칙입니다.

- `.env`, 인증서 개인 키(`ch06-security-operations/certs/`), `.env` 백업은 커밋하지 않습니다(`.gitignore`). 파일 권한은 600입니다.
- 설정 파일에는 비밀 값을 직접 쓰지 않고 `os.environ/이름`으로만 참조합니다.
- 스크립트는 키 값을 출력하지 않습니다. `.env` 내용을 확인할 때는 `sed 's/=.*/=<redacted>/' .env`로 값을 가립니다.
- 커밋 전에 비밀 값 패턴을 검사합니다.
  ```bash
  git grep --cached -n -E 'sk-[A-Za-z0-9]{20,}|sk-ant-api|AIza[0-9A-Za-z_-]{20,}|BEGIN (RSA |EC )?PRIVATE KEY'
  ```
- Mock 서버와 관리 입구는 `127.0.0.1`에만 엽니다.
