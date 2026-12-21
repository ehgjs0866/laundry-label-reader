"""test_photos 폴더의 실제 라벨 사진으로 인식 정확도를 잰다. 결과는 logs/test_result.txt에도 남긴다."""
import json
import sys
from collections import Counter
from pathlib import Path

import gemini
from pipeline import analyze, load_labels

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "test_photos"
RESULT_FILE = ROOT / "logs" / "test_result.txt"


def main() -> None:
    if not gemini.has_key():
        sys.exit(".env 파일의 GEMINI_API_KEY에 키를 넣은 뒤 다시 실행하세요.")
    names = {label["code"]: label["name"] for label in load_labels()}
    expected = json.loads((FOLDER / "expected.json").read_text(encoding="utf-8"))
    lines, right, total, extra = [], 0, 0, 0

    def log(text: str = "") -> None:
        print(text, flush=True)
        lines.append(text)

    log(f"모델: {gemini.setting('GEMINI_MODEL', gemini.DEFAULT_MODEL)}")
    for file, answer in expected.items():
        log(f"\n[{file}]")
        if not (FOLDER / file).exists():
            log("  사진이 없어 건너뜀")
            continue
        want = Counter(answer["codes"])
        total += len(answer["codes"])
        try:
            result = analyze((FOLDER / file).read_bytes(), log=log)
        except gemini.GeminiError as error:
            log(f"  실패: {error}")
            continue
        got = Counter(result["codes"])
        for code in (want & got).elements():
            right += 1
            log(f"  맞음  {code} {names.get(code, '표에 없는 기호')}")
        for code in (want - got).elements():
            log(f"  놓침  {code} {names.get(code, '표에 없는 기호')}")
        for code in (got - want).elements():
            extra += 1
            log(f"  틀림  {code} {names.get(code, '표에 없는 기호')}")
        log(f"  세탁법: {result['guide']}")
    log(f"\n결과: 기호 {total}개 중 {right}개 맞음, 잘못 읽은 것 {extra}개")
    RESULT_FILE.parent.mkdir(exist_ok=True)
    RESULT_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    # 윈도우 콘솔이 표시하지 못하는 글자가 있어도 멈추지 않게 한다.
    sys.stdout.reconfigure(errors="replace")
    main()
