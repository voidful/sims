#!/usr/bin/env python3
"""從設定檔抽出一批模擬使用者。同一個 seed 永遠得到同一批人。

  python3 make_panel.py panel.config.json -o panel.json            # 人數自動算：任兩個條件的搭配都至少出現一次
  python3 make_panel.py panel.config.json -o duel.json --size 30   # 指定人數，照權重分配；比輸贏要幾位看 howmany.py
  python3 make_panel.py panel.config.json -o fresh.json --seed 2   # 換一批沒看過的人
  python3 make_panel.py panel.config.json -o lap1.json --lap 1     # 同一批人換設備；第 2 輪再加上深淺對調
  python3 make_panel.py panel.config.json -o panel.json --deep 8   # 另外標出 8 位差異最大的人做深訪

範例在 assets/panel.example.json，每個欄位的意思在 references/files.md。只用標準函式庫。
"""
import argparse, itertools, json, random, sys

sys.dont_write_bytecode = True
from common import die, load, number, save

RESERVED = {"id", "goal", "needs", "device_from"}


def check(cfg, path):
    """名字打錯的規則不會生效，也不會有人發現，所以開始前全部核對。"""
    axes, goals = cfg.get("axes"), cfg.get("goals")
    if not isinstance(axes, dict) or not axes:
        die(f"{path} 的 axes 至少要有一個軸，例如 {{\"device\": {{\"iPhone\": 3, \"桌機\": 1}}}}")
    if not isinstance(goals, list) or not goals:
        die(f"{path} 的 goals 至少要有一件使用者要做的事")
    for axis, options in axes.items():
        if axis in RESERVED:
            die(f"軸不能叫 {axis}，這個名字腳本自己要用")
        if not isinstance(options, dict) or not options:
            die(f"軸 {axis} 要寫成 {{選項: 權重}}")
        for name, w in options.items():
            number(w, f"軸 {axis} 的「{name}」權重")
        if not any(options.values()):
            die(f"軸 {axis} 的權重全部是 0，沒有人可以抽")
    ids = []
    for g in goals:
        if not isinstance(g, dict) or not g.get("id") or not g.get("say"):
            die(f"每個 goal 都要有 id 和 say：{json.dumps(g, ensure_ascii=False)}")
        if g["id"] in ids:
            die(f"goal 的 id 重複：{g['id']}")
        ids.append(g["id"])
        number(g.get("weight", 1), f"goal {g['id']} 的 weight")
        if g.get("budget") is not None:
            number(g["budget"], f"goal {g['id']} 的 budget", 1)
    if not any(g.get("weight", 1) for g in goals):
        die("goals 的 weight 全部是 0")
    rules = [("exclude", x) for x in cfg.get("exclude", [])] + [(f"goal {g['id']} 的 only_if", g["only_if"]) for g in goals if g.get("only_if")]
    for where, rule in rules:
        for axis, values in rule.items():
            known = ids if axis == "goal" and where == "exclude" else axes.get(axis)
            if known is None:
                die(f"{where} 用了不存在的軸「{axis}」，現有的是：{'、'.join(axes)}")
            for v in values if isinstance(values, list) else [values]:
                if v not in known:
                    die(f"{where} 的 {axis} 沒有「{v}」這個選項，現有的是：{'、'.join(known)}")
    for name, group in (cfg.get("device_groups") or {}).items():
        for d in group:
            if d not in axes.get("device", {}):
                die(f"device_groups 的 {name} 裡，「{d}」不在 device 軸")
    for name, w in cfg.get("needs", {}).items():
        if not number(w, f"需求「{name}」的權重"):
            die(f"需求「{name}」的權重是 0，永遠抽不到；不需要就刪掉")
    if "actors" in cfg:
        if not isinstance(cfg["actors"], list):
            die(f"{path} 的 actors 要寫成陣列")
        seen_actors = set()
        for actor in cfg["actors"]:
            if not isinstance(actor, dict) or not isinstance(actor.get("id"), str) or not actor["id"].strip():
                die(f"{path} 的每個 actor 都要有非空白的 id")
            aid = actor["id"].strip()
            if aid in seen_actors:
                die(f"{path} 的 actor id 重複：{aid}")
            seen_actors.add(aid)
            kind = actor.get("kind", "organization")
            if kind not in ("person", "organization"):
                die(f"{path} 的 actor {aid} 的 kind 必須是 person 或 organization")


def build_rules(cfg):
    rules = list(cfg.get("exclude", []))
    for g in cfg["goals"]:
        for axis, allowed in g.get("only_if", {}).items():
            allowed = allowed if isinstance(allowed, list) else [allowed]
            bad = [v for v in cfg["axes"][axis] if v not in allowed]
            if bad:
                rules.append({"goal": [g["id"]], axis: bad})
    return rules


def quota(weights, n, rng):
    """依權重分配名額，每個選項至少一人（名額夠的話），再洗牌。"""
    names = [k for k, w in weights.items() if w > 0]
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
    rules = build_rules(cfg)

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

    return people, adjusted, left


def dress(people, cfg, seed):
    """每人配上在意的事和編號。"""
    rng, needs = random.Random(f"{seed}-needs"), cfg.get("needs", {})
    k = min(cfg.get("needs_per_person", 4), len(needs))
    for p in people:
        pool, mine = dict(needs), []
        for _ in range(k):  # 第一個抽到的是他最在意的
            pick = rng.choices(list(pool), weights=list(pool.values()))[0]
            mine.append(pick)
            del pool[pick]
        p["needs"] = mine
    width = max(3, len(str(len(people))))
    return [dict(id=f"U{i + 1:0{width}d}", **p) for i, p in enumerate(people)]


def cover(cfg, seed, tries=30):
    """人數不指定時用。每次補一位能帶來最多新搭配的人，直到任兩個條件的可行搭配都出現過。"""
    rng, rules = random.Random(seed), build_rules(cfg)
    columns = {k: [o for o, w in v.items() if w > 0] for k, v in cfg["axes"].items()}
    columns["goal"] = [g["id"] for g in cfg["goals"] if g.get("weight", 1) > 0]
    ruled = {a for r in rules for a in r}
    key = lambda a, x, b, y: (a, x, b, y) if a < b else (b, y, a, x)

    def finish(p, order, left):
        """把其他條件補滿；補不出合理的人就回傳 None。"""
        if clashes(p, rules):
            return None
        if not order:
            return p
        axis, gain = order[0], {}
        for v in columns[axis]:
            gain[v] = sum(key(axis, v, b, y) in left for b, y in p.items()) + rng.random()
        return next((q for v in sorted(gain, key=gain.get, reverse=True) if (q := finish({**p, axis: v}, order[1:], left))), None)

    left = {key(a, x, b, y) for a, b in itertools.combinations(columns, 2) for x in columns[a] for y in columns[b]}
    people = []
    while left:
        best, best_score = None, 0
        for a, x, b, y in rng.sample(sorted(left), min(tries, len(left))):
            rest = [c for c in columns if c not in (a, b)]
            rng.shuffle(rest)
            p = finish({a: x, b: y}, sorted(rest, key=lambda c: c not in ruled), left)  # 有規則的先決定，矛盾才會早點發現
            if p is None:
                left.discard((a, x, b, y))  # 規則排除掉的搭配
                continue
            score = sum(key(c, p[c], d, p[d]) in left for c, d in itertools.combinations(p, 2))
            if score > best_score:
                best, best_score = p, score
        if best:
            people.append({c: best[c] for c in columns})
            left -= {key(c, best[c], d, best[d]) for c, d in itertools.combinations(best, 2)}
    return people


def lap(people, cfg, turn):
    """同一批人換一台操作方式相同的設備；第偶數輪另外把深淺色對調。"""
    groups = cfg.get("device_groups") or {"all": list(cfg["axes"].get("device", {}))}
    where = {d: g for g in groups.values() for d in g}
    looks = list(cfg["axes"].get("appearance", {}))
    pinned = {g["id"] for g in cfg["goals"] if g.get("keep_device")}
    rules = build_rules(cfg)
    moved = 0
    for p in people:
        g = where.get(p.get("device"), [])
        if len(g) > 1 and p["goal"] not in pinned:
            at = g.index(p["device"])
            for i in range(len(g) - 1):  # 換到第一台不違反規則的設備，都不行就留在原本那台
                new = g[(at + 1 + (turn - 1 + i) % (len(g) - 1)) % len(g)]
                if cfg["axes"]["device"][new] > 0 and not clashes({**p, "device": new}, rules):
                    p["device_from"], p["device"] = p["device"], new
                    moved += 1
                    break
        if turn % 2 == 0 and len(looks) == 2:
            other = looks[1 - looks.index(p["appearance"])]
            if not clashes({**p, "appearance": other}, rules):
                p["appearance"] = other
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


def render_cards(payload, axes):
    """將名單轉成可直接微調的人物卡草稿（若標了 --deep 則只輸出深訪名單，並包含機構／利害關係人角色）。"""
    goals = {g["id"]: g for g in payload["goals"]}
    deep_ids = payload.get("deep") or []
    by_id = {p["id"]: p for p in payload["people"]}
    chosen = [by_id[i] for i in deep_ids if i in by_id] if deep_ids else payload["people"]
    lines = [
        f"# {payload.get('product') or '產品'} · 人物卡草稿",
        "",
        f"由 `make_panel.py` 產生（seed {payload['seed']}、lap {payload['lap']}，共 {len(payload['people'])} 人"
        + (f"，以下為差異最大的 {len(chosen)} 位深訪名單" if deep_ids else "") + "）。"
        "尚未補上真人評論或客服紀錄的部分，預設標記為「假設」。",
        "",
    ]
    for p in chosen:
        g = goals.get(p["goal"], {})
        traits = "；".join(f"{a}={p[a]}" for a in axes if a in p)
        lines += [
            f"### {p['id']} · {p['goal']}",
            f"- 條件與設備：{traits}",
            f"- 要做的事（用他的話）：「{g.get('say', p['goal'])}」",
            f"- 最在意的事：{'、'.join(p.get('needs') or []) or '（待補）'}",
            "- 不知道的事：（待補：寫明他不具備的背景知識）",
            "- 根據：假設（有真人評論、客服信或訪談原句時請補上來源與日期）",
            "",
        ]
    if payload.get("actors"):
        lines += ["## 機構與利害關係人角色", ""]
        for actor in payload["actors"]:
            lines += [
                f"### {actor['id']} · {actor.get('name', actor['id'])}（{actor.get('kind', 'organization')}）",
                f"- 角色：{actor.get('role') or '（待補）'}",
                f"- 說明：{actor.get('summary') or '（待補）'}",
                "",
            ]
    return "\n".join(lines).rstrip() + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config", help="設定檔 / panel config (JSON)")
    ap.add_argument("-o", "--out", default="panel.json", help="輸出檔，預設 panel.json / output file")
    ap.add_argument("--size", type=int, help="人數，蓋過設定檔的 size；都不寫就自動算到搭配齊全 / number of people; omit to cover every pair of conditions")
    ap.add_argument("--seed", type=int, help="換號碼就換一批人 / change it to draw different people")
    ap.add_argument("--lap", type=int, default=0, help="第幾輪重測：同一批人換設備 / retest lap: same people, other devices")
    ap.add_argument("--deep", type=int, default=0, help="標出幾位差異最大的人做深訪 / how many most-different people to interview in depth")
    ap.add_argument("--cards", help="同時輸出人物卡草稿 Markdown（例如 sims/personas.md）/ also export starter persona cards")
    ap.add_argument("--force", action="store_true", help="允許覆蓋已存在的輸出檔 / overwrite the output file")
    a = ap.parse_args()
    cfg = load(a.config)
    check(cfg, a.config)
    n = a.size if a.size is not None else cfg.get("size")
    if n is not None and (not isinstance(n, int) or isinstance(n, bool) or n < 1):
        die(f"人數要是 1 以上的整數，現在是 {n}。不寫人數就自動算")
    seed, axes = a.seed if a.seed is not None else cfg.get("seed", 1), list(cfg["axes"])
    people, adjusted, left = build(cfg, n, seed) if n else (cover(cfg, seed), 0, 0)
    if not people:
        die("沒有任何一種人符合規則，檢查 exclude / only_if 是否互相矛盾")
    auto, n, people = n is None, len(people), dress(people, cfg, seed)
    moved = lap(people, cfg, a.lap) if a.lap else 0
    deep = pick_deep(people, axes, a.deep)
    payload = {"product": cfg.get("product", ""), "seed": seed, "lap": a.lap, "goals": cfg["goals"],
               "deep": deep, "people": people}
    if "actors" in cfg:
        payload["actors"] = cfg["actors"]
    save(a.out, json.dumps(payload, ensure_ascii=False, indent=1), [a.config], a.force)
    if a.cards:
        save(a.cards, render_cards(payload, axes), [a.config, a.out], a.force)

    cols = axes + ["goal"]
    names = {**{x: cfg["axes"][x] for x in axes}, "goal": {g["id"]: 1 for g in cfg["goals"]}}
    possible = sum(len(names[x]) * len(names[y]) for x, y in itertools.combinations(cols, 2))
    seen = len(pairs_seen(people, cols))
    print(f"{n} 人，seed {seed}" + (f"，第 {a.lap} 輪換了 {moved} 人的設備" if a.lap else "") + f" → {a.out}")
    if a.cards:
        print(f"人物卡草稿 → {a.cards}")
    if possible:
        rest = "其餘是規則排除的，所以再加人也不會有新搭配" if auto else "其餘是人數不夠或被排除的"
        print(f"任兩個條件的搭配（例如 iPhone SE × 很暗）出現了 {seen}/{possible} 種（{seen / possible:.0%}）" + (f"；{rest}" if seen < possible else ""))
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
