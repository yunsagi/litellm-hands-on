"""03-2. 모델마다 네 가지 기능(Streaming, Tool Calling, Structured Output, JSON 모드)을 검사한다.

사용법: python compat_check.py [모델 ...]
"""
import json
import sys
import time

from dotenv import load_dotenv
import litellm

load_dotenv()

DEFAULT_MODELS = [
    "anthropic/claude-sonnet-5-5",
    "gemini/gemini-3.8-flash",
]
TIMEOUT = 240  # Gemini 무료 등급은 한 번에 수십 초 걸리기도 한다

WEATHER_TOOL = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "도시의 현재 날씨를 조회한다",
        "parameters": {
            "type": "object",
            "properties": {"city": {"type": "string"}},
            "required": ["city"],
        },
    },
}

CITY_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "city_info",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "city": {"type": "string"},
                "country": {"type": "string"},
                "population_million": {"type": "number"},
            },
            "required": ["city", "country", "population_million"],
            "additionalProperties": False,
        },
    },
}


def completion(**kwargs):
    return litellm.completion(timeout=TIMEOUT, **kwargs)


def check_stream(model):
    stream = completion(
        model=model,
        messages=[{"role": "user",
                   "content": "숫자 1부터 5까지 쉼표로 이어서 쓰세요. 숫자만."}],
        stream=True,
    )
    text = "".join(chunk.choices[0].delta.content or "" for chunk in stream)
    return text.strip()


def check_tool(model):
    response = completion(
        model=model,
        messages=[{"role": "user", "content": "서울 날씨 알려줘"}],
        tools=[WEATHER_TOOL],
    )
    call = response.choices[0].message.tool_calls[0]
    # 원문 문자열도 함께 보여 준다(유니코드 이스케이프 확인용)
    return f"{call.function.name}({json.loads(call.function.arguments)})  원문={call.function.arguments!r}"


def check_tool_roundtrip(model):
    """도구 호출을 받고, 도구 결과를 다시 보내 최종 답까지 받는다."""
    messages = [{"role": "user", "content": "서울 날씨 알려줘"}]
    first = completion(model=model, messages=messages, tools=[WEATHER_TOOL])
    message = first.choices[0].message
    call = message.tool_calls[0]
    messages.append(message.model_dump())
    result = {"city": "서울", "temp_c": 18, "sky": "맑음"}
    messages.append({"role": "tool", "tool_call_id": call.id,
                     "content": json.dumps(result, ensure_ascii=False)})
    final = completion(model=model, messages=messages, tools=[WEATHER_TOOL])
    answer = final.choices[0].message.content or ""
    assert "18" in answer, f"도구 결과(18도)가 답에 없음: {answer[:60]}"
    return " ".join(answer.split())[:50]


def check_structured(model):
    response = completion(
        model=model,
        messages=[{"role": "user", "content": "대한민국 수도의 정보를 알려줘."}],
        response_format=CITY_SCHEMA,
    )
    return json.loads(response.choices[0].message.content)


def check_json_mode(model):
    response = completion(
        model=model,
        messages=[{"role": "user",
                   "content": "한국의 큰 도시 세 곳을 JSON 객체로 알려줘."}],
        response_format={"type": "json_object"},
    )
    content = response.choices[0].message.content
    try:
        return list(json.loads(content).keys())
    except json.JSONDecodeError:
        print("      (응답 원문) " + repr(content[:200]))
        raise


CHECKS = [
    ("Streaming", check_stream),
    ("Tool Calling", check_tool),
    ("Tool 결과 반영", check_tool_roundtrip),
    ("Structured Output", check_structured),
    ("JSON 모드", check_json_mode),
]


def main(models):
    for model in models:
        print(f"=== {model}", flush=True)
        for name, check in CHECKS:
            start = time.time()
            try:
                result, status = check(model), "OK  "
            except Exception as e:
                result, status = f"{type(e).__name__}: {str(e).splitlines()[0][:120]}", "실패"
            print(f"  {name:<18} {status}  {time.time() - start:5.1f}s  {result}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:] or DEFAULT_MODELS)
