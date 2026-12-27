"""table（表）と linechart（折れ線グラフ）の配置の計算と描画（docs/table-linechart-design.md）

table_layout() / chart_layout() … 台本の中身から位置と大きさを決める（描かない）
problems() / late()             … 配置に入りきらない所、シーンの最後までに出そろわない所の一覧。lint が呼ぶ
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


ROW_DUR = 0.5                    # 表の行と注記が出そろうまでの秒数（draw.appear の既定）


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
LEGEND_Y, UNIT_Y, XLABEL_Y = 380, 432, 1116
MIN_PLOT_W = 450                 # グラフの横幅の下限。これより狭ければ単位を変えてもらう
END_SIZE, END_GAP = 44, 54       # 終わりの数字の大きさと、縦の間隔の下限
MID_SIZE = 36                    # 途中で終わる線の数字の大きさ
LINE_W = 7
DRAW_DELAY, DRAW_DUR = 0.2, 1.5  # 線は cue の 0.2 秒後（bars と同じ）から 1.5 秒で伸びる
END_LEAD, END_DUR = 0.2, 0.3     # 終わりの数字は、線が伸びきる 0.2 秒前から 0.3 秒で出る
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
        lo, hi = (0.0, 1.0) if sc.zero else (max(lo - 1, 0.0) if lo >= 0 else lo - 1, min(hi + 1, 0.0) if hi <= 0 else hi + 1)
    tv, tdec = ticks(lo, hi)
    dec, unit = max(decimals_of(v) for v in vals), sc.unit or ""
    ends = [fmt(next(v for v in reversed(s.values) if v is not None), dec) + unit for s in sc.series]
    px0 = X0 + max(_w(fmt(v, tdec), 28, False) for v in tv) + 34     # 左は目盛の文字
    px1 = X1 - max(_w(e, END_SIZE) for e in ends) - 30               # 右は終わりの数字
    room = px1 - px0                                                 # 数字だけを考えたときの幅
    px0 = max(px0, X0 - 8 + _w(sc.x[0], 28, False) / 2)             # 横軸の端の文字も画面に入れる
    px1 = min(px1, X1 + 8 - _w(sc.x[-1], 28, False) / 2)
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
        lines.append(SimpleNamespace(pts=pts, first=next(p for p in pts if p), last=pts[last], end=ends[k], label_y=None, mid=None))
        if last == n - 1:
            right.append(lines[-1])
    for ln, y in zip(right, spread([ln.last[1] for ln in right], END_GAP, P_BOTTOM)):
        ln.label_y = y                               # 右端まで届く線だけ、グラフの右に数字を出す
    boxes = []
    for ln in lines:
        if ln.label_y is None:                       # 途中で終わる線の数字は、グラフの中の空いた所に出す
            ln.mid = _mid_label(ln, lines, boxes, px0 - 14, px1 + 14)
    return SimpleNamespace(ticks=[(v, fmt(v, tdec), ys(v)) for v in tv], px0=px0, px1=px1, xs=xs, room=room,
                           shown=[i for i in range(n) if (n - 1 - i) % every == 0], lines=lines,
                           cut=not tv[0] <= 0 <= tv[-1])


def _crosses(box, p, q, pad):
    """線分 p-q（左から右）が、pad だけ広げた四角 box を通るか"""
    l, r = max(p[0], box[0] - pad), min(q[0], box[2] + pad)
    if l > r:
        return False
    y0, y1 = sorted(p[1] + (q[1] - p[1]) * (x - p[0]) / (q[0] - p[0]) for x in (l, r))
    return y0 < box[3] + pad and box[1] - pad < y1


def _lead(p, x, y, anchor):
    """点 p から数字の位置 (x, y) への引き出し線の両端。斜めのときは点の横から出す"""
    dx = {"m": 0, "l": 12, "r": -12}[anchor[0]]
    side = (y > p[1]) - (y < p[1])                   # 下へ出すなら 1、上なら -1、真横なら 0
    return (p[0] + dx, p[1] + side * (8 if dx else 14)), (x, y - side * 6)


def _mid_label(ln, lines, boxes, left, right):
    """グラフの途中で終わる線の数字の (x, y, anchor, 引き出し線の両端 or None)。点の上下・右・右上・右下、だめなら少しずつ
    離れた所の順に、線・点・ほかの数字（boxes）と重ならない所を探す。終わりの点のすぐ近くにほかの線の点があるときは、
    取り違えないよう必ず引き出し線を付ける。どこも空いていなければ None（lint で止まる）"""
    (x, y), w = ln.last, _w(ln.end, MID_SIZE)
    before = [p for p in ln.pts[:ln.pts.index(ln.last)] if p]
    cx = min(max(x, left + w / 2), right - w / 2)
    others = [p for o in lines if o is not ln for p in o.pts if p]
    near = [p for p in others if math.dist(p, ln.last) < 40]
    up = -1 if before[-1][1] >= y else 1             # 上がって（または平らに）終わる線は上、下がって終わる線は下を先に試す
    spots = [(cx, y + 22 * up, False), (cx, y - 22 * up, False), (x + 24, y, False), (x + 16, y - 14, False), (x + 16, y + 14, False)]
    if near:
        spots, up = [], 1 if y > sum(p[1] for p in near) / len(near) else -1       # 近い点と反対の側へ離す
    for far in (52, 84, 116):                        # 離すときは、どの点の数字か分かるように引き出し線を付ける
        spots += [(px, y + far * k, True) for k in (up, -up) for px in (cx, x + 40, x - 40)]
    spots += [(x + 40, y, True), (x - 40, y, True)]
    segs = [(p, q) for o in lines for p, q in zip(o.pts, o.pts[1:]) if p and q]
    dots = [p for o in lines for p in o.pts if p]
    for px, py, lead in spots:
        anchor = ("m" if px == cx else "l" if px > x else "r") + ("m" if py == y else "b" if py < y else "t")
        b = F(MID_SIZE).getbbox(ln.end, anchor=anchor)
        box = (px + b[0], py + b[1], px + b[2], py + b[3])
        line = _lead(ln.last, px, py, anchor) if lead else None
        new = [box] + ([(min(p[0] for p in line) - 2, min(p[1] for p in line), max(p[0] for p in line) + 2,
                         max(p[1] for p in line))] if lead else [])          # 数字と引き出し線の範囲
        if (left <= box[0] + 1 and box[2] <= right + 1 and UNIT_Y + 40 <= box[1] and box[3] <= P_BOTTOM + 10
                and not any(_crosses(box, p, q, LINE_W / 2 + 3) for p, q in segs)
                and not any(box[0] - 13 < p[0] < box[2] + 13 and box[1] - 13 < p[1] < box[3] + 13 for p in dots)
                and not any(n[0] - 8 < o[2] and o[0] < n[2] + 8 and n[1] < o[3] and o[1] < n[3]
                            for o in boxes for n in new)
                and not any(n[0] - 6 < p[0] < n[2] + 6 and n[1] - 6 < p[1] < n[3] + 6 for n in new[1:] for p in others)):
            boxes += new
            return px, py, anchor, line
    return None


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
        _series(d, t, _at(c, s) + DRAW_DELAY, s.color, ln)
    x = X0
    if L.cut:
        para(d, x, NOTE_Y, CUT_NOTE, 26, SUB, a0, False, maxw=2000)
        x += _w(CUT_NOTE, 26, False) + 26
    _note(d, t, sc, c, x)
    credit(d, cr)


def _series(d, t, st, color, ln):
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
    a = appear(t, st + DRAW_DUR - END_LEAD, END_DUR)
    if a <= 0:
        return
    fill = mix(ACC if color == "acc" else FG, a)
    if ln.label_y is None:
        if ln.mid:
            mx, my, anchor, lead = ln.mid
            if lead:
                d.line(lead, fill=mix(col, a), width=3)
            d.text((mx, my), ln.end, font=F(MID_SIZE), fill=fill, anchor=anchor)
        return
    x, y = ln.last
    if abs(ln.label_y - y) > 6:                      # ほかの数字とぶつかってずらしたときは、点から引き出し線
        d.line([(x + 12, y), (x + 26, ln.label_y)], fill=mix(col, a), width=3)
    d.text((x + 30, ln.label_y), ln.end, font=F(END_SIZE), fill=fill, anchor="lm")


def chart_problems(sc):
    L = _once(chart_layout, sc)
    out = []
    if L.px1 - L.px0 < MIN_PLOT_W:
        why, fix = (("数字が長く", "単位を万・億などにして桁を減らす") if L.room < MIN_PLOT_W else
                    ("横軸の両端の文字が長く", "短く書く（「2026年度」→「26年度」など）"))
        out.append(f"{why}、グラフの幅が足りない（{L.px1 - L.px0:.0f}、下限 {MIN_PLOT_W}）。{fix}")
    years = [YEAR.fullmatch(s) for s in sc.x]
    if all(years):
        ys = [int(m[1]) for m in years]
        steps = {b - a for a, b in zip(ys, ys[1:])}
        if min(steps) <= 0:
            out.append("横軸の年が古い順に並んでいない（同じ年が2回あるか、順番が逆）")
        elif len(steps) > 1:
            out.append("横軸の年の間隔がそろっていない。抜けた年を x に入れ、値は null にする")
    for i, a in enumerate(sc.series):
        out += [f"「{a.name}」と「{b.name}」の値が全部同じで、片方の線が隠れる。1本にまとめる"
                for b in sc.series[i + 1:] if a.values == b.values]
    out += [f"「{s.name}」の終わりの数字「{ln.end}」を置く場所がない（ほかの線や数字と重なる）。グラフを2つのシーンに分ける"
            for s, ln in zip(sc.series, L.lines) if ln.label_y is None and ln.mid is None]
    return out


PROBLEMS = {"table": table_problems, "linechart": chart_problems}


def _texts(sc):
    if sc.type == "table":
        out = [c.name for c in sc.columns] + [s for r in sc.rows for s in [r.label, *r.cells] if s]
    else:
        out = [*sc.x, *(s.name for s in sc.series), sc.unit or ""]
    return out + ([sc.note.text] if sc.note else [])


def _no_glyph(texts):
    """フォントにない文字（絵文字など。画面では四角になる）"""
    f = F(40)
    box = bytes(f.getmask("\U0010ffff"))              # どのフォントにもない文字 = 四角の絵
    return sorted({ch for s in texts for ch in s if ch != "\n" and bytes(f.getmask(ch)) == box})


def problems(sc):
    """新しく足した判定（docs/table-linechart-design.md 6章）。エラー文の一覧"""
    if sc.type not in PROBLEMS:
        return []
    bad = _no_glyph(_texts(sc))
    return PROBLEMS[sc.type](sc) + ([f"フォントにない文字 {'・'.join(bad)}（四角で表示される）。○・×・△・✓ などに替える"] if bad else [])


def late(sc, sc_t, tail):
    """シーンの最後（長さ − tail 秒）までに出そろわない行・線・注記。sc_t は build.make_timeline の1シーン分"""
    if sc.type not in PROBLEMS:
        return []
    if sc.type == "table":
        parts = [(f"rows[{i}]", r, ROW_DUR) for i, r in enumerate(sc.rows)]
    else:
        parts = [(f"series[{i}]「{s.name}」", s, DRAW_DELAY + DRAW_DUR - END_LEAD + END_DUR) for i, s in enumerate(sc.series)]
    if sc.note:
        parts.append(("note", sc.note, ROW_DUR))
    last = sc_t["len"] - tail
    return [f"{name} が出そろうのは {_at(sc_t['cues'], x) + dur:.2f}秒 で、シーンの最後（{last:.2f}秒）に間に合わない。"
            "delay を短くするか、前のセリフの cue にする"
            for name, x, dur in parts if _at(sc_t["cues"], x) + dur > last + 1e-6]
