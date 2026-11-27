#!/usr/bin/env python3
"""Qiita 収集済み記事メタデータをタグ別に集計する。

使い方:
  python3 qiita_aggregate.py 入力items.jsonl 出力.csv [--from YYYY-MM-DD] [--to YYYY-MM-DD]

- 入力は qiita-collect が保存した items.jsonl（tags は文字列の配列、
  likes / stocks / comments は整数、created_at は ISO8601）。
- 出力 CSV の列: tag, articles, likes, stocks, comments（記事数の降順）。
- 集計の母数と期間は、CSV と同じ場所に <出力名>.meta.json として書き出す。
  レポート側はこのメタを必ず読み、数字に母数と期間を添える。
- 新規取得はしない。取得済みデータの集計のみ。
"""
import argparse
import csv
import itertools
import json
import os
import statistics
import time
from collections import Counter, defaultdict


def percentile(vals, q):
    if not vals:
        return 0
    s = sorted(vals)
    k = (len(s) - 1) * q
    f = int(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def dist_stats(vals):
    if not vals:
        return {"median": 0, "mean": 0, "p90": 0, "max": 0, "zero_share_pct": 0}
    return {
        "median": statistics.median(vals),
        "mean": round(statistics.mean(vals), 2),
        "p90": round(percentile(vals, 0.9), 1),
        "max": max(vals),
        "zero_share_pct": round(sum(1 for v in vals if v == 0) / len(vals) * 100, 1),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--from", dest="date_from", default=None)
    ap.add_argument("--to", dest="date_to", default=None)
    args = ap.parse_args()

    stats = defaultdict(lambda: {"articles": 0, "likes": 0, "stocks": 0, "comments": 0})
    pairs = Counter()
    likes_list, stocks_list, comments_list = [], [], []
    items_brief = []
    total = 0
    days = []
    with open(args.src, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            it = json.loads(line)
            day = (it.get("created_at") or "")[:10]
            if args.date_from and day < args.date_from:
                continue
            if args.date_to and day > args.date_to:
                continue
            total += 1
            days.append(day)
            tags = it.get("tags") or []
            likes_list.append(it.get("likes") or 0)
            stocks_list.append(it.get("stocks") or 0)
            comments_list.append(it.get("comments") or 0)
            items_brief.append({
                "title": it.get("title") or "",
                "url": it.get("url") or "",
                "tags": tags,
                "likes": it.get("likes") or 0,
                "stocks": it.get("stocks") or 0,
                "comments": it.get("comments") or 0,
            })
            for a, b in itertools.combinations(sorted(set(tags)), 2):
                pairs[(a, b)] += 1
            for tag in tags:
                s = stats[tag]
                s["articles"] += 1
                s["likes"] += it.get("likes") or 0
                s["stocks"] += it.get("stocks") or 0
                s["comments"] += it.get("comments") or 0

    rows = sorted(stats.items(), key=lambda kv: (-kv[1]["articles"], kv[0]))
    with open(args.out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tag", "articles", "likes", "stocks", "comments"])
        for tag, s in rows:
            w.writerow([tag, s["articles"], s["likes"], s["stocks"], s["comments"]])

    pair_rows = sorted(pairs.items(), key=lambda kv: (-kv[1], kv[0]))
    pairs_path = os.path.splitext(args.out)[0] + "_pairs.csv"
    with open(pairs_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tag_a", "tag_b", "articles"])
        for (a, b), n in pair_rows:
            w.writerow([a, b, n])

    engagement = {
        "likes": dist_stats(likes_list),
        "stocks": dist_stats(stocks_list),
        "comments": dist_stats(comments_list),
        "top_by_likes": sorted(items_brief, key=lambda x: (-x["likes"], -x["stocks"], x["title"]))[:5],
        "top_by_stocks": sorted(items_brief, key=lambda x: (-x["stocks"], -x["likes"], x["title"]))[:5],
        "reading_note": ("母数は収集済みの記事のみ。収集は投稿直後の記事が中心で、"
                         "いいね・ストックがまだ付いていない記事が多い。"
                         "分布はこの母数の実測であり、Qiita 全体の傾向としては読まない。"),
    }

    meta = {
        "total_items": total,
        "period_from": min(days) if days else None,
        "period_to": max(days) if days else None,
        "filter_from": args.date_from,
        "filter_to": args.date_to,
        "distinct_tags": len(rows),
        "distinct_pairs": len(pair_rows),
        "engagement": engagement,
        "source_file": os.path.abspath(args.src),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": "Qiita API v2（Qiita）をもとに作成",
    }
    meta_path = os.path.splitext(args.out)[0] + ".meta.json"
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print("items: %d, period: %s -> %s, tags: %d" % (total, meta["period_from"], meta["period_to"], len(rows)))
    for tag, s in rows[:10]:
        print("  %s: %d記事 / いいね%d / ストック%d" % (tag, s["articles"], s["likes"], s["stocks"]))
    print("pairs: %d -> %s" % (len(pair_rows), pairs_path))
    for (a, b), n in pair_rows[:5]:
        print("  %s x %s: %d記事" % (a, b, n))
    print("engagement: likes median %s / stocks median %s (n=%d)"
          % (engagement["likes"]["median"], engagement["stocks"]["median"], total))


if __name__ == "__main__":
    main()
