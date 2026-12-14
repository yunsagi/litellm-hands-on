"""07-4. 예산·팀·동시 요청 제한이 실제로 막히는지, 몇 번째에, 어떤 응답으로 막히는지 기록한다.

사용법 (실험 이름을 하나 이상 띄어 쓴다. 생략하거나 all이면 전부):
    python keys_lab.py all
    python keys_lab.py budget
    python keys_lab.py team burst
실험 이름: budget, team, burst, duration
mock 모델은 호출당 정확히 $0.01 (입력 10 × 0.0005 + 출력 5 × 0.001, 07-3)
키 값은 출력하지 않는다. 별칭 뒤에 실행 시각을 붙여 다시 돌려도 겹치지 않게 한다.
"""
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
from dotenv import load_dotenv

load_dotenv()

BASE = os.environ.get("LITELLM_BASE_URL", "http://localhost:4000")
MASTER = {"Authorization": f"Bearer {os.environ['LITELLM_MASTER_KEY']}"}
RUN = time.strftime("%H%M%S")

client = httpx.Client(base_url=BASE, timeout=60)


def admin(path, body):
    r = client.post(path, headers=MASTER, json=body)
    r.raise_for_status()
    return r.json()


def new_key(alias, **fields):
    return admin("/key/generate", {"key_alias": f"{alias}-{RUN}", **fields})["key"]


def chat(key, model="mock", max_tokens=None):
    body = {"model": model, "messages": [{"role": "user", "content": "hi"}]}
    if max_tokens is not None:
        body["max_tokens"] = max_tokens
    r = httpx.post(f"{BASE}/v1/chat/completions", headers={"Authorization": f"Bearer {key}"},
                   json=body, timeout=60)
    msg = "OK" if r.status_code == 200 else str(r.json().get("error", {}).get("message", ""))
    return r.status_code, msg


def spend(key):
    return client.get("/key/info", headers=MASTER, params={"key": key}).json()["info"]["spend"]


def budget():
    print("== 실습 1: 키 예산 $0.03, 1초 간격 7번")
    for mt in (None, 5):
        print(f"-- max_tokens={mt}")
        key = new_key(f"budget-3c-mt{mt}", models=["mock"], max_budget=0.03)
        codes = []
        for i in range(1, 8):
            code, msg = chat(key, max_tokens=mt)
            codes.append(code)
            print(f"  {i}번째 HTTP {code} spend={spend(key):.4f} :: {msg[:100]}")
            time.sleep(1)
        print(f"  → 통과 {codes.count(200)}회")


def team():
    print("== 실습 2: 팀 예산 $0.02, 키 A·B 번갈아 (키 개별 예산 없음)")
    for mt in (None, 5):
        print(f"-- max_tokens={mt}")
        team_id = admin("/team/new", {"team_alias": f"budget-team-mt{mt}-{RUN}",
                                      "models": ["mock"], "max_budget": 0.02})["team_id"]
        keys = {"A": new_key(f"team-a-mt{mt}", team_id=team_id),
                "B": new_key(f"team-b-mt{mt}", team_id=team_id)}
        for i in range(1, 6):
            who = "AB"[(i - 1) % 2]
            code, msg = chat(keys[who], max_tokens=mt)
            print(f"  {i}번째 ({who}) HTTP {code} :: {msg[:90]}")
            time.sleep(1)


def burst():
    print("== 실습 3: 예산 $0.03 키에 요청 10개 동시")
    for mt in (None, 5):
        key = new_key(f"burst-mt{mt}", models=["mock"], max_budget=0.03)
        with ThreadPoolExecutor(10) as pool:
            codes = [c for c, _ in pool.map(lambda _: chat(key, max_tokens=mt), range(10))]
        time.sleep(12)  # DB 반영 대기
        print(f"  max_tokens={str(mt):<4} 성공 {codes.count(200)}개, 차단 {codes.count(422)}개 → {codes}"
              f"  · 최종 DB spend ${spend(key):.4f}")


def duration():
    print("== 더 해 보기: budget_duration=1d를 건 키의 초기화 예정 시각")
    key = new_key("budget-daily", models=["mock"], max_budget=0.05, budget_duration="1d")
    info = client.get("/key/info", headers=MASTER, params={"key": key}).json()["info"]
    for f in ("max_budget", "budget_duration", "budget_reset_at", "spend"):
        print(f"  {f}: {info.get(f)}")


STEPS = {"budget": budget, "team": team, "burst": burst, "duration": duration}
for name in (sys.argv[1:] if sys.argv[1:] and sys.argv[1] != "all" else STEPS):
    STEPS[name]()
