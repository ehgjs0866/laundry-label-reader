"""Gemini가 적은 기호의 특징(모양, X, 글자, 밑줄 등)을 KS K 0021 번호로 바꾸는 규칙.

모델이 59개 번호 중에서 바로 고르면 비슷한 번호를 자주 헷갈린다.
그래서 모델에게는 보이는 것만 적게 하고, 번호는 여기서 정해진 규칙으로 정한다.
"""
import re

UNKNOWN = "UNKNOWN"
SHAPES = ["세탁기", "물통", "삼각형", "다리미", "원", "비튼 천", "해 모양 원", "사각형 안의 원", "기타"]

# 세탁기 기호: (온도, 강도) -> 번호
MACHINE = {
    (95, ""): "101", (70, ""): "102", (60, ""): "103", (60, "약"): "104",
    (50, ""): "105", (50, "약"): "106", (40, ""): "107", (40, "약"): "108",
    (40, "매우 약"): "109", (30, ""): "110", (30, "약"): "111", (30, "매우 약"): "112",
}
# 드라이클리닝 원: 용제 글자 -> (일반, 약하게)
SOLVENTS = {"석유": ("403", "404"), "메테인": ("405", "406"), "실리콘": ("407", "408")}


def numbers(text: str) -> list[int]:
    """온도 숫자만 뽑는다. 다리미 단계 표시(1, 2, 3)는 빼고, 단계가 온도에 붙어 "2160"처럼 읽히면 떼어낸다."""
    found = [int(n) for n in re.findall(r"\d+", text)]
    return [n % 1000 if n >= 1000 else n for n in found if n >= 10]


def strength(text: str) -> str:
    if "매우" in text:
        return "매우 약"
    return "약" if "약" in text else ""


def to_code(symbol: dict) -> str:
    """특징 하나를 번호 하나로 바꾼다. 규칙에 맞지 않으면 UNKNOWN."""
    shape = symbol.get("shape", "기타")
    crossed = bool(symbol.get("crossed"))
    temps = numbers(str(symbol.get("text", "")))
    text = str(symbol.get("text", "")).replace(" ", "")
    temp = max(temps) if temps else None  # 옛 라벨의 "80-120℃"는 높은 쪽 온도로 본다.

    if shape == "세탁기":
        if crossed or temp is None:
            return UNKNOWN
        if temp == 30 and "중성" in text:
            return "113"
        return MACHINE.get((temp, strength(text)), MACHINE.get((temp, ""), UNKNOWN))

    if shape == "물통":
        if crossed:
            return "118"
        if "손" not in text or temp not in (30, 40):  # "손세탁" 글자 없는 물통은 해외 기호
            return UNKNOWN
        if "중성" in text:  # "약"이 빠진 옛 라벨도 중성이면 매우 약한 손세탁으로 본다.
            return "116" if temp == 40 else "117"
        return "114" if temp == 40 else "115"

    if shape == "삼각형":
        chlorine, oxygen = "염소" in text, "산소" in text
        if crossed:
            if chlorine and oxygen or not (chlorine or oxygen):
                return "206"
            return "202" if chlorine else "204"
        if chlorine and oxygen:
            return "205"
        if chlorine:
            return "201"
        return "203" if oxygen else UNKNOWN

    if shape == "다리미":
        if crossed:
            return "308"
        if symbol.get("steam_crossed"):
            return "307"
        if temp is None:  # 점으로 온도를 나타내는 해외 기호
            return UNKNOWN
        base = "301" if temp >= 180 else "303" if temp >= 140 else "305"
        return str(int(base) + 1) if symbol.get("wave_under") else base

    if shape == "원":
        if re.search(r"[A-Za-z]", text):  # P, F 같은 영문자가 있는 해외 기호
            return UNKNOWN
        lines = int(symbol.get("underlines") or 0)
        if "웨트" in text:
            return "414" if crossed else {0: "411", 1: "412"}.get(lines, "413")
        if crossed:
            return "410"
        if "전문점" in text:
            return "409"
        for solvent, (normal, gentle) in SOLVENTS.items():
            if solvent in text:
                return gentle if lines else normal
        return "402" if lines else "401"

    if shape == "비튼 천":
        return "502" if crossed else "501"

    if shape == "해 모양 원":
        if "옷걸이" in text:
            code = 601
        elif "뉘어" in text:
            code = 605
        else:
            return UNKNOWN
        return str(code + bool(symbol.get("shade")) + 2 * ("비탈수" in text))

    if shape == "사각형 안의 원":
        if crossed:
            return "611"
        return {80: "609", 60: "610"}.get(temp, UNKNOWN)

    return UNKNOWN


def describe(symbol: dict) -> str:
    """로그에 남길 한 줄 설명."""
    parts = [symbol.get("shape", "?")]
    if symbol.get("text"):
        parts.append(f"글자 '{symbol['text']}'")
    for key, name in (("crossed", "X"), ("wave_under", "아래 물결선"), ("shade", "빗금"), ("steam_crossed", "스팀 금지")):
        if symbol.get(key):
            parts.append(name)
    if symbol.get("underlines"):
        parts.append(f"밑줄 {symbol['underlines']}개")
    return ", ".join(parts)
