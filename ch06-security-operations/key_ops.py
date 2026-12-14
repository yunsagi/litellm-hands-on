"""09-2. 가상 키 차단·해제·삭제와 마스터 키 교체를 실측한다.

사용법 (실험 이름을 하나 이상 띄어 쓴다):
    python key_ops.py ops       # 가상 키 차단·해제·삭제, 재발급 API
    python key_ops.py rotate    # 마스터 키 교체: restart로 시도 → up -d로 재생성

관리 작업은 모두 관리 입구(127.0.0.1:8444)로 한다. 키 값은 출력하지 않는다.
rotate는 .env(링크면 원본 파일)의 LITELLM_MASTER_KEY를 새 값으로 바꾼다.
바꾸기 전 원본을 같은 폴더의 .env.bak-<시각>(권한 600)으로 백업한다.
"""
import os
import re
import secrets
import shutil
import subprocess
import sys
import time

import httpx
from dotenv import dotenv_values

HERE = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.realpath(os.path.join(HERE, ".env"))   # 링크를 따라간 원본
ADMIN = "http://127.0.0.1:8444"
RUN = time.strftime("%H%M%S")
QUESTION = {"model": "fast", "max_tokens": 200, "messages": [{"role": "user", "content": "1+1은? 숫자만 답하세요."}]}

client = httpx.Client(base_url=ADMIN, timeout=60)


def master():
    return dotenv_values(ENV_FILE)["LITELLM_MASTER_KEY"]


def auth(key):
    return {"Authorization": f"Bearer {key}"}


def new_key(alias):
    r = client.post("/key/generate", headers=auth(master()), json={"key_alias": f"{alias}-{RUN}", "models": ["fast"]})
    r.raise_for_status()
    return r.json()["key"]


def call(key):
    r = client.post("/v1/chat/completions", headers=auth(key), json=QUESTION)
    if r.status_code == 200:
        return "200 OK"
    return f"{r.status_code} {str(r.json().get('error', {}).get('message', r.text))[:90]!r}"


def admin_post(path, key):
    return client.post(path, headers=auth(master()), json={"key": key} if "delete" not in path else {"keys": [key]}).status_code


def ops():
    print("== 가상 키 차단·해제·삭제 (작업 직후 그 키로 바로 호출)")
    key = new_key("ops")
    print(f"  발급 직후                 → {call(key)}")
    for path in ("/key/block", "/key/unblock", "/key/delete"):
        code = admin_post(path, key)
        print(f"  {path:<13} HTTP {code} → {call(key)}")

    print("== 재발급 API (/key/{key}/regenerate)")
    key = new_key("regen")
    r = client.post(f"/key/{key}/regenerate", headers=auth(master()), json={})
    print(f"  HTTP {r.status_code} :: {r.text[:150]}")
    client.post("/key/delete", headers=auth(master()), json={"keys": [key]})


def compose(*args):
    env = {k: v for k, v in os.environ.items() if k not in ("LITELLM_MASTER_KEY", "POSTGRES_PASSWORD")}
    subprocess.run(["docker", "compose", *args], cwd=HERE, env=env, check=True, capture_output=True)


def wait_ready():
    start = time.time()
    while time.time() - start < 180:
        try:
            if '"db":"connected"' in client.get("/health/readiness", timeout=2).text:
                return time.time() - start
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    sys.exit("180초 안에 준비되지 않음")


def check(label, old, new, vkey):
    def info(k):
        return client.get("/key/info", headers=auth(k), params={"key": vkey}).status_code
    print(f"  [{label}] 이전 마스터 키 /key/info: {info(old)} · 새 마스터 키 /key/info: {info(new)} · "
          f"교체 전 가상 키 호출: {call(vkey)}")


def write_master(new):
    text = open(ENV_FILE).read()
    text, n = re.subn(r"(?m)^LITELLM_MASTER_KEY=.*$", f"LITELLM_MASTER_KEY={new}", text)
    assert n == 1, "LITELLM_MASTER_KEY 줄이 정확히 하나여야 한다"
    with open(ENV_FILE, "w") as f:   # 같은 파일을 덮어써서 링크와 권한(600)을 유지한다
        f.write(text)


def rotate():
    print(f"== 마스터 키 교체 (.env 원본: {os.path.relpath(ENV_FILE, os.path.dirname(HERE))})")
    old = master()
    vkey = new_key("before-rotate")
    backup = f"{ENV_FILE}.bak-{RUN}"
    shutil.copy2(ENV_FILE, backup)
    os.chmod(backup, 0o600)
    print(f"  백업: {os.path.relpath(backup, os.path.dirname(HERE))} (600)")

    new = "sk-" + secrets.token_hex(32)
    write_master(new)
    print("  1·2단계: 새 키 생성 → .env 수정 (값은 출력하지 않음)")

    print("  3단계(잘못된 방법): docker compose restart litellm")
    compose("restart", "litellm")
    print(f"    준비까지 {wait_ready():.0f}초")
    check("restart 후", old, new, vkey)

    print("  3단계(올바른 방법): docker compose up -d litellm")
    t0 = time.time()
    compose("up", "-d", "litellm")
    print(f"    재생성 명령 {time.time() - t0:.0f}초 + 준비까지 {wait_ready():.0f}초")
    check("up -d 후", old, new, vkey)


STEPS = {"ops": ops, "rotate": rotate}
for name in sys.argv[1:] or ["ops"]:
    STEPS[name]()
