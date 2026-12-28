# movie-maker 引き継ぎメモ（技術）

台本 JSON から、ずんだもん音声（VOICEVOX）の縦型解説動画を生成する Python＋ffmpeg のパイプライン。

最終更新：2026/12/28（JST）

---

## 1. 現状

| ステップ | 内容 | 状態 |
|---|---|---|
| 1 | 台本 JSON のスキーマ（Pydantic） | 実装済み |
| 2 | 縦切り：hook / list の2型で JSON → 動画 | 実装済み・チャット環境で実行確認（2026/9/28） |
| 3 | 残り5型（tier / bars / price / cards / end）を追加し、legacy の Opus 5.5 縦型動画を JSON だけで再現 | 実装済み・legacy と全シーン画素一致を確認（2026/9/29） |
| 4 | 自動チェック（長さ・音量・字幕はみ出し・行頭禁則・speak の英字など） | 実装済み・チャット環境で実行確認（2026/9/29） |
| 5 | skill 化（SKILL.md に台本の書き方・セットアップ・分割描画の手順） | SKILL.md 作成・チャット環境で手順どおりに1本通して確認。ひが claude.ai の別チャットで skill を使い、台本で止まって確認を求める → 動画作成まで動いたことを確認（2026/9/30） |
| 6 | Windows 対応（音声合成を CORE / VOICEVOX アプリの HTTP API で差し替え可能に） | 実装済み・Windows の Claude Code で実行確認（2026/9/30）、変更後の Linux でも claude.ai のチャットで確認（2026/10/1） |
| 7 | （任意）立ち絵：口パク・まばたき・表情 | 未着手 |
| canvas | 自由に描ける図解のシーン型 `canvas` と、コマを1枚に並べる `sheet` コマンド（設計は DESIGN.md） | ステップ1〜4 実装済み（2026/12/01〜12/12）、ステップ5（skill・文書）を更新（2026/12/14）。Windows で canvas を含む1本を作る確認は未実施 |
| 表・折れ線 | シーンの型 `table` と `linechart`（設計は docs/table-linechart-design.md） | 実装・クラウドの Linux で確認（2026/12/28、声は仮の長さ）。VOICEVOX の声と Windows での確認は未実施 |

範囲の方針：事実確認と投稿は人が行い、自動化しない。パイプラインの責任範囲は動画ファイルの生成まで。

---

## 2. ファイル構成

| ファイル | 役割 |
|---|---|
| setup.sh | チャット環境（Linux）用。VOICEVOX 一式と Python 依存を揃える。再実行すると揃っている物は飛ばす（初回約12秒、2回目約3秒） |
| setup.ps1 | Windows 用（BOM 付き UTF-8）。フォント・.venv・Python 依存を揃え、ffmpeg と VOICEVOX を確認（2回目約3秒） |
| build.py | CLI 本体。タイムライン計算（実際の声の長さ・仮の長さ）・フレーム描画・声トラック・最終合成・コマの一覧（sheet） |
| schema.py | 台本 JSON の Pydantic モデル。単体で `python3 schema.py 台本.json` で検証可 |
| voice.py | 全セリフを合成。エンジンは実行環境で決まる（vv/ に CORE があれば core、なければ VOICEVOX の HTTP API）。durations.json と kana.txt（読み確認）を出力 |
| draw.py | 描画の共通部品（色・フォント・イージング・折り返し・見出し・字幕・クレジット）。フォントは環境変数 → /usr/share/fonts → fonts/ の順に探す |
| canvas.py | canvas 型の「時刻 t の部品の状態を計算する関数」と「状態から描く関数」。lint は状態の計算だけを使う |
| charts.py | table・linechart の「配置を計算する関数」「描く関数」と、lint が呼ぶ `problems()`（セルに入らない・グラフの幅が足りないなど）・`late()`（シーンの最後までに出そろわない） |
| scenes.py | シーン型ごとの描画関数と `RENDERERS = {type: 関数}` の対応表（canvas は canvas.py、table・linechart は charts.py を呼ぶ） |
| bgm.py | numpy で BGM を生成。`python3 bgm.py <秒数> <出力wav>` |
| samples/ | 台本サンプル（opus55_slice.json：hook＋list、opus55_full.json：全7型・9シーン、canvas_demo.json：canvas の部品と動きをすべて使う3シーン、charts_demo.json：表2シーン・折れ線3シーン） |
| tests/compare_legacy.py | legacy と新描画を同じ cue で全コマ画素比較（ステップ3の合格判定） |
| lint.py | 描画前チェック（はみ出し・重なり・枠からのはみ出し・行頭禁則・speak の英字）。`check` / `voice` / `all` から自動で呼ばれる。canvas は `scene` / `all` の描画前に実際の声の長さでもう一度調べる |
| .claude/skills/movie-maker/ | skill 本体。SKILL.md（共通：流れ・台本の書き方）＋ references/chat.md（claude.ai）・claude-code.md（Windows）。Claude Code はこの場所から自動で読み込む。claude.ai にはこのフォルダを zip にしてアップロード |
| tests/schema_negative.py | わざと壊した台本78件（既存26・canvas 20・表と折れ線 32）がスキーマで弾かれるか |
| tests/lint_negative.py | わざと壊した台本12件を lint が見つけるか。canvas は37件（異常・正常・`scene` の前で止まるか）、表と折れ線は38件が期待どおりか |
| tests/canvas_state.py | canvas の状態の計算（開始前・境界・途中・dur 0・moves・exit・`back`・`to` の引き継ぎ）29件 |
| tests/charts_layout.py | 表と折れ線の配置の計算（目盛・数字の書式・欠けた値・数字の重なり・横軸の間引き・文字の大きさ選び）と、描いた文字・色・時刻の60件 |
| tests/verify_negative.py | 完成 mp4 をわざと壊した5件を verify が見つけるか |
| DESIGN.md | canvas 型と sheet の設計（ひ合意 2026/12/01）と、実装ステップ・レビューの記録 |
| docs/table-linechart-design.md | table・linechart の設計（ひ合意 2026/12/28）と、実装で変えた点 |
| legacy/ | 旧試作（手書きシーン版）。ステップ3の配置・数値の参照元。make_vertical.py は make_video.py を import する |

生成物（git 管理外）：`vv/`（VOICEVOX 一式、約100MB）、`build/<台本名>/`（音声・シーン動画・中間ファイル）、`fonts/`（Windows 用 Noto Sans CJK、約40MB）、`.venv/`（Windows の Python 環境）。

---

## 3. 使い方

```
bash setup.sh
python3 build.py check   台本.json              # スキーマ検証＋描画前チェック（lint）
python3 build.py voice   台本.json              # 合成し、読みのカナを表示 → 目で確認
python3 build.py scene   台本.json <番号>       # シーン1つを描画（1コマンド300秒制限のため分割）
python3 build.py finish  台本.json <出力.mp4>   # 結合＋声＋BGM＋音量調整 → 最後に verify
python3 build.py verify  台本.json <出力.mp4>   # 描画後チェック（形式・コマ数・音声の長さ・音量）
python3 build.py all     台本.json <出力.mp4>   # 短い台本なら一括
python3 build.py preview 台本.json <番号> <秒> <出力.png>
python3 build.py sheet   台本.json <番号> <出力.png> [--draft]   # シーンのコマを最大12枚、1/4の大きさで並べる

python3 tests/schema_negative.py                                   # スキーマの異常系
python3 tests/lint_negative.py                                     # 描画前チェックの異常系（canvas を含む）
python3 tests/canvas_state.py                                      # canvas の状態の計算
python3 tests/charts_layout.py                                     # 表と折れ線の配置の計算
python3 tests/verify_negative.py 台本.json 完成.mp4                 # 描画後チェックの異常系（完成品が必要）
python3 tests/compare_legacy.py samples/opus55_full.json <新> <旧>  # 仮の声（全セリフ3秒）で全コマ比較
python3 tests/compare_legacy.py … --real --step 5                   # 合成済みの実際の長さで、5コマおき
```

チャット環境はセッションごとにリセットされるので、毎回 `setup.sh` から。
Windows では `powershell -ExecutionPolicy Bypass -File .\setup.ps1` のあと、`python3` を `.venv\Scripts\python.exe` に読み替える（VOICEVOX を起動しておく。手順は skill の references/claude-code.md）。
`voice` の後に台本の speak や voice 設定を変えると、`scene` / `finish` は止まる（manifest.json と照合）。canvas の部品だけを変えたときは `voice` のやり直しはいらない。
`sheet --draft` はセリフの長さを仮に1つ3秒として描くので、`voice` の前でも使える。`--draft` なしは合成済みの長さを使う。

---

## 4. 台本 JSON の仕様

```json
{
  "meta": {
    "title": "…",
    "format": "vertical",
    "voice": {"engine": "core", "style_id": 3, "speed": 1.25},
    "audio": {"lufs": -14.0, "true_peak": -1.0},
    "credit": "出典：…（画面下に出す表記）",
    "sources": [{"label": "…", "url": "https://…"}]
  },
  "scenes": [ {"type": "hook", …}, {"type": "list", …} ]
}
```

共通ルール
- 定義にないキーはエラー（`extra="forbid"`）。打ち間違い検出のため。
- `sources` は1件以上必須（URL 形式を検証）。
- 空白（改行・全角スペース含む）だけの文字列はエラー。
- `meta.audio` は省略可（既定 −14 LUFS / −1.0 dBTP）。finish がこの目標に合わせ、verify が ±1.0 LU・上限以下かを確かめる。
- 各シーンは `lines: [{"text": 字幕, "speak": 読み上げ}]` を1つ以上持つ。**speak は省略不可**（字幕と同じ文でも書く）。英語の固有名詞は speak 側をカタカナに。
- `cue` は「lines の何番目のセリフの開始に合わせて表示するか」（0始まり）。範囲外はエラー。
- `cue` を持つ要素はすべて任意の `delay`（秒、0〜5、既定0）を持てる。表示時刻 = cue のセリフ開始 + delay。
- 色は名前で指定：`fg`（白）/ `sub`（薄い灰）/ `acc`（オレンジ）/ `warn`（黄）/ `gray`（濃い灰）/ `blue` / `card`（カードの地の色。背景に近い暗い色）。実際の色は draw.py の `PALETTE`。
- シーンの `credit` を書くと、そのシーンだけ meta.credit を上書き。

hook（つかみ）

| キー | 型 | 説明 |
|---|---|---|
| title | str 1〜2個 | 大きいアクセント色の行 |
| lead | str | 白い中サイズの行（1.2秒で表示、描画側で固定） |
| big | str | 一番強い情報（2.6秒でポップ表示、描画側で固定） |
| ask | {text, cue, delay?} 任意 | 「何が変わった？」など |

list（箇条書き・注意点）

| キー | 型 | 説明 |
|---|---|---|
| num | "05" 形式 | 見出し番号 |
| title | str | 見出し |
| style | "normal" / "warn" | warn は「!」＋黄色 |
| items | 1〜3個 {main, note?, cue, delay?} | main は `\n` で手動改行可 |

tier / bars / price / cards / table / linechart は list と同じく `num`（"01" 形式）と `title`（見出し）が必須。

tier（位置づけ）

| キー | 型 | 説明 |
|---|---|---|
| intro | {text, cue, delay?} 任意 | 見出し下の小さい説明 |
| tiers | 2〜3個 {name, desc, color, highlight?, cue, delay?} | 上から順。間に ▲ が入る。highlight=true は枠が横幅いっぱい |

bars（棒グラフ）

| キー | 型 | 説明 |
|---|---|---|
| legend | 1〜3個 {name, color} | 系列。color が "acc" の系列だけ数値もオレンジ |
| rows | 1〜3個 {label, sublabel?, values, cue, delay?} | values は legend と同数・0〜max。棒は cue の0.2秒後から1.2秒で伸びる |
| max | 数値（既定100） | 棒の最大幅に当たる値 |
| unit | 3文字まで（既定 "%"） | 数値の後ろに付く |

price（料金の比較）

| キー | 型 | 説明 |
|---|---|---|
| intro | {text, cue, delay?} 任意 | 見出し下の小さい説明 |
| rows | 1〜3個 {name, old, new, change, cue, delay?} | 表示用の文字列。new は0.25秒、change は0.45秒遅れて出る |
| summary | {lines: 1〜2個, cue, delay?} 任意 | オレンジの帯。1行目が大きい |
| note | {text, cue, delay?} 任意 | 帯の下の小さい注記 |

table（表。設計の詳細は docs/table-linechart-design.md）

| キー | 型 | 説明 |
|---|---|---|
| columns | 1〜3個 {name, highlight?} | 列の見出し（左端の項目の列は数えない）。highlight=true は1列まで。文字がオレンジ、地がカードの色になる |
| rows | 2〜6個 {label, cells, cue, delay?} | cells は columns と同数。1つは文字列か null（「—」が出る） |
| note | {text, cue, delay?} 任意 | 表の下の小さい注記 |

- 表の文字は `\n` で2行まで。自動では折り返さない。文字の大きさは、全部が入る一番大きいもの（48〜34）が表全体に使われる。34 でも入らなければ lint のエラー。

linechart（折れ線グラフ。設計の詳細は docs/table-linechart-design.md）

| キー | 型 | 説明 |
|---|---|---|
| x | 2〜12個の str | 横軸の文字。間隔は必ず等しい。重なるときは間引かれる（最後は必ず出る） |
| series | 1〜3個 {name, color, values, cue, delay?} | 線。values は x と同数で、1つは数（小数2桁まで、絶対値は1兆未満）か null（線を切る）。数が2つ以上必要。color は card 以外で、重複不可。線は cue の0.2秒後から1.5秒で伸びる |
| unit | 3文字まで 任意 | 縦軸の上と、終わりの数字の後ろに付く |
| zero | 真偽（既定 true） | 縦軸を 0 から始めるか。false で軸に 0 が入らないときは「※縦軸は0から始まっていません」が自動で出る |
| note | {text, cue, delay?} 任意 | 下の小さい注記（1行） |

cards（数字を大きく見せる事例）

| キー | 型 | 説明 |
|---|---|---|
| items | 1〜2個 {big, mid, rest, cue, delay?} | big は大きいオレンジの数字、mid はその右、rest は下の段。3枚目は字幕と重なるため不可 |

end（締め。見出しなし）

| キー | 型 | 説明 |
|---|---|---|
| items | 1〜5個 {text, size, color?, y, cue, delay?} | 中央揃えで y（文字の上端、200〜1250）に置く。size は30〜130 |

canvas（図解。部品を座標と動きつきで自由に置く。設計の詳細は DESIGN.md の5章）

| キー | 型 | 説明 |
|---|---|---|
| num, title | 任意 | 書くなら両方。既存と同じ見出しが出る（下線は y 340〜346） |
| elements | 1〜40個 | 部品。配列の順に描く（後ろほど手前） |

部品の共通キー：`id`（英小文字・数字・`_`、先頭は英字、シーン内で重複不可）、`kind`（text / rect / circle / line / ring）、
`enter`（必須、出る動き）、`moves`（0〜3個、途中の動き）、`exit`（任意、消える動き。なければ最後まで出たまま）。
座標は画面のピクセル（横 1080 × 縦 1920）で整数。置いてよい範囲は横 70〜940、縦 150〜字幕枠の上端（目安 1300）。

| kind | 必須 | 任意（既定） |
|---|---|---|
| text | x, y, size(20〜160), `text` か `count` のどちらか1つ | color(fg), bold(true), anchor(lt / mt / rt / lm / mm / rm、既定 lt), maxw(100〜1080、870), bg(画面の背景) |
| rect | x, y（左上）, w, h, `fill` か `outline` の少なくとも1つ | radius(0〜60、0), width(1〜20、4), alpha(0.1〜1、1), grow(none / x / y、none) |
| circle | cx, cy, r(4〜540), `fill` か `outline` の少なくとも1つ | width, alpha（rect と同じ） |
| line | points（2〜20点の `[x, y]`）, color | width(2〜30、6), arrow(false。終点に矢じり) |
| ring | cx, cy, r(20〜540), width(2〜r), value(0〜1), color | track（下に敷く一周分の色、なし） |

- count（text の数字が増える表示）：`to`（必須）、`from`(0)、`decimals`(0〜2、0)、`prefix`・`suffix`（1〜8文字。付けないときはキーを書かない）、`comma`(false)。
- `bg`：文字が半透明のときに混ぜる色。カードの上の文字はカードの塗りの色にする（出てくる途中で縁が暗く見えないように）。
- `grow`：出る動きの間に、四角を左端から横へ（x）・下端から上へ（y）伸ばす。自作の棒グラフ用。

動き（enter / moves / exit）

```json
"enter": {"cue": 0, "delay": 0.0, "dur": 0.5, "ease": "out", "from": {"opacity": 0, "dy": 30}},
"moves": [{"cue": 2, "dur": 0.5, "ease": "inout", "to": {"dy": -200, "scale": 0.8}}],
"exit":  {"cue": 3, "dur": 0.4, "ease": "in", "to": {"opacity": 0}}
```

- 状態は4つ：`opacity`(0〜1)、`dx`・`dy`（基準位置からのずれ、−1500〜1500）、`scale`(0.2〜3)。基準は opacity 1・dx 0・dy 0・scale 1。
- `enter.from` は出る前の状態（書かない値は基準）。`moves[].to`（値を1つ以上書く）と `exit.to`（省略可）は動いたあとの状態で、書かない値は直前を引き継ぐ。
- 開始 = `cue` 番目のセリフの開始 + `delay`（0〜5秒）。`dur` は 0〜3秒（既定 0.5）。どの動きも前の動きが終わってから始める。
  同じ cue の中の順番はスキーマ、cue をまたぐ順番は lint で調べる。cue が前の動きより小さいとスキーマでエラー。
- `ease`：out（既定）/ in / inout / linear / back（少し行き過ぎて戻る）。
- line は線を引く・ring は回る・count は増える・grow の四角は伸びる。どれも enter の dur の間に進む。
- 描くときの不透明度は `alpha` × 動きの opacity。

---

## 5. 設計判断の記録

- スキーマ：型ごとに厳密な discriminated union（`type` の値で検証するクラスを切り替える）。Pydantic 2.13.5 で実行確認。
- 描画の割り当て：`type → 描画関数` の対応表（dict）。モデルに render() を持たせる案は、検証だけしたい場面でも描画部品が必要になるため不採用。
- タイムライン：シーンの長さを先にフレーム数に丸めてから開始時刻を積む。映像と声の位置が一致する（旧版は最大0.1秒ずれる可能性があった）。
- 型を追加する手順：schema.py にモデルを書いて `Scene` の Union に追加し、`timed()` で cue を持つ要素を返す（範囲チェックは共通） → scenes.py に関数を書いて `RENDERERS` に登録。
- 色：台本では名前で指定（色コードは不可）。打ち間違いをスキーマで弾け、色味の変更が draw.py の1か所で済むため（2026/9/29、ひが選択）。
- セリフ開始からのずらし：要素ごとの任意 `delay`（2026/9/29、ひが選択）。描画側の固定値は、hook の lead/big、bars の棒、price の new/change のように型の演出として決まっているものだけ。
- 再現の判定：legacy の描画関数と同じ cue を渡して全コマの画素差分がゼロであること（2026/9/29、ひが選択）。仮の声の長さ（全セリフ3秒）で全コマ、実際の長さで5コマおきを確認済み。
- end は配置が不規則（行間がそろっていない）ため、y と size を台本で直接指定する形にした。
- 描画前チェック（2026/9/29、ひが選択）：描画関数は変えず、ImageDraw の代わりに記録係（lint.Recorder）を渡して、描いた文字・枠の外接矩形で判定する。どの要素が原因かを名指しできるため、画像の画素で調べる案より優先した。全要素が出そろった状態（t=1e4）で判定する。
- lint の重さ：はみ出し・重なり・枠またぎはエラー（止める）、行頭禁則・speak の英字は警告（「AI」のようにそのままで正しく読まれる英字があるため）。許可する英字は lint.SPEAK_OK。
- 音量（2026/9/29、ひが選択）：finish で loudnorm を2パス（1回目で測定→2回目に反映）。目標は −14 LUFS / −1.0 dBTP。TikTok は公式の数値を出しておらず、−14 LUFS・−1 dBTP は一般的な目安（要検証）。AAC でピークが上がるので loudnorm には上限より1.0dB低い値を渡す（build.TP_MARGIN）。当初は約0.2dBの上昇に対して0.5dBだったが、2026/12/14 以降、上昇が約0.6dBで −0.9 dBTP になり verify の上限 −1.0 を超える例が出たため 1.0dB に上げた（2026/12/18。報告では同じ音声で −1.8 dBTP、要検証）。
- 1コマ落ち（2026/9/29、ひが選択）：finish の `-shortest` を外し、verify でコマ数の完全一致を確かめる。
- skill（2026/9/30）：claude.ai 向けを主にする（もとの目的が「普通のチャットで指示して作れる」こと）。skill は1つにして環境別の手順を references/ に分ける。claude.ai の skill は Claude Code にも同期されるため、別名で2つ作ると同時に読み込まれて取り合いになる。
- skill の frontmatter は name と description だけ（claude.ai のアップロードで使える項目に限る）。description は claude.ai の上限200文字以内（現在99文字）。
- コードの持ち込み（2026/9/30、ひが選択）：claude.ai では skill の手順で GitHub から clone する（同梱しない）。コードの更新は push だけで反映される。
- 確認待ち（2026/9/30、ひと合意）：台本ができたら既定で止め、台本と「確認してほしい事実の一覧」を出す。依頼文に「確認なしで」などの明示があるときだけ止めない。Claude の判断では省かない。
- Windows の音声合成（2026/9/30、ひが選択）：VOICEVOX アプリ（エンジン）の HTTP API。導入済みのアプリで済み、追加のダウンロードがいらないため。Windows 版 CORE は不採用。
- エンジンの切り替え口（2026/9/30、ひが選択）：台本ではなく実行環境で決める（環境変数 `MOVIE_MAKER_VOICE_ENGINE`、未指定なら vv/ に CORE があれば core）。同じ台本を claude.ai と Windows の両方で使えるようにするため。`meta.voice.engine` は既存の台本を通すために残しているが、使っていない。どのエンジンで作ったかは kana.txt の先頭行に出す（manifest には入れない。エンジンが違っても wav と durations.json は同じ実行で作られるので、ずれは起きない）。
- Windows のフォント（2026/9/30、ひが選択）：Linux と同じ Noto Sans CJK 2.004 の OTC を GitHub から取ってくる。文字幅をそろえて lint の判定を一致させるため。場所は環境変数 `MOVIE_MAKER_FONT_BOLD` / `MOVIE_MAKER_FONT_REGULAR` で変えられる。
- Windows のセットアップ（2026/9/30、ひが選択）：setup.sh とは別に setup.ps1 を作る。Windows からは Linux 側の動作を確かめられないので、setup.sh には手を入れない。Python は `.venv` に入れる。
- 描画の RGBA 対応と色名 card 追加（2026/12/01、canvas ステップ1）：build.Job.frame を ImageDraw.Draw(img, "RGBA") に変更し、draw.PALETTE と schema.Color に card を追加。Windows（Pillow 13.0.0・Noto Sans CJK）で samples/opus55_full.json 全9シーン・107コマ（0.5秒・中間・最後・各要素の出現途中）の変更前後が全画素一致、schema_negative 26/26・lint_negative 12/12 を確認。
- canvas 型（2026/12/01、ひと合意。詳細は DESIGN.md）：台本はデータのまま（コードは書かせない）、動きは cue ＋ delay で決める、既存の lint の判定を canvas にもかける、Claude が描画結果を見て直すための sheet を足す。既存7型は残し、済むならそちらを使う。
- canvas の lint は2回（2026/12/01、Codex のレビューを受けて）：声の前は仮の長さ（セリフ1つ3秒）で調べ、2つの部品の関係で決まる判定（文字の重なり・枠またぎ・cue をまたぐ順番）は警告にとどめる。声のあと、`scene` / `all` の描画前に実際の長さで全部をエラーとして調べ直す。調べる時刻は各動きが終わった「落ち着いた時刻」で、動いている途中は調べない。
- canvas の実装（2026/12/11、ステップ2〜4。Claude 実装・Antigravity レビュー）：状態の計算（canvas.py）と描画を分け、lint は状態だけを使う。仮の長さの計算は build.draft_timeline で、lint と `sheet --draft` が同じものを使う。sheet は落ち着いた時刻を切り上げて、動きが終わった最初のコマを選ぶ。
- skill の canvas 手順（2026/12/14、ステップ5）：`check` のあと canvas のシーンごとに `sheet --draft` を見て構図を直す。直す往復は2回まで。確認を待って止まる（手順4）前に済ませる。
- canvas のシーンの最後より後に落ち着く動き（2026/12/18、PR #3 の独立レビューの指摘）：enter・moves がシーンの最後（長さ − 0.3 秒＝ sheet の最後のコマ）より後に終わると、声の前は警告、描画前の再チェックではエラー。exit は調べない。それまでは lint も sheet も何も言わず、sheet は最後のコマに寄せていた。

- 表と折れ線の型（2026/12/28、ひと合意。詳細は docs/table-linechart-design.md）：canvas に部品を足さず、専用の型を2つ足す。台本には中身だけを書き、配置は charts.py が決める。表の文字は自動で折り返さない（語の途中で切れて読みにくかったため）。折れ線の縦軸は 0 から始め、途中から始めるときは注記を自動で出す。新しい判定はエラーにする。行や線がシーンの最後までに出そろうかだけは、canvas と同じく声の前は警告、描画の前はエラー。独立レビュー（別の Claude。Codex・Antigravity ではない）の必須1件・推奨7件は直した。

---

## 6. 環境（setup.sh の中身）

- VOICEVOX CORE 0.17.0（Python wheel）、音声モデル voicevox_vvm 0.16.4 の `0.vvm`、VOICEVOX 用 ONNX Runtime 1.17.3、Open JTalk 辞書 1.11。URL は setup.sh 参照。
- ずんだもんのスタイルID：0.vvm でノーマル=3、あまあま=1、ツンツン=7、セクシー=5。5.vvm でささやき=22、ヒソヒソ=38。
- 出力 WAV は 24kHz / モノラル / 16bit。
- フォント：`/usr/share/fonts/opentype/noto/NotoSansCJK-{Bold,Regular}.ttc` の index=0（JP）。

Windows（setup.ps1、2026/9/30 に実行確認）
- VOICEVOX 0.25.2（`C:\Program Files\VOICEVOX`）。画面なしのエンジン `vv-engine\run.exe` だけでも API（`http://127.0.0.1:50021`）が使える。場所は環境変数 `VOICEVOX_URL` で変えられる。
- Python 3.14.3 の `.venv`（numpy・Pillow 12.3.0・pydantic 2.13.5）。ffmpeg 8.1.1（gyan.dev の full ビルド、winget）。
- フォント：`fonts/NotoSansCJK-{Bold,Regular}.ttc`（notofonts/noto-cjk の Sans2.004 から取得）。

---

## 7. ハマりどころ

- GitHub API の回数制限（共有 IP）で公式ダウンローダーが失敗する → setup.sh はリリースの直接 URL を使う。
- 1コマンド300秒で打ち切られ、`nohup … &` でも止まる → シーン単位で `build.py scene` を分けて実行。
- 描画速度：実時間の約1.3〜2.2倍（2026/9/29〜30 の実測。zunda-rules 40.8秒 → 4シーンで68秒。list 20.3秒 → 44秒、bars 20.7秒 → 31秒、end 9.5秒 → 13秒）。1分を超えるシーンは300秒に近づく（原因未調査・要検証）。
- 以前の finish は `-shortest` で最後の1コマが落ちていた（AAC 化した音声が約0.3ミリ秒短いため）→ `-shortest` を外して解消（2026/9/29）。
- ffprobe の音声 duration は AAC の前後の詰め物を含み、実際より長く出る（opus55_full で 140.800s、実際は 140.736s）。verify は音声を復号して長さを数える。loudnorm 後も声の位置のずれは 0ms（8kHz で相互相関を取って確認）。
- 元のミックスは、瞬間的な山が平均より約20dB高い（−20.1 LUFS に対して −0.4 dBTP）。このため loudnorm は同じ倍率をかけるだけでは目標を満たせず、自動追従（dynamic）方式に切り替わる。声の抑揚が少し平らになる方向だが、ひが opus55_full を聴いて問題なしと確認（2026/9/30）。
- 読み間違い：「C言語」→「スィー言語」と読まれた（「しー言語」に）。`voice` の kana 出力で必ず確認。「AI」は「エエアイ」で問題なし。
- VOICEVOX の出力は冒頭に約0.1秒強の無音がある（声の実際の開始は cue の約0.14秒後）。
- bgm.py：動画の長さが1小節（2.727秒）の倍数をわずかに超えると落ちていた → エンベロープとフェードの長さを区間長で頭打ちにして修正済み。
- 字幕の改行：句読点で区切ったまとまりごとに詰める／英数字のかたまりは切らない／句読点・小さい文字を行頭に置かない。
- Windows の Python は `subprocess.run(..., text=True)` を cp932 で読む。台本名が日本語だと ffmpeg の出力に UTF-8 のパスが混ざるので、build.py では `encoding="utf-8"` を指定した（日本語名の台本で `all` が通ることを確認、2026/9/30）。
- Windows PowerShell 5.1 は BOM のない .ps1 を cp932 として読む → setup.ps1 は BOM 付き UTF-8。また外部コマンドの引数の中の `"` を壊すので、setup.ps1 から渡す Python コードは `'` だけで書いている。
- Claude Code は `PYTHONIOENCODING=utf-8` を設定しているので、「⏎」などの表示では落ちない（11 章の推測は外れ）。自分の PowerShell でファイルにリダイレクトするときは未確認。
- Windows の描画速度：実時間の約0.9〜1.4倍（2026/9/30、opus55_full の9シーン。list 20.3秒 → 28.2秒、bars 20.8秒 → 21.7秒、end 9.6秒 → 8.8秒）。finish は 141秒の動画で約30秒。

---

## 8. 縦型の仕様（現行値）

- 1080×1920、30fps、H.264（crf 21, preset fast）、AAC 192k。
- 配置（縦型 SNS の UI を避ける）：本文 x 70〜940／字幕枠の下端 y=1470／出典・クレジット y 1500〜1540／y 1580 以降は何も置かない。
- 間：最初のシーンの前 0.3秒、各シーンの前 0.45秒、セリフ間 0.22秒、シーン後 0.6秒（最後は1.2秒）。話速 1.25。
- ミックス：声 ×1.25、BGM ×0.2、サイドチェインで声の間は BGM を下げる → loudnorm（2パス）。実測（2026/9/29）：opus55_full 140.7秒・opus55_slice 32.8秒とも −14.3 LUFS / −1.3 dBTP。
- BGM：88BPM、Cmaj7→G→Am7→Fmaj7、パッド・ベース・アルペジオ・軽いリズム。

---

## 9. 規約・クレジット

- VOICEVOX 音声モデル：商用・非商用とも可。VOICEVOX を使ったとわかるクレジットが必要。
- ずんだもん：「VOICEVOX:ずんだもん」のクレジットで商用・非商用とも可。詳細 https://zunko.jp/con_ongen_kiyaku.html
- 動画内（credit）と投稿の説明欄の両方にクレジットと出典を入れる。
- 立ち絵などの素材は `assets/` に置き、git に入れない（素材ごとの規約で再配布不可が多い）。
- API キー等は `.env` に置き、git に入れない。

---

## 10. 未確認事項

- TikTok 実機で字幕などが UI にかぶらないか。
- lint の安全範囲の上端 y=150 は仮の値（縦型SNSの上部タブを避ける目安）。実機で未確認。
- lint が見ていないもの：出てくる途中（フェード・スライド中）の重なり／枠どうしの重なり／文字が別の枠の内側に完全に入り込む場合。
  canvas でも、動いている途中（enter・moves・exit の最中）は調べない（画面の外からスライドで入る演出を許すため）。線・リングは安全範囲だけを調べ、文字との重なりは見ない。
- lint は色の見分けやすさを見ない。たとえば `card` は背景に近い色なので、既存7型や canvas の文字色にすると、ほとんど見えなくてもエラーにならない。
- 見出しが長く2行以上に折り返すと下線（y 340〜346）と重なって見えるが、lint は検出しない（既存7型と canvas で同じ）。
- canvas を含む動画を、VOICEVOX の声で最後まで作った確認はまだない（ステップ2〜4はクラウドの Linux で仮の声の長さだけで確認）。Windows での確認は DESIGN.md 6章ステップ5の終わりの条件。
- 表と折れ線を含む動画を、VOICEVOX の声で作った確認と、Windows・スマホの実機での見え方の確認はまだない。
- 最後のセリフが短いと、bars と list では要素が出そろう前にシーンが終わることがあるが、lint は調べない（調べるのは canvas・table・linechart だけ）。
- 折れ線が混み合っていて、途中で終わる線の数字を置く場所がないと、lint のエラーになる。グラフを2つのシーンに分けて避ける。
- 部品の上限 40 個は仮の値。実際の canvas シーンで描画速度を測り直す（DESIGN.md 7章）。
- Windows（VOICEVOX 0.25.2 の HTTP API）と Linux（CORE 0.17.0）で、同じ台本でも声の長さがわずかに違う（opus55_full：Windows 141.3秒、Linux 140.7秒）。聞いた印象の差は未確認。
- tests/compare_legacy.py は Windows では動かない（legacy/make_video.py のフォントの場所が Linux 固定のまま）。画素比較は Linux 側で行う前提。
- opus55_full.json の sources は Anthropic 公式の1件だけ。注意点シーンの出典（Artificial Analysis、Wccftech 経由）の URL が入っていない。また各 URL が実在するかも未確認（事実確認は人が行う範囲）。

---

## 11. ステップ6 着手メモ（Claude Code 向け、2026/9/30 作成）

ステップ6は、ひの Windows PC 上の Claude Code で進める（チャットの Linux 環境では Windows・VOICEVOX アプリでの確認ができないため）。
このメモは、チャット側で Linux 環境からコードを読んで洗い出したもの。**Windows では一つも実行していない。**

### 目的

Windows の Claude Code から `build.py check → voice → scene → finish` を通し、verify が OK の mp4 を作れるようにする。
チャット環境（Linux・VOICEVOX CORE）で今の動作が壊れないこと。

### コードから見つけた Linux 依存（未実行・要確認）

| 場所 | 内容 | Windows で起きそうなこと |
|---|---|---|
| voice.py | Linux 用の VOICEVOX CORE（`.so`、manylinux の wheel）を読み込む | 動かない。音声合成の差し替えが必要 |
| setup.sh | bash スクリプト。Linux 用の一式を取ってくる | そのままでは使えない |
| draw.py | フォントの場所が `/usr/share/fonts/opentype/noto/…` 固定 | 描画・lint・preview がすべて止まる |
| build.py の BGM 生成 | `subprocess.run(["python3", …bgm.py…])` | Windows では `python3` というコマンドがないことが多い。`sys.executable` にすれば環境に依らない |
| lint.py など | 表示に「⏎」などを使う | 出力が cp932（Windows の日本語の既定の文字コード）だと表示で落ちる可能性（推測） |
| ffmpeg / ffprobe | PATH から呼ぶ | 入っていなければ入れる。ebur128・loudnorm・sidechaincompress が使えるビルドか確認 |

ファイルの読み書きは、日本語を含むものは `encoding="utf-8"` 指定済み。指定のない箇所（durations.json・segs.txt）は ASCII だけなので影響しない見込み。

### 決めること（着手前にひと相談）

1. 音声合成のつなぎ方
   - VOICEVOX アプリの HTTP API（アプリを起動しておき `http://localhost:50021` の audio_query → synthesis を呼ぶ想定・要確認）
   - Windows 用の VOICEVOX CORE を入れる（Windows 版の wheel・ランタイムがあるか要確認）
   - schema.py の `meta.voice.engine` は今 `"core"` だけ。差し替え口として値を足す想定（コメントに `"http"` 予定と書いてある）
2. フォント
   - Noto Sans CJK（OFL ライセンスで再配布可）を取ってきて使う → Linux と同じ見た目・同じ文字幅。legacy との画素比較・lint の結果もそろう見込み（Pillow や FreeType の版の違いで細かくずれる可能性はある・要検証）
   - Windows に入っているフォント（游ゴシックなど）を使う → 手軽だが文字幅が変わり、lint の結果も画素比較も Linux と一致しなくなる
   - どちらにしても、場所を環境変数か設定で変えられるようにする
3. セットアップの方法：setup.sh の Windows 版（PowerShell）を作るか、Python で書き直して両環境で共通にするか
4. 描画の分け方：Claude Code のコマンドは既定2分・上限10分で時間切れになり、時間切れのコマンドは裏で続く（公式ドキュメント tools-reference、2026/9/30 確認）。シーンごとに分けるかを決める

### 着手前に手元で確かめること

- VOICEVOX アプリが起動し、ずんだもんで喋るか（2026/9/7 に導入済みとの報告あり。現在の状態は未確認）
- アプリ起動中にブラウザで `http://localhost:50021/docs` が開けるか（API の説明ページ・要確認）
- `ffmpeg -version`・`python --version`（または `py --version`）の結果
- Claude Code のシェルが PowerShell か Git Bash か

### 終わりの条件（案）

- Windows：samples/opus55_slice.json で `all` が通り、verify が OK。
- Linux：push 後に claude.ai のチャット環境で、`tests/` の3本と `compare_legacy.py`（全シーン）が今まで通り通ることを確認する（Windows の Claude Code からは確かめられない）。
- `.claude/skills/movie-maker/references/claude-code.md` を、実際に動いた手順に書き換える。

### 結果（2026/9/30、Windows の Claude Code）

決めたことは 5 章（2026/9/30 の4項目）。描画の分け方は、chat.md と同じくシーンごとに分け、1コマンドで描く長さを60秒以内にする。

| 確認 | 結果 |
|---|---|
| setup.ps1 | 初回で fonts・.venv・依存を揃えて `setup OK`、2回目は約3秒で全部 skip |
| opus55_slice で `all` | verify OK（983 コマ / 32.787s / −14.3 LUFS / −1.4 dBTP）、全体で約61秒 |
| opus55_full で voice → scene 0〜8 → finish | verify OK（4239 コマ / 141.317s / −14.3 LUFS / −1.3 dBTP） |
| 日本語名の台本で `all` | verify OK |
| tests/schema_negative・lint_negative・verify_negative | 26/26・12/12・5/5 |
| エラーの出方 | VOICEVOX 未起動・エンジン名の誤り・フォントの指定先なし で、それぞれ原因と直し方が出る |

Linux 側（2026/10/1、claude.ai のチャット、ブランチ claude/handoff-chapter-11-step-6-de9fd5 の 6acf1c1）：setup.sh 正常終了、schema_negative 26/26・lint_negative 12/12、opus55_slice の `all` で verify OK（983 コマ / 32.787s / −14.3 LUFS / −1.3 dBTP、kana の先頭行は `core（voicevox_core 0.17.0）`）、verify_negative 5/5、compare_legacy で opus55_full の9シーンすべて全コマ画素一致（仮の声の長さ。`--real` は未実行）。

終わりの条件はすべて満たした。

