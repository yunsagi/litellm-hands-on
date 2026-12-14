"""03-1. 같은 요청을 여러 제공자에 보내기"""
import time

from dotenv import load_dotenv
import litellm

load_dotenv()

MODELS = [
    "anthropic/claude-sonnet-5-5",   # ANTHROPIC_API_KEY
    "gemini/gemini-3.8-flash",       # GEMINI_API_KEY (Google AI Studio 무료 등급)
]

messages = [
    {"role": "system", "content": "항상 한 문장으로 답합니다."},
    {"role": "user", "content": "LiteLLM이 무엇인가요?"},
]

for model in MODELS:
    start = time.time()
    try:
        response = litellm.completion(model=model, messages=messages)
    except Exception as e:   # 키가 없는 제공자는 오류만 보이고 다음으로
        print(f"[{model}] 실패: {type(e).__name__}")
        print("  ", str(e).splitlines()[0][:200])
        continue
    print(f"[{model}] {time.time() - start:.1f}초")
    print("  응답:", response.choices[0].message.content)
    usage = response.usage
    print("  토큰:", usage.prompt_tokens, "+", usage.completion_tokens)
    details = getattr(usage, "completion_tokens_details", None)
    if details and getattr(details, "reasoning_tokens", None):
        print("  ㄴ 그중 추론 토큰:", details.reasoning_tokens)
