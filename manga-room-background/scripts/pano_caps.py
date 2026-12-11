"""帯状パノラマ（4:1、上下45度）に、真上（天井）と真下（床）の正方形画像を足すための道具。

真上・真下の画像は、画角 FOV 度（既定 104 度）の透視投影で、画像の上 = 北。
  真上（up）  : 見上げた写真と同じ向き（北が上、東が左）
  真下（down）: 見下ろした写真と同じ向き（北が上、東が右）
画角を 90 度より広くするのは、東西南北の向きでも帯と重なる縁（緯度 38〜45 度）を正方形に入れるため。
90 度だと東西南北の向きでは正方形の端がちょうど緯度 45 度（帯の端）になり、AI が帯につながる手がかりを持てない。

使い方:
  python pano_caps.py base   <帯パノラマ> <出力フォルダ> <一辺px> [画角]
      → cap_up_base.png / cap_down_base.png（周りの縁を帯から書き写し、中央を灰色で塗った下絵）
  python pano_caps.py finish <帯パノラマ> <AIの真上画像> <AIの真下画像> <出力フォルダ> <一辺px> [画角]
      → cap_up.png / cap_down.png（縁は帯の絵、中央はAIの絵。境目をぼかして合成）
"""
import os
import sys

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
BAND = 45.0       # 帯の上下の範囲（度）
KEEP = 42.5       # この角度までは帯の絵をそのまま使う
FADE = (39.0, 42.5)  # 合成で帯の絵からAIの絵に切り替える範囲（度）
FOV = 104.0


def face_dirs(n, which, fov):
    t = np.tan(np.radians(fov / 2))
    a = ((np.arange(n) + 0.5) / n * 2 - 1) * t
    A, B = np.meshgrid(a, a)          # A: 右が+、B: 下が+
    if which == "up":
        x, y, z = -A, np.ones_like(A), -B
    else:
        x, y, z = A, -np.ones_like(A), -B
    lon = np.arctan2(x, z)
    lat = np.degrees(np.arctan2(y, np.hypot(x, z)))
    return lon, lat


def sample_band(band, lon, lat):
    H, W, _ = band.shape
    u = (lon / (2 * np.pi) + 0.5) * W - 0.5
    t = (0.5 - lat / (2 * BAND)) * H - 0.5
    u = np.mod(u, W)
    t = np.clip(t, 0, H - 1)
    x0 = np.floor(u).astype(int); y0 = np.floor(t).astype(int)
    fx = (u - x0)[..., None]; fy = (t - y0)[..., None]
    x1 = (x0 + 1) % W; y1 = np.minimum(y0 + 1, H - 1)
    c = (band[y0, x0] * (1 - fx) + band[y0, x1] * fx) * (1 - fy) + (band[y1, x0] * (1 - fx) + band[y1, x1] * fx) * fy
    return c


def load_band(p):
    return np.asarray(Image.open(p).convert("RGB")).astype(np.float32)


def cmd_base(band_p, out, n, fov):
    band = load_band(band_p)
    os.makedirs(out, exist_ok=True)
    for which in ("up", "down"):
        lon, lat = face_dirs(n, which, fov)
        c = sample_band(band, lon, np.clip(lat, -BAND, BAND))
        c[np.abs(lat) > KEEP] = (128, 128, 128)
        Image.fromarray(c.clip(0, 255).astype(np.uint8)).save(os.path.join(out, f"cap_{which}_base.png"))
        print(os.path.join(out, f"cap_{which}_base.png"))


def cmd_finish(band_p, up_p, down_p, out, n, fov):
    band = load_band(band_p)
    for which, p in (("up", up_p), ("down", down_p)):
        ai = np.asarray(Image.open(p).convert("RGB").resize((n, n), Image.LANCZOS)).astype(np.float32)
        lon, lat = face_dirs(n, which, fov)
        al = np.abs(lat)
        ref = sample_band(band, lon, np.clip(lat, -BAND, BAND))
        # AIの絵の明るさ・色味を、縁の重なり（帯の絵がある所）で帯に合わせる
        ring = (al > FADE[0] - 4) & (al < FADE[1])
        gain = ref[ring].mean(0) / np.maximum(ai[ring].mean(0), 1)
        ai = ai * gain
        w = np.clip((al - FADE[0]) / (FADE[1] - FADE[0]), 0, 1)[..., None]
        w = w * w * (3 - 2 * w)
        c = ref * (1 - w) + ai * w
        Image.fromarray(c.clip(0, 255).astype(np.uint8)).save(os.path.join(out, f"cap_{which}.png"))
        print(os.path.join(out, f"cap_{which}.png"), "gain", gain.round(3))


if __name__ == "__main__":
    if len(sys.argv) < 5 or sys.argv[1] not in ("base", "finish"):
        sys.exit(__doc__)
    if sys.argv[1] == "base":
        cmd_base(sys.argv[2], sys.argv[3], int(sys.argv[4]), float(sys.argv[5]) if len(sys.argv) > 5 else FOV)
    else:
        cmd_finish(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], int(sys.argv[6]),
                   float(sys.argv[7]) if len(sys.argv) > 7 else FOV)
