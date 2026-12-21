"""Tailscale로 연결된 내 휴대폰에서 이 앱을 열 수 있게 한다. 끄려면 `phone.bat off`."""
import shutil
import subprocess
import sys
from pathlib import Path

PORT = "8000"


def main() -> None:
    installed = Path(r"C:\Program Files\Tailscale\tailscale.exe")
    tailscale = shutil.which("tailscale") or (str(installed) if installed.exists() else None)
    if not tailscale:
        sys.exit("Tailscale을 찾지 못했습니다. 이 노트북에 설치하고 로그인한 뒤 다시 실행하세요.")
    if "off" in sys.argv[1:]:
        subprocess.run([tailscale, "serve", "--https=443", "off"])
        print("휴대폰 연결을 껐습니다.")
        return
    print("아래에 https://login.tailscale.com 링크가 나오면 열어서 허용하세요.\n", flush=True)
    if subprocess.run([tailscale, "serve", "--bg", PORT]).returncode:
        sys.exit("\n연결하지 못했습니다. Tailscale이 켜져 있고 로그인돼 있는지 확인하세요.")
    print("\n위의 https://...ts.net 주소를 휴대폰 Chrome에서 여세요.")
    print("휴대폰의 Tailscale도 켜져 있어야 하고, run.bat 창은 계속 켜 두어야 합니다.")


if __name__ == "__main__":
    main()
