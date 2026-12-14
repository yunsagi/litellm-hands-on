"""03-2. 메타데이터와 파라미터 차이(temperature, reasoning_effort, max_tokens, drop_params) 확인

사용법: python params_check.py [모델 ...]   (기본: Anthropic만. Gemini는 할당량 소진으로 제외)
"""
import sys
import time

from dotenv import load_dotenv
import litellm

load_dotenv()

MODELS = sys.argv[1:] or ["anthropic/claude-sonnet-5-5"]
MESSAGES = [{"role": "user", "content": "LiteLLM을 한 문장으로 설명하세요."}]


def show(label, **kwargs):
    start = time.time()
    try:
        r = litellm.completion(messages=MESSAGES, timeout=240, **kwargs)
    except Exception as e:
        print(f"  {label:<34} 거부  {time.time() - start:4.1f}s  {type(e).__name__}: {str(e).splitlines()[0][:150]}")
        return
    u = r.usage
    details = getattr(u, "completion_tokens_details", None)
    reasoning = getattr(details, "reasoning_tokens", None) or 0
    text = " ".join((r.choices[0].message.content or "").split())
    print(f"  {label:<34} 통과  {time.time() - start:4.1f}s  출력 {u.completion_tokens}토큰"
          f"(추론 {reasoning}), finish={r.choices[0].finish_reason}")
    print(f"      └ {text[:90]}")


print("== 메타데이터 (API 호출 없음)")
for model in ["anthropic/claude-sonnet-5-5", "gemini/gemini-3.8-flash"]:
    print(f"  {model:<30} function_calling={litellm.supports_function_calling(model=model)}"
          f"  response_schema={litellm.supports_response_schema(model=model)}"
          f"  reasoning={litellm.supports_reasoning(model=model)}")

for model in MODELS:
    print(f"\n== {model}")
    show("기본", model=model)
    show("temperature=0.2", model=model, temperature=0.2)
    show("temperature=0.2 + reasoning=none", model=model, temperature=0.2, reasoning_effort="none")
    show('reasoning_effort="low"', model=model, reasoning_effort="low")
    show("max_tokens=100", model=model, max_tokens=100)
    show("temperature=0.2 + drop_params", model=model, temperature=0.2, drop_params=True)
