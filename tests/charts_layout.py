"""table・linechart の配置の計算（charts.py）が docs/table-linechart-design.md どおりかの確認。python3 tests/charts_layout.py

描いた結果は、描画の受け口を記録係（lint.Recorder）に差し替えて調べる。フォントが要る（声は使わない）。
"""
import copy, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import charts  # noqa: E402
import lint  # noqa: E402
from schema import Script, decimals_of  # noqa: E402

base = json.loads((ROOT / "samples/charts_demo.json").read_text(encoding="utf-8"))
results = []


def check(name, got, want):
    ok = got == want
    results.append(ok)
    print(f"[{'OK' if ok else 'NG'}] {name}: {got}" + ("" if ok else f"（期待 {want}）"))


def scene(k, **kw):
    return Script.model_validate({"meta": base["meta"], "scenes": [{**copy.deepcopy(base["scenes"][k]), **kw}]}).scenes[0]


def chart(x, *values, zero=True, unit="円"):
    ser = [{"name": f"線{i}", "color": c, "values": v, "cue": 0} for i, (c, v) in enumerate(zip(("acc", "blue", "warn"), values))]
    return scene(4, x=x, series=ser, zero=zero, unit=unit)


def drawn(sc, t, cues=(0.0, 10.0, 20.0)):
    r = lint.Recorder()
    {"table": charts.table, "linechart": charts.linechart}[sc.type](r, t, sc, list(cues), "出典")
    return r.items


def data_lines(items):
    """目盛線（横いっぱいの水平線）と凡例を除いた、線の1区間ごとの (左端, 右端)"""
    return [(round(b[0]), round(b[2])) for kind, b, *_ in items
            if kind == "line" and b[1] > 430 and not (b[2] - b[0] > 400 and b[3] - b[1] < 4)]


# ---------- 目盛と数字 ----------
def T(lo, hi):
    tv, dec = charts.ticks(lo, hi)
    return [charts.fmt(v, dec) for v in tv]


check("目盛 0〜82", T(0, 82), ["0", "20", "40", "60", "80", "100"])
check("目盛 負の値をまたぐ", T(-12.5, 33), ["−20", "0", "20", "40"])
check("目盛 1未満", T(0, 0.3), ["0.0", "0.1", "0.2", "0.3"])
check("目盛 2.5 きざみ", T(0, 12.3), ["0.0", "2.5", "5.0", "7.5", "10.0", "12.5"])
check("目盛 途中から", T(96.2, 98.4), ["96.0", "96.5", "97.0", "97.5", "98.0", "98.5"])
check("目盛 大きい値", T(0, 1234567), ["0", "250,000", "500,000", "750,000", "1,000,000", "1,250,000"])
bad = [(lo, hi) for lo, hi in [(a, a + s * 10.0 ** e) for e in range(-2, 12) for s in (1, 1.7, 3.3, 9.9) for a in (0, -7, 123.45)]
       for tv in [charts.ticks(lo, hi)[0]] if not (2 <= len(tv) <= 6 and tv[0] <= lo + (hi - lo) * 1e-6 and tv[-1] >= hi - (hi - lo) * 1e-6)]
check("目盛は必ず2〜6本で、値の範囲を含む（168通り）", bad, [])

check("数字 桁区切り", charts.fmt(1234567, 0), "1,234,567")
check("数字 負の符号", charts.fmt(-1200.5, 1), "−1,200.5")
check("数字 −0 を出さない", [charts.fmt(-0.0, 0), charts.fmt(-0.04, 1)], ["0", "0.0"])
check("小数の桁数", [decimals_of(v) for v in (82.0, 66.4, 0.25, -3.5, 1e11)], [0, 1, 2, 1, 0])
check("桁は一番多い値にそろえる", [ln.end for ln in charts.chart_layout(chart(["a", "b"], [1, 33], [2, 31.5])).lines], ["33.0円", "31.5円"])

# ---------- 縦軸 ----------
ax = lambda *v, **kw: (lambda L: ([x[1] for x in L.ticks][:: len(L.ticks) - 1], L.cut))(charts.chart_layout(chart(["a", "b"], *v, **kw)))
check("軸は 0 から（注記なし）", ax([96, 98]), (["0", "100"], False))
check("zero=false なら途中から（注記あり）", ax([96, 98], zero=False), (["96.0", "98.0"], True))
check("負の値だけでも 0 を含む", ax([-3, -1]), (["−3", "0"], False))
check("負の値だけで zero=false なら注記あり", ax([-98, -96], zero=False), (["−98.0", "−96.0"], True))
check("zero=false でも 0 をまたぐなら注記なし", ax([-3, 4], zero=False), (["−4", "4"], False))
check("zero=false で全部同じ 0.5 でも、負の目盛を出さない", ax([0.5, 0.5], zero=False), (["0.0", "1.5"], False))
check("全部 0", ax([0, 0]), (["0.0", "1.0"], False))
check("zero=false で全部同じ値", ax([5, 5], zero=False), (["4.0", "6.0"], True))
texts = lambda sc: [it[2] for it in drawn(sc, 1e4)]
check("注記は途中から始めたときだけ出る", [charts.CUT_NOTE in texts(chart(["a", "b"], [96, 98], zero=z)) for z in (True, False)], [False, True])

# ---------- 線 ----------
SIX = list("abcdef")
L = charts.chart_layout(chart(SIX, [1, 2, None, 4, None, 6]))
xs = [round(x) for x in L.xs]
segs = data_lines(drawn(chart(SIX, [1, 2, None, 4, None, 6]), 1e4))
check("null で線が切れる（つながるのは a-b だけ）", [(abs(a - xs[0]) < 6, abs(b - xs[1]) < 6) for a, b in segs], [(True, True)])
dots = lambda sc, t: sum(it[0] == "ellipse" for it in drawn(sc, t)) // 2       # 1点につき、抜きと点の2つの円
check("孤立した点も描く", dots(chart(SIX, [1, 2, None, 4, None, 6]), 1e4), 4)
grow = chart(SIX, [1, 2, 3, 4, 5, 6])
check("線は出る前・途中・後で点が増える", [dots(grow, t) for t in (0.1, 0.45, 5.0)], [0, 3, 6])
check("伸びている途中で、線の端が次の点を越えない", max(b for _, b in data_lines(drawn(grow, 0.45))) < xs[3] + 6, True)
reach = max(b for _, b in data_lines(drawn(grow, 0.45)))
check("伸びている途中の線の端は、点と点の間にある", xs[2] + 12 < reach < xs[3] - 12, True)

ends = lambda *v: [ln.label_y for ln in charts.chart_layout(chart(["a", "b"], *v)).lines]
ys = sorted(ends([10, 50], [20, 50], [30, 50.5]))
check("近い値の数字は 54 以上離れる", all(b - a >= charts.END_GAP - 1e-6 for a, b in zip(ys, ys[1:])), True)
ys = ends([10, 0], [20, 0], [30, 1])
check("下端に集まっても、グラフの下にはみ出さない", (max(ys) <= charts.P_BOTTOM, sorted(ys)[0] > charts.P_TOP), (True, True))
check("離れていればずらさない", ends([10, 0], [20, 100]), [1090.0, 490.0])

# ---------- 途中で終わる線の数字 ----------
def mid(values, other=(1, 2, 3, 100)):
    L = charts.chart_layout(chart(list("abcd"), list(other), values))
    x, y, anchor, _ = L.lines[1].mid
    return anchor, y - L.lines[1].last[1]


def boxes(sc):
    """途中で終わる線の数字の範囲と、全部の線の1区間ごとの両端"""
    L = charts.chart_layout(sc)
    its = {it[2]: it[1] for it in drawn(sc, 1e4) if it[0] == "text"}
    return [its[ln.end] for ln in L.lines if ln.mid], [(p, q) for ln in L.lines for p, q in zip(ln.pts, ln.pts[1:]) if p and q]


def touches(box, p, q):
    """線分を細かく刻んで、箱の中を通るか（charts.py とは別のやり方で確かめる）"""
    return any(box[0] < p[0] + (q[0] - p[0]) * k / 200 < box[2] and box[1] < p[1] + (q[1] - p[1]) * k / 200 < box[3] for k in range(201))


check("上がって終わる：点の上", mid([10, 50, 90, None]), ("mb", -22))
check("下がって終わる：点の下", mid([90, 50, 40, None]), ("mt", 22))
check("0 まで下がる：横軸の文字を避けて右", mid([90, 50, 0, None], (60, 70, 80, 100)), ("lb", -14))
check("近くが空いていなければ、離して引き出し線", charts.chart_layout(chart(list("abcd"), [1, 2, 3, 100], [90, 50, 0, None])).lines[1].mid[3] is not None, True)
CROWD = chart(list("abcdefgh"), [10, 20, 30, 40, 50, 60, 70, 80], [80, 70, 60, 50, 40, None, None, None], [30, 32, 34, 36, 38, 38, 37, 36])
bs, segs = boxes(CROWD)
check("途中で終わる線の数字が、ほかの線にかからない", (len(bs), any(touches(b, p, q) for b in bs for p, q in segs)), (1, False))
bs, _ = boxes(chart(list("abcd"), [1, 2, 3, 6], [1, 3, 4.9, None], [2, 4, 5, None]))
check("同じ所で終わる2本の数字が重ならない", (len(bs), lint._overlap(*bs)), (2, False))

# ---------- 描いた中身（取り違えると、間違った動画になる所） ----------
class Colors(lint.Recorder):
    """色も覚える記録係。seen = (種類, 文字, 色)"""
    def __init__(self):
        super().__init__()
        self.seen = []

    def text(self, xy, text, fill=None, **kw):
        super().text(xy, text, **kw); self.seen.append(("text", text, fill))

    def line(self, xy, fill=None, width=0, **kw):
        super().line(xy, width=width); self.seen.append((f"line{width}", None, fill))


def seen(sc, t=1e4, cues=(0.0, 10.0, 20.0)):
    c = Colors()
    {"table": charts.table, "linechart": charts.linechart}[sc.type](c, t, sc, list(cues), "出典")
    return c


THREE = chart(["1月", "2月", "3月"], [10, 20, 30], [30, 25, 5], [15, 50, None])
c = seen(THREE)
want = [charts.PALETTE[k] for k in ("acc", "blue", "warn")]
check("凡例の色が線の色と同じ順", [f for k, _, f in c.seen if k == "line8"] == want, True)
check("線の色（主役の acc は最後＝一番手前）", list(dict.fromkeys(f for k, _, f in c.seen if k == "line7")) == [want[1], want[2], want[0]], True)
tx = lambda sc, **kw: [(it[2], it[1]) for it in seen(sc, **kw).items if it[0] == "text"]
check("横軸の文字が左から x の順", [t for t, _ in sorted(((t, b) for t, b in tx(THREE) if t in THREE.x), key=lambda p: p[1][0])], ["1月", "2月", "3月"])
check("終わりの数字が線の数だけ出る", [t for t, _ in tx(THREE) if t in ("30円", "5円", "50円")], ["5円", "50円", "30円"])
check("単位と台本の注記が出る", [w in [t for t, _ in tx(sc)] for sc, w in [(THREE, "（円）"), (scene(4), scene(4).note.text)]], [True, True])
mean = lambda b: (b[0] + b[2]) / 2
by = dict(tx(THREE))
check("右端の数字は、大きい値ほど上", by["30円"][1] < by["5円"][1], True)
lead = lambda sc: sum(k == "line3" and f in charts.PALETTE.values() and f != charts.SUB for k, _, f in seen(sc).seen)
check("ずらした数字・離した数字には引き出し線が付く", [lead(sc) for sc in (
    chart(["a", "b"], [1, 50], [2, 50.5]), chart(list("abcd"), [1, 2, 3, 100], [90, 50, 0, None]), chart(["a", "b"], [1, 50], [2, 10]))], [1, 1, 0])
later = scene(4, x=["1月", "2月"], series=[{"name": "線", "color": "acc", "values": [1, 2], "cue": 0, "delay": 3}])
check("線は delay のぶん遅れる", [dots(later, t) for t in (2.5, 5.5)], [0, 2])
late_note = scene(4, zero=False, note={"text": "※台本の注記", "cue": 1})
check("自動の注記は、台本の注記を待たない", [[any(x == w and f != charts.BG for _, x, f in seen(late_note, t).seen) for w in (charts.CUT_NOTE, "※台本の注記")] for t in (5.0, 1e4)],
      [[True, False], [True, True]])
grid = scene(0, columns=[{"name": "甲"}, {"name": "乙", "highlight": True}, {"name": "丙"}],
             rows=[{"label": "一", "cells": ["a", "b", "c"], "cue": 0}, {"label": "二", "cells": ["d", "e", "f"], "cue": 0, "delay": 4}])
by = {t: b for t, b in tx(grid)}
check("セルが自分の列の見出しの下にある", [abs(mean(by[h]) - mean(by[x])) < 3 for h, xs2 in (("甲", "ad"), ("乙", "be"), ("丙", "cf")) for x in xs2], [True] * 6)
check("列は左から順", mean(by["一"]) < mean(by["甲"]) < mean(by["乙"]) < mean(by["丙"]), True)
check("セルが自分の行にある", [abs(by[l][3] - by[x][3]) < 60 for l, xs2 in (("一", "abc"), ("二", "def")) for x in xs2], [True] * 6)
check("行は delay のぶん遅れる", ["二" in dict(tx(grid, t=t)) for t in (3.5, 5.0)], [False, True])
check("目立たせる列だけオレンジ", [t for k, t, f in seen(grid).seen if k == "text" and f == charts.ACC and t in "甲乙丙abcdef"], ["乙", "b", "e"])

# ---------- 横軸の間引き ----------
shown = lambda x: [x[i] for i in charts.chart_layout(chart(x, [1] * len(x))).shown]
check("重ならなければ全部出す", shown(SIX), SIX)
check("年12個は1つおき（最後は必ず出す）", shown([f"{y}年" for y in range(2015, 2027)]), [f"{y}年" for y in range(2016, 2027, 2)])

# ---------- 表 ----------
rows = lambda n, cell: [{"label": "四文字だ", "cells": [cell] * 3, "cue": 0} for _ in range(n)]
fit = lambda n, cell: (lambda L: (L.size, not L.misfit and not L.over))(charts.table_layout(scene(1, rows=rows(n, cell))))
check("6行・1行ずつなら 48", fit(6, "あいう"), (48, True))
check("5行・2行ずつなら 34", fit(5, "あいう\nえお"), (34, True))
check("6行・2行ずつは入らない", fit(6, "あいう\nえお"), (34, False))
check("5文字は小さくして入れる", fit(3, "あいうえお")[1], True)
check("6文字は入らない", fit(3, "あいうえおか")[1], False)
L = charts.table_layout(scene(1))
check("表は 1170 までに収まる", charts.TOP + L.head + sum(L.rows) <= charts.BOTTOM - charts.NOTE_H + 1e-6, True)
check("null は「—」", texts(scene(1)).count("—"), 1)
sc = scene(0)
check("行は cue の時刻に出る", ["使える回数" in [it[2] for it in drawn(sc, t)] for t in (9.9, 10.6)], [False, True])
check("目立たせる列の地は、出した行の分だけ", [sum(it[0] == "rect" for it in drawn(sc, t)) - 1 for t in (5.0, 1e4)], [2, 6])

print(f"{sum(results)}/{len(results)} 件が期待どおり")
sys.exit(0 if all(results) else 1)
