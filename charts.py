"""table（表）と linechart（折れ線グラフ）の配置の計算と描画（docs/table-linechart-design.md）

table_layout() / chart_layout() … 台本の中身から位置と大きさを決める（描かない）
problems()                      … 配置に入りきらない所などの一覧。lint が呼ぶ
table() / linechart()           … scenes.RENDERERS に登録する描画。配置の結果から描く

罫線・目盛線は四角ではなく線（d.line）で描く。四角にすると、lint が近くの文字を「枠をまたぐ」と判定するため。
"""
import math
import re
from types import SimpleNamespace

from draw import (X0, X1, BG, FG, SUB, ACC, GRAY, CARD, PALETTE, F, ease, mix, appear, para, header, credit)
from schema import decimals_of

TOP, BOTTOM = 390, 1220          # 中身を置く範囲。字幕が3行のときの枠の上端（1234）より上で終える
NOTE_Y, NOTE_H = 1180, 50        # 注記の位置と、注記があるときに表の下に空ける高さ
RULE = (58, 57, 53)              # 罫線・目盛線（背景から一段だけ明るい灰）
CUT_NOTE = "※縦軸は0から始まっていません"

_last = {}


def _once(calc, sc):
    """シーン sc の配置を1回だけ計算して使い回す（毎コマやり直すと遅いため）。覚えるのは最後のシーンだけ"""
    hit = _last.get(calc)
    if hit is None or hit[0] is not sc:
        hit = _last[calc] = (sc, calc(sc))
    return hit[1]


def _at(c, x):
    """要素 x を出す時刻（scenes.at と同じ）"""
    return c[x.cue] + x.delay


def _w(s, size, bold=True):
    """一番長い行の幅（\\n の手動改行を見る）"""
    return max(F(size, bold).getlength(p) for p in s.split("\n"))


def _nlines(s):
    return s.count("\n") + 1


def _note(d, t, sc, c, x=X0):
    if sc.note:
        para(d, x, NOTE_Y, sc.note.text, 26, SUB, appear(t, _at(c, sc.note)), False, maxw=2000)


# ---------- 表 ----------
SIZES = (48, 44, 40, 36, 34)     # 文字の大きさ。大きいほうから試す。34 はスマホ（幅 390pt）で約12pt
HEAD_SIZE = 40                   # 列の見出しの最大
PAD_X, PAD_Y = 16, 24            # セルの中の余白（片側）
ROW_EXTRA = 44                   # 縦に余ったとき、1行あたり広げてよい高さ
LABEL_W = (180, 330)             # 左端の項目の列の幅（最小・最大）


def table_layout(sc):
    """全部の文字が入る一番大きい文字の大きさを選ぶ。どれでも入らなければ最小の大きさのまま、入らない所を misfit に入れる"""
    bottom = BOTTOM - (NOTE_H if sc.note else 0)
    grid = [[r.label] + ["—" if x is None else x for x in r.cells] for r in sc.rows]
    for size in SIZES:
        hsize = min(size, HEAD_SIZE)
        lw = min(max(max(_w(g[0], size) for g in grid) + PAD_X * 2, LABEL_W[0]), LABEL_W[1])
        cw = (X1 - X0 - lw) / len(sc.columns)
        misfit = [(i, j) for i, g in enumerate(grid) for j, s in enumerate(g)
                  if _w(s, size) > (lw if j == 0 else cw) - PAD_X * 2]                 # (行, 列)。列 0 は項目名
        misfit += [(None, j) for j, col in enumerate(sc.columns) if _w(col.name, hsize) > cw - PAD_X * 2]   # 列の見出し
        head = max(_nlines(col.name) for col in sc.columns) * int(hsize * 1.35) + PAD_Y
        rows = [max(map(_nlines, g)) * int(size * 1.35) + PAD_Y * 2 for g in grid]
        spare = bottom - TOP - head - sum(rows)
        if not misfit and spare >= 0:
            break
    add = min(max(spare, 0) / len(rows), ROW_EXTRA)
    return SimpleNamespace(size=size, hsize=hsize, label_w=lw, col_w=cw, head=head, rows=[h + add for h in rows],
                           misfit=misfit, over=max(0, -spare))


def _block(d, x, yc, s, size, color, a, anchor):
    """1〜2行の文字を、かたまりの真ん中が yc に来るように描く"""
    ls, lh = s.split("\n"), int(size * 1.35)
    for k, l in enumerate(ls):
        d.text((x, yc + (k - (len(ls) - 1) / 2) * lh + (1 - a) * 30), l, font=F(size), fill=color, anchor=anchor + "m")


def table(d, t, sc, c, cr):
    header(d, t, sc.num, sc.title)
    L = _once(table_layout, sc)
    a0 = appear(t, 0.3)
    xs = [X0 + L.label_w + L.col_w * j for j in range(len(sc.columns))]
    y = TOP + L.head
    for x, col in zip(xs, sc.columns):
        if col.highlight:
            d.rectangle([x, TOP, x + L.col_w, y], fill=mix(CARD, a0))
        _block(d, x + L.col_w / 2, TOP + L.head / 2, col.name, L.hsize, mix(ACC if col.highlight else SUB, a0), a0, "m")
    d.line([(X0, y), (X1, y)], fill=mix(SUB, a0), width=3)
    for r, h in zip(sc.rows, L.rows):
        a = appear(t, _at(c, r))
        if a > 0:
            _block(d, X0 + PAD_X, y + h / 2, r.label, L.size, mix(SUB, a), a, "l")
            for x, col, s in zip(xs, sc.columns, r.cells):
                bg = BG
                if col.highlight:                    # 地は行と一緒に出す（先に全部塗ると、まだ出していない行の数が分かる）
                    bg = mix(CARD, a)
                    d.rectangle([x, y + 2, x + L.col_w, y + h - 1], fill=bg)
                fg = GRAY if s is None else ACC if col.highlight else FG
                fill = tuple(int(bg[i] + (fg[i] - bg[i]) * a) for i in range(3))
                _block(d, x + L.col_w / 2, y + h / 2, "—" if s is None else s, L.size, fill, a, "m")
            d.line([(X0, y + h), (X1, y + h)], fill=mix(RULE, a), width=2)
        y += h
    _note(d, t, sc, c)
    credit(d, cr)


def table_problems(sc):
    L = _once(table_layout, sc)
    out = []
    for i, j in L.misfit:
        if i is None:
            where, s, w, size = f"columns[{j}].name", sc.columns[j].name, L.col_w, L.hsize
        elif j == 0:
            where, s, w, size = f"rows[{i}].label", sc.rows[i].label, L.label_w, L.size
        else:
            where, s, w, size = f"rows[{i}].cells[{j - 1}]", sc.rows[i].cells[j - 1], L.col_w, L.size
        shown = s.replace("\n", "⏎")
        out.append(f"{where}「{shown}」が列に入らない（1行の目安は全角{int((w - PAD_X * 2) // size)}文字）。"
                   "\\n で2行に分けるか短くする")
    if L.over:
        out.append(f"表が縦に {math.ceil(L.over)} はみ出す。行を減らすか、2行のセルを1行にする")
    return out


# ---------- 折れ線 ----------
P_TOP, P_BOTTOM = 490, 1090      # グラフの上端・下端
LEGEND_Y, UNIT_Y, XLABEL_Y = 380, 432, 1106
MIN_PLOT_W = 450                 # グラフの横幅の下限。これより狭ければ単位を変えてもらう
END_SIZE, END_GAP = 44, 54       # 終わりの数字の大きさと、縦の間隔の下限
MID_SIZE = 36                    # 途中で終わる線の数字の大きさ
LINE_W = 7
DRAW_DELAY, DRAW_DUR = 0.2, 1.5  # 線は cue の 0.2 秒後（bars と同じ）から 1.5 秒で伸びる
YEAR = re.compile(r"([0-9]{4})(?:年度?)?")


def fmt(v, dec):
    """3桁ごとの「,」と小数の桁をそろえた文字。負の符号は「−」、「−0」は出さない"""
    s = f"{abs(v):,.{dec}f}"
    return "−" + s if v < 0 and any(ch in "123456789" for ch in s) else s


def ticks(lo, hi):
    """切りのよい目盛（間隔は 1・2・2.5・5 × 10のべき乗、間は5つまで）と、その小数の桁数。lo < hi"""
    e = math.floor(math.log10(hi - lo)) - 1
    while True:
        for m in (1, 2, 2.5, 5):
            step = m * 10.0 ** e
            a, b = math.floor(lo / step + 1e-9), math.ceil(hi / step - 1e-9)
            if b - a <= 5:
                return [i * step for i in range(a, b + 1)], max(0, (1 if m == 2.5 else 0) - e)
        e += 1


def spread(ys, gap, bottom):
    """ys の並び順を変えずに、間が gap 以上・bottom 以下になるようにずらした位置"""
    order = sorted(range(len(ys)), key=lambda i: ys[i])
    out = list(ys)
    for a, b in zip(order, order[1:]):
        out[b] = max(out[b], out[a] + gap)
    limit = bottom
    for i in reversed(order):
        out[i] = min(out[i], limit)
        limit = out[i] - gap
    return out


def chart_layout(sc):
    vals = [v for s in sc.series for v in s.values if v is not None]
    lo, hi = min(vals), max(vals)
    if sc.zero:
        lo, hi = min(lo, 0.0), max(hi, 0.0)
    if lo == hi:                                     # 全部 0、または途中から始める軸で全部同じ値
        lo, hi = (0.0, 1.0) if sc.zero else (lo - 1, hi + 1)
    tv, tdec = ticks(lo, hi)
    dec, unit = max(decimals_of(v) for v in vals), sc.unit or ""
    ends = [fmt(next(v for v in reversed(s.values) if v is not None), dec) + unit for s in sc.series]
    px0 = X0 + max(_w(fmt(v, tdec), 28, False) for v in tv) + 34     # 左は目盛の文字
    px1 = X1 - max(_w(e, END_SIZE) for e in ends) - 30               # 右は終わりの数字
    n = len(sc.x)
    gap = max(px1 - px0, 1) / (n - 1)
    xs = [px0 + gap * i for i in range(n)]
    ys = lambda v: P_BOTTOM - (v - tv[0]) / (tv[-1] - tv[0]) * (P_BOTTOM - P_TOP)
    # 横軸の文字が重なるときは1つおき・2つおきに間引く（最後の文字は必ず出す）
    every = max(1, math.ceil((max(_w(s, 28, False) for s in sc.x) + 14) / gap))
    lines, right = [], []
    for k, s in enumerate(sc.series):
        pts = [None if v is None else (xs[i], ys(v)) for i, v in enumerate(s.values)]
        last = max(i for i, p in enumerate(pts) if p)
        lines.append(SimpleNamespace(pts=pts, first=next(p for p in pts if p), last=pts[last], end=ends[k], label_y=None))
        if last == n - 1:
            right.append(lines[-1])
    for ln, y in zip(right, spread([ln.last[1] for ln in right], END_GAP, P_BOTTOM)):
        ln.label_y = y                               # 右端まで届く線だけ、グラフの右に数字を出す
    return SimpleNamespace(ticks=[(v, fmt(v, tdec), ys(v)) for v in tv], px0=px0, px1=px1, xs=xs,
                           shown=[i for i in range(n) if (n - 1 - i) % every == 0], lines=lines,
                           cut=not tv[0] <= 0 <= tv[-1])


def _mid_label(L, ln):
    """グラフの途中で終わる線の数字の位置と anchor。自分の線に重ならない側に置く"""
    (x, y), w = ln.last, _w(ln.end, MID_SIZE)
    before = [p for p in ln.pts[:ln.pts.index(ln.last)] if p]
    if before[-1][1] >= y:                           # 上がって（または平らに）終わる：点の上
        pos, anchor = y - 22, "mb"
    elif y + 22 + MID_SIZE * 1.2 <= P_BOTTOM:        # 下がって終わる：点の下
        pos, anchor = y + 22, "mt"
    else:                                            # 下に余地がない：右上
        return min(x + 16, L.px1 + 14 - w), y - 14, "lb"
    return min(max(x, L.px0 - 14 + w / 2), L.px1 + 14 - w / 2), pos, anchor


def linechart(d, t, sc, c, cr):
    header(d, t, sc.num, sc.title)
    L = _once(chart_layout, sc)
    a0 = appear(t, 0.3)
    x = X0
    for s in sc.series:                              # 凡例（線が1本でも名前を出す）
        d.line([(x, LEGEND_Y + 21), (x + 34, LEGEND_Y + 21)], fill=mix(PALETTE[s.color], a0), width=8)
        d.text((x + 46, LEGEND_Y), s.name, font=F(32, False), fill=mix(FG, a0))
        x += 46 + _w(s.name, 32, False) + 44
    if sc.unit:
        d.text((X0, UNIT_Y), f"（{sc.unit}）", font=F(26, False), fill=mix(SUB, a0))
    for k, (v, label, y) in enumerate(L.ticks):
        base = v == 0 or (L.cut and k == 0)          # 0 の線（なければ一番下）だけ明るくする
        d.line([(L.px0 - 14, y), (L.px1 + 14, y)], fill=mix(SUB if base else RULE, a0), width=3 if base else 2)
        d.text((L.px0 - 26, y), label, font=F(28, False), fill=mix(SUB, a0), anchor="rm")
    for i in L.shown:
        d.text((L.xs[i], XLABEL_Y), sc.x[i], font=F(28, False), fill=mix(SUB, a0), anchor="ma")   # 文字の種類が違っても下がそろう
    for s, ln in sorted(zip(sc.series, L.lines), key=lambda p: p[0].color == "acc"):   # 主役（acc）を一番手前に
        _series(d, t, _at(c, s) + DRAW_DELAY, s.color, ln, L)
    x = X0
    if L.cut:
        para(d, x, NOTE_Y, CUT_NOTE, 26, SUB, a0, False, maxw=2000)
        x += _w(CUT_NOTE, 26, False) + 26
    _note(d, t, sc, c, x)
    credit(d, cr)


def _series(d, t, st, color, ln, L):
    g = ease((t - st) / DRAW_DUR)
    if g <= 0:
        return
    col = PALETTE[color]
    edge = ln.first[0] + (ln.last[0] - ln.first[0]) * g          # ここまで描く（左から右へ動く）
    for p, q in zip(ln.pts, ln.pts[1:]):
        if p and q and p[0] < edge:                  # 値がない所（None）では線を切る
            if q[0] > edge:
                q = (edge, p[1] + (q[1] - p[1]) * (edge - p[0]) / (q[0] - p[0]))
            d.line([p, q], fill=col, width=LINE_W)
    r = 9 if len(ln.pts) <= 8 else 7
    for p in ln.pts:
        if p and p[0] <= edge + 0.5:                 # 点のまわりを背景の色で抜いて、線が交わっても見えるようにする
            for rr, f in ((r + 3, BG), (r, col)):
                d.ellipse([p[0] - rr, p[1] - rr, p[0] + rr, p[1] + rr], fill=f)
    a = appear(t, st + DRAW_DUR - 0.2, 0.3)
    if a <= 0:
        return
    fill = mix(ACC if color == "acc" else FG, a)
    x, y = ln.last
    if ln.label_y is None:
        mx, my, anchor = _mid_label(L, ln)
        d.text((mx, my), ln.end, font=F(MID_SIZE), fill=fill, anchor=anchor)
        return
    if abs(ln.label_y - y) > 6:                      # ほかの数字とぶつかってずらしたときは、点から引き出し線
        d.line([(x + 12, y), (x + 26, ln.label_y)], fill=mix(col, a), width=3)
    d.text((x + 30, ln.label_y), ln.end, font=F(END_SIZE), fill=fill, anchor="lm")


def chart_problems(sc):
    L = _once(chart_layout, sc)
    out = []
    if L.px1 - L.px0 < MIN_PLOT_W:
        out.append(f"数字が長く、グラフの幅が足りない（{L.px1 - L.px0:.0f}、下限 {MIN_PLOT_W}）。単位を万・億などにして桁を減らす")
    years = [YEAR.fullmatch(s) for s in sc.x]
    if all(years):
        ys = [int(m[1]) for m in years]
        if len({b - a for a, b in zip(ys, ys[1:])}) > 1:
            out.append("横軸の年の間隔がそろっていない。抜けた年を x に入れ、値は null にする")
    return out


PROBLEMS = {"table": table_problems, "linechart": chart_problems}


def problems(sc):
    """新しく足した判定（docs/table-linechart-design.md 6章）。エラー文の一覧"""
    return PROBLEMS[sc.type](sc) if sc.type in PROBLEMS else []
