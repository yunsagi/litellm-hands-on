# 03-1 · 03-2 실습 기록: 여러 제공자 호출과 기능 호환성

- 날짜: 2026-12-14
- 환경: macOS (Apple Silicon), LiteLLM 1.106.1 (`litellm[mcp]`), Python 가상환경은 상위 폴더 `.venv`
- 원문: 위키독스 LiteLLM 실습서 03-1(세 제공자 호출), 03-2(기능 호환성 검사)
- 키: Anthropic(유료)과 Google AI Studio Gemini(무료 등급). `.env`는 `../ch01-setup/.env`를 가리키는 링크

## 책과 다르게 한 부분

| 항목 | 책 | 이 실습 | 이유 |
|---|---|---|---|
| 제공자 | OpenAI, Anthropic, Gemini(OpenRouter 경유) | Anthropic, Gemini(**직접** `gemini/`) | OpenAI 키와 OpenRouter 키 없음 |
| OpenAI 호환 경로 예시 | OpenRouter 주소 | Gemini의 OpenAI 호환 주소 `…/v1beta/openai/` | 같은 이유 |
| 폴더 | `ch03-cloud-providers/` | `ch02-cloud-providers/` | 이 저장소의 폴더 이름 |

## 파일

| 파일 | 내용 |
|---|---|
| `providers.py` | 같은 `messages`를 두 제공자에 보내고 시간, 토큰, 추론 토큰을 출력 |
| `openai_compatible.py` | `openai/` 접두사 + `api_base`로 Gemini 호출 |
| `compat_check.py` | 모델별로 Streaming, Tool Calling(+결과 반영), Structured Output, JSON 모드 검사. 인자로 모델 지정 가능 |
| `params_check.py` | 메타데이터 조회, temperature / reasoning_effort / max_tokens / drop_params 비교 |

## 03-1. 같은 요청을 여러 제공자에 보내기

| 호출 | 시간 | 입력 + 출력 토큰 | 비고 |
|---|---|---|---|
| `anthropic/claude-sonnet-5-5` | 2.6초 | 39 + 166 | 책은 2.3초, 39 + 206 |
| `gemini/gemini-3.8-flash` | **90.0초** | 18 + 378 (추론 326) | 책(OpenRouter)은 5.1초, 17 + 419 |
| `openai/gemini-3.8-flash` + `api_base` | 49.7초 | 14 + **50** | OpenAI 호환 주소 |

- 코드는 `response.choices[0].message.content` 하나로 두 회사의 응답을 다 읽음. Anthropic 원래 API는 주소(`/v1/messages`), 인증 헤더(`x-api-key`), system 위치, 응답 구조가 모두 다름
- 같은 질문인데 입력 토큰이 39와 18로 다름 → 토크나이저 차이
- Gemini는 한 문장으로 답했지만 출력 378토큰 중 326토큰이 보이지 않는 추론 → 비용에 포함됨

### 새로 알게 된 것

1. **무료 Gemini는 매우 느릴 수 있음.** curl로 직접 호출해도 연결 0.05초, 첫 바이트까지 86.8초. LiteLLM이 아니라 서버 쪽 대기 시간. 한 번은 503도 남. `timeout`을 넉넉히 잡아야 함
2. **`load_dotenv()`는 스크립트 파일이 있는 폴더부터 위로 `.env`를 찾음.** 스크립트를 다른 폴더에 두자 `Missing Gemini API key. Set the GEMINI_API_KEY or GOOGLE_API_KEY…` 발생(책이 실측하지 못한 오류). LiteLLM은 "버그 같다"며 이슈 링크를 보여 주지만 실제로는 키 전달 문제
3. **같은 모델이라도 경로에 따라 출력 토큰이 다름.** `gemini/` 경로는 378토큰, `openai/` 호환 경로는 50토큰. 호환 경로가 추론 토큰을 집계에서 빼는지, 기본 추론량이 다른지는 확인하지 못함
4. `reasoning_effort`를 주면 LiteLLM이 Gemini 주소를 `v1beta`가 아니라 `v1alpha`로 바꿔 보냄(오류 로그에서 확인)

## 03-2. 기능 호환성

### 0. `mcp` 버그 (#46045)

`tools=`를 넘기면 모델과 상관없이 요청이 나가기 전에 `ModuleNotFoundError: No module named 'mcp'` 발생(재현함).
해결: `requirements.in`을 `litellm[mcp]==1.106.1`로 바꾸고 `uv pip compile --generate-hashes`로 `requirements.txt`를 다시 만듦.
기존 패키지 버전은 그대로이고 `mcp` 2.3.0과 의존성 14개만 추가됨.

### 1. 네 가지 기능 검사 (`compat_check.py`)

| 기능 | claude-sonnet-5-5 | gemini-3.8-flash (직접) |
|---|---|---|
| Streaming | OK 0.9초 | OK 98.8초 |
| Tool Calling | OK, 인자 원문 `{"city": "서울"}` | OK, 인자 원문 `{"city": "서울"}` |
| Tool 결과 반영 (18°C) | OK | OK (198.6초) |
| Structured Output (JSON Schema) | OK | 미확인 (503, 무료 할당량 소진으로 보임) |
| JSON 모드 (`json_object`) | **실패** | 미확인 (같은 이유) |

- Claude의 JSON 모드 응답 원문은 `` ```json\n{\n  "cities": [ ... `` → 코드 펜스로 감싸서 `json.loads()`가 첫 글자에서 실패. JSON 모드가 "JSON으로 답해 달라"는 힌트로만 전달됨
- Structured Output은 정확히 지킴 → **여러 제공자를 쓸 땐 JSON 모드 대신 JSON Schema**
- Claude는 도구 인자를 유니코드 이스케이프로 돌려줌. `json.loads()` 하면 같은 값이지만, 문자열 비교나 로그에서는 다르게 보임
- 무료 Gemini 할당량이 소진되자 429가 아니라 **503**이 1초 만에 옴. 오류 코드만으로는 과부하와 할당량 소진을 구분하기 어려움

### 2. 메타데이터 (API 호출 없음)

| 모델 | function_calling | response_schema | reasoning |
|---|---|---|---|
| claude-sonnet-5-5 | True | True | True |
| gemini-3.8-flash | True | True | True |

모두 `True`지만 Claude의 JSON 모드는 실패함. JSON 모드 지원 여부를 알려 주는 함수는 없음 → **메타데이터는 출발점일 뿐, 쓸 방식 그대로 직접 호출해서 확인**

### 3. 파라미터 차이 (`params_check.py`, claude-sonnet-5-5)

| 시도 | 결과 |
|---|---|
| 기본 | 통과, 127토큰, `finish=stop` |
| `temperature=0.2` | **거부 0.0초**: 보내기 전에 LiteLLM이 막음(비용 없음) |
| `temperature=0.2` + `reasoning_effort="none"` | **거부**: Claude는 추론을 꺼도 temperature를 받지 않음 |
| `reasoning_effort="low"` | 통과, 126토큰 |
| `max_tokens=100` | 100토큰에서 잘림, **`finish=length`** |
| `temperature=0.2` + `drop_params=True` | 통과. temperature가 **조용히 무시됨** |

- Claude의 추론 토큰은 모두 0으로 집계됨. 짧은 질문이라 추론하지 않은 것인지, 따로 집계되지 않는 것인지는 이 결과로 구분 못 함
- 책의 "max_tokens를 추론에 먼저 써 버림"은 Claude에서는 보이지 않았고, 03-1의 Gemini(378토큰 중 추론 326)가 같은 현상

## 정리: 내가 이해한 것

**형식은 LiteLLM이 맞춰 주지만, 기능·파라미터·비용의 차이는 내가 알고 써야 한다.**

1. **하나의 요청·응답 형식으로 여러 제공자를 처리한다.** 단, 기능은 통일되지 않는다(JSON 모드, temperature)
2. **옵션 차이는 `drop_params`나 추론 설정으로 다룬다.** `drop_params`는 값을 조용히 버리고, 추론을 끌 수 있는지도 모델마다 다르다
3. **두 단계로 처리한다.** `finish_reason`은 응답이 왔을 때 정상 종료인지 본다(`stop`, `length`, `tool_calls`). 응답이 오지 않은 경우는 예외 타입(`AuthenticationError`, `Timeout`, `ServiceUnavailableError`)으로 잡는다
4. **토큰 수는 답 길이가 아니다.** 보이지 않는 추론도 비용이고, `max_tokens`는 추론과 답을 합친 예산이다. 추론량은 작업 난이도에 맞춰 정한다

## 남은 것

Gemini 할당량이 회복되면 다음을 실행해서 미확인 칸을 채운다(이미 통과한 검사도 다시 실행되며 오래 걸림).

```bash
python compat_check.py gemini/gemini-3.8-flash
python params_check.py gemini/gemini-3.8-flash
```
