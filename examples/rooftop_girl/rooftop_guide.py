"""高層ビルの屋上（屋外）の帯状パノラマ用ガイドとプロンプトを作る。
座標：x = 西→東、y = 南→北、z = 上（m）。北 = 元絵の方向（屋上の縁の向こうに広がる街）。

    python rooftop_guide.py   → panorama/guide_band_4x1.png, guide_equirect.png, prompt_band_north.txt
"""
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.expanduser("~/.claude/skills/manga-room-background/scripts"))
import roomlib as rl  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "panorama")
CAM = (0.0, 0.0, 1.5)              # 屋上の北の縁から2.5m手前、目の高さ1.5m
ROOF = (-6.0, -9.0, 6.0, 2.5)      # 屋上の床の範囲 x0, y0, x1, y1（北の縁が y=2.5）
JOINT = 3.0                        # コンクリートの目地の間隔

CONC, PARA, DARK = (205, 195, 170), (170, 165, 150), (70, 75, 90)
METAL, TANK = (120, 125, 135), (150, 160, 170)

BOXES = [
    # 屋上の縁の低い立ち上がり（高さ0.3m）。北は縁が切れていて、向こうはすぐ街
    ("屋上の縁の低いコンクリートの立ち上がり", (-6.0, -9.0, 0.0, -5.7, 2.5, 0.3), PARA, False),
    ("屋上の縁の低いコンクリートの立ち上がり", (5.7, -9.0, 0.0, 6.0, 2.5, 0.3), PARA, False),
    ("屋上の縁の低いコンクリートの立ち上がり", (-6.0, -9.0, 0.0, 6.0, -8.7, 0.3), PARA, False),
    # 南：階段室（塔屋）
    ("コンクリートの階段室（塔屋）と灰色の鉄の扉", (-2.5, -8.6, 0.0, 1.5, -5.0, 3.0), CONC, True),
    ("灰色の鉄の扉", (-0.9, -5.0, 0.0, 0.1, -4.95, 2.1), METAL, False),
    # 西：空調の室外機の列
    ("空調の室外機（3台）", (-5.5, -3.5, 0.0, -4.6, 0.0, 1.0), METAL, True),
    # 東：給水タンク（鉄骨の台の上）
    ("鉄骨の台の上の給水タンク", (3.0, -6.5, 1.2, 5.2, -3.8, 3.2), TANK, True),
    ("給水タンクの鉄骨の台", (3.1, -6.4, 0.0, 5.1, -3.9, 1.2), DARK, False),
    # 北東：細いアンテナの柱
    ("細い金属のアンテナの柱", (4.7, 1.6, 0.0, 4.85, 1.75, 6.0), METAL, True),
]


def render(w=4096):
    h = w // 2
    u = (np.arange(w) + 0.5) / w
    v = (np.arange(h) + 0.5) / h
    yaw, pit = np.meshgrid((u - 0.5) * 2 * np.pi, (0.5 - v) * np.pi)
    D = np.stack([np.sin(yaw) * np.cos(pit), np.cos(yaw) * np.cos(pit), np.sin(pit)], -1)
    elev = np.degrees(pit)
    a = np.zeros((h, w, 3), np.float32)
    a[:] = (170, 205, 240)                       # 空
    a[(elev > -1) & (elev < 4)] = (140, 155, 180)  # 地平線の遠い街並み（かすむ）
    a[elev <= -1] = (85, 95, 120)                  # 見下ろす街（高層ビル群）
    with np.errstate(divide="ignore", invalid="ignore"):
        t = (0 - CAM[2]) / D[..., 2]
    fx, fy = CAM[0] + t * D[..., 0], CAM[1] + t * D[..., 1]
    x0, y0, x1, y1 = ROOF
    floor = (D[..., 2] < 0) & (fx > x0) & (fx < x1) & (fy > y0) & (fy < y1)
    a[floor] = CONC
    gx, gy = np.abs(((fx / JOINT) + 0.5) % 1 - 0.5), np.abs(((fy / JOINT) + 0.5) % 1 - 0.5)
    lw = 0.012 / JOINT * np.maximum(1, t / 3)
    a[floor & ((gx < lw) | (gy < lw))] = (140, 130, 110)
    room = {"furniture": [{"name": n, "box": b, "color": c} for n, b, c, _ in BOXES]}
    a = rl.furniture_overlay(room, CAM, a)
    return a.clip(0, 255).astype(np.uint8)


def layout_lines():
    L = []
    for name, b, _, show in BOXES:
        if not show:
            continue
        lay = rl.box_layout(CAM, b)
        if lay and lay[3] > 0 and lay[2] < 1:
            u0, u1, v0, v1 = lay
            L.append(f"- {name}：横{u0:.0%}〜{u1:.0%}（{rl.compass((u0 + u1) / 2)}）、縦{max(v0, 0):.0%}〜{min(v1, 1):.0%}")
    return L


PROMPT_HEAD = """【出力形式】横4:1の360度パノラマ画像。正距円筒図法（equirectangular）の、水平線を中心に上下45度ずつだけを切り出した帯。
- 横方向は一周360度。画像の横0%＝南、25%＝西、50%＝北、75%＝東、100%＝南（左右の端は継ぎ目なくつながる）
- 縦方向は、上端が45度見上げた方向、下端が45度見下ろした方向。目の高さの水平線は画像の縦50%
- 屋外の場面。帯の上には空、下には屋上の床と、屋上の縁の向こうに見下ろす街が写る。正距円筒図法なので、まっすぐな屋上の縁・コンクリートの目地・建物の縁は曲線になるのが正しい。曲線をまっすぐに直さないこと

【1枚目：構図ガイド】場面の形と物の配置を計算で正確に描いた簡易図（出力と同じ図法・同じ範囲）。色分けはガイド用で、実際の色ではない。
- 水色＝空、灰青色の細い帯＝地平線の遠い街並み、濃い灰青色＝屋上から見下ろす高層ビル群、ベージュ＝屋上のコンクリートの床（線は目地）
- 屋上の縁・立ち上がり・階段室・室外機・給水タンク・アンテナの位置と大きさ、床の目地の曲がり方を、そのまま厳密に守ること
- ガイドにない建物・扉・窓を屋上に追加しないこと

【2枚目：元絵】この場所の絵柄の見本。パノラマの横50%（北）の方向の、屋上の縁の向こうに広がる街を見た絵。
構図・傾き・パースは真似しないこと（構図は1枚目のガイドが正しい。水平線はまっすぐ）。人物・画面の黒い枠は描かない。
絵柄・色・光・質感は、すべてこの元絵に合わせること（下の【絵柄】のとおり）。ほかの方向（西・東・南）も同じ絵柄で描くこと。

【絵柄】（いちばん大事）
- This image is not anime; it's a photorealistic digital painting that captures the scene in a natural, sunlit environment. flat color.
  （アニメの絵ではなく、自然な日差しの中の場所をとらえた、写実的なデジタルペイント。ただし色は平塗り）
- 線画のない、マットな平塗りの絵。輪郭線を描かず、色の面の形だけで描く。写実的な形と遠近のアニメ映画の背景美術
- 影はほとんど黒に近い濃い紺色の大きな面、日の当たる面はクリーム色〜明るいベージュの面。中間の色を少なくした、はっきりした明暗
- 空：上ほど濃い、澄んだコバルトブルー。筆で掃いたような長い筋雲と、ふちのやわらかい白い積雲
- 街：高層ビルと中層の建物が地平線までぎっしり続く。窓は単純な四角の並び。近いビルは濃い紺のシルエットに近く、遠くほど青白くかすむ（空気遠近）
- 屋上の床：古いコンクリート。ひび割れ、平らな水たまりが空を映して青く光る。明るいベージュの日なたと、濃い紺の影がまだらに入る。ごく薄いハッチングの質感
- 光：晴れた昼の強い日差しを、北東の空から少し逆光で受ける。空気が少しかすみ、明るい部分がやわらかく光る

【画像上の配置】（出力画像そのものの座標。横は左端0%→右端100%、縦は上端0%→下端100%）
"""

PROMPT_TAIL = """- コンクリートの階段室（塔屋）と灰色の鉄の扉：横95%〜100%と横0%〜7%（南。左右の端の継ぎ目で分かれて写る）、縦31%〜69%。扉は横0%〜3%付近
- 北（横50%）は、カメラの2.5m先で屋上の床が切れて、その向こうはすぐ見下ろす街。北の縁には立ち上がりがない
- 西・南・東の屋上の縁には、高さ30cmの低いコンクリートの立ち上がりがあり、その向こうに街が広がる
- 屋上の縁の向こう（帯の縦50%より下）は、見下ろした高層ビル群。屋上の上の空間（縦50%より上）は空と遠くの高層ビル
- ここに書いていない位置に、建物・扉・窓・手すりを屋上に追加しないこと

【場所の寸法】屋上は約12m×11.5m。カメラは北の縁から2.5m手前、床から1.50mの高さ。ビルは周りの建物より少し高い。

人物・UFO・飛行機・鳥など空に浮かぶもの・文字・看板・読める文字は描かない（参照の絵にある人物とUFOは持ってこない）。"""


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    full = render(4096)
    Image.fromarray(full).save(os.path.join(OUT, "guide_equirect.png"))
    band = full[full.shape[0] // 4: full.shape[0] * 3 // 4]
    Image.fromarray(band).resize((2048, 512), Image.LANCZOS).save(os.path.join(OUT, "guide_band_4x1.png"))
    prompt = PROMPT_HEAD + "\n".join(layout_lines()) + "\n" + PROMPT_TAIL
    with open(os.path.join(OUT, "prompt_band_north.txt"), "w", encoding="utf-8") as f:
        f.write(prompt)
    print("\n".join(layout_lines()))
