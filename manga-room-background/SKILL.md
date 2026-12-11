---
name: manga-room-background
description: 漫画・イラストの背景を、1枚の元絵から「どの角度から描いても同じ部屋」になるように生成する。元絵を解析して部屋ファイル（寸法・建具・照明の座標）を作り、正確な360度パノラマを生成し、コマごとのカメラ指定から構図ガイドを計算して、パノラマの切り抜きを参照画像にして Higgsfield（GPT Image 2.5）で描く。Nano Banana 3 で家具入りの 4:1 帯状パノラマ（見回せるビューア用、最大8k）も作れる。「この部屋を別の角度から」「背景を一貫させたい」「元絵の部屋をパノラマにして」「同じ部屋で見上げ（アオリ）・見下ろし（フカン）のコマを」「部屋を見回せるパノラマを Nano Banana 3 で」などの依頼で使う。
---

# 一貫性のある部屋背景スキル

1枚の元絵から、同じ部屋をどの角度からでも描けるようにする。
3Dモデルは作らず、**部屋ファイル（数値）＋正確なパノラマ（見た目）**の2つを正典にする。

- 構図（どこに何が写るか）→ 部屋ファイルから計算した**構図ガイド**が担当する
- 色・質感・描き方 → **元絵とパノラマ**が担当する

スクリプトは `scripts/room_bg.py`（中身は `scripts/roomlib.py`）。Python と Pillow が必要（帯状パノラマ・天井と床・動画の手順は numpy・opencv-python・scipy、動画は ffmpeg も使う）。
画像の生成は `higgsfield-generate` スキルの CLI（`higgsfield generate create gpt_image_2_5 ...`）で行う。

## 守ること（テストで分かった失敗の原因）

1. **AIに渡す文章では、左右を「画像上の位置（横○%・縦○%）」だけで伝える。**
   「部屋の中から見て左寄り」「押入れの右隣」と書くと、AIは画像の左右として描いてしまう。
   部屋ファイルの `name` にも、左右・右隣などの方向の言葉を入れない。
2. **構図の違う写真を参照に渡すと、AIはそちらの構図に引っ張られる。**
   パノラマ全体ではなく、コマと同じ向きの切り抜きだけを渡す。あくまで「色・質感の参照」とプロンプトに明記する。
3. **見上げ・見下ろしは、プロンプトの冒頭で言い切らないと水平に戻される。**
   「床は一切写らない」「天井が画面の約3割」のように、写るものと写らないものを割合で書く（スクリプトが自動で入れる）。
4. **パノラマ生成で「歪みを減らす」「広くする」と指示しない。**
   正距円筒図法では、まっすぐな線が曲がるのが正しい。歪みを直させると図法が崩れて、切り抜いたときにパースが狂う。
5. 部屋の名前（「事故物件」など）をプロンプトに入れない。シミや汚れを勝手に足される。汚れの有無は `negative` で明示する。

## 部屋フォルダ

部屋ごとにフォルダを作る（ユーザーの漫画プロジェクトの中、例：`<作品>/背景/和室/`）。

```
和室/
  original.png        元絵（コピーして置く）
  room.json           部屋ファイル
  plan.png            間取り図（5×5マス目）
  panorama/           パノラマ一式（guide_*.png, prompt.txt, panorama.png, check_*.png）
  shots/<コマ名>/     コマごと（guide.png, ref.png, prompt.txt, plan.png, shot.json, result.png, compare.png）
```

## 手順⓪ 元絵から部屋ファイルを作る

1. 元絵を見て、部屋の構造を読み取る。
   - 正面の壁にある建具・棚・家具と、その幅の比率
   - 物差しになるもの（畳 0.91×1.82m、襖・ドアの高さ 約1.8〜2.0m、椅子の座面 約0.45m など）
   - 部屋の寸法と天井高
   - 元絵のカメラ：消失点の高さ（＝目線の高さ）、横位置、画角。正面の壁の幅が画像のどれくらいを占めるかから、距離と画角を逆算する
2. **元絵に写っていない部分だけ**をユーザーに聞く。まとめて1回で聞く。
   - 出入口・窓の位置（どの壁の、元絵で見てどちら寄りか）と種類
   - 背中側の壁に何があるか
   - 汚れや傷みを描くかどうか
3. `references/example_room.json` を手本に `room.json` を書く。書き方は次のとおり。
   - 座標：x = 元絵で見て左→右、y = 手前→奥、z = 上。単位はm
   - 壁：`front`（元絵の正面）/ `back`（背中側）/ `left` / `right`（元絵で見て左右）
   - 建具：`from`/`to` は front・back の壁なら x、left・right の壁なら y の値
     - `type`：`door`（襖・扉）、`opening`（扉なしの棚・くぼみ）、`plain`（何もない区間）
     - `panels`：建具の枚数。`shelves`：棚板の高さのリスト
   - `name`：AIにそのまま渡る名前。方向の言葉は禁止
   - `original_camera`：推定した元絵のカメラ。`panorama_camera`：基本は元絵のカメラと同じ位置
   - `materials` / `lighting` / `scale_anchors`：元絵の色と質感を具体的に書く
   - `furniture`：部屋の中に置く家具を箱で書く（今は帯状パノラマのガイドだけが使う）。`{"name", "kind", "box": [x0, y0, z0, x1, y1, z1]}`
     - `kind`：`table` / `chair` / `desk` / `monitor` / `bed` / `sofa` / `shelf` / `cabinet`（ガイドの色分け用。ほかの値は灰色、`"color": [r, g, b]` で直接指定も可）
     - `chair` と `monitor` はプロンプトの配置表に1つずつ書かない（数が多く表が長くなるため）。`"in_layout": true/false` で個別に変えられる
     - `furniture_summary`（「長机・椅子・スチール机の島・モニター」のような短い列挙）、`furniture_details`（机の上の小物など、描き込む中身）、`furniture_layout_notes`（配置表に足す行。「各机の島の中央にモニターが背中合わせ」など）も書くとよい
4. 間取り図を作ってユーザーに確認する。
   ```bash
   python <skill>/scripts/room_bg.py plan --room-dir <部屋フォルダ>
   ```
   次に、元絵のカメラで構図ガイドを作り、元絵と並べて比べる。正面の壁の位置・幅・高さが合うまで、`original_camera` と寸法を調整する。
   ```bash
   python <skill>/scripts/room_bg.py shot --room-dir <部屋フォルダ> --name 00_元絵 --pos X Y Z --yaw 0 --pitch 0 --lens 91 --aspect 16:10
   python <skill>/scripts/room_bg.py compare --room-dir <部屋フォルダ> --name 00_元絵 --image <部屋フォルダ>/original.png
   ```

## 手順① 正確なパノラマを作る

```bash
python <skill>/scripts/room_bg.py pano-guide --room-dir <部屋フォルダ>
```
`panorama/guide_16x9.png`（正距円筒図法の構図ガイド）と `panorama/prompt.txt`（画像上の配置表つき）ができる。

```bash
higgsfield generate create gpt_image_2_5 --variant sunburst --quality medium --resolution 2k --aspect_ratio 16:9 \
  --prompt "$(cat <部屋フォルダ>/panorama/prompt.txt)" \
  --image-references <部屋フォルダ>/panorama/guide_16x9.png --image-references <部屋フォルダ>/original.png --wait
```
- GPT Image 2.5 には 2:1 がないので、16:9 で作って横に引き伸ばす（ガイドも 16:9 で渡す）
- 画質の設定は、ユーザーの指定があればそれに従う。テストでは Sunburst・Medium・2K で十分だった

結果をダウンロードして仕上げる。
```bash
python <skill>/scripts/room_bg.py pano-finish --room-dir <部屋フォルダ> --image <ダウンロードした画像>
```
`check_front_vs_original.png`（元絵と比べる）と `check_back/left/right_vs_guide.png`（ガイドと比べる）を**自分の目で確認**する。
出入口が逆側にある、建具が増えているなど構造が違えば、作り直す。少しの歪みは許容してよい（コマ生成のときに直る）。

## 手順①B 帯状パノラマを作る（Nano Banana 3・4:1）

見回せるパノラマ（ビューア用）や、家具まで入った参照画像が欲しいときは、こちらを使う。
Nano Banana 3（`nano_banana_3`）には 2:1 がない（4:1・8:1 はある）ので、正距円筒図法の**水平線から上下45度だけ**を切り出した 4:1 の帯で作る。
帯の横は一周360度で、**横0%＝南（`back`）、25%＝西（`left`）、50%＝北（`front`＝元絵の正面）、75%＝東（`right`）**。プロンプトでも東西南北と横%を対応させて書く。

1. `room.json` に `furniture` を書く（手順⓪の3）。**ガイドが家具なしの空の部屋だと、参照画像に家具があっても AI は家具を描かない。** 家具は必ず箱でガイドに描く。
2. ガイドとプロンプトを作る。
   ```bash
   python <skill>/scripts/room_bg.py pano-band --room-dir <部屋フォルダ>            # 元絵1枚を参照に渡す版（既定）
   python <skill>/scripts/room_bg.py pano-band --room-dir <部屋フォルダ> --refs 4   # 東西南北の元絵4枚を渡す版
   ```
   `panorama/guide_band_4x1.png`（2048×512、家具入り・天井は明るい灰色）、`panorama/guide_equirect.png`（同じ内容の全天 2:1。手順①のガイドを家具入りで上書きする）、`panorama/prompt_band_north.txt`（または `prompt_band_4.txt`、帯の座標に直した配置表つき）ができる。
   天井の暗い部屋で明るい天井を描かれるときは、`room.json` の `"guide_ceiling_color": [r, g, b]` でガイドの天井の色を変える。
3. **必ず「1k・思考 High」で試してから、問題なければ「8k・思考 High」で本番を作る。** 思考モードは常に `--thinking_level high`（Higgsfield では Low でも High でも費用は変わらない）。8k では細部が 1k と変わってよい。
   ```bash
   # 試し（1k・High）
   higgsfield generate create nano_banana_3 --resolution 1k --aspect_ratio 4:1 --thinking_level high \
     --prompt "$(cat <部屋フォルダ>/panorama/prompt_band_north.txt)" \
     --image-references <部屋フォルダ>/panorama/guide_band_4x1.png --image-references <部屋フォルダ>/original.png --wait
   # 1k を手順4の確認画像で見て、ユーザーがOKなら同じプロンプト・参照で本番（8k・High）
   higgsfield generate create nano_banana_3 --resolution 8k --aspect_ratio 4:1 --thinking_level high ...（同じ）
   ```
   - 参照は**元絵1枚（正面＝北）を既定にする**。方向ごとに元絵を4枚渡すより、1枚だけのほうが家具の描き方・色味が全体でそろった（事務所の部屋で検証）
   - 4枚渡すときは `--refs 4` のプロンプトで、北・東・南・西の順に `--image-references` を並べる
   - サイズと費用：1k = 2048×512（0.5 クレジット）、8k = 16384×4096（6.25 クレジット）。思考 High でも費用は同じ
4. ダウンロードして仕上げる。左右の端の色ずれをなじませ、確認画像を作る。
   ```bash
   python <skill>/scripts/room_bg.py pano-band-finish --room-dir <部屋フォルダ> --image <ダウンロードした画像>
   ```
   - `panorama/panorama_band.png`：端を補正したパノラマ（端6pxの行平均の差をガウスでならし、幅1200px＝画像幅の1200/16384で、左右に半分ずつ逆向きに足す。`--seam-width` で変更可）
   - `check_band_persp.png`：8方向（北から45度ずつ）の透視図。**自分の目で確認**する（直線がまっすぐか、ガイドどおりの位置に建具・家具があるか、増えた扉・窓がないか）
   - `check_band_seam_before.png` / `_after.png`：右端と左端をつないだ継ぎ目の拡大
   - 補正なしで透視図だけ見たいときは `pano-band-check --room-dir <部屋フォルダ> --image <画像>`

事務所の部屋での検証では、生成された帯は正距円筒図法として正確で、透視変換しても直線がまっすぐだった。左右の端もほぼつながり、わずかな色ずれだけだった（`pano-band-finish` で消える）。

5. （真上・真下まで見たいとき）天井と床の正方形を足す。帯は上下45度までなので、真上・真下は別に描く。
   **画角104度**の透視図（画像の上＝北）で、縁（緯度42.5度まで）は帯から書き写し、中央の灰色の円を Nano Banana 3 に描き足させる。
   天井・床は **1k の試しなしで、いきなり 4k・思考 High で作ってよい**（1:1 で 1枚2クレジット。事務所の部屋で 1k と 4k の結果に差がなく、一発で使えた）。
   ```bash
   # 下絵（帯は panorama_band.png のまま。参照用に 4096×1024 に縮めた帯も作っておく）
   python <skill>/scripts/pano_caps.py base <帯パノラマ> <出力フォルダ> 4096
   higgsfield generate create nano_banana_3 --resolution 4k --aspect_ratio 1:1 --thinking_level high \
     --prompt "$(cat <skill>/references/prompt_cap_up.txt)" \
     --image-references <出力フォルダ>/cap_up_base.png --image-references <帯パノラマ（4096幅に縮めたもの）> --wait
   # 床も同じく prompt_cap_down.txt と cap_down_base.png で
   # 合成（縁は帯の絵、中央はAIの絵。39〜42.5度でぼかし、縁の重なりで明るさを合わせる）
   python <skill>/scripts/pano_caps.py finish <帯パノラマ> <AIの真上> <AIの真下> <出力フォルダ> 4096
   ```
   - **画角は90度にしない。** 90度だと東西南北の向きでは正方形の端がちょうど緯度45度（帯の端）になり、下絵に帯の縁がない。AI が自由に描くので、ビューアで東西南北を見上げ・見下ろしたときに天井の目地や椅子が帯とずれる（事務所の部屋の1回目で起きた）。104度なら東西南北でも緯度38度から写り、縁が一周つながる
   - プロンプトは部屋に合わせて直す（天井の材質・照明、床の材質、カメラの真下に見える家具、画像の幅＝天井まで・床までの距離×2×tan52°）
   - マスク（`mask` パラメータ）は使わず、灰色の円を「描き足す」指示で十分だった。縁の線・梁・家具はほぼそのまま残った（縁の差は平均 2/255 程度）
6. ビューアを作る（1ファイルの HTML。帯は8192px幅ずつに分割して載せ、ミップマップで縮小してもちらつかない）。
   ```bash
   python <skill>/scripts/build_pano.py <帯パノラマ> <出力.html> <タイトル> --up <cap_up.png> --down <cap_down.png>
   ```
   - `--up/--down` なしなら上下45度までのビューアになる
   - `--cap-fov` は `pano_caps.py` と同じ画角（既定 104）。ビューアは正方形の外（画角の外）を使わず、帯から天井・床へ緯度 38〜39.5 度で切り替える
   - 右上の「見え方」で描き方を切り替えられる：普通（透視）／広角・横（パニーニ：縦の線はまっすぐのまま横の端の引き伸ばしを減らす）／広角・全方向（ステレオ：上下左右の端の引き伸ばしを減らす。直線は少し曲がる）。中央の大きさはどれも同じで、広角向けほど同じズームで広く見える。開いたときの見え方は `--view perspective|pannini|stereo`（既定は perspective）。目の前に人物を立たせたパノラマなど、広く見回すと端の顔や体が伸びるときは stereo がよい
   - 右下の半透明の目のボタン（H キー）で、方位・右上のパネル・操作説明を隠す／出す（画面をすっきり見せたいとき・画面を録画するとき）
   - 右上の「この画角を保存（P キー）」で、今見ている向き・画角を PNG で保存できる（縦横比：画面と同じ・16:9・3:2・4:3・1:1・3:4・2:3・9:16、長辺 2048/4096/8192px。画面と違う縦横比では枠が出る）。ファイル名に方位・上下・画角が入る
   - Chrome は file:// の大きな HTML を Browser ペインで開けないので、確認は `python -I -m http.server` で配って見る（終わったら止める）
7. （X などに載せるとき）見回し動画を書き出す。ビューアと同じ計算で1コマずつ描き、ffmpeg で mp4（H.264・1920×1080・60fps）にする。クレジットは使わない。
   ```bash
   python <skill>/scripts/make_spin_video.py <帯パノラマ> <出力.mp4> --up <cap_up.png> --down <cap_down.png> --preset loop5    # 5秒
   python <skill>/scripts/make_spin_video.py <帯パノラマ> <出力.mp4> --up <cap_up.png> --down <cap_down.png> --preset tour10   # 10秒
   ```
   - `loop5`：北から右回りに1周（72°/秒）、少しだけ上下にゆれる。ひたすら回り続ける
   - `tour10`：右回りに1周 → 真上 → 真下 → 正面に戻る（いちばん速い所で横 83°/秒・縦 106°/秒）。正面で止まって始まり、正面で終わる
   - どちらも最後のコマが最初のコマにつながるので、X の自動ループで継ぎ目が出ない。10秒版を正面に戻さずに真下で終えると、ループで床から正面へ急に切り替わる
   - 天井・床がないときは `--up/--down` なしで `loop5` を使う（`tour10` は真上・真下を見るので天井・床が必要）
   - 最初の向きは `--start`（度。0=北、90=東）。動きを細かく決めるときは `--preset` なしで `--yaw-keys` / `--pitch-keys`（秒:角度 のキーフレーム、PCHIP 補間）。一定の速さで回したいところはキーを等間隔に置く（キーの間隔がばらつくと端で速くなる）
   - 必要なもの：ffmpeg（PATH が通っていること）、Python の opencv-python・numpy・scipy

## 手順② コマを作る

1. ユーザーの言葉をカメラ指定に変換する。
   - 位置 `--at`：床の5×5マス目。列A〜E = 元絵で見て左→右、行1〜5 = 手前→奥。`plan.png` を見せながら決めるとよい
   - 高さ `--height`：寝る(0.3m) / 座る(0.8m) / 立つ(1.5m) / 見下ろす(2.0m) / 天井際(2.3m)、または数値
   - 向き `--look`：建具の名前（押入れ・天袋・出入口・ペンダントライト…）、マス目（`C5`）、マス目と高さ（`C5@座る`）。上下の角度は自動で計算される
   - さらに見上げ・見下ろしを強めたいときは `--pitch` で上書きする
   - レンズ `--lens`：超広角(100°) / 広角(85°) / 標準(60°) / 望遠(40°)
   - 縦横比 `--aspect`：コマの形に合わせる（3:2, 2:3, 16:9, 4:3, 1:1 など。GPT Image 2.5 の対応比率から選ぶ）
   - 人物を入れるなら `--char "左寄りに制服の少女が正座している"`（これも位置は画像上で書く）
   ```bash
   python <skill>/scripts/room_bg.py shot --room-dir <部屋フォルダ> --name 04_座って天袋を見上げる \
     --at B2 --height 座る --look 天袋 --lens 広角 --aspect 3:2
   ```
2. `shots/<名前>/plan.png`（間取り図上のカメラ位置）と `guide.png` を確認する。必要ならユーザーにも見せる。
3. 生成する（`ref.png` はパノラマの同じ向きの切り抜き）。
   ```bash
   higgsfield generate create gpt_image_2_5 --variant sunburst --quality medium --resolution 1k --aspect_ratio 3:2 \
     --prompt "$(cat <部屋フォルダ>/shots/<名前>/prompt.txt)" \
     --image-references <部屋フォルダ>/shots/<名前>/guide.png --image-references <部屋フォルダ>/shots/<名前>/ref.png --wait
   ```
4. ダウンロードして `shots/<名前>/result.png` に保存し、比較画像を作って**自分の目で確認**する。
   ```bash
   python <skill>/scripts/room_bg.py compare --room-dir <部屋フォルダ> --name <名前> --image <部屋フォルダ>/shots/<名前>/result.png
   ```
   次のどれかに当てはまれば、作り直しを提案する。
   - 見上げ・見下ろしが弱い（床や天井の写る割合が違う）
   - 建具の位置が左右逆になっている
   - ガイドにない家具や扉が足されている

   色の多少のブレはガチャの範囲として許容する。

## モデルの選び方

- 手順②のコマは、GPT Image 2.5（`gpt_image_2_5 --variant sunburst`）と Nano Banana Pro（`nano_banana_2`）のどちらでも、同じ構図ガイド・参照画像・プロンプトで使える
- 2026-10 のテストでは、構図ガイドへの忠実さは Nano Banana Pro が少し上（天袋の位置・大きさ、壁と天井の境目が正確）。ただし棚板を余分に描くことがあった
- Nano Banana Pro のオプションは `--resolution` と `--aspect_ratio` だけ（`--variant`・`--quality` は付けない）
- CLI には Web アプリの「無制限」スイッチにあたる設定がない。CLI からの生成は毎回クレジットを使う（Nano Banana Pro は1枚2クレジット）

## 費用について

画像の生成はクレジットを使う。1回の依頼で何枚作るかをユーザーと確認してから生成する。
まとめて試すときは、並列で生成してよい。

## 今後の拡張メモ

- 家具（`furniture`）は帯状パノラマのガイドにだけ描いている。コマの構図ガイド（`shot`）と GPT Image 2.5 用のパノラマガイド（`pano-guide`）にも描く
- パノラマを複数の位置（中心・入口側・奥側）で作り、コマのカメラに近いものの切り抜きを使う
- 窓（`type: window`）と、外の景色の設定
