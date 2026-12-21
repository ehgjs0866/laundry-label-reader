"""Gemini API 호출. 키는 .env 파일의 GEMINI_API_KEY에서 읽는다."""
import base64
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-3.1-flash-lite"
TIMEOUT = 90  # 초
RETRY_WAIT = 3  # 초


class GeminiError(Exception):
    """화면에 그대로 보여줄 수 있는 오류."""


def setting(name: str, default: str = "") -> str:
    """환경 변수를 먼저 보고, 없으면 .env에서 찾는다."""
    if os.environ.get(name):
        return os.environ[name].strip()
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() == name:
                return value.strip().strip("\"'") or default
    return default


def has_key() -> bool:
    return bool(setting("GEMINI_API_KEY"))


def image_part(data: bytes) -> dict:
    if data.startswith(b"\x89PNG"):
        mime = "image/png"
    elif data.startswith(b"RIFF"):
        mime = "image/webp"
    else:
        mime = "image/jpeg"
    return {"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode("ascii")}}


def ask_json(parts: list[dict], schema: dict, log=print) -> dict:
    """parts를 보내고 schema 모양의 JSON 답을 받는다. 진행 상황은 log로 알린다."""
    model = setting("GEMINI_MODEL", DEFAULT_MODEL)
    body = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "responseFormat": {"text": {"mimeType": "APPLICATION_JSON", "schema": schema}}
        },
    }
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        URL.format(model=model),
        data=data,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": setting("GEMINI_API_KEY"),
        },
    )
    for last_try in (False, True):
        log(f"Gemini에 요청 보냄 (모델 {model}, {len(data) / 1024:.0f}KB). 최대 {TIMEOUT}초 기다림")
        start = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                answer = json.load(response)
            break
        except urllib.error.HTTPError as error:
            detail = error_detail(error)
            log(f"Gemini 오류 HTTP {error.code} ({time.monotonic() - start:.1f}초): {detail or '설명 없음'}")
            if error.code < 500 or last_try:
                raise GeminiError(explain(error.code, detail)) from None
            log(f"서버 쪽 오류라 {RETRY_WAIT}초 뒤 한 번 더 시도")
            time.sleep(RETRY_WAIT)
        except (OSError, ValueError) as error:
            log(f"연결 실패 ({time.monotonic() - start:.1f}초): {type(error).__name__}: {error}")
            raise GeminiError("Gemini에 연결하지 못했습니다. 인터넷 연결을 확인하고 다시 시도하세요.") from None
    log(f"Gemini 응답 받음 ({time.monotonic() - start:.1f}초)")

    try:
        parts = answer["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        return json.loads(text)
    except (KeyError, IndexError, TypeError, ValueError):
        log(f"응답을 해석하지 못함: {json.dumps(answer, ensure_ascii=False)[:500]}")
        raise GeminiError("Gemini가 읽을 수 없는 답을 보냈습니다. 다시 시도하세요.") from None


def error_detail(error: urllib.error.HTTPError) -> str:
    try:
        detail = str(json.load(error)["error"]["message"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    # 로그에 키가 남지 않게 한다.
    return detail.replace(setting("GEMINI_API_KEY") or "\0", "(키)")[:400]


def explain(code: int, detail: str) -> str:
    if "API key" in detail or code in (401, 403):
        return "API 키가 맞지 않거나 권한이 없습니다. .env의 GEMINI_API_KEY를 확인하세요."
    if code == 429:
        return "Gemini 사용 한도를 넘었습니다. 잠시 뒤에 다시 시도하세요."
    if code == 404:
        return "모델을 찾을 수 없습니다. .env의 GEMINI_MODEL을 확인하세요."
    if code >= 500:
        return "Gemini 서버가 바쁩니다. 잠시 뒤에 다시 시도하세요."
    return f"Gemini 오류 {code}: {detail}"
