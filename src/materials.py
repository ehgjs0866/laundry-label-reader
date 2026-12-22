"""1단계 재질별 세탁법 목록과 2단계 옷 사진으로 재질 추측.

guess_material()은 지금 Gemini를 쓴다. 자체 모델을 만들면 이 함수만 바꾸면 된다.
"""
import json
from pathlib import Path

import gemini

FILE = Path(__file__).resolve().parent.parent / "data" / "materials.json"
CONFIDENCE = ["높음", "보통", "낮음"]
COURSES = ["일반", "약하게", "손세탁", "세탁소"]
COLORS = ["흰색·밝은색", "진한색", "섞임"]

GUESS_PROMPT = """옷 사진이다. 사진에 보이는 옷을 한 벌씩 구별해 items에 담아라. (최대 5벌)

- 겹쳐 입었거나 나란히 놓인 옷은 따로 센다. 같은 옷의 앞뒤, 소매, 확대 부분은 한 벌로 본다.
- 몸에 걸친 액세서리(가방, 신발, 모자)는 빼고, 옷이 보이지 않으면 items를 빈 목록으로 한다.
- garment: 다른 옷과 구별되게 위치와 색을 넣은 짧은 이름 (예: "왼쪽 회색 니트", "안에 입은 흰 셔츠")
- observed: 보이는 질감, 광택, 짜임, 두께를 한 문장으로
- candidates: 겉감 재질을 아래 목록에서 가능성 높은 순서로 최대 3개. 각각 material(목록의 id), confidence(높음/보통/낮음), reason
  - 사진에 라벨이나 혼용률 글자가 보이면 그 글자를 가장 먼저 따른다.
  - 겉모습만으로 구별하기 어려운 재질(예: 울과 아크릴 니트, 실크와 폴리에스터 광택 원단)은 높음으로 하지 않는다.
- guide: 그 옷의 세탁법을 한국어 존댓말로 4~6문장. 가장 가능성 높은 재질을 기준으로 세탁, 표백, 건조, 다림질 순서로 쓰고,
  사진에서 보이는 특징(프린트, 장식, 안감, 니트 짜임 등)에 따른 주의를 덧붙인다.
  재질이 확실하지 않으면 후보 중 가장 까다로운 재질 기준으로 조심스럽게 쓴다. 아래 참고 자료와 어긋나는 온도나 방법은 쓰지 않는다.
- guide와 맞게 세 값도 채운다. 같은 세탁기에 넣어도 되는지 판단하는 데 쓴다.
  - temp: 물 온도 상한(℃, 30/40/60 등). 물세탁하면 안 되면 0
  - course: 일반 / 약하게(울·섬세 코스) / 손세탁 / 세탁소(드라이클리닝, 물세탁 금지)
  - color: 흰색·밝은색 / 진한색 / 섞임(무늬, 배색)

id | 재질 | 라벨 표기
"""

MAX_ITEMS = 5

REFERENCE = "\n\n재질별 참고 자료 (세탁 / 표백 / 건조 / 다림질 / 주의)\n"


def load() -> dict:
    return json.loads(FILE.read_text(encoding="utf-8"))


def list_materials() -> dict:
    """화면에 보여줄 재질 목록."""
    data = load()
    return {"note": data["note"], "blend_rule": data["blend_rule"], "materials": data["materials"]}


def clean_candidates(raw: list, materials: dict) -> list:
    """목록에 없는 재질과 중복을 빼고 확신도 순서로 최대 3개."""
    candidates, seen = [], set()
    for item in raw or []:
        material = materials.get(item.get("material"))
        if not material or material["id"] in seen or item.get("confidence") not in CONFIDENCE:
            continue
        seen.add(material["id"])
        candidates.append({"id": material["id"], "name": material["name"], "confidence": item["confidence"], "reason": item.get("reason", "")})
    candidates.sort(key=lambda c: CONFIDENCE.index(c["confidence"]))
    return candidates[:3]


def profile(raw: dict) -> dict:
    """같이 빨기 묶기에 쓰는 요약. 이상한 값은 '확인 필요'로 바꾼다."""
    course = raw.get("course") if raw.get("course") in COURSES else "확인 필요"
    color = raw.get("color") if raw.get("color") in COLORS else "모름"
    temp = raw.get("temp")
    if course == "세탁소" or not isinstance(temp, int) or temp <= 0:
        temp = None
        if course != "세탁소":
            course = "세탁소" if raw.get("temp") == 0 else course
    else:
        temp = max(20, min(95, temp))
    return {"temp": temp, "course": course, "color": color}


def guess_material(image: bytes, log=print) -> dict:
    """사진 속 옷을 한 벌씩 구별해 재질을 추측하고 세탁법 문장을 만든다.

    확신도가 높지 않은 옷이 있으면 라벨 촬영을 권한다.
    """
    materials = {m["id"]: m for m in load()["materials"]}
    if not gemini.has_key():
        log("API 키가 없어 mock 예시 결과를 사용")
        answer = {"items": [
            {
                "garment": "(예시) 왼쪽 회색 니트",
                "observed": "굵게 짠 털실 질감",
                "temp": 30, "course": "약하게", "color": "섞임",
                "candidates": [
                    {"material": "wool", "confidence": "보통", "reason": "굵게 짠 털실 질감"},
                    {"material": "acrylic", "confidence": "보통", "reason": "울과 겉모습이 비슷함"},
                ],
                "guide": "울일 수 있으니 30℃ 이하 미지근한 물에 중성세제를 풀어 손으로 눌러 빨거나 세탁기의 울 코스를 쓰세요. "
                "염소계 표백제는 쓰지 마세요. 물기는 비틀지 말고 수건으로 눌러 빼고 평평하게 펴서 그늘에 말리세요. "
                "건조기는 줄어들 수 있어 피하세요.",
            },
            {
                "garment": "(예시) 오른쪽 청바지",
                "observed": "두꺼운 능직 데님",
                "temp": 30, "course": "일반", "color": "진한색",
                "candidates": [{"material": "cotton", "confidence": "높음", "reason": "데님 특유의 사선 짜임"}],
                "guide": "뒤집어서 찬물이나 30℃ 물로 세탁기 일반 코스로 빠세요. 처음 몇 번은 물이 빠질 수 있어 따로 빠는 것이 좋습니다. "
                "표백제는 쓰지 마세요. 뒤집은 채 그늘에 말리면 색이 덜 바랩니다. 다림질은 중간 온도로 하세요.",
            },
        ]}
    else:
        table = "\n".join(f"{m['id']} | {m['name']} | {', '.join(m['labels'])}" for m in materials.values())
        table += REFERENCE + "\n".join(
            f"{m['name']}: {m['wash']} / {m['bleach']} / {m['dry']} / {m['iron']} / {' '.join(m['cautions'])}"
            for m in materials.values()
        )
        candidate = {
            "type": "object",
            "properties": {
                "material": {"type": "string", "enum": list(materials)},
                "confidence": {"type": "string", "enum": CONFIDENCE},
                "reason": {"type": "string"},
            },
            "required": ["material", "confidence", "reason"],
        }
        schema = {
            "type": "object",
            "properties": {
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "garment": {"type": "string"},
                            "observed": {"type": "string"},
                            "candidates": {"type": "array", "items": candidate},
                            "guide": {"type": "string"},
                            "temp": {"type": "integer"},
                            "course": {"type": "string", "enum": COURSES},
                            "color": {"type": "string", "enum": COLORS},
                        },
                        "required": ["garment", "observed", "candidates", "guide", "temp", "course", "color"],
                    },
                },
            },
            "required": ["items"],
        }
        answer = gemini.ask_json([{"text": GUESS_PROMPT + table}, gemini.image_part(image)], schema, log)

    items = []
    for raw in (answer.get("items") or [])[:MAX_ITEMS]:
        candidates = clean_candidates(raw.get("candidates"), materials)
        guide = (raw.get("guide") or "").strip() if candidates else ""
        item = {
            "garment": (raw.get("garment") or "옷").strip(),
            "observed": raw.get("observed", ""),
            "candidates": candidates,
            "guide": guide,
            "sure": bool(candidates) and candidates[0]["confidence"] == "높음",
            "profile": profile(raw) if candidates else {"temp": None, "course": "확인 필요", "color": "모름"},
        }
        items.append(item)
        names = ", ".join(f"{c['name']}({c['confidence']})" for c in candidates) or "알 수 없음"
        log(f"{item['garment']}: {names}, 세탁법 {len(guide)}자")

    if not items:
        message = "사진에서 옷을 찾지 못했습니다. 옷이 잘 보이게 다시 찍거나 라벨을 찍어 주세요."
    elif all(i["sure"] for i in items):
        message = "재질은 사진으로 추측한 결과입니다. 정확한 세탁법은 라벨로 한 번 더 확인하세요."
    else:
        message = "사진만으로는 재질을 확신하기 어려운 옷이 있습니다. 옷 안쪽 라벨을 찍으면 더 정확합니다."
    log(f"옷 {len(items)}벌 구별, {'모두 확신' if items and all(i['sure'] for i in items) else '라벨 촬영 권장'}")
    return {"mock": not gemini.has_key(), "items": items, "message": message}
