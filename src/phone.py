"""휴대폰에서 이 앱을 여는 짧은 주소와 QR을 만든다.

- Tailscale이 켜져 있으면 `http://PC이름:8000` (휴대폰 Tailscale도 켜져 있어야 함)
- 같은 와이파이면 `http://192.168.x.x:8000`
주소마다 QR을 만든다. QR은 qrcode 패키지가 있을 때만 만든다. (run.bat이 설치한다)
"""
import io
import json
import shutil
import socket
import subprocess
from pathlib import Path


def tailscale_name() -> str:
    """Tailscale 기기 이름(MagicDNS 짧은 이름). 없으면 빈 문자열."""
    installed = Path(r"C:\Program Files\Tailscale\tailscale.exe")
    exe = shutil.which("tailscale") or (str(installed) if installed.exists() else None)
    if not exe:
        return ""
    try:
        out = subprocess.run([exe, "status", "--json"], capture_output=True, timeout=5).stdout
        status = json.loads(out)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return ""
    if status.get("BackendState") != "Running":
        return ""
    return (status.get("Self", {}).get("DNSName") or "").split(".")[0]


def lan_ip() -> str:
    """와이파이/유선 공유기에서 받은 내부 주소. 실제로 데이터를 보내지는 않는다."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
    except OSError:
        return ""
    return "" if ip.startswith(("127.", "100.")) else ip  # 100.x는 Tailscale 주소


def qr_svg(text: str) -> str:
    try:
        import qrcode
        import qrcode.image.svg
    except ImportError:
        return ""
    buffer = io.BytesIO()
    qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=12, border=2).save(buffer)
    return buffer.getvalue().decode("utf-8")


def links(port: int) -> dict:
    found = []
    if name := tailscale_name():
        found.append({"via": "Tailscale", "url": f"http://{name}:{port}"})
    if ip := lan_ip():
        found.append({"via": "같은 와이파이", "url": f"http://{ip}:{port}"})
    for link in found:
        link["qr"] = qr_svg(link["url"])
    return {"links": found}
