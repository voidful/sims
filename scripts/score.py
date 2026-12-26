#!/usr/bin/env python3
"""先鎖尺，再計分。尺鎖了之後改過就拒絕計分，避免看到結果才放寬標準。

  python3 score.py freeze rubric.json                                  # 第一次執行前鎖定
  python3 score.py run rubric.json panel.json results.jsonl --ours 新版  # 計分，輸出 Markdown

results.jsonl 每行一筆：
  {"product": "新版", "person": "U001", "done": true, "steps": 5, "needs": {"不閃退": 1, "能搜尋": 0.5},
   "flags": ["small_target"], "evidence": "operated", "note": "卡在哪裡"}
evidence：operated＝真的操作過；public＝只看公開資料；estimated＝推估。只用標準函式庫。
"""
import argparse, collections, hashlib, json, math, os, statistics, sys

LEVELS = ["非常滿意", "滿意", "普通", "不滿意"]
EVIDENCE = {"operated", "public", "estimated"}


def digest(path):
    data = json.load(open(path, encoding="utf-8"))
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def freeze(path):
    lock = path + ".lock"
    if os.path.exists(lock) and open(lock).read().strip() != digest(path):
        sys.exit(f"{lock} 已存在而且內容不同。真的要換尺，就刪掉它、全部重跑，並在報告寫明原因。")
    open(lock, "w").write(digest(path) + "\n")
    print(f"已鎖定 {path}（{digest(path)[:12]}）")


def wilson(win, n, z=1.96):
    if n == 0:
        return 0.0, 1.0
    p = win / n
    mid, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (mid - half) / (1 + z * z / n), (mid + half) / (1 + z * z / n)


def grade(row, person, budget, r):
    needs = person["needs"]
    got = [float(row.get("needs", {}).get(k, 0)) for k in needs]  # 沒回報的需求算沒做到
    weight = [r["top_need_weight"] if i == 0 else 1 for i in range(len(needs))]
    need = sum(g * w for g, w in zip(got, weight)) / sum(weight) if needs else 1.0
    if row["done"]:
        process = 1 - sum(r["flag_cost"].get(f, r["flag_cost"]["other"]) for f in row.get("flags", []))
        if budget is not None and row.get("steps") is not None:
            process -= r["extra_step_cost"] * max(0, row["steps"] - budget)
        process = max(r["process_floor"], process)
    else:
        process = 0.0
    share = r["needs_share"] if needs else 0
    score = 100 * (share * need + (1 - share) * process)
    if row["done"] and score >= r["very_satisfied"] and (not needs or (got[0] >= 1 and min(got) > 0)):
        level = 0
    elif row["done"] and score >= r["satisfied"]:
        level = 1
    elif score >= r["neutral"]:
        level = 2
    else:
        level = 3
    return score, level, dict(zip(needs, got))


def run(a):
    lock = a.rubric + ".lock"
    if not os.path.exists(lock):
        sys.exit("尺還沒鎖定。先執行 score.py freeze，再開始測。")
    if open(lock).read().strip() != digest(a.rubric):
        sys.exit("尺在鎖定後被改過，拒絕計分。")
    r = json.load(open(a.rubric, encoding="utf-8"))
    panel = json.load(open(a.panel, encoding="utf-8"))
    people = {p["id"]: p for p in panel["people"]}
    budget = {g["id"]: g.get("budget") for g in panel["goals"]}
    table = collections.OrderedDict()
    for no, line in enumerate(open(a.results, encoding="utf-8"), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if row["person"] not in people:
            sys.exit(f"第 {no} 行：評審團裡沒有 {row['person']}")
        if row.get("evidence") not in EVIDENCE:
            sys.exit(f"第 {no} 行：evidence 要是 {'／'.join(sorted(EVIDENCE))}")
        mine = table.setdefault(row["product"], {})
        if row["person"] in mine:
            sys.exit(f"第 {no} 行：{row['product']} 的 {row['person']} 重複。重測請先移走舊紀錄並註明原因。")
        p = people[row["person"]]
        mine[row["person"]] = (*grade(row, p, budget.get(p["goal"]), r), row)
    if a.ours not in table:
        sys.exit(f"結果裡沒有 {a.ours}，只有：{'、'.join(table)}")

    names = [a.ours] + [n for n in table if n != a.ours]
    out = [f"模擬評審團 {len(people)} 人，seed {panel['seed']}，尺 `{digest(a.rubric)[:12]}`。分數由固定規則算出，不是真人評價。", ""]
    out += ["| | " + " | ".join(names) + " |", "| --- |" + " ---: |" * len(names)]
    for i, name in enumerate(LEVELS):
        out.append(f"| {name} | " + " | ".join(f"{sum(v[1] == i for v in table[n].values())} 人" for n in names) + " |")
    out.append("| 沒測到 | " + " | ".join(f"{len(people) - len(table[n])} 人" for n in names) + " |")
    out.append("| 完成任務 | " + " | ".join(f"{sum(v[3]['done'] for v in table[n].values())}/{len(table[n])}" for n in names) + " |")
    out.append("| 平均分數 | " + " | ".join(f"{statistics.mean(v[0] for v in table[n].values()):.1f}" for n in names) + " |")

    def steps(n):
        s = [v[3]["steps"] for v in table[n].values() if v[3]["done"] and v[3].get("steps") is not None]
        return f"{statistics.median(s):g}" if s else "—"
    out.append("| 完成者步數中位數 | " + " | ".join(steps(n) for n in names) + " |")

    if len(names) > 1:
        out += ["", "| 對手 | 勝 | 負 | 平 | 勝率（不計平手） | 95% 區間 | 判定 |", "| --- | ---: | ---: | ---: | ---: | --- | --- |"]
        for n in names[1:]:
            both = [k for k in table[a.ours] if k in table[n]]
            diff = [table[a.ours][k][0] - table[n][k][0] for k in both]
            win, lose = sum(d > r["tie"] for d in diff), sum(d < -r["tie"] for d in diff)
            lo, hi = wilson(win, win + lose)
            call = "勝出" if lo > 0.5 else "落後" if hi < 0.5 else "分不出勝負"
            kinds = {table[n][k][3]["evidence"] for k in both} | {table[a.ours][k][3]["evidence"] for k in both}
            if kinds != {"operated"}:
                call = f"推估{call}（不是都實際操作過）"
            rate = f"{win / (win + lose):.0%}" if win + lose else "—"
            out.append(f"| {n} | {win} | {lose} | {len(both) - win - lose} | {rate} | {lo:.0%}–{hi:.0%} | {call} |")

    unmet, flags, stuck = collections.Counter(), collections.Counter(), []
    for k, (score, level, got, row) in table[a.ours].items():
        flags.update(row.get("flags", []))
        if level > 0:
            unmet.update(x for x, g in got.items() if g < 1)
        if not row["done"]:
            stuck.append((k, people[k]["goal"], row.get("note", "")))
    if unmet:
        out += ["", "沒有到「非常滿意」的人，缺的是：" + "；".join(f"{x} {c} 人" for x, c in unmet.most_common(12)) + "。"]
    if flags:
        out += ["", "過程中的阻礙：" + "；".join(f"{x} {c} 次" for x, c in flags.most_common()) + "。"]
    if stuck:
        out += ["", "沒完成任務的人：", ""] + [f"- {k}（{g}）：{n or '沒有寫原因'}" for k, g, n in stuck]
    missing = [k for k in people if k not in table[a.ours]]
    if missing:
        out += ["", f"**還有 {len(missing)} 人沒測，不能說整團通過：** " + "、".join(missing[:20]) + ("…" if len(missing) > 20 else "")]
    text = "\n".join(out)
    print(text)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("freeze"); f.add_argument("rubric")
    s = sub.add_parser("run")
    for x in ("rubric", "panel", "results"):
        s.add_argument(x)
    s.add_argument("--ours", required=True); s.add_argument("-o", "--out")
    a = ap.parse_args()
    freeze(a.rubric) if a.cmd == "freeze" else run(a)


if __name__ == "__main__":
    main()
