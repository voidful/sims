#!/usr/bin/env python3
"""從設定檔抽出一批模擬使用者。同一個 seed 永遠得到同一批人。

  python3 make_panel.py panel.config.json -o panel.json            # 抽人
  python3 make_panel.py panel.config.json -o fresh.json --seed 2   # 換一批沒看過的人
  python3 make_panel.py panel.config.json -o lap1.json --lap 1     # 同一批人，換設備、深淺對調
  python3 make_panel.py panel.config.json -o panel.json --deep 8   # 另外標出 8 位差異最大的人做深訪

設定檔格式見 assets/panel.example.json。只用標準函式庫。
"""
import argparse, itertools, json, random, sys


def quota(weights, n, rng):
    """依權重分配名額，每個選項至少一人（名額夠的話），再洗牌。"""
    names = [k for k, w in weights.items() if w > 0]
    if not names:
        sys.exit("有一個軸沒有任何權重大於 0 的選項")
    total = sum(weights[k] for k in names)
    floor = 1 if n >= len(names) else 0
    left = n - floor * len(names)
    raw = {k: left * weights[k] / total for k in names}
    count = {k: floor + int(raw[k]) for k in names}
    order = sorted(names, key=lambda k: raw[k] - int(raw[k]), reverse=True)
    for k in itertools.islice(itertools.cycle(order), n - sum(count.values())):
        count[k] += 1
    out = [k for k in names for _ in range(count[k])]
    rng.shuffle(out)
    return out


def clashes(person, rules):
    """rules: [{"device": ["手錶"], "scene": ["整理大量檔案"]}]，所有條件同時成立就是不合理的組合。"""
    return any(all(person.get(a) in (v if isinstance(v, list) else [v]) for a, v in r.items()) for r in rules)


def pairs_seen(people, axes):
    return {(a, p[a], b, p[b]) for p in people for a, b in itertools.combinations(axes, 2)}


def build(cfg, n, seed):
    rng = random.Random(seed)
    axes = {k: v for k, v in cfg["axes"].items()}
    goals = {g["id"]: g for g in cfg["goals"]}
    columns = dict(axes, goal={g: goals[g].get("weight", 1) for g in goals})
    rules = list(cfg.get("exclude", []))
    for g in goals.values():
        for axis, allowed in g.get("only_if", {}).items():
            bad = [v for v in axes[axis] if v not in allowed]
            if bad:
                rules.append({"goal": [g["id"]], axis: bad})

    people = [{} for _ in range(n)]
    done = []
    for axis, weights in columns.items():
        best, best_score = None, -1
        for _ in range(40):  # 多洗幾次牌，留下兩兩組合最多的那次
            col = quota(weights, n, rng)
            score = len({(b, p[b], v) for p, v in zip(people, col) for b in done})
            if score > best_score:
                best, best_score = col, score
        for p, v in zip(people, best):
            p[axis] = v
        done.append(axis)

    # 不合理的組合：跟別人交換一個值，不改名額
    for _ in range(200):
        bad = [i for i, p in enumerate(people) if clashes(p, rules)]
        if not bad:
            break
        for i in bad:
            if not clashes(people[i], rules):
                continue
            for j in rng.sample(range(n), n):
                axis = rng.choice(done)
                a, b = people[i], people[j]
                before = clashes(a, rules) + clashes(b, rules)
                a[axis], b[axis] = b[axis], a[axis]
                if clashes(a, rules) + clashes(b, rules) < before:
                    break
                a[axis], b[axis] = b[axis], a[axis]
    # 名額本身湊不攏的（例如要用手錶的任務比手錶多），才改掉那個人的一個值
    adjusted = 0
    for p in people:
        if not clashes(p, rules):
            continue
        options = [(a, v) for a in reversed(done) for v in columns[a] if columns[a][v] > 0 and not clashes({**p, a: v}, rules)]
        if options:
            axis, value = rng.choice([o for o in options if o[0] == options[0][0]])
            p[axis] = value
            adjusted += 1
    left = sum(clashes(p, rules) for p in people)

    needs = cfg.get("needs", {})
    k = min(cfg.get("needs_per_person", 4), len(needs))
    for i, p in enumerate(people):
        pool, mine = dict(needs), []
        for _ in range(k):  # 第一個抽到的是他最在意的
            pick = rng.choices(list(pool), weights=list(pool.values()))[0]
            mine.append(pick)
            del pool[pick]
        p["needs"] = mine
    width = len(str(n))
    people = [dict(id=f"U{i + 1:0{max(3, width)}d}", **p) for i, p in enumerate(people)]
    return people, list(axes), adjusted, left


def lap(people, cfg, turn):
    """同一批人換一台操作方式相同的設備；第偶數輪另外把深淺色對調。"""
    groups = cfg.get("device_groups") or {"all": list(cfg["axes"].get("device", {}))}
    where = {d: g for g in groups.values() for d in g}
    looks = list(cfg["axes"].get("appearance", {}))
    pinned = {g["id"] for g in cfg["goals"] if g.get("keep_device")}
    moved = 0
    for p in people:
        g = where.get(p.get("device"), [])
        if len(g) > 1 and p["goal"] not in pinned:
            p["device_from"] = p["device"]
            step = turn % len(g) or 1
            p["device"] = g[(g.index(p["device"]) + step) % len(g)]
            moved += 1
        if turn % 2 == 0 and len(looks) == 2:
            p["appearance"] = looks[1 - looks.index(p["appearance"])]
    return moved


def pick_deep(people, axes, n):
    """挑彼此差最多的 n 位，避免深訪都是同一種人。"""
    if n <= 0:
        return []
    keys = axes + ["goal"]
    freq = {(a, p[a]): sum(q[a] == p[a] for q in people) for p in people for a in keys}
    first = min(people, key=lambda p: sum(freq[a, p[a]] for a in keys))  # 從最少見的人開始
    chosen = [first]
    while len(chosen) < min(n, len(people)):
        rest = [p for p in people if p not in chosen]
        chosen.append(max(rest, key=lambda p: (min(sum(p[a] != c[a] for a in keys) for c in chosen),
                                               sum(p[a] != c[a] for c in chosen for a in keys))))
    return [p["id"] for p in chosen]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config")
    ap.add_argument("-o", "--out", default="panel.json")
    ap.add_argument("--size", type=int)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--lap", type=int, default=0)
    ap.add_argument("--deep", type=int, default=0)
    a = ap.parse_args()
    cfg = json.load(open(a.config, encoding="utf-8"))
    n = a.size or cfg.get("size", 200)
    seed = a.seed if a.seed is not None else cfg.get("seed", 1)
    people, axes, adjusted, left = build(cfg, n, seed)
    moved = lap(people, cfg, a.lap) if a.lap else 0
    deep = pick_deep(people, axes, a.deep)
    json.dump({"product": cfg.get("product", ""), "seed": seed, "lap": a.lap, "goals": cfg["goals"],
               "deep": deep, "people": people}, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    cols = axes + ["goal"]
    names = {**{x: cfg["axes"][x] for x in axes}, "goal": {g["id"]: 1 for g in cfg["goals"]}}
    possible = sum(len(names[x]) * len(names[y]) for x, y in itertools.combinations(cols, 2))
    seen = len(pairs_seen(people, cols))
    print(f"{n} 人，seed {seed}" + (f"，第 {a.lap} 輪換了 {moved} 人的設備" if a.lap else "") + f" → {a.out}")
    print(f"兩兩組合涵蓋 {seen}/{possible}（{seen / possible:.0%}）；其餘是人數不夠或被排除的組合")
    for c in cols:
        count = {v: sum(p[c] == v for p in people) for v in names[c]}
        print(f"  {c}: " + "、".join(f"{v} {k}" for v, k in count.items()))
        missing = [v for v, k in count.items() if k == 0]
        if missing:
            print(f"    沒有抽到：{'、'.join(missing)}")
    if adjusted:
        print(f"名額湊不攏，改了 {adjusted} 人的一個條件，所以人數和設定的比例略有出入")
    if deep:
        print("深訪名單：" + "、".join(deep))
    if left:
        print(f"警告：還有 {left} 人的組合不合理，檢查 exclude / only_if 是否互相矛盾", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
