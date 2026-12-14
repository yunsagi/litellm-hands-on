"""06-4. 내장 난이도 라우터의 판정과 비용을 '전부 smart'와 비교한다.

사용법: python complexity_probe.py
결과는 표준 출력과 complexity_probe.json에 남긴다.
"""
import json
import os
from concurrent.futures import ThreadPoolExecutor

import httpx
from dotenv import load_dotenv

load_dotenv()

PROXY = os.environ.get("ROUTER_BASE_URL", "http://localhost:4002")
KEY = os.environ["LITELLM_MASTER_KEY"]
MAX_TOKENS = 400

# 배포 ID → 모델 (ID는 설정 내용으로 정해져서 Proxy가 달라도 같다)
MODEL_BY_ID = {}

QUESTIONS = [
    ("SIMPLE", "안녕하세요!", "Hi there!"),
    ("SIMPLE", "1+1은?", "What is 1+1?"),
    ("SIMPLE", "프랑스의 수도는?", "What is the capital of France?"),
    ("MEDIUM", "캐시(cache)가 무엇인지 설명해 주세요.", "Explain what a cache is."),
    ("MEDIUM", "회의 일정이 바뀌었다고 알리는 짧은 이메일을 써 주세요.",
     "Write a short email announcing that a meeting has been rescheduled."),
    ("MEDIUM", "파이썬으로 리스트를 정렬하는 예시 코드를 보여 주세요.",
     "Show example Python code that sorts a list."),
    ("COMPLEX", "다음 코드의 버그를 고쳐 주세요.\ndef avg(xs):\n    return sum(xs) / len(xs)\n빈 리스트가 들어오면 문제가 생깁니다.",
     "Fix the bug in this code.\ndef avg(xs):\n    return sum(xs) / len(xs)\nIt fails on an empty list."),
    ("COMPLEX", "10명 규모 스타트업에 마이크로서비스와 모놀리식 아키텍처 중 무엇이 맞는지 장단점을 비교해 주세요.",
     "Compare microservices and monolithic architecture for a 10-person startup, with trade-offs."),
    ("COMPLEX", "장애가 나도 멈추지 않는 고가용성 PostgreSQL 클러스터를 설계해 주세요.",
     "Design a highly available PostgreSQL cluster that survives node failures."),
    ("REASONING", "단계별로 생각해서 루트 2가 무리수임을 증명해 주세요.",
     "Think step by step and prove that the square root of 2 is irrational."),
    ("REASONING", "A는 'B는 거짓말쟁이다', B는 'C는 거짓말쟁이다', C는 'A와 B 모두 거짓말쟁이다'라고 말했습니다. 진실만 말하는 사람과 거짓만 말하는 사람이 섞여 있을 때 누가 거짓말쟁이인지 추론해 주세요.",
     "A says 'B is a liar', B says 'C is a liar', C says 'A and B are both liars'. Each person always lies or always tells the truth. Reason out who is lying."),
    ("REASONING", "100만 원을 연 5% 복리로 10년 두면 얼마가 되는지 단계별로 계산해 주세요.",
     "Calculate step by step how much 1,000,000 won grows to at 5% annual compound interest over 10 years."),
]


def ask(client, model, text):
    r = client.post(f"{PROXY}/v1/chat/completions",
                    headers={"Authorization": f"Bearer {KEY}"},
                    json={"model": model, "max_tokens": MAX_TOKENS,
                          "messages": [{"role": "user", "content": text}]})
    h, body = r.headers, r.json()
    return {
        "status": r.status_code,
        "tier": h.get("x-litellm-complexity-router-tier"),
        "score": h.get("x-litellm-complexity-router-score"),
        "model_id": (h.get("x-litellm-model-id") or "")[:8],
        "cost": float(h.get("x-litellm-response-cost") or 0),
        "out_tokens": (body.get("usage") or {}).get("completion_tokens"),
    }


def main():
    with httpx.Client(timeout=300) as client:
        # 별칭별 배포 ID 알아내기 (가장 싼 fast로 1번, smart/deep은 /model/info로)
        info = client.get(f"{PROXY}/model/info", headers={"Authorization": f"Bearer {KEY}"}).json()
        for d in info["data"]:
            MODEL_BY_ID[d["model_info"]["id"][:8]] = d["model_name"]

        jobs = [(exp, lang, text) for exp, ko, en in QUESTIONS for lang, text in (("ko", ko), ("en", en))]
        with ThreadPoolExecutor(4) as pool:
            auto = list(pool.map(lambda j: ask(client, "auto", j[2]), jobs))
            smart = list(pool.map(lambda j: ask(client, "smart", j[2]), jobs))

    rows = []
    print(f"{'기대':<9} {'언어'} {'판정':<9} {'점수':>6}  {'실제 모델':<6} {'출력':>4}  {'auto 비용':>10}  {'smart 비용':>10}  질문")
    for (exp, lang, text), a, s in zip(jobs, auto, smart):
        a["model"] = MODEL_BY_ID.get(a["model_id"], a["model_id"])
        rows.append({"expected": exp, "lang": lang, "question": text, "auto": a, "smart": s})
        score = f"{float(a['score']):+.2f}" if a["score"] else "-"
        print(f"{exp:<9} {lang:<4} {a['tier'] or '-':<9} {score:>6}  {a['model']:<6} {a['out_tokens'] or '-':>4}"
              f"  ${a['cost']:.6f}  ${s['cost']:.6f}  {text.splitlines()[0][:28]}")

    for lang in ("ko", "en"):
        hit = sum(r["auto"]["tier"] == r["expected"] for r in rows if r["lang"] == lang)
        print(f"일치 ({lang}): {hit}/12")
    ca = sum(r["auto"]["cost"] for r in rows)
    cs = sum(r["smart"]["cost"] for r in rows)
    over = [r["auto"]["out_tokens"] for r in rows if (r["auto"]["out_tokens"] or 0) > MAX_TOKENS]
    print(f"총비용: auto ${ca:.4f} / 전부 smart ${cs:.4f} → {ca / cs:.0%}")
    print(f"max_tokens={MAX_TOKENS}를 넘긴 auto 응답: {len(over)}개 {over}")
    with open("complexity_probe.json", "w") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)


main()
