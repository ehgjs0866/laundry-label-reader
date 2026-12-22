"""Gradio로 휴대폰 카메라 화면을 열고, 분석은 pipeline.analyze에 맡긴다.

    python src/gradio_app.py          같은 와이파이 또는 Tailscale에서만
    python src/gradio_app.py --share  인터넷 어디서나 열리는 https 링크도 만든다
"""
import io
import queue
import sys
import threading
import time
from pathlib import Path

import gradio as gr

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gemini  # noqa: E402
import materials  # noqa: E402
from pipeline import analyze  # noqa: E402

PORT = 7860


def to_jpeg(image) -> bytes:
    """휴대폰 사진은 크므로 긴 변을 2048px로 줄여 JPEG로 바꾼다."""
    image = image.convert("RGB")
    image.thumbnail((2048, 2048))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=92)
    return buffer.getvalue()


def stream(task):
    """task(log)를 따로 돌리면서 로그를 한 줄씩 내보내고, 마지막에 ("done", 결과 또는 오류)를 낸다."""
    messages, done = queue.Queue(), {}

    def work():
        try:
            done["result"] = task(messages.put)
        except gemini.GeminiError as error:
            done["error"] = str(error)
        except Exception as error:  # 화면에 원인을 보여주기 위해 모두 잡는다.
            done["error"] = f"프로그램 오류: {type(error).__name__}: {error}"
        messages.put(None)

    threading.Thread(target=work, daemon=True).start()
    lines = []
    while (message := messages.get()) is not None:
        lines.append(f"{time.strftime('%H:%M:%S')} {message}")
        print(lines[-1], flush=True)
        yield "log", "\n".join(lines)
    yield "done", ("\n".join(lines), done)


MATERIALS = materials.list_materials()
NAMES = {m["name"]: m for m in MATERIALS["materials"]}


def material_text(name: str) -> str:
    m = NAMES.get(name)
    if not m:
        return ""
    rows = [("세탁", "wash"), ("표백", "bleach"), ("건조", "dry"), ("다림질", "iron"), ("세탁소", "professional")]
    text = [f"### {m['name']}  ({m['difficulty']})", f"라벨 표기: {', '.join(m['labels'])}", ""]
    text += [f"- **{title}**: {m[key]}" for title, key in rows]
    text += [f"- **주의**: {' '.join(m['cautions'])}", "", f"{MATERIALS['blend_rule']} 옷 안쪽 라벨이 가장 정확한 기준입니다.", ""]
    text.append("참고: " + ", ".join(f"[{s['title']}]({s['url']})" for s in m["sources"]))
    return "\n".join(text)


def run_cloth(image):
    """옷 사진으로 재질을 추측한다. (결과, 진행 로그)"""
    if image is None:
        yield "옷 사진을 먼저 찍거나 고르세요.", ""
        return
    photo = to_jpeg(image)
    for kind, value in stream(lambda log: materials.guess_material(photo, log)):
        if kind == "log":
            yield "재질을 살펴보는 중...", value
            continue
        log, done = value
        if "error" in done:
            yield f"오류: {done['error']}", log
            return
        result = done["result"]
        text = [f"보이는 옷: {result['observed']}", ""] if result["observed"] else []
        for c in result["candidates"]:
            text += [f"**{c['name']}** · 확신도 {c['confidence']}: {c['reason']}", ""]
        text.append(f"> {result['message']}")
        if result["candidates"]:
            text += ["", "---", material_text(result["candidates"][0]["name"])]
        if not result["sure"]:
            text += ["", "**3. 라벨 사진** 탭에서 라벨을 찍으면 더 정확합니다."]
        if result["mock"]:
            text.insert(0, "[mock] API 키가 없어 예시 결과입니다.\n")
        yield "\n".join(text), log


def run(image):
    """분석하면서 (세탁법, 기호 목록, 진행 로그)를 계속 화면에 보낸다."""
    if image is None:
        yield "세탁 라벨을 먼저 찍거나 사진을 고르세요.", "", ""
        return
    photo = to_jpeg(image)
    for kind, value in stream(lambda log: analyze(photo, log=log)):
        if kind == "log":
            yield "라벨을 읽는 중...", "", value
            continue
        log, done = value
    if "error" in done:
        yield f"오류: {done['error']}", "", log
        return
    result = done["result"]
    symbols = [f"{l['code']} · {l['category_name']}: {l['name']}" for l in result["matched"]]
    symbols += ["확인 필요: 읽지 못한 기호"] * len(result["unknown"])
    guide = result["guide"] or "안내할 세탁법이 없습니다."
    if result["warning"]:
        guide += "\n\n⚠ " + result["warning"]
    if result["mock"]:
        guide = "[mock] API 키가 없어 예시 결과입니다.\n\n" + guide
    yield guide, "\n".join(symbols), log


def camera_input(label: str):
    return gr.Image(
        type="pil",
        sources=["upload", "webcam"],
        label=label,
        webcam_options=gr.WebcamOptions(
                mirror=False,
                # exact로 두면 후면 카메라가 없는 노트북에서 카메라가 아예 켜지지 않는다.
                constraints={"video": {"facingMode": {"ideal": "environment"}}},
            ),
    )


with gr.Blocks(title="세탁법 찾기") as demo:
    gr.Markdown("# 세탁법 찾기\n재질을 알면 1번, 모르면 2번(옷 사진), 가장 정확하게는 3번(라벨 사진)을 쓰세요.")
    with gr.Tab("1. 재질로 찾기"):
        choice = gr.Dropdown(list(NAMES), label="재질", value=None)
        guide_md = gr.Markdown("재질을 고르면 세탁법이 나옵니다.")
        choice.change(material_text, inputs=choice, outputs=guide_md)
    with gr.Tab("2. 옷 사진"):
        gr.Markdown("옷 겉면이 잘 보이게 가까이 찍어 주세요. 확실하지 않으면 라벨 촬영을 안내합니다.")
        cloth = camera_input("옷 촬영/업로드")
        cloth_button = gr.Button("재질 추측하기", variant="primary")
        cloth_result = gr.Markdown()
        cloth_log = gr.Textbox(lines=8, label="진행 로그")
        cloth_button.click(run_cloth, inputs=cloth, outputs=[cloth_result, cloth_log])
    with gr.Tab("3. 라벨 사진"):
        with gr.Row():
            photo = camera_input("세탁 라벨 촬영/업로드")
            with gr.Column():
                guide = gr.Textbox(lines=6, label="세탁법")
                symbols = gr.Textbox(lines=6, label="라벨에서 읽은 기호")
        button = gr.Button("세탁법 분석", variant="primary")
        log = gr.Textbox(lines=10, label="진행 로그")
        button.click(run, inputs=photo, outputs=[guide, symbols, log])

if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    demo.queue().launch(server_name="0.0.0.0", server_port=PORT, share="--share" in sys.argv)
