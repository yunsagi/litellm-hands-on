"""06-3. 429·500 재현과 쿨다운 관찰

사용법:
  python experiments.py retry      # 429, 500 재현
  python experiments.py cooldown   # 쿨다운 관찰 (20회 × 2, 쿨다운이 끝난 뒤 1회 더)
"""
import os
import sys
import time
from collections import Counter

import httpx
from dotenv import load_dotenv

load_dotenv()

PROXY = os.environ.get("ROUTER_BASE_URL", "http://localhost:4002")
MOCK = os.environ.get("MOCK_URL", "http://localhost:8901")
KEY = os.environ["LITELLM_MASTER_KEY"]
COOLDOWN = 30  # config.cooldown.yaml의 cooldown_time

client = httpx.Client(timeout=120)


def call(group):
    start = time.time()
    resp = client.post(
        f"{PROXY}/v1/chat/completions",
        headers={"Authorization": f"Bearer {KEY}"},
        json={"model": group, "messages": [{"role": "user", "content": "hi"}]},
    )
    h = resp.headers
    if resp.status_code == 200:
        body = resp.json()["choices"][0]["message"]["content"]
    else:
        body = resp.json().get("error", {}).get("message", "").splitlines()[0][:90]
    return resp.status_code, time.time() - start, h.get("x-litellm-attempted-retries"), \
        h.get("x-litellm-attempted-fallbacks"), body


def retry():
    for group in ["always-429", "always-500"]:
        client.post(f"{MOCK}/reset")
        code, sec, retries, fallbacks, body = call(group)
        print(f"[{group}] HTTP {code} {sec:.2f}초 retries={retries} fallbacks={fallbacks} :: {body}")
        print(f"  Mock이 받은 요청: {client.get(f'{MOCK}/stats').json()}")


def cooldown_round(label, n=20):
    client.post(f"{MOCK}/reset")
    status = Counter()
    for i in range(1, n + 1):
        code, sec, retries, fallbacks, body = call("mixed")
        status[code] += 1
        if code != 200 or i <= 3:
            print(f"  [mixed #{i}] HTTP {code} {sec:.2f}초 retries={retries} :: {body}")
    got = client.get(f"{MOCK}/stats").json()
    print(f"{label}: 성공 {status[200]} · 실패 {n - status[200]} · "
          f"고장 배포 호출 {got.get('e500-mixed', 0)}회 · 정상 배포 호출 {got.get('ok-mixed', 0)}회")


def cooldown():
    cooldown_round("1차")
    cooldown_round("2차")
    print(f"... 쿨다운({COOLDOWN}초)이 끝나도록 {COOLDOWN + 5}초 기다림")
    time.sleep(COOLDOWN + 5)
    cooldown_round("3차 (쿨다운 이후)")


{"retry": retry, "cooldown": cooldown}[sys.argv[1] if len(sys.argv) > 1 else "retry"]()
