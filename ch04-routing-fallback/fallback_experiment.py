"""06-2. 재시도·타임아웃·Fallback이 실제로 몇 번, 몇 초를 쓰는지 잰다.

사용법: python fallback_experiment.py [그룹 ...]   (기본: primary slow limited)
"""
import os
import sys
import time

import httpx
from dotenv import load_dotenv

load_dotenv()

PROXY = os.environ.get("ROUTER_BASE_URL", "http://localhost:4002")
MOCK = os.environ.get("MOCK_URL", "http://localhost:8901")
KEY = os.environ["LITELLM_MASTER_KEY"]
GROUPS = sys.argv[1:] or ["primary", "slow", "limited"]

with httpx.Client(timeout=120) as client:
    for group in GROUPS:
        client.post(f"{MOCK}/reset")
        start = time.time()
        resp = client.post(
            f"{PROXY}/v1/chat/completions",
            headers={"Authorization": f"Bearer {KEY}"},
            json={"model": group, "messages": [{"role": "user", "content": "hi"}]},
        )
        elapsed = time.time() - start
        h = resp.headers
        if resp.status_code == 200:
            body = resp.json()["choices"][0]["message"]["content"]
        else:
            body = resp.json().get("error", {}).get("message", "")[:80]
        print(f"[{group}] HTTP {resp.status_code} {elapsed:.2f}초 "
              f"retries={h.get('x-litellm-attempted-retries', '-')} "
              f"fallbacks={h.get('x-litellm-attempted-fallbacks', '-')} "
              f"model-id={h.get('x-litellm-model-id', '-')[:8]} :: {body}")
        print(f"  Mock이 받은 요청: {client.get(f'{MOCK}/stats').json()}")
