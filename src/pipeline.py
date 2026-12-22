"""세탁 라벨 처리 흐름: 기호 읽기 -> 라벨 DB 대조 -> 세탁법 생성.

라벨 코드는 KS K 0021:2024의 기호 번호(101~611)이고, 내용은 data/labels.db에 있다.
.env에 GEMINI_API_KEY가 있으면 사진을 실제로 읽고, 없으면 mock으로 동작한다.
"""
import io
import re
import sqlite3
from contextlib import closing
from pathlib import Path

import gemini
import symbols

DATA = Path(__file__).resolve().parent.parent / "data"
DB_FILE = DATA / "labels.db"
CHART_FILE = DATA / "symbols_all.png"
UNKNOWN = symbols.UNKNOWN

# mock이 돌려주는 가짜 인식 결과. 사진 내용과는 관계없다.
SAMPLES = {
    "tshirt": {"name": "면 티셔츠", "codes": ["107", "202", "303", "410", "610"]},
    "knit": {"name": "니트", "codes": ["117", "206", "304", "404", "502", "608"]},
    "unclear": {"name": "일부 기호를 못 읽은 경우", "codes": ["111", UNKNOWN, "308", "602"]},
}

FIND_PROMPT = """사진을 보고 세 가지를 답해라.
- kind: 세탁 기호나 혼용률이 적힌 옷 라벨(케어 라벨)을 찍은 사진이면 "라벨", 옷 자체를 찍은 사진이면 "옷", 둘 다 아니면 "기타".
  옷 전체가 보이고 라벨이 작게 달려 있기만 하면 "옷"이다. 아래 두 항목은 "라벨"일 때만 의미가 있다.
- rotate: 라벨의 글자가 똑바로 읽히려면 사진을 시계 방향으로 몇 도 돌려야 하는지. 이미 똑바르면 0, 위아래가 뒤집혀 있으면 180.
- box: 세탁 기호(물통, 삼각형, 다리미, 원 같은 그림)가 모여 있는 영역 전체를 [ymin, xmin, ymax, xmax]로, 이 사진 그대로의 좌표를 0~1000 범위로 적는다. 기호가 없으면 빈 목록.
"""

READ_PROMPT = """첫 번째 이미지는 한국 표준 KS K 0021의 세탁 기호표이고, 두 번째 이미지는 옷 라벨에서 세탁 기호 부분을 잘라낸 사진이다.
사진에 있는 세탁 기호를 왼쪽부터 하나씩 모두 찾아, 각 기호의 특징을 적어라. 번호는 고르지 않는다.

- shape: 세탁기(사각형 위에 작은 원), 물통, 삼각형, 다리미, 원(물결선이 있는 드라이/웨트 클리닝), 비튼 천(짜기), 해 모양 원(둘레에 짧은 선이 있는 자연건조), 사각형 안의 원(기계건조), 기타
- crossed: 기호 전체에 큰 X가 그어져 있는지
- text: 기호 안이나 바로 위에 적힌 글자와 숫자를 그대로 (예: "손세탁 30℃ 약 중성", "염소 표백", "80-120℃", "드라이 석유계", "옷걸이 비탈수"). 없으면 빈 문자열
- underlines: 원 아래 밑줄 개수 (0, 1, 2)
- wave_under: 다리미 아래에 물결선(헝겊)이 있는지
- shade: 해 모양 원의 왼쪽에 빗금(그늘)이 있는지
- steam_crossed: 다리미 아래에 X 친 스팀 표시가 있는지

규칙
- 그림으로 된 기호만 적는다. 설명 문장, KC 마크, 상표, 검사 도장은 기호가 아니다.
- 흐려서 확실하지 않은 글자는 적지 않는다. 지어내지 않는다.
- 세탁 기호가 하나도 없으면 빈 목록을 돌려준다.
"""

GUIDE_PROMPT = """아래는 옷 라벨에서 확인한 취급 방법이다. 옷 주인이 바로 따라 할 수 있게 자연스러운 한국어 존댓말로 정리해라.

- 세탁, 표백, 탈수, 건조, 다림질, 세탁소 순서로 쓰고, 해당 내용이 없는 단계는 언급하지 않는다.
- 아래에 있는 내용만 쓴다. 온도, 금지 사항, 세제 조건을 빠뜨리거나 바꾸지 말고, 다른 조언을 더하지 않는다.
- 아래에 없는 단계를 "주의사항이 없다", "해도 된다"처럼 쓰지 않는다. 읽지 못한 기호일 수 있기 때문이다.
- 2~5문장으로 쓰고 목록이나 제목은 쓰지 않는다.

"""


def load_labels() -> list[dict]:
    """labels.db의 모든 라벨을 분류 이름과 함께 KS 번호순으로 돌려준다."""
    with closing(sqlite3.connect(f"{DB_FILE.as_uri()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("""
            SELECT labels.*, categories.name AS category_name
            FROM labels JOIN categories ON categories.id = labels.category
            ORDER BY labels.code
        """)
        return [dict(row) for row in rows]


KINDS = {"라벨": "label", "옷": "cloth", "기타": "none"}


def locate(image: bytes, log=print) -> dict:
    """사진 종류(라벨/옷/기타)와 라벨의 방향, 기호 위치를 한 번에 묻는다.

    Pillow가 없거나 API가 실패하면 kind는 None이다.
    """
    try:
        from PIL import Image, ImageOps
    except ImportError:
        log("Pillow가 없어 방향 보정과 자르기를 건너뜀")
        return {"kind": None, "picture": None}
    picture = ImageOps.exif_transpose(Image.open(io.BytesIO(image))).convert("RGB")
    schema = {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": list(KINDS)},
            "rotate": {"type": "string", "enum": ["0", "90", "180", "270"]},
            "box": {"type": "array", "items": {"type": "integer"}},
        },
        "required": ["kind", "rotate", "box"],
    }
    try:
        answer = gemini.ask_json([{"text": FIND_PROMPT}, gemini.image_part(to_jpeg(picture))], schema, log)
        return {
            "kind": KINDS.get(answer.get("kind")),
            "picture": picture,
            "degrees": int(answer["rotate"]),
            "box": [int(v) for v in answer["box"]],
        }
    except (gemini.GeminiError, KeyError, TypeError, ValueError):
        log("사진 종류와 기호 위치를 알아내지 못함")
        return {"kind": None, "picture": None}


def prepare(image: bytes, log=print, found: dict | None = None) -> bytes:
    """사진을 똑바로 세우고 세탁 기호 부분만 크게 잘라낸다. 실패하면 원래 사진을 쓴다."""
    found = found or locate(image, log)
    if found["picture"] is None:
        log("원래 사진을 그대로 사용")
        return image
    from PIL import Image
    picture, degrees, box = found["picture"], found["degrees"], found["box"]

    width, height = picture.size
    if len(box) == 4 and box[0] < box[2] and box[1] < box[3]:
        top, left, bottom, right = (v / 1000 for v in box)
        # 모델이 영역을 조금 좁게 잡는 경우가 있어 위아래 50%, 좌우 15%씩 넓혀 자른다.
        pad_y, pad_x = (bottom - top) * 0.5, (right - left) * 0.15
        crop = (
            int(max(0, left - pad_x) * width), int(max(0, top - pad_y) * height),
            int(min(1, right + pad_x) * width), int(min(1, bottom + pad_y) * height),
        )
        picture = picture.crop(crop)
        log(f"기호 영역을 잘라냄: {crop[2] - crop[0]}x{crop[3] - crop[1]}px (원본 {width}x{height}px)")
    else:
        log("기호 위치를 받지 못해 자르지 않음")
    if degrees:
        picture = picture.rotate(-degrees, expand=True)  # rotate는 반시계 방향
        log(f"사진을 시계 방향으로 {degrees}도 돌림")
    if max(picture.size) < 1600:  # 작은 기호가 잘 보이게 키운다.
        scale = 1600 / max(picture.size)
        picture = picture.resize((round(picture.width * scale), round(picture.height * scale)), Image.LANCZOS)
    return to_jpeg(picture)


def to_jpeg(picture) -> bytes:
    buffer = io.BytesIO()
    picture.save(buffer, "JPEG", quality=92)
    return buffer.getvalue()


def read_symbols(image: bytes, log=print, found: dict | None = None) -> list[str]:
    """사진 속 기호의 특징을 비전 API로 읽고, 규칙으로 KS 번호를 정한다."""
    image = prepare(image, log, found)
    schema = {
        "type": "object",
        "properties": {
            "symbols": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "shape": {"type": "string", "enum": symbols.SHAPES},
                        "crossed": {"type": "boolean"},
                        "text": {"type": "string"},
                        "underlines": {"type": "integer"},
                        "wave_under": {"type": "boolean"},
                        "shade": {"type": "boolean"},
                        "steam_crossed": {"type": "boolean"},
                    },
                    "required": ["shape", "crossed", "text"],
                },
            }
        },
        "required": ["symbols"],
    }
    answer = gemini.ask_json(
        [
            {"text": READ_PROMPT},
            gemini.image_part(CHART_FILE.read_bytes()),
            gemini.image_part(image),
        ],
        schema,
        log,
    )
    try:
        found = list(answer["symbols"])
    except (KeyError, TypeError):
        raise gemini.GeminiError("Gemini가 읽을 수 없는 답을 보냈습니다. 다시 시도하세요.") from None
    log(f"기호 {len(found)}개를 읽음")
    codes = []
    for symbol in found:
        code = symbols.to_code(symbol)
        codes.append(code)
        log(f"  {code} <- {symbols.describe(symbol)}")
    # 같은 기호가 두 번 나오면 한 번만 남긴다. 못 읽은 기호는 개수를 알려야 하므로 그대로 둔다.
    return [c for i, c in enumerate(codes) if c == UNKNOWN or c not in codes[:i]]


def match_labels(codes: list[str]) -> tuple[list[dict], list[str]]:
    """코드를 라벨 DB와 대조한다. DB에 없는 코드는 따로 모은다."""
    labels = {label["code"]: label for label in load_labels()}
    matched, unknown = [], []
    for code in codes:
        if code in labels:
            matched.append(labels[code])
        else:
            unknown.append(code)
    return matched, unknown


def plain_guide(matched: list[dict]) -> str:
    return " ".join(label["instruction"] for label in matched)


def write_guide(matched: list[dict], log=print) -> str:
    """DB에서 찾은 내용만 API에 넘겨 세탁법 문장을 만든다.

    API가 실패하거나 온도를 바꿔 쓰면 DB 문장을 그대로 이어 붙여 쓴다.
    """
    plain = plain_guide(matched)
    if len(matched) < 2:
        log("라벨이 1개 이하라 DB 문장을 그대로 사용")
        return plain
    facts = "\n".join(f"- {l['category_name']}: {l['instruction']}" for l in matched)
    schema = {"type": "object", "properties": {"guide": {"type": "string"}}, "required": ["guide"]}
    try:
        guide = gemini.ask_json([{"text": GUIDE_PROMPT + facts}], schema, log)["guide"].strip()
    except (gemini.GeminiError, KeyError, TypeError, AttributeError):
        log("문장 생성에 실패해 DB 문장을 그대로 사용")
        return plain
    same_numbers = set(re.findall(r"\d+", guide)) == set(re.findall(r"\d+", plain))
    claims_safe = re.search(r"주의\s?사항[은이]?\s*(따로\s*|특별히\s*)?없|제한[은이]?\s*없|자유롭게", guide)
    if guide and same_numbers and not claims_safe:
        return guide
    log(f"생성된 문장이 DB 내용과 달라 버리고 DB 문장을 사용: {guide}")
    return plain


COURSES = ["일반", "약하게", "손세탁", "세탁소", "확인 필요"]


def wash_profile(matched: list[dict]) -> dict:
    """같이 빨기 묶기에 쓰는 요약: 최고 온도와 코스. 색은 라벨로 알 수 없다."""
    wash = next((l for l in matched if l["category"] == "wash"), None)
    if not wash:
        return {"temp": None, "course": "확인 필요", "color": "모름"}
    if wash["prohibited"]:
        return {"temp": None, "course": "세탁소", "color": "모름"}
    if "손세탁" in wash["name"]:
        course = "손세탁"
    else:
        course = "일반" if wash.get("strength") == "일반" else "약하게"
    return {"temp": wash.get("max_temp"), "course": course, "color": "모름"}


def analyze(image: bytes, sample: str = "tshirt", log=print, found: dict | None = None) -> dict:
    mock = not gemini.has_key()
    log("[1/3] 기호 읽기")
    if mock:
        log("API 키가 없어 mock 예시 결과를 사용")
        codes = list(SAMPLES[sample]["codes"])
    else:
        codes = read_symbols(image, log, found)
    log("[2/3] 라벨 DB 대조")
    matched, unknown = match_labels(codes)
    log(f"DB에서 찾음 {len(matched)}개, 확인 필요 {len(unknown)}개")
    log("[3/3] 세탁법 만들기")
    guide = plain_guide(matched) if mock else write_guide(matched, log)
    log("완료")
    warning = ""
    if not codes:
        warning = "세탁 기호를 찾지 못했습니다. 라벨의 기호가 크고 선명하게 보이도록 다시 찍어주세요."
    elif unknown:
        warning = f"읽지 못한 기호가 {len(unknown)}개 있습니다. 세탁 전에 라벨을 직접 확인하세요."
    if codes and not any(label["category"] == "wash" for label in matched):
        warning = (warning + " 물세탁 기호를 읽지 못했습니다. 물세탁해도 되는 옷인지 라벨에서 꼭 확인하세요.").strip()
    return {
        "mock": mock,
        "codes": codes,
        "matched": matched,
        "unknown": unknown,
        "guide": guide,
        "warning": warning,
        "profile": wash_profile(matched),
    }


def auto(image: bytes, kind: str = "auto", sample: str = "tshirt", name: str = "", log=print) -> dict:
    """사진이 라벨인지 옷인지 가려서 알맞은 분석으로 보낸다.

    kind가 "label"이나 "cloth"면 가리지 않고 그대로 분석한다(사용자가 고쳐 고른 경우).
    """
    import materials  # materials가 pipeline을 쓰지 않으므로 순환 import는 없다.

    found = None
    if kind == "auto":
        if not gemini.has_key():
            # mock에서는 사진을 볼 수 없으니 파일 이름으로 정한다.
            kind = "label" if re.search(r"label|라벨|tag", name, re.I) else "cloth"
            log(f"mock: 파일 이름으로 {'라벨' if kind == 'label' else '옷'} 사진으로 판단")
        else:
            log("사진 종류 확인 (라벨 / 옷)")
            found = locate(image, log)
            kind = found["kind"] or "cloth"
            if found["kind"] is None:
                log("종류를 알아내지 못해 옷 사진으로 처리")
            elif kind == "none":
                log("옷이나 라벨이 보이지 않음")
                return {"kind": "none", "message": "사진에서 옷이나 세탁 라벨을 찾지 못했습니다. 옷이나 라벨이 잘 보이게 다시 찍어 주세요."}
            else:
                log(f"판단: {'라벨' if kind == 'label' else '옷'} 사진")
    if kind == "label":
        usable = found if found and found["kind"] == "label" else None
        return {"kind": "label", "data": analyze(image, sample, log, usable)}
    return {"kind": "cloth", "data": materials.guess_material(image, log)}
