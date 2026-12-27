"""わざと壊した台本を lint が見つけるかの確認。python3 tests/lint_negative.py

前半は既存の7型、次に canvas（DESIGN.md 5.6・6章ステップ3）、最後に table・linechart。
canvas は「声を作る前（仮の長さ）」と「描画の前の再チェック（実際の長さ）」の両方を確かめる。
"""
import copy, json, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import lint  # noqa: E402
from schema import Script  # noqa: E402

base = json.loads((ROOT / "samples/opus55_full.json").read_text(encoding="utf-8"))
S = lambda d, i: d["scenes"][i]      # 0 hook, 1 tier, 2 bars, 3 price, 4 cards, 5-7 list, 8 end
LONG = "とても長い説明文がここに入って画面の幅を大きく超えてしまうような場合を想定した文章"

# (名前, 壊し方, 期待：エラーか警告か, 期待するメッセージの一部)
CASES = [
    ("hook のタイトルが長い", lambda d: S(d, 0).update(title=["Claude Opus 5.5 Ultra Max"]), "error", "横にはみ出し"),
    ("クレジットが長い", lambda d: S(d, 1).update(credit="出典：" + LONG), "error", "横にはみ出し"),
    ("list の項目が長く字幕と重なる", lambda d: [it.update(main=LONG, note=LONG) for it in S(d, 5)["items"]],
     "error", "字幕枠と重なる"),
    ("字幕が長く本文と重なる", lambda d: S(d, 6)["lines"][0].update(text=LONG * 3), "error", "字幕枠と重なる"),
    ("end の文字が重なる", lambda d: S(d, 8)["items"][2].update(y=600), "error", "が重なる"),
    ("price の項目名が長い", lambda d: S(d, 3)["rows"][0].update(name=LONG), "error", "が重なる"),
    ("bars の見出しが長い", lambda d: S(d, 2)["rows"][0].update(label="コマンドライン作業の長いベンチマーク"),
     "error", "が重なる"),
    ("tier の名前が長い", lambda d: S(d, 1)["tiers"][0].update(name="Mythos / Fable / Opus / Sonnet"),
     "error", "枠からはみ出す"),
    ("cards の下段が長い", lambda d: S(d, 4)["items"][0].update(rest=LONG), "error", "枠からはみ出す"),
    ("price のまとめが長い", lambda d: S(d, 3)["summary"].update(lines=["典型的な作業で 約40%安くなって出力も速い"]),
     "error", "枠からはみ出す"),
    ("手動改行の直後が句読点", lambda d: S(d, 5)["items"][0].update(main="大事な情報を\n、先に書く"),
     "warn", "行頭に"),
    ("speak に英字", lambda d: S(d, 0)["lines"][1].update(speak="Claude がまとめるのだ。"), "warn", "英字"),
]

ng = 0
for name, mutate, want, key in CASES:
    d = copy.deepcopy(base); mutate(d)
    errors, warns = lint.lint(Script.model_validate(d))
    hit = [m for m in (errors if want == "error" else warns) if key in m]
    if hit:
        print(f"[OK] {name}: {hit[0]}")
    else:
        ng += 1
        print(f"[NG] {name}: 見つからない（エラー {errors[:2]} / 警告 {warns[:2]}）")
print(f"{len(CASES) - ng}/{len(CASES)} 件を検出")


# ---------- canvas ----------
import build  # noqa: E402
import draw  # noqa: E402

demo = json.loads((ROOT / "samples/canvas_demo.json").read_text(encoding="utf-8"))
LINES = [{"text": "ひとつめのセリフなのだ。", "speak": "ひとつめのセリフなのだ。"},
         {"text": "ふたつめのセリフなのだ。", "speak": "ふたつめのセリフなのだ。"}]


def canvas_script(elements, **scene):
    """見本の meta に、部品 elements だけを持つ canvas シーンを1つ付けた台本（scene で lines・num・title を変える）"""
    return {"meta": demo["meta"], "scenes": [{"type": "canvas", "lines": LINES, "elements": elements, **scene}]}


def T(id, text, x, y, cue=0, **kw):
    return {"id": id, "kind": "text", "text": text, "x": x, "y": y, "size": 48, "enter": {"cue": cue}, **kw}


def run(d, mode, durs):
    """mode: draft = 声を作る前の lint（仮の長さ）／actual = 描画の前の再チェック（実際の長さ durs）"""
    sc = Script.model_validate(d)
    if mode == "draft":
        return lint.lint(sc)
    tl, _ = build.make_timeline(durs)
    return lint.recheck(sc, tl), []


# 仮の長さ（3秒）なら別々、1つめのセリフが 1秒なら同時に出る2つの文字
SWAP_LATE = [T("a", "先に出る文字", 200, 600, exit={"cue": 0, "delay": 2.0, "to": {"opacity": 0}}),
             T("b", "後に出る文字", 200, 600, cue=1)]
SHORT = [[1.0, 3.0]]
# 前が消えてから次が出る（正常）
SWAP_OK = [T("a", "先に出る文字", 200, 600, exit={"cue": 1, "dur": 0.4, "to": {"opacity": 0}}),
           {**T("b", "後に出る文字", 200, 600), "enter": {"cue": 1, "delay": 0.4}}]
BOX = {"id": "box", "kind": "rect", "x": 100, "y": 500, "w": 300, "h": 100, "fill": "card", "enter": {"cue": 0}}
RING = {"id": "dot", "kind": "circle", "cx": 540, "cy": 800, "r": 150, "outline": "acc", "enter": {"cue": 0}}
DRAFT = [[3.0, 3.0]]
# シーンの最後（長さ − 0.3 秒）より後に落ち着く部品。セリフ2つで最後のシーンなので、仮の長さでは
# 2つめの cue 3.52秒・長さ 7.73秒（コマ単位に丸めた値）・シーンの最後 7.43秒
LATE_ENTER = [{**BOX, "enter": {"cue": 1, "delay": 5.0}}]                    # 終わり 9.02秒
LATE_MOVE = [{**BOX, "moves": [{"cue": 1, "delay": 4.0, "to": {"dy": 40}}]}]  # 終わり 8.02秒
# 仮の長さ（3秒）では間に合う（終わり 5.02秒）が、2つめのセリフが 0.5秒だと長さ 5.23秒・最後 4.93秒で間に合わない
LATE_ACTUAL = [{**BOX, "enter": {"cue": 1, "delay": 1.0}}]
SHORT_LAST = [[3.0, 0.5]]

# 字幕の先頭の「、」は字幕の折り返し（draw.wrap_sub）が描かないので、行頭に出る「」」で確かめる
SUB_HEAD = [{"text": "」から始まる字幕なのだ。", "speak": "から始まる字幕なのだ。"}, LINES[1]]
SPEAK_EN = [{"text": "Claude なのだ。", "speak": "Claude なのだ。"}, LINES[1]]

# (名前, 部品, mode, 実際の長さ, 期待：エラーか警告か, 期待するメッセージの一部[, シーンの変更])
CANVAS = [
    ("文字が横にはみ出す", [T("t", "とても長い見出しの文字", 600, 600, maxw=1080)], "draft", None, "error",
     "部品 t: 「とても長い見出しの文字」 が横にはみ出し"),
    ("四角が字幕枠と重なる", [{**BOX, "y": 1200, "h": 200}], "draft", None, "error", "部品 box: 四角 が字幕枠と重なる"),
    ("文字の重なり（仮の長さ：警告）", [T("a", "重なる文字", 200, 600), T("b", "重なる文字", 220, 610)], "draft", None,
     "warn", "「重なる文字」と「重なる文字」が重なる"),
    ("文字の重なり（実際の長さ：エラー）", [T("a", "重なる文字", 200, 600), T("b", "重なる文字", 220, 610)], "actual", DRAFT,
     "error", "「重なる文字」と「重なる文字」が重なる"),
    ("四角の枠またぎ（警告）", [BOX, T("t", "枠をまたぐ文字", 300, 520)], "draft", None, "warn", "box の枠からはみ出す"),
    ("四角の枠またぎ（エラー）", [BOX, T("t", "枠をまたぐ文字", 300, 520)], "actual", DRAFT, "error", "box の枠からはみ出す"),
    # 文字は円の外接矩形（390〜690, 650〜950）の中にあるが、右上の角が円の外に出る
    ("円周またぎ（警告）", [RING, {**T("t", "あ", 640, 700), "size": 40, "anchor": "mm"}], "draft", None, "warn",
     "dot の円周をまたぐ"),
    ("円周またぎ（エラー）", [RING, {**T("t", "あ", 640, 700), "size": 40, "anchor": "mm"}], "actual", DRAFT, "error",
     "dot の円周をまたぐ"),
    # 線（太さ 10）は y 155〜165 で収まるが、矢じり（幅は太さの3倍）が上に出る
    ("矢じりのはみ出し", [{"id": "arw", "kind": "line", "points": [[300, 160], [700, 160]], "color": "sub", "width": 10,
                          "arrow": True, "enter": {"cue": 0}}], "draft", None, "error", "部品 arw: 矢じり が縦にはみ出し"),
    ("moves のあとのはみ出し", [{**BOX, "moves": [{"cue": 1, "to": {"dx": 600}}]}], "draft", None, "error",
     "部品 box: 四角 が横にはみ出し"),
    ("count の増えきったあとのはみ出し",
     [{"id": "n", "kind": "text", "count": {"to": 123456789, "comma": True}, "x": 700, "y": 600, "size": 60,
       "enter": {"cue": 0, "dur": 1.0}}], "draft", None, "error", "部品 n: 「123,456,789」 が横にはみ出し"),
    ("cue をまたぐ動きの順番（仮の長さ：警告）",
     [{**BOX, "enter": {"cue": 0, "delay": 2.9, "dur": 0.5}, "moves": [{"cue": 1, "to": {"dy": 40}}]}], "draft", None,
     "warn", "moves[0] が前の enter の終わる前に始まる"),
    ("cue をまたぐ動きの順番（実際の長さ：エラー）",
     [{**BOX, "enter": {"cue": 0, "delay": 2.9, "dur": 0.5}, "moves": [{"cue": 1, "to": {"dy": 40}}]}], "actual", SHORT,
     "error", "moves[0] が前の enter の終わる前に始まる"),
    ("実際の長さで同時に出る2つの文字", SWAP_LATE, "actual", SHORT, "error", "部品 a と b"),
    # レビュー（Antigravity、2026-12-11）で足したもの
    ("リングのはみ出し", [{"id": "g", "kind": "ring", "cx": 900, "cy": 800, "r": 120, "width": 20, "value": 0.5,
                          "color": "acc", "enter": {"cue": 0}}], "draft", None, "error", "部品 g: リング が横にはみ出し"),
    ("部品の文字の行頭禁則", [T("t", "大事な\n、先に書く", 200, 600)], "draft", None, "warn", "部品 t: 行頭に「、」"),
    # 折り返し（draw.wrap）は句読点を行頭に置かないので、count で行頭に来うるのは prefix の先頭
    ("count の prefix の行頭禁則",
     [{"id": "n", "kind": "text", "count": {"to": 12345, "prefix": "、約", "suffix": "円"}, "x": 200, "y": 600,
       "size": 60, "enter": {"cue": 0}}], "draft", None, "warn", "部品 n: 行頭に「、」がある行「、約12345円」"),
    ("字幕の行頭禁則", [T("t", "ふつうの文字", 200, 600)], "draft", None, "warn", "行頭に「」」がある行「」から始まる",
     {"lines": SUB_HEAD}),
    ("見出しの行頭禁則", [T("t", "ふつうの文字", 200, 600)], "draft", None, "warn", "行頭に「、」がある行「、先に書く」",
     {"num": "01", "title": "大事なこと\n、先に書く"}),
    ("speak の英字", [T("t", "ふつうの文字", 200, 600)], "draft", None, "warn", "lines[0].speak に英字 ['Claude']",
     {"lines": SPEAK_EN}),
    ("シーンの最後より後に出終わる（仮の長さ：警告）", LATE_ENTER, "draft", None, "warn",
     "部品 box: enter の終わり 9.02秒 がシーンの最後（7.43秒"),
    ("シーンの最後より後に出終わる（実際の長さ：エラー）", LATE_ENTER, "actual", DRAFT, "error",
     "部品 box: enter の終わり 9.02秒 がシーンの最後"),
    ("シーンの最後より後に moves が終わる", LATE_MOVE, "actual", DRAFT, "error", "部品 box: moves[0] の終わり 8.02秒"),
    ("実際の長さでシーンの最後に間に合わない", LATE_ACTUAL, "actual", SHORT_LAST, "error",
     "部品 box: enter の終わり 5.02秒 がシーンの最後（4.93秒"),
    ("見出しと部品の文字が重なる（文の言い方）", [T("t", "見出しに重なる", 70, 250)], "actual", DRAFT, "error",
     "の見出し と t:", {"num": "01", "title": "見出し"}),
]

cng = 0
for name, els, mode, durs, want, key, *scene in CANVAS:
    errors, warns = run(canvas_script(els, **(scene[0] if scene else {})), mode, durs)
    hit = [m for m in (errors if want == "error" else warns) if key in m]
    if hit:
        print(f"[OK] canvas {name}: {hit[0]}")
    else:
        cng += 1
        print(f"[NG] canvas {name}: 見つからない（エラー {errors[:2]} / 警告 {warns[:2]}）")

# 見出しの文字が見出しの線にかかると、仮の長さでもエラー（声の長さに関係ないため）。
# いまの見出しの配置では文字の外接矩形が線にかからないので、見出しの描き方だけ差し替えて確かめる
def _fake_header(d, t, num, title):
    d.text((70, 320), title, font=draw.F(40))
    d.rectangle([70, 340, 430, 346])


_real_header, lint.header = lint.header, _fake_header
try:
    errors, warns = run(canvas_script([T("t", "ふつうの文字", 200, 600)], num="01", title="線にかかる見出し"), "draft", None)
finally:
    lint.header = _real_header
hit = [m for m in errors if "見出しの線にかかる" in m]
CANVAS_EXTRA = 1
if hit:
    print(f"[OK] canvas 見出しが線にかかる（仮の長さでもエラー）: {hit[0]}")
else:
    cng += 1
    print(f"[NG] canvas 見出しが線にかかる: 見つからない（エラー {errors[:2]} / 警告 {warns[:2]}）")

# 正常な例：エラーにも警告にもならない（警告も出ないことまで確かめる）
NORMAL = [
    ("入れ替わりで出る2つの文字（仮の長さ）", SWAP_OK, "draft", None),
    ("入れ替わりで出る2つの文字（実際の長さが短い）", SWAP_OK, "actual", [[0.6, 0.6]]),
    ("入れ替わりで出る2つの文字（実際の長さが長い）", SWAP_OK, "actual", [[6.0, 6.0]]),
    ("仮の長さでは別々の2つの文字", SWAP_LATE, "draft", None),
    ("円の内側に収まる文字", [RING, {**T("t", "円の中", 540, 800), "anchor": "mm"}], "actual", DRAFT),
    ("仮の長さではシーンの最後に間に合う", LATE_ACTUAL, "draft", None),
    ("シーンの最後の直前に落ち着く（終わり 7.42秒）", [{**BOX, "enter": {"cue": 1, "delay": 3.4}}], "actual", DRAFT),
    # exit は消える途中でシーンが終わってもよい（シーンの最後より後に始まり、長さより後に終わる）
    ("シーンの最後より後の exit", [{**BOX, "exit": {"cue": 1, "delay": 4.0, "dur": 1.0, "to": {"opacity": 0}}}],
     "actual", DRAFT),
    ("下から画面に入ってくる文字（動きの途中は調べない）",
     [{**T("t", "入ってくる", 200, 600), "enter": {"cue": 0, "from": {"dy": 1400}}}], "draft", None),
]
for name, els, mode, durs in NORMAL:
    errors, warns = run(canvas_script(els), mode, durs)
    if errors or warns:
        cng += 1
        print(f"[NG] canvas 正常 {name}: エラー {errors[:2]} / 警告 {warns[:2]}")
    else:
        print(f"[OK] canvas 正常 {name}: エラー・警告なし")


# scene の前で止まるか（build.py scene を実際に呼ぶ。声の合成は仮の manifest と durations で代わりにする）
def scene_stops(elements, durs):
    tmp = Path(tempfile.mkdtemp())
    path = tmp / "_lint_negative_tmp.json"
    path.write_text(json.dumps(canvas_script(elements), ensure_ascii=False), encoding="utf-8")
    job = build.Job(str(path))
    try:
        job.voice.mkdir(parents=True, exist_ok=True)
        (job.voice / "manifest.json").write_text(json.dumps(job.manifest(), ensure_ascii=False), encoding="utf-8")
        (job.voice / "durations.json").write_text(json.dumps(durs))
        r = subprocess.run([sys.executable, str(ROOT / "build.py"), "scene", str(path), "0"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        return r.returncode != 0 and not (job.dir / "seg_0.mp4").exists(), (r.stdout + r.stderr).strip()
    finally:
        shutil.rmtree(job.dir, ignore_errors=True)
        shutil.rmtree(tmp, ignore_errors=True)


STOPS = [("同時に出る2つの文字", SWAP_LATE, SHORT, "部品 a と b"),
         ("シーンの最後に間に合わない部品", LATE_ACTUAL, SHORT_LAST, "部品 box: enter の終わり")]
for name, els, durs, key in STOPS:
    ok, out = scene_stops(els, durs)
    if ok and "描画前の再チェック" in out and key in out:
        print(f"[OK] canvas scene の前で止まる（{name}）: {out.splitlines()[-1]}")
    else:
        cng += 1
        print(f"[NG] canvas scene の前で止まらない（{name}）: {out[-300:]}")

total = len(CANVAS) + CANVAS_EXTRA + len(NORMAL) + len(STOPS)
print(f"canvas: {total - cng}/{total} 件が期待どおり")


# ---------- table・linechart（docs/table-linechart-design.md 6章） ----------
charts_base = json.loads((ROOT / "samples/charts_demo.json").read_text(encoding="utf-8"))
TWO = ["一行目\n二行目"] * 3
YEARS = lambda ys: [f"{y}年" for y in ys]


def one(k, **kw):
    """見本の k 番目のシーンだけの台本（kw で中身を変える）"""
    return {"meta": charts_base["meta"], "scenes": [{**copy.deepcopy(charts_base["scenes"][k]), **kw}]}


def chart(x, *values, **kw):
    """セリフ2つ、線は values の本数だけの折れ線"""
    ser = [{"name": f"線{i}", "color": c, "values": v, "cue": 0} for i, (c, v) in enumerate(zip(("acc", "blue", "warn"), values))]
    return one(4, x=x, series=ser, **{"unit": "円", "zero": True, **kw})


LONG_CELL = one(0)
LONG_CELL["scenes"][0]["rows"][2]["cells"][1] = "1か月前に連絡"
TALL = one(1)
for r in TALL["scenes"][0]["rows"]:
    r["cells"] = TWO
FOUR_SUBS = one(1)
FOUR_SUBS["scenes"][0]["lines"][0]["text"] = "とても長い字幕が四行になる場合を確かめるための文章なのだ" * 3

# (名前, 台本, エラー文の一部。None なら正常＝エラーも警告もない)
CHARTS = [
    ("セルが列に入らない", LONG_CELL, "rows[2].cells[1]「1か月前に連絡」が列に入らない（1行の目安は全角5文字）"),
    ("項目名が列に入らない", one(0, rows=[{"label": "とても長い項目の名前", "cells": ["a", "b", "c"], "cue": 0}] * 2),
     "rows[0].label「とても長い項目の名前」が列に入らない"),
    ("列の見出しが入らない", one(0, columns=[{"name": "無料"}, {"name": "とても長い見出し"}, {"name": "上位"}]),
     "columns[1].name「とても長い見出し」が列に入らない"),
    ("表が縦に入らない", TALL, "表が縦に"),
    ("字幕が4行になって表と重なる", FOUR_SUBS, "字幕枠と重なる"),
    ("数字が長くグラフの幅が足りない", chart(["1月", "2月"], [0, 1234567]), "グラフの幅が足りない"),
    ("数字が極端に長い", chart(["1月", "2月"], [-99999999999.25, 99999999999.25]), "グラフの幅が足りない"),
    ("横軸の文字が長すぎる", chart(["とても長い横軸の文字その一です。まだ続きます", "とても長い横軸の文字その二です。まだ続きます"], [1, 2]), "横軸の両端の文字が長く"),
    ("横軸の年の間隔が違う", chart(YEARS([2000, 2010, 2015]), [1, 2, 3]), "年の間隔がそろっていない"),
    ("横軸の年が逆順", chart(YEARS([2020, 2019, 2018]), [1, 2, 3]), "古い順に並んでいない"),
    ("横軸に同じ年が続く", chart(YEARS([2020, 2020, 2020]), [1, 2, 3]), "古い順に並んでいない"),
    ("2本の線の値が全部同じ", chart(["1月", "2月"], [1, 2], [1, 2]), "「線0」と「線1」の値が全部同じ"),
    ("表に絵文字", one(0, rows=[{"label": "項目", "cells": ["✅", "○", "×"], "cue": 0}] * 2), "フォントにない文字 ✅"),
    ("凡例が横にはみ出す", one(2, series=[{**s, "name": "とても長いサービスの名前です"} for s in charts_base["scenes"][2]["series"]]),
     "横にはみ出し"),
    ("正常：年の間隔が5年ずつ", chart(YEARS([2000, 2005, 2010]), [1, 2, 3]), None),
    ("正常：抜けた年を null にする", chart(YEARS([2000, 2005, 2010, 2015]), [1, None, 2, 3]), None),
    ("正常：全部 0", chart(["1月", "2月"], [0, 0]), None),
    ("正常：途中から始める軸で全部同じ値", chart(["1月", "2月"], [5, 5], zero=False), None),
    ("正常：近い値が3つ", chart(["1月", "2月"], [10, 50], [20, 50], [30, 50.5]), None),
    ("正常：0 まで下がって途中で終わる線", chart(["1月", "2月", "3月", "4月"], [1, 2, 3, 4], [4, 2, 0, None]), None),
    ("正常：最後の1つ前で終わる線", chart(list("abcdefghijkl"), [-50.5] * 12, [12.5] * 11 + [None]), None),
    ("正常：右端が 0 で、単位と横軸の文字の背が高い", chart(["2024年度", "2025年度", "2026年度"], [3, 2, 0], unit="億円"), None),
    ("正常：横軸の最初の文字が長い", chart(["第1四半期", "第2四半期", "第3四半期"], [1, 2, 3]), None),
    ("正常：横軸の最後の文字が長く、数字が短い", chart(["第1四半期", "第2四半期", "第3四半期"], [1, 2, 3], unit=None), None),
    ("正常：2点目が最大で終わる線", chart(list("abcdefgh"), [10, 100] + [None] * 6, [5] * 8, unit="万人"), None),
    ("正常：同じ所で終わる近い値", chart(list("abcd"), [1, 3, 4.9, None], [2, 4, 5, None]), None),
    ("正常：○×△✓", one(0, rows=[{"label": "項目", "cells": ["○", "×", "△"], "cue": 0}, {"label": "項目", "cells": ["✓", None, "◎"], "cue": 0}]), None),
    ("正常：単位と注記なし", chart(["1月", "2月"], [1, 2], unit=None, note=None), None),
]
hng = 0
for name, d, key in CHARTS + [(f"正常：見本 {k}", one(k), None) for k in range(5)]:
    errors, warns = lint.lint(Script.model_validate(d))
    hit = [m for m in errors if key and key in m]
    if hit or (key is None and not errors and not warns):
        print(f"[OK] charts {name}: {hit[0] if hit else 'エラー・警告なし'}")
    else:
        hng += 1
        print(f"[NG] charts {name}: エラー {errors[:3]} / 警告 {warns[:2]}")
# 実際の声が短く、最後の行や線がシーンの最後までに出そろわない（6行を 0.6 秒ずつずらす。セリフ1つ 1.5 秒）
SLOW = one(0, rows=[{"label": "項目", "cells": ["a", "b", "c"], "cue": 0, "delay": 0.6 * i} for i in range(6)])
SLOW["scenes"][0]["lines"] = SLOW["scenes"][0]["lines"][:1]
SLOW["scenes"][0].pop("note", None)
SLOW_LINE = chart(["1月", "2月"], [1, 2], note=None)
SLOW_LINE["scenes"][0]["lines"] = SLOW_LINE["scenes"][0]["lines"][:1]
SLOW_LINE["scenes"][0]["series"][0]["delay"] = 1.5
LATE = [
    ("行が出そろわない（実際の長さ：エラー）", SLOW, "actual", [[1.5]], "error", "rows[5] が出そろうのは"),
    ("行が間に合う（3秒）", SLOW, "actual", [[3.0]], None, None),
    ("線が出そろわない（実際の長さ：エラー）", SLOW_LINE, "actual", [[1.5]], "error", "series[0]「線0」 が出そろうのは"),
    ("線が間に合う（3秒）", SLOW_LINE, "actual", [[3.0]], None, None),
    ("行が出そろわない（仮の長さ：警告）", one(0, lines=SLOW["scenes"][0]["lines"], note=None,
        rows=[{"label": "項目", "cells": ["a", "b", "c"], "cue": 0, "delay": 5.0 * i} for i in range(2)]), "draft", None, "warn", "rows[1] が出そろうのは"),
]
for name, d, mode, durs, kind, key in LATE:
    errors, warns = run(d, mode, durs)
    got = {"error": errors, "warn": warns}
    if (not errors and not warns) if kind is None else (any(key in m for m in got[kind]) and (kind == "error" or not errors)):
        print(f"[OK] charts {name}: {got[kind][0] if kind else 'エラー・警告なし'}")
    else:
        hng += 1
        print(f"[NG] charts {name}: エラー {errors[:3]} / 警告 {warns[:2]}")
total = len(CHARTS) + 5 + len(LATE)
print(f"charts: {total - hng}/{total} 件が期待どおり")
sys.exit(1 if ng or cng or hng else 0)
