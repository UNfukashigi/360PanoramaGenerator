# 360PanoramaGenerator

<img src="samples/cafe_original.jpg" width="320"> → <img src="samples/cafe_loop5.gif" width="480">

部屋や場所の絵を1枚渡すと、その場所を**ぐるっと見回せる360度パノラマ**にする、Claude Code のスキルです。
上の動画は、左のカフェの絵1枚から作りました（絵に写っていない東・南・西の方向も、同じ場所として描き足しています）。
真上の天井・真下の床まで見られるビューア（HTML 1ファイル）と、X に載せられる見回し動画（mp4）まで作れます。
漫画の背景を「どの角度から描いても同じ部屋」にするための参照画像作りにも使えます。

A Claude Code skill that turns one picture of a room into a full 360° panorama (including the ceiling and the floor),
a single-file HTML viewer, and loop videos for social media. Image generation uses Higgsfield (Nano Banana 3).

## サンプル

- 見回せるビューア（ブラウザでそのまま開けます）：[https://fukachan.jp/tools/360PanoramaGenerator/sample_rooftop](https://fukachan.jp/tools/360PanoramaGenerator/sample_rooftop)
- 10秒の見回し動画（1周 → 真上 → 真下 → 正面に戻る）。目の前に女の子を立たせた屋上のサンプル

<img src="samples/rooftop_tour10.gif" width="480">

## できること

1. **4:1 の帯状パノラマ**（水平線から上下45度、最大 16384×4096）を Nano Banana 3 で生成する
2. **天井と床の正方形**を描き足して、真上・真下までつなげる
3. **見回せるビューア**（HTML 1ファイル、WebGL）を作る
   - マウスのドラッグで見回し、ホイールで画角を変える
   - 右上の「見え方」で、普通の透視／広角・横（パニーニ）／広角・全方向（ステレオ）を切り替えられる。広く見回しても端が引き伸ばされにくい（開いたときの見え方は `build_pano.py --view stereo` などで選べる）
   - 右下の半透明の目のボタン（H キー）で、方位や保存パネルなどの表示を隠せる
   - 「この画角を保存」ボタン（P キー）で、今見ている向きをそのまま PNG で保存できる（16:9・3:2・1:1・9:16 など、長辺 8192px まで）
4. **見回し動画**（1920×1080・60fps・mp4）を書き出す。どちらも最後のコマが最初のコマにつながるので、X の自動ループで継ぎ目が出ない
   - `loop5`：5秒。右回りにひたすら回り続ける
   - `tour10`：10秒。1周してから真上・真下を見て、正面に戻る
5. （漫画の背景用）部屋の寸法・建具・家具の配置を `room.json` にまとめ、コマごとのカメラ位置から構図ガイドを計算して、同じ部屋のコマを描く

## 必要なもの

- [Claude Code](https://claude.com/claude-code)
- Higgsfield の CLI と、`higgsfield-generate` スキル（画像の生成に使います）
- Python 3.10 以上と、`pip install -r requirements.txt`（Pillow・numpy・opencv-python・scipy）
- ffmpeg（見回し動画を作るときだけ。PATH を通しておく）

## 入れ方

`manga-room-background` フォルダを、Claude Code のスキルのフォルダにコピーします。

```
~/.claude/skills/manga-room-background/
```

Windows なら `C:\Users\<ユーザー名>\.claude\skills\manga-room-background\` です。

## 使い方

Claude Code に部屋の絵を渡して、こう頼みます。

- 「この部屋の絵を、見回せるパノラマにして」
- 「天井と床まで見られるようにして」
- 「X に載せる見回し動画を作って（5秒のループ / 10秒の上下込み）」

Claude が次の順に進めます。生成の前には、何枚作るか（クレジットをどれだけ使うか）を確認します。

1. 部屋の絵を解析して `room.json`（寸法・建具・家具）とガイド画像を作る
2. 帯状パノラマを **1k で試す** → よければ **8k で本番**
3. 天井と床を **4k で**作って、帯とつなげる
4. ビューアと動画を書き出す

## かかるクレジット（Higgsfield）の目安

| 手順 | 設定 | クレジット |
|---|---|---|
| 帯状パノラマの試し | Nano Banana 3・4:1・1k | 0.5 |
| 帯状パノラマの本番 | Nano Banana 3・4:1・8k | 6.25 |
| 天井・床 | Nano Banana 3・1:1・4k × 2枚 | 4 |
| **合計（1部屋）** | | **約 10.75** |

ビューアと動画はパソコンの中で作るので、クレジットは使いません。
モデル名・料金は 2026年12月時点のものです。Higgsfield 側で変わることがあります。

## うまく作るコツ（スキルに書いてあること）

- 帯状パノラマの参照には、元の絵を**1枚だけ**（正面）渡すほうが、家具の描き方・色がそろう
- ガイドに家具を箱で描いておかないと、AI は家具のない空の部屋を描く
- 天井・床の下絵は**画角104度**で作る（90度だと東西南北の方向で帯とずれる）
- パノラマに「歪みを減らして」と指示しない（正距円筒図法の正しい曲がりが崩れる）

## 屋外の場面について

スキルの道具（`room_bg.py`）は、壁と天井で囲まれた部屋を前提にしています。
屋外の場面は、[examples/cafe_terrace/terrace_guide.py](examples/cafe_terrace/terrace_guide.py) のように、建物・手すり・家具を箱で並べてガイドを描きます（空と遠くの街並みは高さの角度で塗り分け）。
天井の代わりに空を描くので、真上のプロンプトも空用に変えます（同じフォルダの `prompt_cap_up.txt`）。

## 目の前に人物を立たせる

サンプルの屋上は、背景のパノラマ（人物なし）を作ってから、縦長の全身の絵（透明 PNG）を北の方向に貼っています。
[examples/rooftop_girl/place_strip.py](examples/rooftop_girl/place_strip.py) は、絵の縦の位置をそのまま上下の角度に対応させて貼るので、顔を見ても足元を見ても、その部分は絵のとおりの形に見えます。足元には影も足します。

```
python place_strip.py <全身の絵.png> <帯パノラマ> <真上の画像> <真下の画像> <出力フォルダ> <頭のてっぺんの仰角> <足の俯角> [方位]
# 例：頭のてっぺんを上30度、足を下78度（足元まで約0.3m）、北から東へ6度
python place_strip.py girl.png panorama_band.png cap_up.png cap_down.png out 30 -78 6
```

- 足が床に着くよう、全身（頭から足まで）が描かれた絵を使う。胸から上だけの絵だと、真下を向いたときに体が途中で切れる
- 目の前に立つ人を広く見回すと、普通の透視では画面の端の顔や体が伸びる。ビューアの「見え方」を「広角・全方向（ステレオ）」にすると伸びにくい（`build_pano.py --view stereo`）

## ファイル

```
manga-room-background/
  SKILL.md               スキル本体（Claude が読む手順書）
  scripts/
    room_bg.py, roomlib.py   部屋ファイル・ガイド・帯状パノラマの仕上げ・コマの構図ガイド
    pano_caps.py             天井・床の下絵づくりと合成
    build_pano.py            ビューア（HTML 1ファイル）を作る
    pano_template.html       ビューアのひな形
    make_spin_video.py       見回し動画（mp4）を作る
  references/              部屋ファイルの例、天井・床のプロンプトの例
examples/cafe_terrace/     屋外（屋上テラス）のサンプルを作ったときのガイド・プロンプト
examples/rooftop_girl/     屋上のサンプルのガイド・プロンプトと、人物を目の前に立たせるスクリプト
samples/                   カフェと屋上のサンプル（元の絵・GIF・ビューア）
```

## ライセンス

スキルとスクリプトは [Apache License 2.0](LICENSE) です。
`samples/` と `examples/` の中の画像・HTML（カフェ・屋上の絵）はサンプルとしての掲載で、ライセンスの対象外です。転載・再配布はご遠慮ください。

見回し動画を投稿するときに `#360PanoramaGenerator` を付けてもらえると、作者が見に行きます！
