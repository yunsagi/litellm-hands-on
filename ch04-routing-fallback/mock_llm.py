"""06. 동작을 모델 이름으로 정하는 가짜 OpenAI 호환 서버

모델 이름      동작
ok            바로 정상 응답
ok-d500       500ms 기다린 뒤 정상 응답 (-d 뒤 숫자가 지연 ms, 다른 이름에도 붙일 수 있음)
e429          항상 429 (속도 제한)
e500          항상 500 (서버 오류)
flaky50       50% 확률로 500 (숫자가 실패 확률 %)
hang          응답하지 않음 (타임아웃 시험)

GET  /stats   모델 이름별로 받은 요청 수
POST /reset   카운터 초기화

실행: uvicorn mock_llm:app --host 127.0.0.1 --port 8901
"""
import asyncio
import random
import re
import time
import uuid
from collections import Counter

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI()
counts: Counter = Counter()


def error(status: int, message: str, kind: str) -> JSONResponse:
    return JSONResponse(status_code=status,
                        content={"error": {"message": message, "type": kind, "code": str(status)}})


@app.post("/v1/chat/completions")
@app.post("/chat/completions")
async def chat(request: Request):
    body = await request.json()
    model = body.get("model", "")
    counts[model] += 1

    delay = re.search(r"-d(\d+)", model)
    if delay:
        await asyncio.sleep(int(delay.group(1)) / 1000)

    if model.startswith("hang"):
        await asyncio.sleep(3600)
    if model.startswith("e429"):
        return error(429, "mock: rate limited", "rate_limit_error")
    if model.startswith("e500"):
        return error(500, "mock: internal error", "server_error")
    flaky = re.match(r"flaky(\d+)", model)
    if flaky and random.random() * 100 < int(flaky.group(1)):
        return error(500, "mock: flaky failure", "server_error")

    return {
        "id": f"chatcmpl-mock-{uuid.uuid4().hex[:8]}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [{
            "index": 0,
            "finish_reason": "stop",
            "message": {"role": "assistant", "content": f"mock answer from {model}"},
        }],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


@app.get("/stats")
async def stats():
    return dict(counts)


@app.post("/reset")
async def reset():
    counts.clear()
    return {"ok": True}
