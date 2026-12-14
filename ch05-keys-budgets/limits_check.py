"""07-2. 가상 키·팀에 건 제한이 각각 어떤 응답을 돌려주는지 확인한다.

사용법 (실험 이름을 하나 이상 띄어 쓴다. 생략하면 전부):
    python limits_check.py
    python limits_check.py tpm team
실험 이름: models, rpm, tpm, team, expiry
키 값은 출력하지 않는다. 키 별칭 뒤에 실행 시각을 붙여 다시 돌려도 겹치지 않게 한다.
"""
import os
import sys
import time

import httpx
from dotenv import load_dotenv

load_dotenv()

BASE = os.environ.get("LITELLM_BASE_URL", "http://localhost:4000")
MASTER = {"Authorization": f"Bearer {os.environ['LITELLM_MASTER_KEY']}"}
RUN = time.strftime("%H%M%S")
QUESTION = [{"role": "user", "content": "1+1은? 숫자만 답하세요."}]

client = httpx.Client(base_url=BASE, timeout=120)


def new_key(alias, **limits):
    r = client.post("/key/generate", headers=MASTER, json={"key_alias": f"{alias}-{RUN}", **limits})
    r.raise_for_status()
    return r.json()["key"]


def chat(key, model="fast", **extra):
    r = client.post("/v1/chat/completions", headers={"Authorization": f"Bearer {key}"},
                    json={"model": model, "messages": QUESTION, **extra})
    body = r.json()
    if r.status_code == 200:
        return r.status_code, body["usage"]["total_tokens"], "OK"
    return r.status_code, 0, str(body.get("error", {}).get("message", body))[:110]


def models():
    print("== 허용 모델 (models=['fast'])")
    key = new_key("lim-models", models=["fast"])
    for m in ("fast", "smart"):
        code, _, msg = chat(key, m, max_tokens=200)
        print(f"  [{m}] HTTP {code} :: {msg}")


def rpm():
    print("== RPM (rpm_limit=2)")
    key = new_key("lim-rpm", models=["fast"], rpm_limit=2)
    for i in range(1, 4):
        code, _, msg = chat(key, max_tokens=200)
        print(f"  {i}번째 HTTP {code} :: {msg}")


def tpm():
    print("== TPM (같은 질문을 최대 8번, 한 분 안에)")
    cases = [(20, 20), (20, None), (100, 20), (300, 20), (300, 200)]
    for limit, max_tokens in cases:
        # 키 별칭은 중복될 수 없다(400). 한도와 max_tokens를 둘 다 붙인다
        key = new_key(f"lim-tpm{limit}-mt{max_tokens}", models=["fast"], tpm_limit=limit)
        extra = {"max_tokens": max_tokens} if max_tokens else {}
        passed, used, first_block = 0, 0, ""
        for _ in range(8):
            code, tokens, msg = chat(key, **extra)
            if code != 200:
                first_block = f"{code} {msg[:70]}"
                break
            passed += 1
            used += tokens
        print(f"  tpm_limit={limit:<4} max_tokens={str(max_tokens):<5} → 통과 {passed}회 "
              f"(실사용 {used}토큰){'  | 막힘: ' + first_block if first_block else ''}")


def team():
    print("== 팀 (models=['fast'], max_budget=0.02)")
    r = client.post("/team/new", headers=MASTER,
                    json={"team_alias": f"research-{RUN}", "models": ["fast"], "max_budget": 0.02})
    r.raise_for_status()
    team_id = r.json()["team_id"]
    print(f"  team_id: {team_id[:8]}…")
    key_a = new_key("research-a", team_id=team_id)
    key_b = new_key("research-b", team_id=team_id, models=["smart"])   # 키는 smart 허용, 팀은 fast만
    for label, key, m in (("research-a → fast", key_a, "fast"),
                          ("research-a → smart", key_a, "smart"),
                          ("research-b(키: smart 허용) → smart", key_b, "smart"),
                          ("research-b(키: smart 허용) → fast", key_b, "fast")):
        code, _, msg = chat(key, m, max_tokens=200)
        print(f"  [{label}] HTTP {code} :: {msg}")


def expiry():
    print("== 유효 기간 (duration=20s)")
    key = new_key("lim-expiry", models=["fast"], duration="20s")
    auth = {"Authorization": f"Bearer {key}"}
    print(f"  발급 직후: HTTP {client.get('/v1/models', headers=auth).status_code}")
    time.sleep(25)
    r = client.get("/v1/models", headers=auth)
    print(f"  25초 뒤:   HTTP {r.status_code} :: {str(r.json().get('error', {}).get('message', ''))[:110]}")


STEPS = {"models": models, "rpm": rpm, "tpm": tpm, "team": team, "expiry": expiry}
for name in sys.argv[1:] or STEPS:
    STEPS[name]()
