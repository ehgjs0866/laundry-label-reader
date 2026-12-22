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
from pipeline import analyze  # noqa: E402

PORT = 7860


def to_jpeg(image) -> bytes:
    """휴대폰 사진은 크므로 긴 변을 2048px로 줄여 JPEG로 바꾼다."""
    image = image.convert("RGB")
    image.thumbnail((2048, 2048))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=92)
    return buffer.getvalue()


def run(image):
    """분석하면서 (세탁법, 기호 목록, 진행 로그)를 계속 화면에 보낸다."""
    if image is None:
        yield "세탁 라벨을 먼저 찍거나 사진을 고르세요.", "", ""
        return
    lines, messages, done = [], queue.Queue(), {}

    def work():
        try:
            done["result"] = analyze(to_jpeg(image), log=messages.put)
        except gemini.GeminiError as error:
            done["error"] = str(error)
        except Exception as error:  # 화면에 원인을 보여주기 위해 모두 잡는다.
            done["error"] = f"프로그램 오류: {type(error).__name__}: {error}"
        messages.put(None)

    threading.Thread(target=work, daemon=True).start()
    while (message := messages.get()) is not None:
        lines.append(f"{time.strftime('%H:%M:%S')} {message}")
        print(lines[-1], flush=True)
        yield "라벨을 읽는 중...", "", "\n".join(lines)

    log = "\n".join(lines)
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


with gr.Blocks(title="세탁 라벨 읽기") as demo:
    gr.Markdown("# 세탁 라벨 읽기\n휴대폰 후면 카메라로 라벨을 찍으면 KS K 0021 기호와 대조해 세탁법을 알려줍니다.")
    with gr.Row():
        photo = gr.Image(
            type="pil",
            sources=["upload", "webcam"],
            label="세탁 라벨 촬영/업로드",
            webcam_options=gr.WebcamOptions(
                mirror=False,
                # exact로 두면 후면 카메라가 없는 노트북에서 카메라가 아예 켜지지 않는다.
                constraints={"video": {"facingMode": {"ideal": "environment"}}},
            ),
        )
        with gr.Column():
            guide = gr.Textbox(lines=6, label="세탁법")
            symbols = gr.Textbox(lines=6, label="라벨에서 읽은 기호")
    button = gr.Button("세탁법 분석", variant="primary")
    log = gr.Textbox(lines=10, label="진행 로그")
    button.click(run, inputs=photo, outputs=[guide, symbols, log])

if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    demo.queue().launch(server_name="0.0.0.0", server_port=PORT, share="--share" in sys.argv)
