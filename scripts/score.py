#!/usr/bin/env python3
"""先鎖標準和名單，再計分。鎖了之後改過就拒絕計分，避免看到結果才放寬。

  cp <skill>/assets/rubric.default.json rubric.json                     # 先複製一份標準來改
  python3 score.py freeze rubric.json panel.json                        # 第一次測試前鎖定
  python3 score.py run rubric.json panel.json results.jsonl --ours 新版  # 計分，輸出 Markdown

results.jsonl 每行一筆，一位使用者用一款產品：
  {"product": "新版", "person": "U001", "done": true, "steps": 5, "needs": {"不閃退": 1, "能搜尋": 0.5},
   "flags": ["small_target"], "evidence": "operated", "note": "卡在哪裡"}
每個欄位怎麼填，見 references/files.md。只用標準函式庫。
"""
import argparse, collections, datetime, hashlib, json, os, statistics, sys

sys.dont_write_bytecode = True
from common import die, load, number, parse, read, save
from howmany import ALPHA, holm, interval, sign_p

LEVELS = ["非常滿意", "滿意", "普通", "不滿意"]
EVIDENCE = {"operated": "實際操作", "scripted": "固定腳本", "public": "看公開資料", "estimated": "推估"}


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def check_rubric(r, path):
    keys = {"needs_share": (0, 1), "top_need_weight": (1, None), "process_floor": (0, 1), "extra_step_cost": (0, 1),
            "very_satisfied": (0, 100), "satisfied": (0, 100), "neutral": (0, 100), "tie": (0, 100)}
    for k, (low, high) in keys.items():
        if k not in r:
            die(f"{path} 少了 {k}，請從 assets/rubric.default.json 複製再改")
        number(r[k], f"{path} 的 {k}", low, high)
    if not isinstance(r.get("flag_cost"), dict) or "other" not in r["flag_cost"]:
        die(f"{path} 的 flag_cost 要是 {{阻礙: 扣分}}，而且要有 other")
    for k, v in r["flag_cost"].items():
        number(v, f"{path} 的 flag_cost「{k}」", 0, 1)
    if not r["very_satisfied"] >= r["satisfied"] >= r["neutral"]:
        die(f"{path} 的門檻順序要是 very_satisfied ≥ satisfied ≥ neutral")


def freeze(a):
    rubric = load(a.rubric)
    check_rubric(rubric, a.rubric)
    path, now = a.rubric + ".lock", datetime.datetime.now().isoformat(timespec="minutes")
    lock = load(path) if os.path.exists(path) else {"rubric": digest(rubric), "at": now, "panels": {}}
    if lock["rubric"] != digest(rubric):
        die(f"{a.rubric} 在 {lock['at']} 鎖定後改過。真的要換標準，請另存新檔名、全部重跑，並在報告寫明原因。")
    for p in a.panel:
        name, panel = os.path.basename(p), load(p)
        old = lock["panels"].setdefault(name, {"hash": digest(panel), "at": now})
        if old["hash"] != digest(panel):
            die(f"{name} 在 {old['at']} 鎖定後改過。換一批人請另存新檔名，例如 panel-seed2.json。")
    save(path, json.dumps(lock, ensure_ascii=False, indent=1) + "\n", force=True)
    print(f"已鎖定標準 {a.rubric}（{lock['rubric']}）和名單 {'、'.join(lock['panels'])}")


def grade(row, person, budget, r):
    """沒做完就是 0 分：他來是為了把事情做完，畫面上有再多功能都不算。"""
    needs = person.get("needs", [])
    got = [row["needs"].get(k, 0) for k in needs]
    weight = [r["top_need_weight"] if i == 0 else 1 for i in range(len(needs))]
    if not row["done"]:
        return 0.0, 3, dict(zip(needs, got))
    need = sum(g * w for g, w in zip(got, weight)) / sum(weight) if needs else 1.0
    process = 1 - sum(r["flag_cost"][f] for f in row["flags"])
    if budget is not None and row["steps"] is not None:
        process -= r["extra_step_cost"] * max(0, row["steps"] - budget)
    share = r["needs_share"] if needs else 0
    score = 100 * (share * need + (1 - share) * max(r["process_floor"], process))
    if score >= r["very_satisfied"] and (not needs or (got[0] >= 1 and min(got) > 0)):
        return score, 0, dict(zip(needs, got))
    return score, 1 if score >= r["satisfied"] else 2 if score >= r["neutral"] else 3, dict(zip(needs, got))


def read_rows(path, people, known_needs, flag_cost):
    """名字打錯或型別寫錯都會悄悄改變分數，所以每一筆都核對，錯了就停。"""
    for no, line in enumerate(read(path).splitlines(), 1):
        if not line.strip():
            continue
        at = f"{path} 第 {no} 行"
        row = parse(line, at)
        if not isinstance(row, dict):
            die(f"{at} 要是一個 {{ }}")
        for k in ("product", "person", "done", "evidence"):
            if k not in row:
                die(f"{at} 少了 {k}")
        for key in ("product", "person", "evidence"):
            if not isinstance(row[key], str) or not row[key].strip():
                die(f"{at} 的 {key} 要填非空白字串")
        row["product"] = row["product"].strip()
        at += f"（{row['product']}，{row['person']}）"
        if row["person"] not in people:
            die(f"{at}：名單裡沒有 {row['person']}")
        if not isinstance(row["done"], bool):
            die(f"{at}：done 要是 true 或 false，不加引號")
        if row["evidence"] not in EVIDENCE:
            die(f"{at}：evidence 要是 {'／'.join(EVIDENCE)}")
        row["steps"] = row.get("steps")
        if row["steps"] is not None and (type(row["steps"]) is not int or row["steps"] < 0):
            die(f"{at} 的 steps 要是非負整數，沒辦法計算時填 null")
        if "note" in row and not isinstance(row["note"], str):
            die(f"{at} 的 note 要填文字")
        row.setdefault("needs", {})
        row.setdefault("flags", [])
        if not isinstance(row["needs"], dict):
            die(f"{at}：needs 要寫成 {{需求: 0 到 1}}")
        for k, v in row["needs"].items():
            if k not in known_needs:
                die(f"{at}：沒有「{k}」這個需求，名單裡的是：{'、'.join(sorted(known_needs))}")
            number(v, f"{at}：需求「{k}」", 0, 1)
        if not isinstance(row["flags"], list):
            die(f"{at}：flags 要寫成 [ ]，例如 [\"slow\"]")
        for f in row["flags"]:
            if not isinstance(f, str):
                die(f"{at} 的 flags 要是字串陣列")
            if f not in flag_cost:
                die(f"{at}：沒有「{f}」這種阻礙，可用的是：{'、'.join(flag_cost)}")
        yield at, row


def compare(ours, theirs, name, r, size, en=False):
    """同一個人兩款都用過才比：先比有沒有做完，再比分數。"""
    both = [k for k in ours if k in theirs]
    diff = []
    for k in both:
        a, b = ours[k], theirs[k]
        diff.append(100 * (a[3]["done"] - b[3]["done"]) or a[0] - b[0])
    win, lose = sum(d > r["tie"] for d in diff), sum(d < -r["tie"] for d in diff)
    done = [sum(t[k][3]["done"] for k in both) for t in (ours, theirs)]
    kinds = [(label, {t[k][3]["evidence"] for k in both}) for label, t in (("our product" if en else "我們", ours), (name, theirs))]
    guessed = [label for label, kind in kinds if kind & {"public", "estimated"}]
    if guessed:
        why = (", ".join(guessed) + " includes public or estimated evidence" if en
               else f"{'、'.join(guessed)}不是全部實際操作過")
    elif any("scripted" in kind for _, kind in kinds):
        why = ("scripted cases are fixed" if en else "固定腳本跑的，人數再多也是同一個結果")
    else:
        why = ""
    gap = collections.Counter()
    for k in both:
        for need in ours[k][2]:
            gap[need] += ours[k][2][need] - theirs[k][2][need]
    up = [f"{k} (+{v:g})" if en else f"{k}（多 {v:g}）" for k, v in gap.most_common(3) if v > 0]
    down = [f"{k} ({v:g})" if en else f"{k}（少 {-v:g}）" for k, v in reversed(gap.most_common()) if v < 0][:3]

    def steps(t):
        s = [t[k][3]["steps"] for k in both if t[k][3]["done"] and t[k][3]["steps"] is not None]
        return statistics.median(s) if s else None
    mine, other = steps(ours), steps(theirs)
    if en:
        said = [f"- Compared with {name}, completions were {done[0]} vs {done[1]}"]
        if mine is not None and other is not None:
            said.append(f"Median steps were {mine:g} vs {other:g}")
        said.append("Higher need totals — " + (", ".join(up) or "none"))
        said.append("Lower need totals — " + (", ".join(down) or "none"))
        summary = ". ".join(said) + "."
    else:
        said = [f"做完的人 {done[0]} 比 {done[1]}"]
        if mine is not None and other is not None:
            said.append(f"步數中位數 {mine:g} 比 {other:g}")
        said.append("我們比較強的需求：" + ("、".join(up) or "沒有"))
        said.append("比較弱的：" + ("、".join(down) or "沒有"))
        summary = f"- 和{name}比：" + "；".join(said) + "。"
    return {"name": name, "win": win, "lose": lose, "both": len(both), "size": size, "why": why,
            "fewer_done": done[0] < done[1], "said": summary}


def verdict(c, p, rivals, en=False):
    """判定只有在人數照計畫測完、而且兩邊都真的操作過時才做檢定。"""
    win, lose, both = c["win"], c["lose"], c["both"]
    tie = both - win - lose
    if both < c["size"]:
        if en:
            return f"Incomplete ({both}/{c['size']} pairs)"
        return f"還沒測完，先不判（{both}/{c['size']} 人兩款都用過）"
    if c["why"]:
        if en:
            trend = "Higher" if win > lose else "Lower" if win < lose else "No clear difference"
            return f"{trend} ({c['why']}, no statistical test)"
        return f"{'看起來較好' if win > lose else '看起來較差' if win < lose else '看不出差別'}（{c['why']}，不做檢定）"
    most = (f", with {tie}/{both} ties" if en else f"，但 {tie}/{both} 人沒差別") if tie > both / 2 else ""
    if p < ALPHA:
        if win < lose:
            return ("Significantly lower" if en else "顯著落後") + most
        if en:
            return "Higher score but fewer completions, no win" if c["fewer_done"] else "Significantly higher" + most
        return "不算勝出：分數較高，但做完的人比較少" if c["fewer_done"] else "顯著勝出" + most
    if most:
        return f"Mostly ties ({tie}/{both})" if en else f"多半平手（{tie}/{both}）"
    if sign_p(win + lose, 0) * rivals >= ALPHA:
        if en:
            return f"Too few decisive pairs ({win + lose}) to reach significance even with all wins"
        return f"樣本不足（只有 {win + lose} 人分出高下，全贏也不會顯著）"
    return "No significant difference. Equivalence remains untested." if en else "沒有顯著差異（不代表一樣好）"


def run(a):
    if not os.path.exists(a.rubric + ".lock"):
        die("標準還沒鎖定。先執行 score.py freeze rubric.json panel.json，再開始測。")
    r, panel, lock = load(a.rubric), load(a.panel), load(a.rubric + ".lock")
    if lock["rubric"] != digest(r):
        die(f"{a.rubric} 在 {lock['at']} 鎖定後被改過，拒絕計分。")
    if digest(panel) not in {p["hash"] for p in lock["panels"].values()}:
        die(f"{a.panel} 沒有鎖定過，或鎖定後被改過，拒絕計分。換了一批人請先執行：score.py freeze {a.rubric} {a.panel}")
    check_rubric(r, a.rubric)
    people = {p["id"]: p for p in panel["people"]}
    budget = {g["id"]: g.get("budget") for g in panel["goals"]}
    known = {k for p in people.values() for k in p.get("needs", [])}
    ours, table, silent = a.ours.strip(), {}, 0
    for at, row in read_rows(a.results, people, known, r["flag_cost"]):
        mine, p = table.setdefault(row["product"], {}), people[row["person"]]
        if row["person"] in mine:
            die(f"{at}：這個人重複了。重測請另存一份結果檔，並註明原因。")
        silent += any(k not in row["needs"] for k in p.get("needs", []))
        mine[row["person"]] = (*grade(row, p, budget.get(p["goal"]), r), row)
    if ours not in table:
        die(f"結果裡沒有「{ours}」，只有：{'、'.join(table) or '（空的）'}")

    names = [ours] + [n for n in table if n != ours]
    en = a.lang == "en"
    if en:
        out = [f"Simulated users {len(people)}, seed {panel['seed']}. Rubric `{digest(r)}` locked at {lock['at']}. "
               "Satisfaction scores follow fixed rules and cannot measure human opinions."]
    else:
        out = [f"模擬使用者 {len(people)} 人，seed {panel['seed']}，標準 `{digest(r)}` 於 {lock['at']} 鎖定。滿意度是固定規則算出來的分數，不是真人評價。"]
    missing = [k for k in people if k not in table[ours]]
    if missing:
        msg = (f"**Provisional results. Untested cases ({len(missing)})** " if en
               else f"**還有 {len(missing)} 人沒測，以下都是暫時的結果：** ")
        out += ["", msg + (", " if en else "、").join(missing[:20]) + ("…" if len(missing) > 20 else "")]
    for name in names[1:]:
        untested = [pid for pid in people if pid not in table[name]]
        if untested:
            label = (f"**{name} — untested cases ({len(untested)})** " if en
                     else f"**{name} 還有 {len(untested)} 人沒測** ")
            out += ["", label + (", " if en else "、").join(untested[:20]) + ("…" if len(untested) > 20 else "")]
    if silent:
        out += ["", (f"Rows with unreported needs ({silent}). Missing values count as unmet." if en
                     else f"有 {silent} 筆沒有回報全部需求，沒回報的算沒做到。")]
    out += ["", "| | " + " | ".join(names) + " |", "| --- |" + " ---: |" * len(names)]

    def line(label, cell):
        out.append(f"| {label} | " + " | ".join(cell(table[n]) for n in names) + " |")
    line("Completed" if en else "做完任務", lambda t: f"{sum(v[3]['done'] for v in t.values())}/{len(t)}")
    levels = ["Very satisfied", "Satisfied", "Neutral", "Dissatisfied"] if en else LEVELS
    for i, name in enumerate(levels):
        line(name, lambda t: str(sum(v[1] == i for v in t.values())) + ("" if en else " 人"))
    line("Untested" if en else "沒測到", lambda t: str(len(people) - len(t)) + ("" if en else " 人"))
    line("Mean score" if en else "平均分數", lambda t: f"{statistics.mean(v[0] for v in t.values()):.1f}")
    done_steps = lambda t: [v[3]["steps"] for v in t.values() if v[3]["done"] and v[3]["steps"] is not None]
    line("Median steps to completion" if en else "做完的人步數中位數",
         lambda t: f"{statistics.median(done_steps(t)):g}" if done_steps(t) else "—")
    for key, label in EVIDENCE.items():
        line(f"Evidence ({key})" if en else f"根據：{label}",
             lambda t: str(sum(v[3]["evidence"] == key for v in t.values())) + ("" if en else " 筆"))

    if len(names) > 1:
        rows = [compare(table[ours], table[n], n, r, len(people), en) for n in names[1:]]
        tested = [c for c in rows if not c["why"]]
        fixed = holm([sign_p(c["win"], c["lose"]) if c["both"] == c["size"] else 1.0 for c in tested])
        ps = {c["name"]: p for c, p in zip(tested, fixed)}
        header = ("| Compared with | Wins | Losses | Ties | Win rate excluding ties | 95% interval | p | Verdict |" if en
                  else "| 對手 | 勝 | 負 | 平 | 勝率（不計平手） | 95% 區間 | p 值 | 判定 |")
        out += ["", header, "| --- | ---: | ---: | ---: | ---: | --- | ---: | --- |"]
        base_verdicts = {}
        for c in rows:
            win, lose, p = c["win"], c["lose"], ps.get(c["name"], 1.0)
            ready = not c["why"] and c["both"] == c["size"]
            rate = f"{win / (win + lose):.0%}" if c["both"] == c["size"] and win + lose else "—"
            ci = "—"
            if ready and win + lose:
                low, high = interval(win, lose)
                ci = f"{low:.0%}–{high:.0%}"
            v = verdict(c, p, len(tested), en)
            base_verdicts[c["name"]] = v
            out.append(f"| {c['name']} | {win} | {lose} | {c['both'] - win - lose} | {rate} | "
                       f"{ci} | {('<0.001' if p < 0.001 else f'{p:.3f}') if ready else '—'} | {v} |")
        if tested and en:
            adjustment = f" Holm correction covers {len(tested)} comparisons." if len(tested) > 1 else ""
            out += ["", "Each p value comes from a two-sided exact paired sign test with a 0.05 threshold."
                    + adjustment + " Inference is limited to these simulations. Human outcomes may differ."]
            if len(lock["panels"]) > 1:
                out += ["", f"This rubric covers {len(lock['panels'])} panels. Report every panel to avoid selection bias."]
        elif tested:
            out += ["", "p 值來自同一人用兩款的配對檢定（精確、雙尾），小於 0.05 才說顯著" + (f"；一次比 {len(tested)} 款，已校正" if len(tested) > 1 else "") +
                    "。顯著只代表這批模擬使用者：同一個模型扮的人比真人像彼此，不能推論到真正的使用者。"]
            if len(lock["panels"]) > 1:
                out += ["", f"這把標準鎖過 {len(lock['panels'])} 份名單。每一份的結果都要列出來，只挑顯著的那份會騙人。"]
        out += [""] + [c["said"] for c in rows if c["both"] == c["size"]]
        if a.sensitivity:
            out += sensitivity_section(table, ours, names[1:], r, people, panel["goals"], base_verdicts, en)

    unmet, flags, stuck = collections.Counter(), collections.Counter(), []
    for k, (_, level, got, row) in table[ours].items():
        flags.update(row["flags"])
        if level > 0:
            unmet.update(x for x, g in got.items() if g < 1)
        if not row["done"]:
            if en:
                stuck.append(f"- {k} ({people[k]['goal']}) — {row.get('note') or 'No reason recorded'}")
            else:
                stuck.append(f"- {k}（{people[k]['goal']}）：{row.get('note') or '沒有寫原因'}")
    if unmet:
        if en:
            out += ["", f"**Unmet needs below the highest rating for {ours}**", ""]
            out += [f"- {x} ({c})" for x, c in unmet.most_common(12)]
        else:
            out += ["", f"{ours}沒有到「非常滿意」的人，缺的是：" + "；".join(f"{x} {c} 人" for x, c in unmet.most_common(12)) + "。"]
    if flags:
        if en:
            out += ["", f"**Obstacles for {ours}**", ""] + [f"- {x} ({c})" for x, c in flags.most_common()]
        else:
            out += ["", f"{ours}過程中的阻礙：" + "；".join(f"{x} {c} 次" for x, c in flags.most_common()) + "。"]
    if stuck:
        out += ["", f"**Incomplete tasks for {ours}**" if en else f"{ours}沒做完任務的人：", ""] + stuck
    text = "\n".join(out)
    print(text)
    if a.out:
        save(a.out, text + "\n", [a.rubric, a.panel, a.results, a.rubric + ".lock"], a.force)


def sensitivity_section(table, ours, rivals, r, people, goals, base_verdicts, en=False):
    """事後敏感度重算（只看完成率、平手門檻加倍、逐一移除任務），檢查原本結論是否翻盤。"""
    lines = [
        "",
        "**Post-hoc sensitivity checks** (recalculated after locking; does not replace the primary verdict)" if en
        else "**事後敏感度重算**（鎖定後另行檢驗，不取代主判定）",
        "",
        "| Compared with | Assumption | Wins | Losses | Ties | p | Recomputed verdict | Change |" if en
        else "| 對手 | 改換假設 | 勝 | 負 | 平 | p 值 | 重算判定 | 是否翻盤 |",
        "| --- | --- | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    goal_ids = [g["id"] for g in goals if any(p["goal"] == g["id"] for p in people.values())]
    wider_r = dict(r, tie=r["tie"] * 2)
    scenarios = [
        ("Completion only" if en else "只看有沒有做完", None, r, True),
        (f"2x tie band ({wider_r['tie']:g})" if en else f"平手範圍加倍（{wider_r['tie']:g} 分）", None, wider_r, False),
    ]
    if len(goal_ids) > 1:
        for gid in goal_ids:
            scenarios.append((f"Drop goal `{gid}`" if en else f"拿掉任務 `{gid}`", gid, r, False))

    for label, drop_goal, alt_r, done_only in scenarios:
        kept = {pid for pid, p in people.items() if p["goal"] != drop_goal} if drop_goal else set(people)
        sub_ours = {k: v for k, v in table[ours].items() if k in kept}
        comps = []
        for rival in rivals:
            sub_theirs = {k: v for k, v in table[rival].items() if k in kept}
            c = compare(sub_ours, sub_theirs, rival, alt_r, len(kept), en)
            if done_only:
                both = [k for k in sub_ours if k in sub_theirs]
                c["win"] = sum(sub_ours[k][3]["done"] and not sub_theirs[k][3]["done"] for k in both)
                c["lose"] = sum(sub_theirs[k][3]["done"] and not sub_ours[k][3]["done"] for k in both)
            comps.append(c)
        tested = [c for c in comps if not c["why"]]
        fixed = holm([sign_p(c["win"], c["lose"]) if c["both"] == c["size"] else 1.0 for c in tested])
        ps = {c["name"]: p for c, p in zip(tested, fixed)}
        for c in comps:
            ready = not c["why"] and c["both"] == c["size"]
            p = ps.get(c["name"], 1.0)
            v = verdict(c, p, max(1, len(tested)), en)
            base = base_verdicts.get(c["name"], "")
            if not ready:
                tag = "—"
            else:
                def _polarity(text):
                    if text.startswith(("Significantly higher", "顯著勝出")):
                        return "sig_win"
                    if text.startswith(("Significantly lower", "顯著落後")):
                        return "sig_lose"
                    return "non_sig"
                flipped = _polarity(base) != _polarity(v)
                tag = ("FLIPS" if flipped else "holds") if en else ("**翻盤**" if flipped else "維持")
            p_str = ("<0.001" if p < 0.001 else f"{p:.3f}") if ready else "—"
            lines.append(f"| {c['name']} | {label} | {c['win']} | {c['lose']} | {c['both'] - c['win'] - c['lose']} | {p_str} | {v} | {tag} |")
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("freeze", help="鎖定標準和名單 / lock the rubric and panels before testing")
    f.add_argument("rubric", help="評分標準，從 assets/rubric.default.json 複製 / scoring rules")
    f.add_argument("panel", nargs="+", help="make_panel.py 產生的名單，可以多份 / panel files")
    s = sub.add_parser("run", help="計分並和競品比 / score results and compare products")
    s.add_argument("rubric", help="鎖定過的標準 / locked rubric")
    s.add_argument("panel", help="鎖定過的名單 / locked panel")
    s.add_argument("results", help="測試結果，一行一筆 / results, one JSON object per line")
    s.add_argument("--lang", choices=("zh", "en"), default="zh", help="報告語言 / report language (default zh)")
    s.add_argument("--ours", required=True, help="結果檔裡我們的產品名稱 / our product name in the results")
    s.add_argument("--sensitivity", action="store_true", help="附上事後敏感度重算（只看完成率、平手加倍、逐一拿掉任務）/ add post-hoc sensitivity checks")
    s.add_argument("-o", "--out", help="另存成 Markdown 檔 / also save the report")
    s.add_argument("--force", action="store_true", help="允許覆蓋已存在的輸出檔 / overwrite the output file")
    a = ap.parse_args()
    freeze(a) if a.cmd == "freeze" else run(a)


if __name__ == "__main__":
    main()
