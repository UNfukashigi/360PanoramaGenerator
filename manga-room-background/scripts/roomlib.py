"""部屋ファイル（room.json）から、構図ガイド・パノラマ用ガイド・プロンプトを計算するライブラリ。

座標系（room.json 共通）:
  x = 元絵で見て左 → 右（0 〜 width）
  y = 手前 → 奥（0 〜 depth）。奥の壁 = 元絵の正面の壁
  z = 床 → 上（0 〜 ceiling_height）
  壁の名前: front = 奥の壁（元絵の正面）、back = 手前の壁（元絵のカメラの背中側）、left / right = 元絵で見て左右の壁
  yaw: 0 = 奥の壁を向く、90 = 右の壁、180 = 手前の壁、270 = 左の壁（右回りが正）
  pitch: 正 = 見上げ、負 = 見下ろし
AIに渡す文章には「左右」「右隣」など部屋の中での方向の言葉を使わない（画像の左右と取り違えられるため）。
位置はすべて「画像上の横%・縦%」で伝える。
"""
import math
import re

from PIL import Image, ImageDraw

NEAR = 0.05

# ---------------------------------------------------------------- カメラ指定
GRID = 5
COLS = "ABCDE"
HEIGHTS = {"寝る": 0.3, "床": 0.3, "座る": 0.8, "立つ": 1.5, "見下ろす": 2.0, "天井際": 2.3}
LENSES = {"超広角": 100, "広角": 85, "標準": 60, "望遠": 40}


def cell_center(room, cell):
    """'B2' → 床のマス目の中心 (x, y)。列A〜E = 元絵で見て左→右、行1〜5 = 手前→奥。"""
    m = re.fullmatch(r"([A-Ea-e])([1-5])", cell.strip())
    if not m:
        raise ValueError(f"マス目の指定が不正です: {cell}（例: B2）")
    R = room["room"]
    col, row = COLS.index(m.group(1).upper()), int(m.group(2)) - 1
    return ((col + 0.5) * R["width"] / GRID, (row + 0.5) * R["depth"] / GRID)


def height_value(room, h):
    H = room["room"]["ceiling_height"]
    v = HEIGHTS[h] if isinstance(h, str) and h in HEIGHTS else float(h)
    return max(0.15, min(H - 0.15, v))


def feature_center(room, name):
    """要素の名前（部分一致）→ 中心座標。見つからなければ None。"""
    for f in all_features(room):
        if name in f["name"] or name == f.get("id"):
            q = f["poly"]
            return tuple(sum(p[k] for p in q) / 4 for k in range(3))
    for fx in room.get("fixtures", []):
        if name in fx["name"]:
            return (fx["x"], fx["y"], fx["z"])
    return None


def resolve_camera(room, spec):
    """言葉に近いカメラ指定 → 位置・yaw・pitch・画角。

    spec 例: {"at": "B2", "height": "座る", "look": "押入れ", "lens": "広角"}
      at:     マス目 'B2' または [x, y]
      height: 寝る/座る/立つ/見下ろす/天井際 または m
      look:   要素の名前（押入れ・天袋・出入口・照明…）、マス目 'C5'、'C5@座る'（マス目＋高さ）、[x,y,z]
      lens:   超広角/広角/標準/望遠 または水平画角の数値
      pitch:  指定すると look から計算した上下角を上書き（例: 見上げを強めたい）
      yaw:    指定すると look を使わずこの向きにする
    """
    R = room["room"]
    at = spec.get("at", "C1")
    x, y = cell_center(room, at) if isinstance(at, str) else (float(at[0]), float(at[1]))
    z = height_value(room, spec.get("height", "立つ"))
    look = spec.get("look")
    target = None
    if isinstance(look, (list, tuple)):
        target = tuple(float(v) for v in look)
    elif isinstance(look, str):
        cell, _, hh = look.partition("@")
        if re.fullmatch(r"[A-Ea-e][1-5]", cell.strip()):
            tx, ty = cell_center(room, cell)
            target = (tx, ty, height_value(room, hh) if hh else z)
        else:
            target = feature_center(room, look)
            if target is None:
                raise ValueError(f"見る対象が見つかりません: {look}")
    if "yaw" in spec:
        yaw = float(spec["yaw"])
        pitch = 0.0
    elif target:
        dx, dy, dz = target[0] - x, target[1] - y, target[2] - z
        yaw = math.degrees(math.atan2(dx, dy)) % 360
        pitch = math.degrees(math.atan2(dz, math.hypot(dx, dy)))
    else:
        yaw, pitch = 0.0, 0.0
    if "pitch" in spec:
        pitch = float(spec["pitch"])
    lens = spec.get("lens", "広角")
    hfov = LENSES[lens] if isinstance(lens, str) else float(lens)
    return {"pos": [round(x, 3), round(y, 3), round(z, 3)], "yaw": round(yaw, 1), "pitch": round(pitch, 1),
            "hfov": hfov}


# ---------------------------------------------------------------- ベクトル・投影
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


class Camera:
    def __init__(self, pos, yaw, pitch, hfov, aspect):
        self.pos = tuple(pos)
        self.yaw, self.pitch, self.hfov, self.aspect = yaw, pitch, hfov, aspect
        y, p = math.radians(yaw), math.radians(pitch)
        self.f = (math.sin(y) * math.cos(p), math.cos(y) * math.cos(p), math.sin(p))
        self.r = (math.cos(y), -math.sin(y), 0.0)
        self.u = (-math.sin(y) * math.sin(p), -math.cos(y) * math.sin(p), math.cos(p))
        self.tx = math.tan(math.radians(hfov) / 2)
        self.ty = self.tx / aspect

    def to_cam(self, p):
        d = sub(p, self.pos)
        return (dot(d, self.r), dot(d, self.u), dot(d, self.f))

    def project(self, c):
        x, y, z = c
        return ((x / (z * self.tx) + 1) / 2, (1 - y / (z * self.ty)) / 2)


def clip_near(poly):
    out = []
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        if a[2] >= NEAR:
            out.append(a)
        if (a[2] >= NEAR) != (b[2] >= NEAR):
            t = (NEAR - a[2]) / (b[2] - a[2])
            out.append(tuple(a[k] + t * (b[k] - a[k]) for k in range(3)))
    return out


def clip_rect(poly):
    def clip(pts, inside, inter):
        out = []
        for i in range(len(pts)):
            a, b = pts[i], pts[(i + 1) % len(pts)]
            if inside(a):
                out.append(a)
            if inside(a) != inside(b):
                out.append(inter(a, b))
        return out

    def ix(a, b, x):
        t = (x - a[0]) / (b[0] - a[0]); return (x, a[1] + t * (b[1] - a[1]))

    def iy(a, b, y):
        t = (y - a[1]) / (b[1] - a[1]); return (a[0] + t * (b[0] - a[0]), y)

    pts = poly
    for inside, inter in ((lambda p: p[0] >= 0, lambda a, b: ix(a, b, 0)),
                          (lambda p: p[0] <= 1, lambda a, b: ix(a, b, 1)),
                          (lambda p: p[1] >= 0, lambda a, b: iy(a, b, 0)),
                          (lambda p: p[1] <= 1, lambda a, b: iy(a, b, 1))):
        if not pts:
            return []
        pts = clip(pts, inside, inter)
    return pts


def area(poly):
    n = len(poly)
    return abs(sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1] for i in range(n))) / 2


def screen_poly(cam, poly3d):
    pc = clip_near([cam.to_cam(p) for p in poly3d])
    if len(pc) < 3:
        return [], []
    sp = [cam.project(c) for c in pc]
    return sp, clip_rect(sp)


def screen_segment(cam, a, b):
    ca, cb = cam.to_cam(a), cam.to_cam(b)
    if ca[2] < NEAR and cb[2] < NEAR:
        return None
    if ca[2] < NEAR or cb[2] < NEAR:
        t = (NEAR - ca[2]) / (cb[2] - ca[2])
        m = tuple(ca[k] + t * (cb[k] - ca[k]) for k in range(3))
        ca, cb = (m, cb) if ca[2] < NEAR else (ca, m)
    return cam.project(ca), cam.project(cb)


# ---------------------------------------------------------------- 部屋のジオメトリ
def wall_rect(room, wall, s0, s1, z0, z1, inset=0.002):
    """壁上の長方形。s は front/back 壁なら x、left/right 壁なら y の値。"""
    W, D = room["room"]["width"], room["room"]["depth"]
    if wall == "front":
        y = D - inset; return [(s0, y, z0), (s1, y, z0), (s1, y, z1), (s0, y, z1)]
    if wall == "back":
        y = inset; return [(s0, y, z0), (s1, y, z0), (s1, y, z1), (s0, y, z1)]
    if wall == "right":
        x = W - inset; return [(x, s0, z0), (x, s1, z0), (x, s1, z1), (x, s0, z1)]
    x = inset; return [(x, s0, z0), (x, s1, z0), (x, s1, z1), (x, s0, z1)]


def all_features(room):
    H = room["room"]["ceiling_height"]
    out = []
    for wid, w in room["walls"].items():
        for i, f in enumerate(w.get("features", [])):
            z0, z1 = f.get("z_from", 0.0), f.get("z_to", H)
            out.append({**f, "wall": wid, "id": f.get("id", f"{wid}_{i}"),
                        "poly": wall_rect(room, wid, f["from"], f["to"], z0, z1)})
    return out


def build_room(room):
    R = room["room"]
    W, D, H = R["width"], R["depth"], R["ceiling_height"]
    surfaces = [("floor", R.get("floor_name", "床"), [(0, 0, 0), (W, 0, 0), (W, D, 0), (0, D, 0)], (200, 190, 150)),
                ("ceiling", R.get("ceiling_name", "天井"), [(0, 0, H), (W, 0, H), (W, D, H), (0, D, H)], (90, 70, 60))]
    for wid, w in room["walls"].items():
        full = wall_rect(room, wid, 0, W if wid in ("front", "back") else D, 0, H, inset=0)
        surfaces.append((f"wall_{wid}", w["name"], full, (215, 215, 210)))
    features = all_features(room)

    lines = []
    posts = {(0, 0), (W, 0), (W, D), (0, D)}
    for wid, w in room["walls"].items():
        for s in w.get("posts", []):
            posts.add((s, D) if wid == "front" else (s, 0) if wid == "back" else (W, s) if wid == "right" else (0, s))
    for f in features:
        if f.get("posts", True):
            for p in f["poly"][:2]:
                posts.add((round(min(max(p[0], 0), W), 3), round(min(max(p[1], 0), D), 3)))
    for x, y in posts:
        lines.append(((x, y, 0), (x, y, H), "pillar"))
    if R.get("rail_height"):
        z = R["rail_height"]
        c = [(0, 0), (W, 0), (W, D), (0, D)]
        for i in range(4):
            lines.append(((c[i][0], c[i][1], z), (c[(i + 1) % 4][0], c[(i + 1) % 4][1], z), "rail"))
    for x0, y0, x1, y1 in R.get("floor_rects", []):
        p = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        for i in range(4):
            lines.append(((p[i][0], p[i][1], 0.001), (p[(i + 1) % 4][0], p[(i + 1) % 4][1], 0.001), "floor_line"))
    if R.get("ceiling_grid"):
        g = R["ceiling_grid"]
        for i in range(1, round(W / g)):
            lines.append(((i * g, 0, H - 0.001), (i * g, D, H - 0.001), "ceiling_line"))
        for i in range(1, round(D / g)):
            lines.append(((0, i * g, H - 0.001), (W, i * g, H - 0.001), "ceiling_line"))
    return W, D, H, surfaces, features, lines, room.get("fixtures", [])


def feature_extra_segments(f):
    """建具の合わせ目・棚板など、輪郭以外の線。"""
    q = f["poly"]
    segs = []
    n = f.get("panels", 0)
    for k in range(1, n):
        t = k / n
        a = tuple(q[0][m] + t * (q[1][m] - q[0][m]) for m in range(3))
        b = tuple(q[3][m] + t * (q[2][m] - q[3][m]) for m in range(3))
        segs.append((a, b))
    for z in f.get("shelves", []):
        segs.append(((q[0][0], q[0][1], z), (q[1][0], q[1][1], z)))
    return segs


def feature_fill(f):
    return (150, 150, 145) if f.get("type") == "opening" else (245, 245, 240)


# ---------------------------------------------------------------- 1コマの計算
def cut_edges(sp):
    us, vs = [p[0] for p in sp], [p[1] for p in sp]
    e = []
    if min(us) < -0.001: e.append("左")
    if max(us) > 1.001: e.append("右")
    if min(vs) < -0.001: e.append("上")
    if max(vs) > 1.001: e.append("下")
    return e


def nearest_dist(cam, poly):
    o = poly[0]
    e1, e2 = sub(poly[1], o), sub(poly[3], o)
    d = sub(cam.pos, o)
    s = max(0, min(1, dot(d, e1) / dot(e1, e1)))
    t = max(0, min(1, dot(d, e2) / dot(e2, e2)))
    q = tuple(o[k] + s * e1[k] + t * e2[k] for k in range(3))
    return math.dist(q, cam.pos)


def compute(room, cam):
    W, D, H, surfaces, features, lines, fixtures = build_room(room)
    res = {"camera": {"pos": list(cam.pos), "yaw": cam.yaw, "pitch": cam.pitch, "hfov": cam.hfov,
                      "aspect": cam.aspect},
           "horizon_v": round(0.5 + math.tan(math.radians(cam.pitch)) / cam.ty / 2, 3)}
    vis = []
    for sid, label, poly, _ in surfaces:
        _, cl = screen_poly(cam, poly)
        a = area(cl) if len(cl) >= 3 else 0
        if a > 0.003:
            us, vs = [p[0] for p in cl], [p[1] for p in cl]
            vis.append({"id": sid, "label": label, "kind": "surface", "share": round(a, 3),
                        "u": [round(min(us), 2), round(max(us), 2)], "v": [round(min(vs), 2), round(max(vs), 2)]})
    for f in features:
        sp, cl = screen_poly(cam, f["poly"])
        a = area(cl) if len(cl) >= 3 else 0
        if a > 0.0015:
            us, vs = [p[0] for p in cl], [p[1] for p in cl]
            vis.append({"id": f["id"], "label": f["name"], "kind": "feature", "share": round(a, 3),
                        "u": [round(min(us), 2), round(max(us), 2)], "v": [round(min(vs), 2), round(max(vs), 2)],
                        "cut_off": cut_edges(sp), "distance": round(nearest_dist(cam, f["poly"]), 2)})
    for i, fx in enumerate(fixtures):
        c = cam.to_cam((fx["x"], fx["y"], fx["z"]))
        if c[2] > NEAR:
            u, v = cam.project(c)
            if -0.02 <= u <= 1.02 and -0.02 <= v <= 1.02:
                vis.append({"id": f"fixture_{i}", "label": fx["name"], "kind": "fixture",
                            "u": [round(u, 2)] * 2, "v": [round(v, 2)] * 2,
                            "distance": round(math.dist(cam.pos, (fx["x"], fx["y"], fx["z"])), 2)})
    res["visible"] = vis
    seen = {v["id"] for v in vis}
    res["not_visible"] = [f["name"] for f in features if f["id"] not in seen and f.get("type") != "plain"] + \
                         [fx["name"] for i, fx in enumerate(fixtures) if f"fixture_{i}" not in seen]
    return res


def pitch_text(p):
    if abs(p) < 3: return "水平（アオリもフカンもなし）"
    if p > 0: return f"{p:.0f}度見上げる（アオリ）"
    return f"{-p:.0f}度見下ろす（フカン）"


def shot_prompt(room, res, char_note=None):
    c = res["camera"]
    R = room["room"]
    share = {v["id"]: v["share"] for v in res["visible"] if v["kind"] == "surface"}
    floor, ceil = share.get("floor", 0), share.get("ceiling", 0)
    hv = res["horizon_v"]
    L = ["【最重要：構図の要点】",
         f"- カメラは床から{c['pos'][2]:.2f}mの高さで、{pitch_text(c['pitch'])}。画角は水平{c['hfov']:.0f}度",
         f"- {R.get('floor_name', '床')}は画面に一切写らない" if floor == 0 else f"- {R.get('floor_name', '床')}は画面の約{floor:.0%}",
         f"- {R.get('ceiling_name', '天井')}は画面に一切写らない" if ceil == 0 else f"- {R.get('ceiling_name', '天井')}は画面の約{ceil:.0%}"]
    if 0 <= hv <= 1:
        L.append(f"- アイレベル（水平線）は画面の上から{hv:.0%}の高さ")
    else:
        L.append(f"- アイレベル（水平線）は画面の{'下' if hv > 1 else '上'}の外側")
    if abs(c["pitch"]) >= 10:
        L.append(f"- 三点透視：柱など縦の線は画面の{'上' if c['pitch'] > 0 else '下'}に向かってすぼまる")
    else:
        L.append("- 柱など縦の線は垂直のまま")
    L += ["",
          f"【描くもの】{room.get('style', 'カラーの日本のアニメ・漫画風の背景画')}。{room.get('kind', '室内')}の背景。"
          + (char_note or "人物は描かない。"),
          "1枚目の画像は構図ガイド（色分けした簡易図。色はガイド用で実際の色ではない）。線の位置・パース・消失点を厳密に守る。ガイドにない家具や窓を追加しない。",
          "2枚目の画像は同じ部屋を同じ方向に見た参考画像。色・質感・線の描き方・建具のデザインはこれに合わせる。"
          "ただしカメラの位置と角度は1枚目のガイドが正しいので、構図は2枚目を真似しない。",
          "",
          "【画面上の配置】（画像そのものの座標。横は左端0%→右端100%、縦は上端0%→下端100%）"]
    for v in sorted(res["visible"], key=lambda v: (v["kind"] != "feature", v["u"][0])):
        if v["kind"] == "surface":
            L.append(f"- {v['label']}：画面の約{v['share']:.0%}（横{v['u'][0]:.0%}〜{v['u'][1]:.0%}、縦{v['v'][0]:.0%}〜{v['v'][1]:.0%}）")
        elif v["kind"] == "feature":
            cut = f"、画面の{'・'.join(v['cut_off'])}端で切れる" if v["cut_off"] else "、全体が収まる"
            L.append(f"- {v['label']}：横{v['u'][0]:.0%}〜{v['u'][1]:.0%}、縦{v['v'][0]:.0%}〜{v['v'][1]:.0%}、カメラから{v['distance']}m{cut}")
        else:
            L.append(f"- {v['label']}：横{v['u'][0]:.0%}・縦{v['v'][0]:.0%}、カメラから{v['distance']}m")
    if res["not_visible"]:
        L.append("- 画面に写らないもの（描かないこと）：" + "、".join(res["not_visible"]))
    L += ["", "【部屋の寸法】", f"- {R.get('size_text', '')}（{R['width']}m×{R['depth']}m）、天井高{R['ceiling_height']}m"]
    L += [f"- {s}" for s in room.get("scale_anchors", [])]
    L += ["", "【質感・光】"] + [f"- {m}" for m in room.get("materials", [])]
    if room.get("lighting"):
        L.append(f"- 光：{room['lighting']}")
    L.append("- " + room.get("negative", "汚れ・シミ・傷み・文字は描かない"))
    return "\n".join(L)


def render_guide(room, cam, path, width=1536):
    W, D, H, surfaces, features, lines, fixtures = build_room(room)
    h = round(width / cam.aspect)
    img = Image.new("RGB", (width, h), "white")
    dr = ImageDraw.Draw(img)
    px = lambda p: (p[0] * width, p[1] * h)
    for _, _, poly, col in surfaces:
        sp, _ = screen_poly(cam, poly)
        if len(sp) >= 3:
            dr.polygon([px(p) for p in sp], fill=col, outline=(60, 60, 60))
    for f in features:
        if f.get("type") == "plain":
            continue
        sp, _ = screen_poly(cam, f["poly"])
        if len(sp) >= 3:
            dr.polygon([px(p) for p in sp], fill=feature_fill(f), outline=(0, 0, 0), width=3)
        for a, b in feature_extra_segments(f):
            s = screen_segment(cam, a, b)
            if s: dr.line([px(s[0]), px(s[1])], fill=(0, 0, 0), width=2)
    style = {"pillar": ((70, 40, 20), 6), "rail": ((70, 40, 20), 5), "floor_line": ((30, 50, 40), 3),
             "ceiling_line": ((50, 35, 25), 1)}
    for a, b, kind in lines:
        s = screen_segment(cam, a, b)
        if s:
            dr.line([px(s[0]), px(s[1])], fill=style[kind][0], width=style[kind][1])
    for fx in fixtures:
        lc = cam.to_cam((fx["x"], fx["y"], fx["z"]))
        if lc[2] > NEAR:
            cx, cy = px(cam.project(lc))
            r = max(6, fx.get("radius", 0.25) / lc[2] / cam.tx * width / 2)
            top = cam.to_cam((fx["x"], fx["y"], H))
            if top[2] > NEAR:
                dr.line([px(cam.project(top)), (cx, cy)], fill=(0, 0, 0), width=2)
            dr.ellipse([cx - r, cy - r * 0.45, cx + r, cy + r * 0.45], fill=(255, 240, 200), outline=(0, 0, 0), width=2)
    img.save(path)


# ---------------------------------------------------------------- パノラマ（正距円筒図法）
def eq_dir(u, v):
    yaw, pitch = (u - 0.5) * 2 * math.pi, (0.5 - v) * math.pi
    return (math.sin(yaw) * math.cos(pitch), math.cos(yaw) * math.cos(pitch), math.sin(pitch))


def eq_uv(cam, p):
    d = sub(p, cam)
    return math.atan2(d[0], d[1]) / (2 * math.pi) + 0.5, 0.5 - math.atan2(d[2], math.hypot(d[0], d[1])) / math.pi


def render_equirect(room, cam, w, path):
    W, D, H, surfaces, features, lines, fixtures = build_room(room)
    h = w // 2
    base = {"floor": (200, 190, 150), "ceiling": (90, 70, 60)}
    by_wall = {}
    for f in features:
        if f.get("type") == "plain":
            continue
        q = f["poly"]
        s0, s1 = sorted((q[0][0], q[1][0]) if f["wall"] in ("front", "back") else (q[0][1], q[1][1]))
        by_wall.setdefault(f["wall"], []).append((s0, s1, q[0][2], q[2][2], feature_fill(f)))
    planes = (("floor", 2, 0), ("ceiling", 2, H), ("back", 1, 0), ("front", 1, D), ("left", 0, 0), ("right", 0, W))
    img = Image.new("RGB", (w, h))
    pxl = img.load()
    for j in range(h):
        for i in range(w):
            d = eq_dir((i + 0.5) / w, (j + 0.5) / h)
            best = None
            for name, ax, val in planes:
                if abs(d[ax]) > 1e-9:
                    t = (val - cam[ax]) / d[ax]
                    if t > 0 and (best is None or t < best[1]):
                        best = (name, t)
            name, t = best
            p = tuple(cam[k] + t * d[k] for k in range(3))
            col = base.get(name, (215, 215, 210))
            s = p[0] if name in ("front", "back") else p[1]
            for s0, s1, z0, z1, c in by_wall.get(name, []):
                if s0 <= s <= s1 and z0 <= p[2] <= z1:
                    col = c
            pxl[i, j] = col
    dr = ImageDraw.Draw(img)
    style = {"pillar": ((70, 40, 20), 4), "rail": ((70, 40, 20), 3), "floor_line": ((30, 50, 40), 2),
             "ceiling_line": ((50, 35, 25), 1), "edge": ((0, 0, 0), 2)}
    segs = list(lines)
    for f in features:
        if f.get("type") == "plain":
            continue
        q = f["poly"]
        segs += [(q[k], q[(k + 1) % 4], "edge") for k in range(4)]
        segs += [(a, b, "edge") for a, b in feature_extra_segments(f)]
    for z in (0.0, H):
        c = [(0, 0, z), (W, 0, z), (W, D, z), (0, D, z)]
        segs += [(c[k], c[(k + 1) % 4], "edge") for k in range(4)]
    for a, b, kind in segs:
        col, wd = style[kind]
        n = max(2, int(math.dist(a, b) * 400))
        prev = None
        for k in range(n + 1):
            u, v = eq_uv(cam, tuple(a[m] + k / n * (b[m] - a[m]) for m in range(3)))
            cur = (u * w, v * h)
            if prev and abs(cur[0] - prev[0]) < w / 2:
                dr.line([prev, cur], fill=col, width=wd)
            prev = cur
    for fx in fixtures:
        lu, lv = eq_uv(cam, (fx["x"], fx["y"], fx["z"]))
        tu, tv = eq_uv(cam, (fx["x"], fx["y"], H))
        dr.line([(lu * w, lv * h), (tu * w, tv * h)], fill=(0, 0, 0), width=2)
        r = fx.get("radius", 0.25) / math.dist(cam, (fx["x"], fx["y"], fx["z"])) / (2 * math.pi) * w
        dr.ellipse([lu * w - r, lv * h - r * 0.5, lu * w + r, lv * h + r * 0.5], fill=(255, 240, 200), outline=(0, 0, 0), width=2)
    img.save(path)


def equirect_layout(room, cam):
    """各要素がパノラマ画像のどこに写るか（横・縦の%）。継ぎ目をまたぐ要素は2つに分ける。"""
    out = []
    for f in all_features(room):
        if f.get("type") == "plain":
            continue
        q = f["poly"]
        us, vs = [], []
        for a in range(21):
            for b in range(21):
                p = tuple(q[0][k] + a / 20 * (q[1][k] - q[0][k]) + b / 20 * (q[3][k] - q[0][k]) for k in range(3))
                u, v = eq_uv(cam, p)
                us.append(u); vs.append(v)
        if max(us) - min(us) > 0.5:
            parts = [(min(u for u in us if u > 0.5), 1.0), (0.0, max(u for u in us if u < 0.5))]
        else:
            parts = [(min(us), max(us))]
        for u0, u1 in parts:
            out.append((f["name"], u0, u1, min(vs), max(vs), len(parts) > 1))
    for fx in room.get("fixtures", []):
        u, v = eq_uv(cam, (fx["x"], fx["y"], fx["z"]))
        out.append((fx["name"], u, u, v, v, False))
    return sorted(out, key=lambda x: x[1])


def pano_prompt(room, cam):
    R = room["room"]
    L = ["【出力形式】360度の正距円筒図法（equirectangular）パノラマ画像。左右の端は継ぎ目なくつながる。"
         "※出力は16:9だが、横に引き伸ばして2:1のパノラマとして使う前提で、1枚目の構図ガイドと同じ配置で描くこと。",
         "",
         "【1枚目：構図ガイド】部屋の形を計算で正確に描いた正距円筒図法の簡易図。色分けはガイド用で実際の色ではない。",
         "- 壁・柱・建具・棚・床の線・天井の線の位置と曲がり方を、そのまま厳密に守ること",
         "- 正距円筒図法なので、まっすぐな梁や床の線が曲線になるのは正しい。曲線をまっすぐに直さないこと",
         "- ガイドにない家具・窓・扉を追加しないこと",
         "",
         "【2枚目：元絵】この部屋を、パノラマ中央（正面）方向から見た絵。色・質感・線の描き方・照明の雰囲気はすべてこの元絵に合わせる。"]
    L += [f"- {m}" for m in room.get("materials", [])]
    if room.get("lighting"):
        L.append(f"- 光：{room['lighting']}")
    L += ["", "【画像上の配置】（パノラマ画像そのものの座標。横は左端0%→右端100%、縦は上端0%→下端100%）"]
    for name, u0, u1, v0, v1, split in equirect_layout(room, cam):
        pos = f"横{u0:.0%}" if u0 == u1 else f"横{u0:.0%}〜{u1:.0%}"
        vp = f"縦{v0:.0%}" if v0 == v1 else f"縦{v0:.0%}〜{v1:.0%}"
        L.append(f"- {name}：{pos}、{vp}" + ("（左右の端の継ぎ目で分かれて写る）" if split else ""))
    L.append("- 上記以外の壁は、柱などの構造だけの壁。ここに書いていない位置に扉・窓・家具を描かないこと")
    L += ["", f"【部屋の寸法】{R.get('size_text', '')}（{R['width']}m×{R['depth']}m）、天井高{R['ceiling_height']}m。"
              f"カメラは床から{cam[2]:.2f}mの高さ。",
          "",
          f"{room.get('style', 'アニメ・漫画の背景美術')}の品質で、清潔で丁寧な線と彩色。人物は描かない。"
          + room.get("negative", "汚れ・シミ・文字は描かない")]
    return "\n".join(L)


def crop_equirect(pano, yaw, pitch, hfov, width, aspect):
    pano = pano.convert("RGB")
    pw, ph = pano.size
    pp = pano.load()
    h = round(width / aspect)
    out = Image.new("RGB", (width, h))
    op = out.load()
    cam = Camera((0, 0, 0), yaw, pitch, hfov, aspect)
    for j in range(h):
        sy = (1 - 2 * (j + 0.5) / h) * cam.ty
        for i in range(width):
            sx = (2 * (i + 0.5) / width - 1) * cam.tx
            d = [cam.f[k] + sx * cam.r[k] + sy * cam.u[k] for k in range(3)]
            a = math.atan2(d[0], d[1])
            b = math.atan2(d[2], math.hypot(d[0], d[1]))
            op[i, j] = pp[int((a / (2 * math.pi) + 0.5) * pw) % pw, min(ph - 1, max(0, int((0.5 - b / math.pi) * ph)))]
    return out


# ---------------------------------------------------------------- 帯状パノラマ（4:1、Nano Banana 3 用）
# 正距円筒図法の、水平線を中心に上下45度（全天の縦25%〜75%）だけを切り出した帯。
# 横は全天と同じ：0% = 南（手前の壁 back）、25% = 西（left）、50% = 北（奥の壁 front）、75% = 東（right）。
# 家具（room.json の "furniture"）は箱として扱い、構図ガイドに描き込む。numpy が必要。
FURNITURE_COLORS = {"table": (215, 185, 130), "chair": (185, 80, 80), "desk": (160, 165, 178), "monitor": (35, 35, 40),
                    "bed": (200, 200, 225), "sofa": (150, 120, 170), "shelf": (180, 140, 90), "cabinet": (150, 150, 140)}
LAYOUT_SKIP_KINDS = ("chair", "monitor")  # 配置表に1つずつ書かない小さな家具（"in_layout" で個別に上書きできる）
CEILING_GUIDE = (90, 70, 60)
CEILING_LIGHT = (232, 232, 236)
COMPASS8 = ["南", "南西", "西", "北西", "北", "北東", "東", "南東", "南"]


def compass(u):
    """パノラマの横位置（0〜1）→ 8方位。0 = 南、0.25 = 西、0.5 = 北、0.75 = 東。"""
    return COMPASS8[round((u % 1.0) * 8)]


def band_v(v):
    """全天の縦位置（0〜1）→ 帯の縦位置（0〜1）。"""
    return min(1.0, max(0.0, (v - 0.25) / 0.5))


def furniture_overlay(room, cam, a):
    """正距円筒図法の画像（numpy 配列 H×W×3, float）に、家具の箱をレイキャストして上書きする。"""
    import numpy as np
    furniture = room.get("furniture", [])
    H, W = a.shape[:2]
    u = (np.arange(W) + 0.5) / W
    v = (np.arange(H) + 0.5) / H
    yaw, pit = np.meshgrid((u - 0.5) * 2 * np.pi, (0.5 - v) * np.pi)
    D = np.stack([np.sin(yaw) * np.cos(pit), np.cos(yaw) * np.cos(pit), np.sin(pit)], -1)
    D[np.abs(D) < 1e-9] = 1e-9
    C = np.array(cam)
    best_t = np.full((H, W), np.inf)
    best_id = np.full((H, W), -1)
    best_ax = np.zeros((H, W), int)
    for i, f in enumerate(furniture):
        b = np.array(f["box"], float)
        t1 = (b[:3] - C) / D
        t2 = (b[3:] - C) / D
        tn, tx = np.minimum(t1, t2), np.maximum(t1, t2)
        tmin, tmax = tn.max(-1), tx.min(-1)
        hit = (tmax >= np.maximum(tmin, 0)) & (tmin > 0) & (tmin < best_t)
        best_t[hit] = tmin[hit]
        best_id[hit] = i
        best_ax[hit] = tn.argmax(-1)[hit]
    shade = np.array([0.82, 0.7, 1.0])  # x面・y面・上面
    for i, f in enumerate(furniture):
        m = best_id == i
        col = f.get("color") or FURNITURE_COLORS.get(f.get("kind"), (180, 180, 180))
        a[m] = np.array(col) * shade[best_ax[m]][:, None]
    key = best_id * 3 + best_ax
    edge = np.zeros((H, W), bool)
    edge[:, :-1] |= key[:, :-1] != key[:, 1:]
    edge[:-1, :] |= key[:-1, :] != key[1:, :]
    a[edge] = (20, 20, 20)
    return a


def render_band_guide(room, cam, w, full_path, band_path):
    """家具入りの正距円筒ガイド（2:1, 幅 w）と、その上下45度の帯（4:1）を書き出す。天井は明るい灰色にする。"""
    import numpy as np
    render_equirect(room, cam, w, full_path)
    a = np.array(Image.open(full_path).convert("RGB")).astype(np.float32)
    # 焦げ茶の天井だと AI が暗い天井を描くので明るくする（暗い天井の部屋は room.json の "guide_ceiling_color" で変える）
    a[np.all(a == CEILING_GUIDE, axis=2)] = room.get("guide_ceiling_color", CEILING_LIGHT)
    a = furniture_overlay(room, cam, a)
    a = a.clip(0, 255).astype(np.uint8)
    Image.fromarray(a).save(full_path)
    H = a.shape[0]
    Image.fromarray(a[H // 4: H * 3 // 4]).save(band_path)


def box_layout(cam, bx):
    """箱がパノラマのどこに写るか（u0, u1, 帯の v0, v1）。継ぎ目をまたぐときは None。"""
    import numpy as np
    us, vs = [], []
    for x in np.linspace(bx[0], bx[3], 9):
        for y in np.linspace(bx[1], bx[4], 9):
            for z in np.linspace(bx[2], bx[5], 5):
                uu, vv = eq_uv(cam, (x, y, z))
                us.append(uu); vs.append(vv)
    if max(us) - min(us) > 0.5:
        return None
    return min(us), max(us), band_v(min(vs)), band_v(max(vs))


def band_prompt(room, cam, refs="north"):
    """帯状パノラマ用のプロンプト。refs = "north"（元絵1枚、既定）または "4"（東西南北の元絵4枚）。

    room.json の任意項目:
      furniture_summary       ガイドの箱で描いた家具の短い列挙（例 "長机・椅子・スチール机の島・モニター"）
      furniture_details       【家具と小物】に足す行（机の上の小物など）
      furniture_layout_notes  【画像上の配置】の家具の後に足す行
    """
    R = room["room"]
    furniture = room.get("furniture", [])
    oc = room.get("original_camera") or {"yaw": 0}
    ou = (oc.get("yaw", 0) / 360 + 0.5) % 1.0
    odir = compass(ou)
    L = ["【出力形式】横4:1の360度パノラマ画像。正距円筒図法（equirectangular）の、水平線を中心に上下45度ずつだけを切り出した帯。",
         "- 横方向は一周360度。画像の横0%＝南、25%＝西、50%＝北、75%＝東、100%＝南（左右の端は継ぎ目なくつながる）",
         "- 縦方向は、上端が45度見上げた方向、下端が45度見下ろした方向。目の高さの水平線は画像の縦50%",
         "- 天井と床が帯の上下に写る。正距円筒図法なので、まっすぐな梁・天井パネルの線・床と壁の境目・机の縁は曲線になるのが正しい。曲線をまっすぐに直さないこと",
         "",
         "【1枚目：構図ガイド】部屋の形と家具の配置を計算で正確に描いた簡易図（出力と同じ図法・同じ範囲）。色分けはガイド用で、実際の色ではない。",
         "- 壁の角・柱・建具・棚・ポスター・天井パネルの線・床と壁の境目の位置と曲がり方を、そのまま厳密に守ること"]
    if furniture:
        summary = room.get("furniture_summary") or "・".join(dict.fromkeys(f["name"] for f in furniture))
        L.append(f"- 箱で描いた家具（{summary}）は、同じ位置・同じ大きさで、本物の家具として細かく描き込むこと。家具を省略しないこと")
    L.append("- ガイドにない窓・扉を追加しないこと")
    if refs == "north":
        others = "・".join(c for c in ("北", "西", "東", "南") if c != odir)
        L += ["",
              f"【2枚目：元絵】この部屋を、パノラマの横{ou:.0%}（{odir}）の方向から見た絵。",
              "構図やパースは真似しないこと（構図は1枚目のガイドが正しい）。色・質感・線の描き方・光の雰囲気・家具や小物の描き込みの細かさは、すべてこの元絵に合わせること。",
              f"パノラマのほかの方向（{others}）も、この元絵と同じ部屋として、同じくらい家具や小物を描き込むこと。"]
    else:
        L += ["",
              "【2〜5枚目：同じ部屋を東西南北から描いた元絵】",
              "- 2枚目：北を見た絵。パノラマの横50%付近に描く内容",
              "- 3枚目：東を見た絵。パノラマの横75%付近に描く内容",
              "- 4枚目：南を見た絵。パノラマの横0%と100%（画像の両端）付近に描く内容",
              "- 5枚目：西を見た絵。パノラマの横25%付近に描く内容",
              "元絵は描いた位置がそれぞれ違うので、構図やパースは真似しないこと（構図は1枚目のガイドが正しい）。",
              "何が置いてあるか、色・質感・線の描き方・光の雰囲気・家具や小物の描き込みの細かさは、それぞれの方向の元絵に合わせること。"]
    L += ["", "【家具と小物】元絵と同じくらいの密度で描き込む。"]
    L += [f"- {m}" for m in room.get("materials", [])]
    L += [f"- {m}" for m in room.get("furniture_details", [])]
    if room.get("lighting"):
        L.append(f"- 光：{room['lighting']}")
    L += ["", "【画像上の配置】（出力画像そのものの座標。横は左端0%→右端100%、縦は上端0%→下端100%）", "壁と壁ぎわ："]
    for name, u0, u1, v0, v1, split in equirect_layout(room, cam):
        if v1 <= 0.25 or v0 >= 0.75:  # 帯の上下の外（天井の照明など）は書かない
            continue
        L.append(f"- {name}：横{u0:.0%}〜{u1:.0%}（{compass((u0 + u1) / 2) if not split else '南'}）、縦{band_v(v0):.0%}〜{band_v(v1):.0%}"
                 + ("（左右の端の継ぎ目で分かれて写る）" if split else ""))
    if furniture:
        L.append("床に置く家具（構図ガイドの箱と同じ位置）：")
        for f in furniture:
            if not f.get("in_layout", f.get("kind") not in LAYOUT_SKIP_KINDS):
                continue
            lay = box_layout(cam, f["box"])
            if lay and lay[3] > 0 and lay[2] < 1:
                L.append(f"- {f['name']}：横{lay[0]:.0%}〜{lay[1]:.0%}（{compass((lay[0] + lay[1]) / 2)}）、縦{lay[2]:.0%}〜{lay[3]:.0%}")
        L += [f"- {m}" for m in room.get("furniture_layout_notes", [])]
    L.append("- 上記以外の壁は、柱などの構造だけの壁。ここに書いていない位置に扉・窓を描かないこと")
    L += ["", f"【部屋の寸法】{R.get('size_text', '')}（{R['width']}m×{R['depth']}m）、天井高{R['ceiling_height']}m。"
              f"カメラは床から{cam[2]:.2f}mの高さ。",
          "",
          f"{room.get('style', 'アニメの背景美術')}の品質で、清潔で丁寧な線と彩色。" + room.get("negative", "人物・汚れ・文字は描かない")]
    return "\n".join(L)


def _gauss1d(x, sigma):
    """行方向（axis 0）のガウスぼかし（端は反転して延長）。x: H×C。"""
    import numpy as np
    if sigma <= 0:
        return x
    r = int(3 * sigma)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    p = np.pad(x, ((r, r), (0, 0)), mode="reflect")
    return np.stack([np.convolve(p[:, c], k, mode="valid") for c in range(x.shape[1])], 1)


def fix_seam(im, width=None, edge=6, sigma=None):
    """左右の端の色ずれを、行ごとの差分でなじませる。

    端 edge px の行平均の差（右端 − 左端）をガウスでならし、幅 width px の範囲で
    左端には +差/2、右端には −差/2 を、端で最大・内側で0になるように足す。
    width の既定は画像幅の 1200/16384（8k の 16384px で 1200px）。
    """
    import numpy as np
    a = np.array(im.convert("RGB")).astype(np.float32)
    H, W = a.shape[:2]
    width = width or max(16, round(W * 1200 / 16384))
    sigma = sigma if sigma is not None else max(1.0, H / 256)
    diff = _gauss1d(a[:, -edge:].mean(1) - a[:, :edge].mean(1), sigma)  # H×3
    ramp = np.clip(1 - (np.arange(width) + 0.5) / width, 0, 1)        # 端で1 → 内側で0
    a[:, :width] += diff[:, None, :] / 2 * ramp[None, :, None]
    a[:, W - width:] -= diff[:, None, :] / 2 * ramp[::-1][None, :, None]
    return Image.fromarray(a.clip(0, 255).round().astype(np.uint8))


def crop_band(band, yaw, pitch, hfov, width, aspect, band_top=0.25, band_bottom=0.75):
    """帯状パノラマ（全天の縦 band_top〜band_bottom だけの正距円筒）から透視図を切り出す。帯の外は灰色。"""
    import numpy as np
    b = np.asarray(band.convert("RGB"))
    ph, pw = b.shape[:2]
    h = round(width / aspect)
    cam = Camera((0, 0, 0), yaw, pitch, hfov, aspect)
    sx = (2 * (np.arange(width) + 0.5) / width - 1) * cam.tx
    sy = (1 - 2 * (np.arange(h) + 0.5) / h) * cam.ty
    SX, SY = np.meshgrid(sx, sy)
    d = [cam.f[k] + SX * cam.r[k] + SY * cam.u[k] for k in range(3)]
    lon = np.arctan2(d[0], d[1])
    lat = np.arctan2(d[2], np.hypot(d[0], d[1]))
    u = ((lon / (2 * np.pi) + 0.5) * pw).astype(int) % pw
    vf = 0.5 - lat / np.pi
    vb = (vf - band_top) / (band_bottom - band_top)
    inside = (vb >= 0) & (vb < 1)
    v = np.clip((vb * ph).astype(int), 0, ph - 1)
    out = b[v, u].copy()
    out[~inside] = (128, 128, 128)
    return Image.fromarray(out)
