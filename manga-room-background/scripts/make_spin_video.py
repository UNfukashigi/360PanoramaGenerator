"""帯状パノラマ（＋真上・真下の正方形）から、ぐるっと一周見回す動画（mp4、H.264）を書き出す。
ビューア（pano_template.html）と同じ計算で各コマを描く。最後のコマが最初のコマにつながるので、X などでループ再生しても継ぎ目がない。

使い方:
    python make_spin_video.py <帯パノラマ> <出力.mp4> --up 真上 --down 真下 --preset loop5
    python make_spin_video.py <帯パノラマ> <出力.mp4> --up 真上 --down 真下 --preset tour10

  --preset loop5  : 5秒。北から右回りに1周（72°/秒）、少しだけ上下にゆれる。ひたすら回り続けるループ
  --preset tour10 : 10秒。右回りに1周 → 真上 → 真下 → 正面（北）に戻る。止まった正面から始まり、正面で終わるループ
  どちらも最後のコマが最初のコマにつながるので、X などでループ再生しても継ぎ目がない。

細かく決めるときは --preset を付けずに:
    python make_spin_video.py <帯パノラマ> <出力.mp4> [--up 真上 --down 真下 --cap-fov 104]
        [--sec 5] [--fps 60] [--size 1920x1080] [--vfov 62] [--start 0] [--turns 1]
        [--pitch 0] [--pitch-amp 8] [--crf 18]
  --start    : 最初に向く方位（度。0=北、90=東）
  --turns    : 何周するか（負の数で左回り）
  --pitch    : 上下の向きの中心（度。上が+）。--pitch-amp の幅で、1周に1回ゆっくり上下する

動きを細かく決めるときは、キーフレーム（秒:角度 をカンマ区切り）で方位と上下を別々に書く。
間はなめらかにつなぐ（PCHIP 補間：同じ値が続く所では止まり、行き過ぎない）。動画の長さは最後のキーの秒になる。
    --yaw-keys "0:0,5:300,6.2:360,10:360" --pitch-keys "0:0,5.5:0,6.9:90,7.3:90,9.4:-90,10:-90"
  上の例：北から右回りにゆっくり一周 → 真上を見る → 真下まで見下ろす（10秒）
"""
import argparse
import subprocess

import cv2
import numpy as np

D = np.pi / 180
ap = argparse.ArgumentParser()
ap.add_argument("pano"); ap.add_argument("out")
ap.add_argument("--up"); ap.add_argument("--down"); ap.add_argument("--cap-fov", type=float, default=104.0)
ap.add_argument("--sec", type=float, default=5); ap.add_argument("--fps", type=int, default=60)
ap.add_argument("--size", default="1920x1080"); ap.add_argument("--vfov", type=float, default=62)
ap.add_argument("--start", type=float, default=0); ap.add_argument("--turns", type=float, default=1)
ap.add_argument("--pitch", type=float, default=0); ap.add_argument("--pitch-amp", type=float, default=8)
ap.add_argument("--crf", type=int, default=18)
ap.add_argument("--yaw-keys"); ap.add_argument("--pitch-keys")
ap.add_argument("--preset", choices=["loop5", "tour10"])
a = ap.parse_args()
W, H = map(int, a.size.lower().split("x"))
BAND = 45.0


def load(p):
    im = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR)  # 日本語のパスでも読めるように
    if im is None:
        raise SystemExit(f"読めません: {p}")
    return im


band = load(a.pano)
# 画面の1度あたりの画素数に近づけてから使う（縮小しすぎた絵のちらつきを防ぐ）
px_per_deg = H / a.vfov
target_w = int(min(band.shape[1], max(4096, 360 * px_per_deg * 1.5)))
if target_w < band.shape[1]:
    band = cv2.resize(band, (target_w, target_w * band.shape[0] // band.shape[1]), interpolation=cv2.INTER_AREA)
BH, BW = band.shape[:2]
band_wrap = np.concatenate([band, band[:, :2]], 1)   # 横の継ぎ目を補間でつなぐ
caps = {}
if a.up and a.down:
    caps = {"up": load(a.up), "down": load(a.down)}
T = np.tan(a.cap_fov / 2 * D)
edge = 90 - a.cap_fov / 2
LO, HI = (edge + 0.2, edge + 1.5) if edge < 40 else (41.0, 44.0)

tv = np.tan(a.vfov / 2 * D)
xs = ((np.arange(W) + 0.5) / W * 2 - 1) * tv * W / H
ys = (1 - (np.arange(H) + 0.5) / H * 2) * tv
X0, Y0 = np.meshgrid(xs.astype(np.float32), ys.astype(np.float32))


def frame(yaw, pitch):
    c, s = np.cos(pitch), np.sin(pitch)
    Y = Y0 * c + s
    Z = -Y0 * s + c
    c, s = np.cos(yaw), np.sin(yaw)
    X = X0 * c + Z * s
    Z = -X0 * s + Z * c
    lon = np.arctan2(X, Z)
    lat = np.arctan2(Y, np.hypot(X, Z)) / D
    u = ((lon / (2 * np.pi) + 0.5) % 1) * BW - 0.5
    v = (0.5 - lat / (2 * BAND)) * BH - 0.5
    col = cv2.remap(band_wrap, (u % BW).astype(np.float32), np.clip(v, 0, BH - 1).astype(np.float32),
                    cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    if caps:
        ay = np.maximum(np.abs(Y), 1e-3)
        w = np.clip((np.abs(lat) - LO) / (HI - LO), 0, 1)
        w = w * w * (3 - 2 * w)
        for key, sel, cu, cv_ in (("up", Y > 0, -X / ay, -Z / ay), ("down", Y <= 0, X / ay, -Z / ay)):
            m = sel & (w > 0)
            if not m.any():
                continue
            img = caps[key]; n = img.shape[0]
            cu = cu / T; cv_ = cv_ / T
            inside = (np.maximum(np.abs(cu), np.abs(cv_)) <= 1)
            cc = cv2.remap(img, ((cu * 0.5 + 0.5) * n - 0.5).astype(np.float32), ((cv_ * 0.5 + 0.5) * n - 0.5).astype(np.float32),
                           cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
            ww = (w * m * inside)[..., None]
            col = col * (1 - ww) + cc * ww
    return col.clip(0, 255).astype(np.uint8)


def keys(txt):
    pts = [tuple(map(float, k.split(":"))) for k in txt.split(",")]
    from scipy.interpolate import PchipInterpolator
    t, v = zip(*pts)
    f = PchipInterpolator(t, v, extrapolate=False)
    return lambda x: float(f(min(max(x, t[0]), t[-1]))), t[-1]


def move(t0, t1, ramp):
    """t0〜t1 秒で 0→1 に進む。最初と最後の ramp 秒でなめらかに加速・減速し、間は一定の速さ（台形の速さ）"""
    g = np.linspace(0, 1, 4001)
    r = min(ramp / (t1 - t0), 0.5)
    vel = np.ones_like(g)
    a_ = g < r; b_ = g > 1 - r
    vel[a_] = 0.5 - 0.5 * np.cos(np.pi * g[a_] / r)
    vel[b_] = 0.5 - 0.5 * np.cos(np.pi * (1 - g[b_]) / r)
    pos = np.concatenate([[0], np.cumsum((vel[1:] + vel[:-1]) / 2)]); pos /= pos[-1]
    return lambda t: float(np.interp((t - t0) / (t1 - t0), g, pos))


if a.preset == "loop5":
    a.sec = 5
    path = lambda t: (a.start + 360 * t, a.pitch + 8 * np.sin(2 * np.pi * t))
elif a.preset == "tour10":
    # 右回りに1周（0〜4.9秒）→ 回り終わる直前から見上げて真上（5.8秒）→ 真下（8.4秒）→ 正面（9.85秒）、0.15秒止まって最初に戻る
    a.sec = 10
    turn = move(0.0, 4.9, 0.55)
    up1, down, up2 = move(4.5, 5.8, 0.45), move(5.9, 8.4, 0.5), move(8.5, 9.85, 0.45)
    path = lambda t: (a.start + 360 * turn(t * 10), 90 * up1(t * 10) - 180 * down(t * 10) + 90 * up2(t * 10))
elif a.yaw_keys or a.pitch_keys:
    yk, t1 = keys(a.yaw_keys or f"0:{a.start}")
    pk, t2 = keys(a.pitch_keys or f"0:{a.pitch}")
    a.sec = max(t1, t2)
    path = lambda t: (yk(t * a.sec), pk(t * a.sec))
else:
    path = lambda t: (a.start + 360 * a.turns * t, a.pitch + a.pitch_amp * np.sin(2 * np.pi * t))
N = int(round(a.sec * a.fps))
sp = [path(i / N) for i in range(N + 1)]
dy = max(abs(sp[i + 1][0] - sp[i][0]) for i in range(N)) * a.fps
dp = max(abs(sp[i + 1][1] - sp[i][1]) for i in range(N)) * a.fps
print(f"  {a.sec:g}秒 {N}コマ　いちばん速い所：横 {dy:.0f}°/秒　縦 {dp:.0f}°/秒")
cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
       "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(a.fps), "-i", "-",
       "-c:v", "libx264", "-preset", "slow", "-crf", str(a.crf), "-pix_fmt", "yuv420p",
       "-profile:v", "high", "-movflags", "+faststart", a.out]
p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
for i in range(N):
    yaw, pitch = sp[i]
    yaw *= D; pitch = np.clip(pitch, -90, 90) * D
    p.stdin.write(frame(yaw, pitch).tobytes())
    if i % a.fps == 0:
        print(f"  {i}/{N}", flush=True)
p.stdin.close()
if p.wait() != 0:
    raise SystemExit("ffmpeg が失敗しました")
print("->", a.out)
