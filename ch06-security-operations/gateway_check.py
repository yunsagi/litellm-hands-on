"""09-1. 운영용 Gateway를 "외부" 위치에서 시험한다.

사용법: python gateway_check.py <Gateway-IP>
    <Gateway-IP>는 127.0.0.1이 아닌 사설망 IP를 준다 (같은 네트워크의 다른 기기가 보는 조건).
가상 키는 관리 입구(127.0.0.1:8444)에서 마스터 키로 발급한다. 키 값은 출력하지 않는다.
"""
import os
import socket
import ssl
import sys
import time

import httpx
from dotenv import load_dotenv

load_dotenv()

HOST = sys.argv[1] if len(sys.argv) > 1 else sys.exit(__doc__)
HERE = os.path.dirname(os.path.abspath(__file__))
MASTER = {"Authorization": f"Bearer {os.environ['LITELLM_MASTER_KEY']}"}
CA = ssl.create_default_context(cafile=os.path.join(HERE, "certs", "ca.crt"))
PUBLIC = f"https://{HOST}:8443"


def issue_virtual_key():
    """관리 입구(서버 안)에서만 할 수 있는 일."""
    r = httpx.post("http://127.0.0.1:8444/key/generate", headers=MASTER, timeout=30,
                   json={"key_alias": f"gw-check-{time.strftime('%H%M%S')}", "models": ["fast"]})
    r.raise_for_status()
    return r.json()["key"]


def http(method, url, headers=None, verify=CA, **kw):
    try:
        r = httpx.request(method, url, headers=headers, verify=verify, timeout=60, **kw)
        return f"{r.status_code} {r.text.strip()[:60]!r}" if r.status_code != 200 else "200"
    except httpx.ConnectError as e:
        return f"연결 실패 ({type(e.__cause__ or e).__name__}: {str(e)[:50]})"
    except httpx.HTTPError as e:
        return f"{type(e).__name__}: {str(e)[:60]}"


def tcp(port):
    try:
        socket.create_connection((HOST, port), timeout=3).close()
        return "열림 (TCP 연결 성공)"
    except OSError as e:
        return f"연결 실패 ({e.strerror or type(e).__name__})"


key = issue_virtual_key()
VK = {"Authorization": f"Bearer {key}"}
chat = {"model": "fast", "max_tokens": 200, "messages": [{"role": "user", "content": "1+1은? 숫자만 답하세요."}]}

tests = [
    ("모델 호출 (가상 키, HTTPS 8443)", lambda: http("POST", f"{PUBLIC}/v1/chat/completions", VK, json=chat)),
    ("모델 목록 (가상 키)", lambda: http("GET", f"{PUBLIC}/v1/models", VK)),
    ("상태 확인 /health/readiness", lambda: http("GET", f"{PUBLIC}/health/readiness")),
    ("키 발급 (마스터 키라도)", lambda: http("POST", f"{PUBLIC}/key/generate", MASTER, json={})),
    ("관리 UI /ui", lambda: http("GET", f"{PUBLIC}/ui")),
    ("지표 /metrics/ (마스터 키라도)", lambda: http("GET", f"{PUBLIC}/metrics/", MASTER)),
    ("사용 기록 /spend/logs (마스터 키라도)", lambda: http("GET", f"{PUBLIC}/spend/logs", MASTER)),
    ("경로 우회 /v1/models/../key/generate", lambda: http("POST", f"{PUBLIC}/v1/models/%2e%2e/key/generate", MASTER, json={})),
    ("CA를 신뢰하지 않는 클라이언트", lambda: http("GET", f"{PUBLIC}/v1/models", VK, verify=True)),
    ("8443에 HTTP로 요청", lambda: http("GET", f"http://{HOST}:8443/v1/models", VK)),
    ("관리 입구 8444", lambda: tcp(8444)),
    ("LiteLLM 4000 직접", lambda: tcp(4000)),
    ("PostgreSQL 5432", lambda: tcp(5432)),
]
print(f"== 외부({HOST})에서 시험")
for name, run in tests:
    print(f"  {name:<36} → {run()}")
