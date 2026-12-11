"""縦長の全身絵を、北の縦の線に沿って「上下の角度＝絵の縦の位置」で貼る（カッシーニ図法）。
顔を見ても足元を見ても、その部分は絵のとおりの形に見える。
使い方: python place_strip.py <絵> <帯> <空2048> <床2048> <出力フォルダ> <頭頂の仰角> <足の俯角(負)> [方位]
"""
import sys, os, numpy as np, cv2
sys.path.insert(0, os.path.expanduser("~/.claude/skills/manga-room-background/scripts"))
import pano_caps as pc
from PIL import Image
src, band_p, up_p, down_p, out = sys.argv[1:6]
EH, EF = float(sys.argv[6]), float(sys.argv[7])
YAW = np.radians(float(sys.argv[8]) if len(sys.argv) > 8 else 6.0)
EYE = 1.5
SUN = np.array([-0.45, -0.89])
im = np.asarray(Image.open(src).convert("RGBA")).astype(np.float32)
ys, xs = np.where(im[..., 3] > 128)
yt, yb = ys.min(), ys.max()
fx = xs[ys > yb - 60].mean()
k = np.radians(EH - EF) / (yb - yt)   # 1px あたりの角度（ラジアン）
D_ = EYE / np.tan(np.radians(-EF))
print(f"{np.degrees(k)*1000:.2f} deg/1000px  足元まで {D_:.2f}m  顔の幅 約{np.degrees(k)*1300:.0f}度")
N = np.array([np.sin(YAW), np.cos(YAW), 0.0]); E = np.array([np.cos(YAW), -np.sin(YAW), 0.0])

def render(base, D):
    with np.errstate(divide="ignore", invalid="ignore"):
        t = EYE / -D[..., 2]
    P2 = D[..., :2] * t[..., None]
    foot = N[:2] * D_
    rel = P2 - foot
    along = rel @ SUN; side = rel @ np.array([-SUN[1], SUN[0]])
    L, Wd = 1.15, 0.26
    kk = np.clip(along / L, 0, 1)
    s = np.exp(-((side / (Wd * (1 - 0.35 * kk))) ** 4)) * np.exp(-np.clip(along - L, 0, None) * 12) * np.exp(-np.clip(-along, 0, None) * 30)
    c = np.exp(-((rel[..., 0] / 0.2) ** 2 + (rel[..., 1] / 0.13) ** 2))
    s = np.maximum(s * 0.9, c)
    s = np.where((D[..., 2] < 0) & np.isfinite(s), s, 0)
    outp = base * (1 - 0.55 * s[..., None]) * np.array([1, 1, 1.04])
    th = np.arcsin(np.clip(D @ E, -1, 1))
    e = np.arctan2(D[..., 2], D @ N)
    px = (fx + th / k).astype(np.float32)
    py = (yt + (np.radians(EH) - e) / k).astype(np.float32)
    bad = (np.abs(th) > 1.2) | (np.abs(e) > 1.65)
    px[bad] = -100; py[bad] = -100
    smp = cv2.remap(im, px, py, cv2.INTER_AREA if k < 0 else cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    a = smp[..., 3:4] / 255
    return outp * (1 - a) + smp[..., :3] * a, a[..., 0]

os.makedirs(out, exist_ok=True)
Image.MAX_IMAGE_PIXELS = None
CH = 512  # 大きな画像はこの行数ずつ処理する

band = np.asarray(Image.open(band_p).convert("RGB")).astype(np.float32)
H, W = band.shape[:2]
res = np.empty_like(band)
u = (np.arange(W) + .5) / W
lon1 = (u - .5) * 2 * np.pi
for y0 in range(0, H, CH):
    v = (np.arange(y0, min(H, y0 + CH)) + .5) / H
    lon, lat = np.meshgrid(lon1, (0.5 - (0.25 + v * 0.5)) * np.pi)
    D = np.stack([np.sin(lon) * np.cos(lat), np.cos(lon) * np.cos(lat), np.sin(lat)], -1)
    res[y0:y0 + CH], _ = render(band[y0:y0 + CH], D)
Image.fromarray(res.clip(0, 255).astype(np.uint8)).save(f"{out}/band_closeup.png")
del band, res
for which, p in (("up", up_p), ("down", down_p)):
    cap = np.asarray(Image.open(p).convert("RGB")).astype(np.float32)
    NC = cap.shape[0]
    lo_all, la_all = pc.face_dirs(NC, which, 104)
    r = np.empty_like(cap); cnt = 0
    for y0 in range(0, NC, CH):
        lo = lo_all[y0:y0 + CH]; la = np.radians(la_all[y0:y0 + CH])
        D = np.stack([np.sin(lo) * np.cos(la), np.cos(lo) * np.cos(la), np.sin(la)], -1)
        r[y0:y0 + CH], a = render(cap[y0:y0 + CH], D); cnt += int((a > .5).sum())
    Image.fromarray(r.clip(0, 255).astype(np.uint8)).save(f"{out}/cap_{which}_closeup.png")
    print(which, "girl px", cnt)
