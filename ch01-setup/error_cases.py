"""02-4. 자주 만나는 SDK 오류를 일부러 일으켜 보기"""
import os
import time

from dotenv import load_dotenv
import litellm

load_dotenv()

MODEL = "anthropic/claude-haiku-5-5"
MESSAGES = [{"role": "user", "content": "hi"}]

CASES = [
    ("틀린 API 키", dict(model=MODEL, api_key="sk-ant-wrong-test")),
    ("닫힌 포트", dict(model=MODEL, api_base="http://localhost:9")),
    ("없는 호스트", dict(model=MODEL, api_base="http://no-such-host.invalid")),
    # 10.255.255.1은 라우팅은 되지만 아무도 응답하지 않는 주소
    ("응답 없는 주소 + 5초 타임아웃",
     dict(model=MODEL, api_base="http://10.255.255.1", timeout=5)),
    ("제공자 접두사 없는 모르는 모델", dict(model="claude-haiku-5-5x")),
]


def run(label, kwargs):
    start = time.perf_counter()
    try:
        litellm.completion(messages=MESSAGES, max_tokens=10, **kwargs)
        print(f"[{label}] 성공?! ({time.perf_counter() - start:.1f}s)")
    except Exception as e:  # 실습용: 어떤 예외가 나는지 보는 것이 목적
        elapsed = time.perf_counter() - start
        status = getattr(e, "status_code", "-")
        print(f"[{label}] {type(e).__name__} (status={status}, {elapsed:.1f}s)")
        print("    " + str(e).splitlines()[0][:160])


for label, kwargs in CASES:
    run(label, kwargs)

# 키 없음: 환경변수를 지우고 호출
os.environ.pop("ANTHROPIC_API_KEY", None)
run("키 없음", dict(model=MODEL))
