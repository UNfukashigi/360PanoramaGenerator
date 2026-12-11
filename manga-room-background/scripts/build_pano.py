"""帯状パノラマ（4:1、上下45度）を埋め込んで、1ファイルのパノラマビューアHTMLを作る。
真上（天井）・真下（床）の正方形画像（pano_caps.py で作ったもの）も渡すと、真上・真下まで見られる。

使い方:
    python build_pano.py <パノラマ画像> <出力HTML> [タイトル] [--up 真上の画像 --down 真下の画像 [--cap-fov 104]]
"""
import argparse
import base64
import io
from pathlib import Path

from PIL import Image

Image.MAX_IMAGE_PIXELS = None
here = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument("pano"); ap.add_argument("out"); ap.add_argument("title", nargs="?")
ap.add_argument("--up"); ap.add_argument("--down")
ap.add_argument("--cap-fov", type=float, default=104.0, help="真上・真下の画像の画角（度）。pano_caps.py と同じ値")
a = ap.parse_args()


def data_url(p):
    im = Image.open(p).convert("RGB")
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92, optimize=True)
    print(" ", Path(p).name, im.size, f"{len(buf.getvalue()) // 1024} KB")
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


html = (here / "pano_template.html").read_text(encoding="utf-8")
html = html.replace("__IMAGE__", data_url(a.pano))
html = html.replace("__UP__", data_url(a.up) if a.up else "").replace("__DOWN__", data_url(a.down) if a.down else "")
html = html.replace("__CAPFOV__", repr(a.cap_fov))
html = html.replace("__TITLE__", a.title or Path(a.pano).stem)
out = Path(a.out)
out.write_text(html, encoding="utf-8")
print("->", out, f"{out.stat().st_size // 1024} KB")
