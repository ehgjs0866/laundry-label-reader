"""1단계 재질별 세탁법 목록과 2단계 옷 사진으로 재질 추측.

guess_material()은 지금 Gemini를 쓴다. 자체 모델을 만들면 이 함수만 바꾸면 된다.
"""
import json
from pathlib import Path

import gemini

FILE = Path(__file__).resolve().parent.parent / "data" / "materials.json"
CONFIDENCE = ["높음", "보통", "낮음"]

GUESS_PROMPT = """옷 사진이다. 옷의 겉감 재질을 아래 목록에서 최대 3개까지 골라라.

- observed: 무슨 옷인지와 보이는 질감, 광택, 짜임, 두께를 한 문장으로
- candidates: 가능성이 높은 순서로. 각각 material(목록의 id), confidence(높음/보통/낮음), reason(그렇게 본 근거)
- 사진에 라벨이나 혼용률 글자가 보이면 그 글자를 가장 먼저 따른다.
- 겉모습만으로 구별하기 어려운 재질(예: 울과 아크릴 니트, 실크와 폴리에스터 광택 원단)은 높음으로 하지 않는다.
- 옷이 아니거나 원단이 잘 안 보이면 candidates를 빈 목록으로 하고 guide는 빈 문자열로 한다.
- guide: 이 옷의 세탁법을 한국어 존댓말로 4~7문장. 가장 가능성 높은 재질을 기준으로 세탁, 표백, 건조, 다림질 순서로 쓰고,
  사진에서 보이는 특징(프린트, 장식, 안감, 니트 짜임 등)에 따른 주의를 덧붙인다.
  재질이 확실하지 않으면 후보 중 가장 까다로운 재질 기준으로 조심스럽게 쓴다. 아래 참고 자료와 어긋나는 온도나 방법은 쓰지 않는다.

id | 재질 | 라벨 표기
"""

REFERENCE = "\n\n재질별 참고 자료 (세탁 / 표백 / 건조 / 다림질 / 주의)\n"


def load() -> dict:
    return json.loads(FILE.read_text(encoding="utf-8"))


def list_materials() -> dict:
    """화면에 보여줄 재질 목록."""
    data = load()
    return {"note": data["note"], "blend_rule": data["blend_rule"], "materials": data["materials"]}


def guess_material(image: bytes, log=print) -> dict:
    """옷 사진으로 재질 후보를 고르고 세탁법 문장을 만든다. 확신도가 높은 후보가 없으면 라벨 촬영을 권한다."""
    materials = {m["id"]: m for m in load()["materials"]}
    if not gemini.has_key():
        log("API 키가 없어 mock 예시 결과를 사용")
        answer = {
            "observed": "(예시) 두꺼운 니트 스웨터",
            "candidates": [
                {"material": "wool", "confidence": "보통", "reason": "(예시) 굵게 짠 털실 질감"},
                {"material": "acrylic", "confidence": "보통", "reason": "(예시) 울과 겉모습이 비슷함"},
            ],
            "guide": "(예시) 울일 수 있으니 30℃ 이하 미지근한 물에 중성세제를 풀어 손으로 눌러 빨거나 세탁기의 울 코스를 쓰세요. "
            "염소계 표백제는 쓰지 마세요. 물기는 비틀지 말고 수건으로 눌러 빼고, 옷걸이 대신 평평하게 펴서 그늘에 말리세요. "
            "다림질이 필요하면 천을 덧대고 스팀만 살짝 쏘이세요. 건조기는 줄어들 수 있어 피하세요.",
        }
    else:
        table = "\n".join(f"{m['id']} | {m['name']} | {', '.join(m['labels'])}" for m in materials.values())
        table += REFERENCE + "\n".join(
            f"{m['name']}: {m['wash']} / {m['bleach']} / {m['dry']} / {m['iron']} / {' '.join(m['cautions'])}"
            for m in materials.values()
        )
        schema = {
            "type": "object",
            "properties": {
                "observed": {"type": "string"},
                "candidates": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "material": {"type": "string", "enum": list(materials)},
                            "confidence": {"type": "string", "enum": CONFIDENCE},
                            "reason": {"type": "string"},
                        },
                        "required": ["material", "confidence", "reason"],
                    },
                },
                "guide": {"type": "string"},
            },
            "required": ["observed", "candidates", "guide"],
        }
        answer = gemini.ask_json([{"text": GUESS_PROMPT + table}, gemini.image_part(image)], schema, log)

    candidates, seen = [], set()
    for item in answer.get("candidates") or []:
        material = materials.get(item.get("material"))
        if not material or material["id"] in seen or item.get("confidence") not in CONFIDENCE:
            continue
        seen.add(material["id"])
        candidates.append({"id": material["id"], "name": material["name"], "confidence": item["confidence"], "reason": item.get("reason", "")})
    candidates.sort(key=lambda c: CONFIDENCE.index(c["confidence"]))
    candidates = candidates[:3]

    log(f"보이는 옷: {answer.get('observed', '')}")
    for c in candidates:
        log(f"  {c['name']} (확신도 {c['confidence']}) <- {c['reason']}")
    guide = (answer.get("guide") or "").strip() if candidates else ""
    log(f"세탁법 생성: {len(guide)}자" if guide else "세탁법을 만들지 못함")
    sure = bool(candidates) and candidates[0]["confidence"] == "높음"
    if not candidates:
        message = "사진으로 재질을 알아내지 못했습니다. 옷 안쪽 라벨을 찍어 주세요."
    elif sure:
        message = f"{candidates[0]['name']}일 가능성이 높습니다. 정확한 세탁법은 라벨로 한 번 더 확인하세요."
    else:
        message = "사진만으로는 재질을 확신하기 어렵습니다. 옷 안쪽 라벨을 찍으면 더 정확합니다."
    log(f"판단: {'확신' if sure else '불확실, 라벨 촬영 권장'}")
    return {
        "mock": not gemini.has_key(),
        "observed": answer.get("observed", ""),
        "candidates": candidates,
        "guide": guide,
        "sure": sure,
        "message": message,
    }
