"""세탁 라벨 처리 흐름: 기호 읽기 -> 라벨 DB 대조 -> 세탁법 생성.

라벨 코드는 KS K 0021:2024의 기호 번호(101~611)이고, 내용은 data/labels.db에 있다.
.env에 GEMINI_API_KEY가 있으면 사진을 실제로 읽고, 없으면 mock으로 동작한다.
"""
import re
import sqlite3
from contextlib import closing
from pathlib import Path

import gemini

DATA = Path(__file__).resolve().parent.parent / "data"
DB_FILE = DATA / "labels.db"
CHART_FILE = DATA / "symbols_all.png"
UNKNOWN = "UNKNOWN"

# mock이 돌려주는 가짜 인식 결과. 사진 내용과는 관계없다.
SAMPLES = {
    "tshirt": {"name": "면 티셔츠", "codes": ["107", "202", "303", "410", "610"]},
    "knit": {"name": "니트", "codes": ["117", "206", "304", "404", "502", "608"]},
    "unclear": {"name": "일부 기호를 못 읽은 경우", "codes": ["111", UNKNOWN, "308", "602"]},
}

READ_PROMPT = """첫 번째 이미지는 한국 표준 KS K 0021의 세탁 기호표이고, 두 번째 이미지는 옷 라벨 사진이다.
라벨 사진에 있는 세탁 기호를 왼쪽 위부터 하나씩 모두 찾아, 아래 목록에서 같은 기호의 번호를 골라라.

각 기호마다 seen에 실제로 보이는 모양과 글자를 먼저 적고, 그다음 code를 정한다.

규칙
- 사진에 그림으로 있는 기호만 적는다. 설명 문장, KC 마크, 상표, 검사 도장은 기호가 아니다.
- X 표시, 원 아래 밑줄 개수, 다리미 아래 물결선, 왼쪽 빗금(그늘), 안에 적힌 글자를 꼼꼼히 구별한다.
- 다리미 온도가 "80~120℃"처럼 범위로 적힌 옛 라벨은 높은 쪽 온도로 고른다.
- 손세탁 물통에 "30℃ 중성"만 있고 "약"이 없는 옛 라벨은 117로 고른다.
- 글자 없는 삼각형에 X가 있으면 206으로 고른다.
- 해외 기호는 UNKNOWN으로 한다. "손세탁" 글자 없이 숫자나 손 그림만 있는 물통, 점으로 온도를 나타낸 다리미와 건조기, P나 F 같은 영문자가 있는 원, 플라스크 모양 등이다.
- 흐리거나 가려져 확실하지 않으면 추측하지 말고 UNKNOWN으로 한다.
- 세탁 기호가 하나도 없으면 빈 목록을 돌려준다.

번호 | 모양 | 적힌 글자 | 뜻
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


def read_symbols(image: bytes, log=print) -> list[str]:
    """비전 API로 사진 속 기호를 하나씩 읽어 KS 번호 목록으로 돌려준다."""
    labels = load_labels()
    table = "\n".join(
        f"{l['code']} | {l['shape']} | {l['mark_text'] or '(없음)'} | {l['name']}" for l in labels
    )
    schema = {
        "type": "object",
        "properties": {
            "symbols": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "seen": {"type": "string", "description": "보이는 모양과 글자"},
                        "code": {"type": "string", "enum": [l["code"] for l in labels] + [UNKNOWN]},
                    },
                    "required": ["seen", "code"],
                },
            }
        },
        "required": ["symbols"],
    }
    answer = gemini.ask_json(
        [
            {"text": READ_PROMPT + table},
            gemini.image_part(CHART_FILE.read_bytes()),
            gemini.image_part(image),
        ],
        schema,
        log,
    )
    try:
        codes = [str(symbol["code"]) for symbol in answer["symbols"]]
        log(f"기호 {len(codes)}개를 읽음")
        for symbol in answer["symbols"]:
            log(f"  {symbol['code']} <- {symbol.get('seen', '')}")
    except (KeyError, TypeError):
        raise gemini.GeminiError("Gemini가 읽을 수 없는 답을 보냈습니다. 다시 시도하세요.") from None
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


def analyze(image: bytes, sample: str = "tshirt", log=print) -> dict:
    mock = not gemini.has_key()
    log("[1/3] 기호 읽기")
    if mock:
        log("API 키가 없어 mock 예시 결과를 사용")
        codes = list(SAMPLES[sample]["codes"])
    else:
        codes = read_symbols(image, log)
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
    }
