"""06-1. Router가 요청을 배포에 어떻게 나누는지 Mock 서버의 카운터로 센다.

사용법: python route_experiment.py [요청 수] [반복 횟수] [모델 그룹]
예:     python route_experiment.py 100 4 pool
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

n = int(sys.argv[1]) if len(sys.argv) > 1 else 100
rounds = int(sys.argv[2]) if len(sys.argv) > 2 else 1
group = sys.argv[3] if len(sys.argv) > 3 else "pool"

total: Counter = Counter()
with httpx.Client(timeout=60) as client:
    for r in range(1, rounds + 1):
        client.post(f"{MOCK}/reset")
        start = time.time()
        status: Counter = Counter()
        for _ in range(n):
            resp = client.post(
                f"{PROXY}/v1/chat/completions",
                headers={"Authorization": f"Bearer {KEY}"},
                json={"model": group, "messages": [{"role": "user", "content": "hi"}]},
            )
            status[resp.status_code] += 1
        got = Counter(client.get(f"{MOCK}/stats").json())
        total += got
        print(f"{r}차 {n}회: {dict(sorted(got.items()))}  응답코드 {dict(status)}  {time.time() - start:.1f}s")

if rounds > 1:
    s = sum(total.values())
    share = ", ".join(f"{k} {v} ({v / s:.1%})" for k, v in sorted(total.items()))
    print(f"합계 {s}회: {share}")
