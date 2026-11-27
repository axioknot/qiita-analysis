#!/usr/bin/env python3
"""Qiita タグ集計CSVから可視化HTMLと通知文を作る。

使い方: python3 qiita_report.py 集計.csv 出力.html 通知文.txt
集計CSVと同じ場所にある <集計名>.meta.json（母数・期間）を必ず読み、
HTMLと通知文の両方に母数と期間を明記する。
出典: Qiita API v2（Qiita）をもとに作成
HTMLの様式は分析基盤の共通レポートテンプレート（analysis-hub）に従う。
"""
import csv
import html as html_mod
import json
import os
import sys
import urllib.request

TOP_N = 20


def load(csv_path):
    rows = []
    with open(csv_path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            rows.append({
                "tag": row["tag"],
                "articles": int(row["articles"]),
                "likes": int(row["likes"]),
                "stocks": int(row["stocks"]),
                "comments": int(row["comments"]),
            })
    meta_path = os.path.splitext(csv_path)[0] + ".meta.json"
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    pairs = []
    pairs_path = os.path.splitext(csv_path)[0] + "_pairs.csv"
    if os.path.exists(pairs_path):
        with open(pairs_path, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                pairs.append({"tag_a": row["tag_a"], "tag_b": row["tag_b"],
                              "articles": int(row["articles"])})
    return rows, meta, pairs


def svg_bars(rows):
    top_rows = rows[:TOP_N]
    w, row_h, pad_l, pad_r, pad_t = 880, 26, 170, 60, 10
    h = pad_t * 2 + row_h * len(top_rows)
    maxv = max((r["articles"] for r in top_rows), default=1)
    parts = ['<svg class="svg-wide" viewBox="0 0 %d %d" xmlns="http://www.w3.org/2000/svg" role="img">' % (w, h)]
    for i, r in enumerate(top_rows):
        y = pad_t + i * row_h
        bw = (w - pad_l - pad_r) * r["articles"] / maxv
        label = html_mod.escape(r["tag"])
        parts.append('<text x="%d" y="%d" font-size="12" text-anchor="end" fill="#1C1C1C">%s</text>' % (pad_l - 8, y + 16, label))
        parts.append('<rect x="%d" y="%d" width="%.1f" height="%d" fill="#3b6ea5"><title>%s: %s記事</title></rect>' % (pad_l, y + 3, bw, row_h - 8, label, format(r["articles"], ",")))
        parts.append('<text x="%.1f" y="%d" font-size="12" fill="#1C1C1C">%s</text>' % (pad_l + bw + 6, y + 16, format(r["articles"], ",")))
    parts.append("</svg>")
    return "".join(parts)


def _fit_label(tag, budget=108.0):
    """狭幅グラフ用に、推定幅（全角14・半角7.5）で収まるよう末尾を省略する。"""
    width = 0.0
    out = []
    for ch in tag:
        cw = 14.0 if ord(ch) > 0xFF else 7.5
        if width + cw > budget:
            return "".join(out) + "…"
        width += cw
        out.append(ch)
    return tag


def svg_bars_narrow(rows):
    """狭幅（640px以下）用の別建てグラフ。

    仕様（2026-11-27 デザイン監査で決定）: viewBox 幅480で組み直し、ラベルは
    14px・推定幅で収まらないタグは末尾を「…」で省略する。完全なタグ名は
    <title> と直後の数値表に残るため、情報は欠けない。表示の切替は共通
    テンプレート側の .svg-wide / .svg-narrow で行う。
    """
    top_rows = rows[:TOP_N]
    w, row_h, pad_l, pad_r, pad_t = 480, 30, 124, 56, 10
    h = pad_t * 2 + row_h * len(top_rows)
    maxv = max((r["articles"] for r in top_rows), default=1)
    parts = ['<svg class="svg-narrow" viewBox="0 0 %d %d" xmlns="http://www.w3.org/2000/svg" role="img">' % (w, h)]
    for i, r in enumerate(top_rows):
        y = pad_t + i * row_h
        bw = (w - pad_l - pad_r) * r["articles"] / maxv
        label = html_mod.escape(r["tag"])
        shown = html_mod.escape(_fit_label(r["tag"]))
        parts.append('<text x="%d" y="%d" font-size="14" text-anchor="end" fill="#1C1C1C"><title>%s</title>%s</text>' % (pad_l - 8, y + 20, label, shown))
        parts.append('<rect x="%d" y="%d" width="%.1f" height="%d" fill="#3b6ea5"><title>%s: %s記事</title></rect>' % (pad_l, y + 5, bw, row_h - 10, label, format(r["articles"], ",")))
        parts.append('<text x="%.1f" y="%d" font-size="14" fill="#1C1C1C">%s</text>' % (pad_l + bw + 6, y + 20, format(r["articles"], ",")))
    parts.append("</svg>")
    return "".join(parts)


def render_page(title, kicker, h1, lede, body, foot):
    """共通レポートテンプレート（analysis-hub）でページを組み立てる。

    テンプレートが見つからない環境（パーツ単体での利用）では、
    最小限の埋め込み様式にフォールバックする。
    """
    here = os.path.dirname(os.path.abspath(__file__))
    tpl_path = os.path.join(here, "..", "analysis-hub", "report_template.html")
    try:
        with open(tpl_path, encoding="utf-8") as f:
            tpl = f.read()
    except OSError:
        tpl = None
    if tpl is None:
        return ("<!DOCTYPE html>\n<html lang=\"ja\"><head><meta charset=\"utf-8\">"
                "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
                "<title>%s</title>"
                "<style>.chart svg.svg-narrow{display:none}"
                "@media (max-width:640px){.chart svg.svg-wide{display:none}"
                ".chart svg.svg-narrow{display:block}}</style>"
                "</head><body><h1>%s</h1>%s%s<footer>%s</footer></body></html>"
                % (title, h1, lede, body, foot))
    page = tpl
    for key, val in (("{{TITLE}}", title), ("{{KICKER}}", kicker), ("{{H1}}", h1),
                     ("{{LEDE}}", lede), ("{{BODY}}", body), ("{{FOOT}}", foot)):
        page = page.replace(key, val)
    return page


def section(no, label, title, inner):
    return ('<section class="sec"><div class="sec-head">'
            '<span class="sec-no">%s</span><span class="sec-label">%s</span><h2>%s</h2>'
            '</div>%s</section>' % (no, label, title, inner))


def fmt_num(v):
    if isinstance(v, float) and v == int(v):
        v = int(v)
    return format(v, ",") if isinstance(v, (int, float)) else str(v)


def main(src, html_out, notify_out):
    rows, meta, pairs = load(src)
    n = meta["total_items"]
    period = "%s〜%s" % (meta["period_from"], meta["period_to"])
    by_stocks = sorted(rows, key=lambda r: (-r["stocks"], -r["articles"], r["tag"]))
    eng = meta.get("engagement") or {}

    lines = ["【Qiita・タグ別集計】", "対象: %s の記事 %s件（収集済みメタデータの集計）" % (period, format(n, ","))]
    lines.append("記事数の上位タグ:")
    for r in rows[:5]:
        lines.append("  %s: %s記事（いいね%s／ストック%s）" % (r["tag"], format(r["articles"], ","), format(r["likes"], ","), format(r["stocks"], ",")))
    lines.append("ストック数の上位タグ:")
    for r in by_stocks[:5]:
        lines.append("  %s: ストック%s（%s記事）" % (r["tag"], format(r["stocks"], ","), format(r["articles"], ",")))
    if pairs:
        lines.append("タグ共起の上位:")
        for p in pairs[:3]:
            lines.append("  %s × %s: %s記事" % (p["tag_a"], p["tag_b"], format(p["articles"], ",")))
    if eng:
        lines.append("いいね中央値 %s／ストック中央値 %s（記事 %s件の分布）"
                     % (fmt_num(eng["likes"]["median"]), fmt_num(eng["stocks"]["median"]), format(n, ",")))
    lines.append("注記: 母数は収集済みの期間分のみ。期間が短いうちは割合や傾向の断定はせず、件数の実測として扱う。")
    lines.append("出典: Qiita API v2（Qiita）をもとに作成")
    notify_text = "\n".join(lines)

    table_rows = "".join(
        "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            html_mod.escape(r["tag"]), format(r["articles"], ","), format(r["likes"], ","), format(r["stocks"], ","), format(r["comments"], ","))
        for r in rows[:TOP_N])
    lede = ('<p class="lede">対象: %s の記事 %s件。タグは記事に付与された文字列のまま、'
            'いいね・ストック数とあわせて集計しています。</p>'
            % (period, format(n, ",")))
    chart = '<div class="chart">%s%s</div>' % (svg_bars(rows), svg_bars_narrow(rows))
    table = ('<div class="table-wrap"><table class="data"><thead>'
             '<tr><th>タグ</th><th>記事数</th><th>いいね</th><th>ストック</th><th>コメント</th></tr></thead>'
             '<tbody>%s</tbody></table></div>' % table_rows)
    note = ('<p class="note">注記: 母数は収集済みの期間分のみです。期間が短いうちは割合や傾向の断定はせず、'
            '件数の実測として扱います。</p>')
    body = (section("01", "CHART", "タグ別の記事数", chart)
            + section("02", "DATA", "数値表", table + note))

    if pairs:
        pair_rows = "".join(
            "<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                html_mod.escape(p["tag_a"]), html_mod.escape(p["tag_b"]), format(p["articles"], ","))
            for p in pairs[:15])
        pair_table = ('<div class="table-wrap"><table class="data"><thead>'
                      '<tr><th>タグ A</th><th>タグ B</th><th>共起した記事数</th></tr></thead>'
                      '<tbody>%s</tbody></table></div>' % pair_rows)
        pair_note = ('<p class="note">共起は、同じ記事に両方のタグが付いた件数です（母数 %s件）。'
                     '組み合わせの総数は %s 通り。件数の実測であり、結びつきの強さや傾向の断定はしません。</p>'
                     % (format(n, ","), format(meta.get("distinct_pairs", len(pairs)), ",")))
        body += section("03", "CO-OCCURRENCE", "タグの共起（上位15組）", pair_table + pair_note)

    if eng:
        def dist_row(label, d):
            return ("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s%%</td></tr>" % (
                label, fmt_num(d["median"]), fmt_num(d["mean"]), fmt_num(d["p90"]),
                fmt_num(d["max"]), fmt_num(d["zero_share_pct"])))
        dist_table = ('<div class="table-wrap"><table class="data"><thead>'
                      '<tr><th>指標</th><th>中央値</th><th>平均</th><th>90パーセンタイル</th><th>最大</th><th>0件の割合</th></tr></thead>'
                      '<tbody>%s%s%s</tbody></table></div>' % (
                          dist_row("いいね", eng["likes"]), dist_row("ストック", eng["stocks"]),
                          dist_row("コメント", eng["comments"])))
        top_rows = "".join(
            "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                html_mod.escape(t["title"]), format(t["likes"], ","), format(t["stocks"], ","),
                format(t["comments"], ","), html_mod.escape("、".join(t["tags"])))
            for t in eng.get("top_by_likes", []))
        top_table = ('<div class="table-wrap"><table class="data"><thead>'
                     '<tr><th>記事（いいね上位）</th><th>いいね</th><th>ストック</th><th>コメント</th><th>タグ</th></tr></thead>'
                     '<tbody>%s</tbody></table></div>' % top_rows)
        eng_note = ('<p class="note">読み方: %s</p>' % html_mod.escape(eng.get("reading_note", "")))
        body += section("04", "ENGAGEMENT", "いいね・ストックの分布（記事 %s件）" % format(n, ","),
                        dist_table + top_table + eng_note)

    foot = "<p>出典: Qiita API v2（Qiita）をもとに作成</p>"
    page = render_page("Qiita タグ別集計", "QIITA / TAG STATISTICS",
                       "Qiita タグ別集計（記事数 上位%s）" % TOP_N, lede, body, foot)
    with open(html_out, "w", encoding="utf-8") as f:
        f.write(page)
    with open(notify_out, "w", encoding="utf-8") as f:
        f.write(notify_text + "\n")
    print(notify_text)

    url = os.environ.get("DISCORD_WEBHOOK_URL")
    if url:
        req = urllib.request.Request(url, data=json.dumps({"content": notify_text}).encode(),
                                     headers={"Content-Type": "application/json", "User-Agent": "qiita-analysis/0.1"})
        urllib.request.urlopen(req, timeout=30)
        print("notified: discord webhook")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
