"""07-3. 비용 계산을 검산하고, 사용액이 DB에 언제 남는지, 재시작에도 남는지 확인한다.

사용법 (실험 이름을 하나 이상 띄어 쓴다. 생략하면 전부):
    python cost_check.py
    python cost_check.py verify lag
실험 이름: verify, lag, restart
restart는 docker compose로 Proxy를 재시작한다(이 폴더에서 실행).
"""
import os
import subprocess
import sys
import time

import httpx
from dotenv import load_dotenv

load_dotenv()

BASE = os.environ.get("LITELLM_BASE_URL", "http://localhost:4000")
MASTER = {"Authorization": f"Bearer {os.environ['LITELLM_MASTER_KEY']}"}
RUN = time.strftime("%H%M%S")
HERE = os.path.dirname(os.path.abspath(__file__))

client = httpx.Client(base_url=BASE, timeout=120)


def new_key(alias, **limits):
    r = client.post("/key/generate", headers=MASTER, json={"key_alias": f"{alias}-{RUN}", **limits})
    r.raise_for_status()
    return r.json()["key"]


def chat(key, model, **extra):
    r = client.post("/v1/chat/completions", headers={"Authorization": f"Bearer {key}"},
                    json={"model": model, "messages": [{"role": "user", "content": "1+1은? 숫자만 답하세요."}], **extra})
    msg = "OK" if r.status_code == 200 else str(r.json().get("error", {}).get("message", ""))[:100]
    return r.status_code, msg


def key_spend(key):
    return client.get("/key/info", headers=MASTER, params={"key": key}).json()["info"]["spend"]


def wait_ready():
    for _ in range(120):
        try:
            if '"db":"connected"' in client.get("/health/readiness", timeout=2).text:
                return
        except httpx.HTTPError:
            pass
        time.sleep(1)


def verify():
    print("== 비용 검산 (각 모델 1회, max_tokens=200)")
    prices = {}
    for d in client.get("/model/info", headers=MASTER).json()["data"]:
        mi = d["model_info"]
        prices[d["model_name"]] = (mi.get("input_cost_per_token") or 0, mi.get("output_cost_per_token") or 0)
    key = new_key("cost-verify", models=["fast", "smart", "deep", "mock"])
    for m in ("fast", "smart", "deep", "mock"):
        chat(key, m, max_tokens=200)
    time.sleep(8)  # DB 반영 대기
    logs = client.get("/spend/logs", headers=MASTER, params={"api_key": key}).json()
    total = 0.0
    for row in sorted(logs, key=lambda r: r["startTime"]):
        pin, pout = prices[row["model_group"]]
        expect = row["prompt_tokens"] * pin + row["completion_tokens"] * pout
        total += row["spend"]
        print(f"  {row['model_group']:<6} {row['model']:<28} 토큰 {row['prompt_tokens']:>3}+{row['completion_tokens']:<3} "
              f"기록 ${row['spend']:.7f}  검산 ${expect:.7f}  {'일치' if abs(expect - row['spend']) < 1e-12 else '불일치'}")
    print(f"  /spend/logs 합계 ${total:.7f} · /key/info spend ${key_spend(key):.7f}")


def lag():
    print("== DB 반영 시간 (mock 1회 호출 후 /key/info를 0.5초 간격으로 조회)")
    key = new_key("cost-lag", models=["mock"])
    print(f"  호출 전 spend={key_spend(key)}")
    chat(key, "mock")
    start = time.time()
    while time.time() - start < 30:
        s = key_spend(key)
        if s:
            print(f"  {time.time() - start:.1f}초 뒤 spend={s:.4f}")
            return
        time.sleep(0.5)
    print("  30초 안에 반영되지 않음")


def restart_case(wait_before):
    key = new_key(f"cost-restart-w{wait_before}", models=["mock"], max_budget=0.03)
    for i in (1, 2):
        code, msg = chat(key, "mock")
        print(f"  재시작 전 {i}번째 HTTP {code} :: {msg}")
    time.sleep(wait_before)
    print(f"  재시작 직전 DB spend={key_spend(key):.4f} → docker compose restart litellm")
    subprocess.run(["docker", "compose", "restart", "litellm"], cwd=HERE, check=True, capture_output=True)
    wait_ready()
    print(f"  재시작 후 DB spend={key_spend(key):.4f}")
    for i in range(1, 5):
        code, msg = chat(key, "mock")
        print(f"  재시작 후 {i}번째 HTTP {code} :: {msg}")
        if code != 200:
            break


def restart():
    print("== 재시작 후에도 사용액이 남나 (max_budget=$0.03, mock은 호출당 $0.01)")
    print("-- (A) 책 조건: 2회 호출 후 6초 기다렸다가 재시작")
    restart_case(6)
    print("-- (B) 2회 호출 직후 바로 재시작 (DB 반영 전)")
    restart_case(0)


STEPS = {"verify": verify, "lag": lag, "restart": restart}
for name in sys.argv[1:] or STEPS:
    STEPS[name]()
