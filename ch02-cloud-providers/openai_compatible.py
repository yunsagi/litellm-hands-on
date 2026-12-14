"""03-1. OpenAI 호환 서버는 openai/ 접두사 + api_base로 호출하기

Gemini의 OpenAI 호환 엔드포인트를 예로 쓴다.
5장에서 vLLM 같은 로컬 서버를 연결할 때도 같은 방식을 쓴다.
"""
import os
import time

from dotenv import load_dotenv
import litellm

load_dotenv()

start = time.time()
response = litellm.completion(
    model="openai/gemini-3.8-flash",   # LiteLLM은 openai/를 떼고 gemini-3.8-flash로 보낸다
    api_base="https://generativelanguage.googleapis.com/v1beta/openai/",
    api_key=os.environ["GEMINI_API_KEY"],
    messages=[{"role": "user", "content": "LiteLLM이 무엇인가요? 한 문장으로."}],
    timeout=180,
)
print(f"[openai/ 경로] {time.time() - start:.1f}초")
print("  응답:", response.choices[0].message.content)
print("  토큰:", response.usage.prompt_tokens, "+", response.usage.completion_tokens)
