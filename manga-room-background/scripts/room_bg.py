"""漫画背景の一貫性ツール（room.json を中心に、間取り図・パノラマ・コマの構図ガイドとプロンプトを作る）。

部屋フォルダの構成:
  <room-dir>/room.json              部屋ファイル
  <room-dir>/plan.png               間取り図（5×5マス目つき）
  <room-dir>/panorama/              パノラマ一式
  <room-dir>/shots/<name>/          コマごとの構図ガイド・参照画像・プロンプト

サブコマンド:
  plan         間取り図を作る（カメラ位置の相談用）
  pano-guide   パノラマ生成用の構図ガイドとプロンプトを作る
  pano-finish  生成されたパノラマを 2:1 に直し、元絵と比べる確認画像を作る
  pano-band          Nano Banana 3 用の 4:1 帯状パノラマ（上下45度）の構図ガイド（家具入り）とプロンプトを作る
  pano-band-finish   生成された帯状パノラマの左右の端の色ずれをなじませ、確認画像を作る
  pano-band-check    帯状パノラマから8方向の透視図を切り出した確認画像を作る（端の補正なし）
  shot         コマのカメラ指定から構図ガイド・参照画像・プロンプトを作る
  compare      構図ガイドと生成結果を横に並べた確認画像を作る
"""
import argparse
import json
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import roomlib as rl  # noqa: E402


def load_room(d):
    return json.load(open(os.path.join(d, "room.json"), encoding="utf-8"))


def ratio(s):
    a, b = s.split(":")
    return float(a) / float(b)


def font(size):
    for p in ("C:/Windows/Fonts/meiryo.ttc", "C:/Windows/Fonts/msgothic.ttc",
              "/System/Library/Fonts/ヒラギノ角ゴシック W4.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def side_by_side(a, b, out, labels=("構図ガイド", "生成結果")):
    h = 512
    ims = [im.convert("RGB").resize((round(im.width * h / im.height), h)) for im in (a, b)]
    c = Image.new("RGB", (ims[0].width + ims[1].width + 10, h + 36), "white")
    dr = ImageDraw.Draw(c)
    x = 0
    for im, lab in zip(ims, labels):
        c.paste(im, (x, 36))
        dr.text((x + 8, 4), lab, fill="black", font=font(22))
        x += im.width + 10
    c.save(out)


# ---------------------------------------------------------------- plan
def draw_plan(room, out, shot=None):
    R = room["room"]
    W, D = R["width"], R["depth"]
    s, m = 900 / max(W, D), 110
    img = Image.new("RGB", (round(W * s) + 2 * m, round(D * s) + 2 * m), "white")
    dr = ImageDraw.Draw(img)
    X = lambda x: m + x * s
    Y = lambda y: m + (D - y) * s  # 奥（元絵の正面）が上
    f_s, f_m = font(16), font(22)
    for x0, y0, x1, y1 in R.get("floor_rects", []):
        dr.rectangle([X(x0), Y(y1), X(x1), Y(y0)], fill=(225, 230, 210), outline=(120, 130, 110))
    for i in range(rl.GRID + 1):
        dr.line([X(i * W / rl.GRID), Y(0), X(i * W / rl.GRID), Y(D)], fill=(180, 180, 255), width=1)
        dr.line([X(0), Y(i * D / rl.GRID), X(W), Y(i * D / rl.GRID)], fill=(180, 180, 255), width=1)
    for c in range(rl.GRID):
        for r in range(rl.GRID):
            dr.text((X((c + 0.5) * W / rl.GRID) - 10, Y((r + 0.5) * D / rl.GRID) - 10), f"{rl.COLS[c]}{r + 1}",
                    fill=(110, 110, 200), font=f_s)
    dr.rectangle([X(0), Y(D), X(W), Y(0)], outline="black", width=4)
    count = {}
    for f in rl.all_features(room):
        if f.get("type") == "plain":
            continue
        k = count[f["wall"]] = count.get(f["wall"], -1) + 1
        q = f["poly"]
        col = (60, 120, 200) if f.get("type") == "opening" else (200, 80, 60)
        x0, y0, x1, y1 = q[0][0], q[0][1], q[1][0], q[1][1]
        dr.line([X(x0), Y(y0), X(x1), Y(y1)], fill=col, width=12)
        cx, cy = (X(x0) + X(x1)) / 2, (Y(y0) + Y(y1)) / 2
        off = {"front": (0, -26 - 20 * k), "back": (0, 14 + 20 * k), "left": (-60, 20 * k), "right": (14, 20 * k)}[f["wall"]]
        dr.text((cx + off[0] - 60, cy + off[1]), f["name"].split("（")[0], fill=col, font=f_s)
    for fx in room.get("fixtures", []):
        dr.ellipse([X(fx["x"]) - 8, Y(fx["y"]) - 8, X(fx["x"]) + 8, Y(fx["y"]) + 8], outline=(200, 150, 0), width=3)
    dr.text((img.width / 2 - 70, 10), "▲ 元絵の正面の壁", fill="black", font=f_m)
    dr.text((img.width / 2 - 70, img.height - 34), "▼ 元絵のカメラの背中側", fill="black", font=f_m)
    oc = room.get("original_camera")
    cams = ([("元絵", oc, (0, 150, 0))] if oc else []) + ([("コマ", shot, (220, 0, 120))] if shot else [])
    for lab, c, col in cams:
        x, y = c["pos"][0], c["pos"][1]
        a = math.radians(c["yaw"])
        half = math.radians(c["hfov"] / 2)
        L = 0.9
        for da in (-half, half):
            dr.line([X(x), Y(y), X(x + L * math.sin(a + da)), Y(y + L * math.cos(a + da))], fill=col, width=3)
        dr.ellipse([X(x) - 9, Y(y) - 9, X(x) + 9, Y(y) + 9], fill=col)
        dr.text((X(x) + 12, Y(y) + 4), lab, fill=col, font=f_s)
    img.save(out)


# ---------------------------------------------------------------- commands
def cmd_plan(a):
    room = load_room(a.room_dir)
    draw_plan(room, os.path.join(a.room_dir, "plan.png"))
    print(os.path.join(a.room_dir, "plan.png"))


def cmd_pano_guide(a):
    room = load_room(a.room_dir)
    cam = tuple(room["panorama_camera"]["pos"])
    d = os.path.join(a.room_dir, "panorama")
    os.makedirs(d, exist_ok=True)
    rl.render_equirect(room, cam, 2048, os.path.join(d, "guide_equirect.png"))
    Image.open(os.path.join(d, "guide_equirect.png")).resize((2048, 1152)).save(os.path.join(d, "guide_16x9.png"))
    open(os.path.join(d, "prompt.txt"), "w", encoding="utf-8").write(rl.pano_prompt(room, cam))
    print(open(os.path.join(d, "prompt.txt"), encoding="utf-8").read())


def cmd_pano_finish(a):
    room = load_room(a.room_dir)
    d = os.path.join(a.room_dir, "panorama")
    im = Image.open(a.image).convert("RGB")
    pano = im.resize((im.height * 2, im.height), Image.LANCZOS)
    pano.save(os.path.join(d, "panorama.png"))
    oc = room.get("original_camera")
    if oc:
        asp = oc.get("aspect", 1.5)
        rl.crop_equirect(pano, oc["yaw"], oc["pitch"], oc["hfov"], 1000, asp).save(os.path.join(d, "check_front.png"))
        orig = os.path.join(a.room_dir, room.get("original", "original.png"))
        if os.path.exists(orig):
            side_by_side(Image.open(orig), Image.open(os.path.join(d, "check_front.png")),
                         os.path.join(d, "check_front_vs_original.png"), ("元絵", "パノラマの正面"))
    cam = tuple(room["panorama_camera"]["pos"])
    for name, yaw in (("back", 180), ("left", 270), ("right", 90)):
        rl.crop_equirect(pano, yaw, 0, 100, 900, 1.5).save(os.path.join(d, f"check_{name}.png"))
        g = rl.crop_equirect(Image.open(os.path.join(d, "guide_equirect.png")), yaw, 0, 100, 900, 1.5)
        side_by_side(g, Image.open(os.path.join(d, f"check_{name}.png")), os.path.join(d, f"check_{name}_vs_guide.png"))
    print("確認画像:", ", ".join(f for f in sorted(os.listdir(d)) if f.startswith("check_") and "_vs_" in f))


def cmd_pano_band(a):
    room = load_room(a.room_dir)
    cam = tuple(room["panorama_camera"]["pos"])
    d = os.path.join(a.room_dir, "panorama")
    os.makedirs(d, exist_ok=True)
    rl.render_band_guide(room, cam, 2048, os.path.join(d, "guide_equirect.png"), os.path.join(d, "guide_band_4x1.png"))
    out = os.path.join(d, f"prompt_band_{a.refs}.txt")
    open(out, "w", encoding="utf-8").write(rl.band_prompt(room, cam, a.refs))
    print(os.path.join(d, "guide_band_4x1.png"))
    print(out)


def band_check_images(im, out_persp, hfov=90, tile=600):
    """8方向（yaw 0,45,…,315 = 北から右回り）の透視図を 4×2 に並べる。"""
    aspect = 16 / 9
    th = round(tile / aspect)
    sheet = Image.new("RGB", (tile * 4, th * 2), "white")
    dr = ImageDraw.Draw(sheet)
    for k, yaw in enumerate(range(0, 360, 45)):
        x, y = (k % 4) * tile, (k // 4) * th
        sheet.paste(rl.crop_band(im, yaw, 0, hfov, tile, aspect), (x, y))
        dr.text((x + 8, y + 6), f"yaw {yaw}（{rl.compass(yaw / 360 + 0.5)}）", fill=(220, 0, 0), font=font(18))
    sheet.save(out_persp)


def seam_image(im, out, half=400):
    """右端 half px と左端 half px をつないだ、継ぎ目の確認画像（水平線の付近だけ）。"""
    W, H = im.size
    hh = min(H, 1200)
    top = (H - hh) // 2
    c = Image.new("RGB", (half * 2, hh))
    c.paste(im.crop((W - half, top, W, top + hh)), (0, 0))
    c.paste(im.crop((0, top, half, top + hh)), (half, 0))
    c.save(out)


def cmd_pano_band_finish(a):
    Image.MAX_IMAGE_PIXELS = None
    d = os.path.join(a.room_dir, "panorama")
    im = Image.open(a.image).convert("RGB")
    fixed = rl.fix_seam(im, a.seam_width)
    out = a.out or os.path.join(d, "panorama_band.png")
    fixed.save(out)
    seam_image(im, os.path.join(d, "check_band_seam_before.png"))
    seam_image(fixed, os.path.join(d, "check_band_seam_after.png"))
    band_check_images(fixed, os.path.join(d, "check_band_persp.png"))
    print(out)
    print("確認画像: check_band_persp.png（8方向の透視図）, check_band_seam_before/after.png（継ぎ目）")


def cmd_pano_band_check(a):
    Image.MAX_IMAGE_PIXELS = None
    im = Image.open(a.image).convert("RGB")
    out = a.out or os.path.join(a.room_dir, "panorama", "check_band_persp.png")
    band_check_images(im, out)
    print(out)


def cmd_shot(a):
    room = load_room(a.room_dir)
    spec = {k: v for k, v in (("at", a.at), ("height", a.height), ("look", a.look), ("lens", a.lens)) if v is not None}
    if a.pos:
        spec["at"] = a.pos[:2]
        spec["height"] = a.pos[2]
    if a.look_xyz:
        spec["look"] = a.look_xyz
    if spec.get("lens") and spec["lens"].replace(".", "").isdigit():
        spec["lens"] = float(spec["lens"])
    if a.yaw is not None: spec["yaw"] = a.yaw
    if a.pitch is not None: spec["pitch"] = a.pitch
    c = rl.resolve_camera(room, spec)
    asp = ratio(a.aspect)
    cam = rl.Camera(c["pos"], c["yaw"], c["pitch"], c["hfov"], asp)
    d = os.path.join(a.room_dir, "shots", a.name)
    os.makedirs(d, exist_ok=True)
    rl.render_guide(room, cam, os.path.join(d, "guide.png"))
    res = rl.compute(room, cam)
    prompt = rl.shot_prompt(room, res, a.char)
    open(os.path.join(d, "prompt.txt"), "w", encoding="utf-8").write(prompt)
    pano = os.path.join(a.room_dir, "panorama", "panorama.png")
    if os.path.exists(pano):
        rl.crop_equirect(Image.open(pano), c["yaw"], c["pitch"], c["hfov"], 1000, asp).save(os.path.join(d, "ref.png"))
    draw_plan(room, os.path.join(d, "plan.png"), {**c})
    json.dump({"spec": spec, "camera": c, "aspect": a.aspect, "result": res},
              open(os.path.join(d, "shot.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"カメラ: 位置{c['pos']} yaw {c['yaw']}° pitch {c['pitch']}° 画角{c['hfov']}°")
    print(f"出力: {d}  (guide.png / ref.png / prompt.txt / plan.png)")


def cmd_compare(a):
    d = os.path.join(a.room_dir, "shots", a.name)
    side_by_side(Image.open(os.path.join(d, "guide.png")), Image.open(a.image), os.path.join(d, "compare.png"))
    print(os.path.join(d, "compare.png"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("plan"); p.add_argument("--room-dir", required=True); p.set_defaults(fn=cmd_plan)
    p = sp.add_parser("pano-guide"); p.add_argument("--room-dir", required=True); p.set_defaults(fn=cmd_pano_guide)
    p = sp.add_parser("pano-finish"); p.add_argument("--room-dir", required=True); p.add_argument("--image", required=True)
    p.set_defaults(fn=cmd_pano_finish)
    p = sp.add_parser("pano-band"); p.add_argument("--room-dir", required=True)
    p.add_argument("--refs", choices=["north", "4"], default="north",
                   help="north = 元絵1枚を参照に渡す（既定）、4 = 東西南北の元絵4枚を渡す")
    p.set_defaults(fn=cmd_pano_band)
    p = sp.add_parser("pano-band-finish"); p.add_argument("--room-dir", required=True); p.add_argument("--image", required=True)
    p.add_argument("--seam-width", type=int, help="端の補正の幅 px（既定は画像幅×1200/16384、8kで1200）")
    p.add_argument("--out", help="出力先（既定 panorama/panorama_band.png）")
    p.set_defaults(fn=cmd_pano_band_finish)
    p = sp.add_parser("pano-band-check"); p.add_argument("--room-dir", required=True); p.add_argument("--image", required=True)
    p.add_argument("--out", help="出力先（既定 panorama/check_band_persp.png）")
    p.set_defaults(fn=cmd_pano_band_check)
    p = sp.add_parser("shot")
    p.add_argument("--room-dir", required=True); p.add_argument("--name", required=True)
    p.add_argument("--at", help="マス目 例: B2"); p.add_argument("--height", help="寝る/座る/立つ/見下ろす/天井際 または m")
    p.add_argument("--look", help="要素の名前・マス目（C5）・マス目@高さ（C5@座る）")
    p.add_argument("--lens", help="超広角/広角/標準/望遠 または水平画角")
    p.add_argument("--pos", type=float, nargs=3, help="位置を m で直接指定 x y z")
    p.add_argument("--look-xyz", type=float, nargs=3, help="見る点を m で直接指定")
    p.add_argument("--yaw", type=float); p.add_argument("--pitch", type=float)
    p.add_argument("--aspect", default="3:2", help="画像の縦横比（生成時の --aspect_ratio と合わせる）")
    p.add_argument("--char", help="人物を入れる場合の説明（省略時は人物なし）")
    p.set_defaults(fn=cmd_shot)
    p = sp.add_parser("compare"); p.add_argument("--room-dir", required=True); p.add_argument("--name", required=True)
    p.add_argument("--image", required=True); p.set_defaults(fn=cmd_compare)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
