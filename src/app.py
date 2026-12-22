"""세탁 라벨 웹 서버. 설치할 패키지 없이 `python src/app.py`로 실행한다."""
import json
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import socket

import gemini
import materials
from pipeline import SAMPLES, analyze, auto, load_labels

# 같은 네트워크의 다른 기기에서도 열리도록 모든 네트워크에서 받는다. --local로 실행하면 이 PC에서만 열린다.
HOST = "127.0.0.1" if "--local" in sys.argv else "0.0.0.0"
PORT = 8000
MAX_BYTES = 10 * 1024 * 1024
ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
SYMBOLS = ROOT / "data" / "symbols"
# 휴대폰 홈 화면에 앱으로 설치할 때 쓰는 파일
APP_FILES = {
    "/manifest.webmanifest": "application/manifest+json; charset=utf-8",
    "/icon-192.png": "image/png",
    "/icon-512.png": "image/png",
}
LOG_FILE = ROOT / "logs" / "last_log.txt"  # 가장 최근 분석의 로그


def lan_address() -> str:
    """같은 네트워크의 다른 기기가 여는 주소. 실제로 데이터를 보내지는 않는다."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
    except OSError:
        return ""
    return "" if ip.startswith("127.") else f"http://{ip}:{PORT}/"


def is_image(data: bytes) -> bool:
    return (
        data.startswith(b"\xff\xd8\xff")  # JPEG
        or data.startswith(b"\x89PNG\r\n\x1a\n")
        or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")
    )


class Handler(BaseHTTPRequestHandler):
    def send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status: int, data) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send(status, body, "application/json; charset=utf-8")

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            self.send(200, (WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif path == "/api/config":
            samples = [{"id": k, "name": v["name"]} for k, v in SAMPLES.items()]
            self.send_json(200, {"mock": not gemini.has_key(), "samples": samples})
        elif path == "/api/materials":
            self.send_json(200, materials.list_materials())
        elif path == "/api/address":
            # 화면 아래에 보여줄 공유 링크. 127.0.0.1로 열었을 때만 쓴다.
            self.send_json(200, {"url": lan_address() if HOST != "127.0.0.1" else ""})
        elif path == "/api/labels":
            self.send_json(200, load_labels())
        elif path in {f"/symbols/{file.name}" for file in SYMBOLS.glob("*.png")}:
            self.send(200, (SYMBOLS / path.rsplit("/", 1)[1]).read_bytes(), "image/png")
        elif path in APP_FILES:
            self.send(200, (WEB / path[1:]).read_bytes(), APP_FILES[path])
        else:
            self.send_json(404, {"error": "없는 주소입니다."})

    def do_POST(self) -> None:
        url = urlparse(self.path)
        # 본문을 읽지 않고 거절할 때도 있으므로 연결은 매번 닫는다.
        self.close_connection = True
        if url.path not in ("/api/analyze", "/api/material", "/api/photo"):
            return self.send_json(404, {"error": "없는 주소입니다."})
        query = parse_qs(url.query)
        sample = query.get("sample", ["tshirt"])[0]
        kind = query.get("kind", ["auto"])[0]
        name = query.get("name", [""])[0][:200]
        if kind not in ("auto", "label", "cloth"):
            return self.send_json(400, {"error": "없는 종류입니다."})
        if sample not in SAMPLES:
            return self.send_json(400, {"error": "없는 예시입니다."})
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            length = 0
        if length > MAX_BYTES:
            return self.send_json(413, {"error": "10MB 이하의 사진을 올려주세요."})
        image = self.rfile.read(max(length, 0))
        if not is_image(image):
            return self.send_json(400, {"error": "JPG, PNG, WebP 사진을 올려주세요."})
        if url.path == "/api/photo":  # 라벨인지 옷인지 알아서 가린다
            self.stream_analysis(image, lambda log: auto(image, kind, sample, name, log))
        elif url.path == "/api/material":
            self.stream_analysis(image, lambda log: materials.guess_material(image, log))
        else:
            self.stream_analysis(image, lambda log: analyze(image, sample, log))

    def stream_analysis(self, image: bytes, task) -> None:
        """분석하면서 한 줄에 JSON 하나씩 보낸다. {"log"}가 이어지다 {"result"}나 {"error"}로 끝난다."""
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        lines = []

        def push(data: dict) -> None:
            try:
                self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8") + b"\n")
                self.wfile.flush()
            except OSError:
                pass  # 브라우저를 닫아도 로그 파일은 끝까지 남긴다.

        def log(text: str) -> None:
            line = f"{time.strftime('%H:%M:%S')} {text}"
            lines.append(line)
            print(line, flush=True)
            push({"log": line})

        try:
            log(f"서버가 사진을 받음 ({len(image) / 1024:.0f}KB)")
            push({"result": task(log)})
        except gemini.GeminiError as error:
            log(f"중단: {error}")
            push({"error": str(error)})
        except Exception as error:
            traceback.print_exc()
            where = traceback.extract_tb(error.__traceback__)[-1]
            log(f"프로그램 오류: {type(error).__name__}: {error} ({Path(where.filename).name} {where.lineno}번째 줄)")
            push({"error": "프로그램 오류가 났습니다. 아래 진행 로그를 확인하세요."})
        LOG_FILE.parent.mkdir(exist_ok=True)
        LOG_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    # 윈도우 콘솔이 표시하지 못하는 글자가 있어도 멈추지 않게 한다.
    sys.stdout.reconfigure(errors="replace")
    try:
        server = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        sys.exit(f"{PORT}번 포트를 이미 쓰고 있습니다. app.py의 PORT를 바꿔주세요.")
    address = f"http://127.0.0.1:{PORT}"
    print(f"실행 중 (종료: Ctrl+C)\n  이 PC: {address}", flush=True)
    if HOST != "127.0.0.1" and (share := lan_address()):
        print(f"  다른 기기: {share}", flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(0.5, webbrowser.open, [address]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
