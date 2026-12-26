#!/usr/bin/env python3
"""要幾位模擬使用者才夠。找問題看「還有沒有新發現」，比輸贏看「差多少才算數」。

  python3 howmany.py enough findings.jsonl                # 找問題：現在可以停了嗎
  python3 howmany.py compare                              # 比輸贏：各種差距各要幾位
  python3 howmany.py compare --better 50 --worse 10       # 預期 50% 的人只有我們做得好、10% 的人只有對手做得好
  python3 howmany.py compare --better 50 --worse 10 --rivals 3

findings.jsonl 每行一位，照上場順序：{"person": "U1", "found": ["送出鍵被蓋住", "提示是美國格式"]}
同一個問題要用同一個名字。文獻出處在 references/sources.md。只用標準函式庫。
"""
import argparse, functools, math, sys

sys.dont_write_bytecode = True
from common import die, number, parse, read

ALPHA, POWER = 0.05, 0.8
BASE, RUN, NEW = 4, 2, 0.05  # Guest 等 2020：前 4 位當底，看最近 2 位帶來多少新的


def sign_p(win, lose):
    """兩邊其實一樣好時，出現這麼懸殊（或更懸殊）結果的機率。雙尾、精確計算。"""
    n = win + lose
    tail = sum(math.comb(n, k) for k in range(max(win, lose), n + 1))
    return min(1.0, 2 * tail / 2 ** n)


def holm(ps):
    """一次比好幾款，總有一款會碰巧顯著，所以一起校正。"""
    out, worst = [0.0] * len(ps), 0.0
    for rank, i in enumerate(sorted(range(len(ps)), key=lambda i: ps[i])):
        worst = max(worst, min(1.0, ps[i] * (len(ps) - rank)))
        out[i] = worst
    return out


def interval(win, lose, alpha=ALPHA):
    """勝率的精確區間（Clopper-Pearson），和 sign_p 用同一套算法，結論不會互相打架。"""
    n = win + lose
    if not n:
        return 0.0, 1.0

    def solve(k, want):  # 找出 p，讓「至少贏 k 次」的機率剛好是 want
        low, high = 0.0, 1.0
        for _ in range(60):
            mid = (low + high) / 2
            if sum(math.comb(n, i) * mid ** i * (1 - mid) ** (n - i) for i in range(k, n + 1)) < want:
                low = mid
            else:
                high = mid
        return low
    return (solve(win, alpha / 2) if win else 0.0), (solve(win + 1, 1 - alpha / 2) if lose else 1.0)


@functools.lru_cache(maxsize=None)
def hit(d, share, alpha):
    """d 位分出高下時，測出「我們顯著較好」的機率。"""
    need = next((w for w in range(d // 2 + 1, d + 1) if sign_p(w, d - w) < alpha), None)
    return 0.0 if need is None else sum(math.comb(d, w) * share ** w * (1 - share) ** (d - w) for w in range(need, d + 1))


def power(n, better, worse, alpha=ALPHA):
    """n 位都用過兩款，而且真的有這種差距時，測得出來的機率。"""
    apart = better + worse
    return sum(math.comb(n, d) * apart ** d * (1 - apart) ** (n - d) * hit(d, better / apart, alpha) for d in range(1, n + 1))


def pairs_needed(better, worse, rivals=1, target=POWER, limit=300):
    """最少幾位。多一位時機率偶爾會掉一點點，所以連續三個人數都達標才算。"""
    streak = 0
    for n in range(5, limit + 3):
        streak = streak + 1 if power(n, better, worse, ALPHA / rivals) >= target else 0
        if streak == 3:
            return n - 2
    return None


def compare(a):
    if (a.better is None) != (a.worse is None):
        die("--better 和 --worse 要一起給")
    number(a.rivals, "--rivals", 1, 20)
    if a.better is None:
        print(f"和 {a.rivals} 款比，同一位兩款都用。八成機會測得出來、p < 0.05 需要的人數：\n")
        print("| 只有我們做得好 | 只有對手做得好 | 需要幾位 |\n| ---: | ---: | ---: |")
        for better, worse in ((90, 0), (70, 10), (50, 0), (50, 10), (40, 10), (30, 10)):
            print(f"| {better}% | {worse}% | {pairs_needed(better / 100, worse / 100, a.rivals)} |")
        print("\n其餘的人兩款沒差別。差距越小，要的人越多。先決定差多少才值得講，再選人數。")
        return
    better, worse = number(a.better, "--better", 0, 100) / 100, number(a.worse, "--worse", 0, 100) / 100
    if better + worse > 1:
        die("--better 加 --worse 不能超過 100")
    if better <= worse:
        die("--better 要大於 --worse；預期沒有差距就不用測輸贏")
    n = pairs_needed(better, worse, a.rivals)
    if n is None:
        die("差距太小，300 位都測不穩。這種差距請找真人做 A/B 測試。")
    print(f"需要 {n} 位，每位都用過我們和對手（{a.rivals} 款對手，共 {n * (a.rivals + 1)} 次操作）。")
    print(f"真的有這種差距時，測得出來的機率是 {power(n, better, worse, ALPHA / a.rivals):.0%}。人數先定好再開跑，中途不看結果加人。")


def enough(a):
    people, seen, fresh = [], set(), []
    for no, line in enumerate(read(a.findings).splitlines(), 1):
        if not line.strip():
            continue
        at = f"{a.findings} 第 {no} 行"
        row = parse(line, at)
        if not isinstance(row, dict) or "person" not in row or not isinstance(row.get("found"), list):
            die(f"{at} 要寫成 {{\"person\": \"U1\", \"found\": [\"問題名稱\"]}}，沒找到就寫 []")
        if not isinstance(row["person"], str) or not row["person"].strip():
            die(f"{at} 的 person 要填非空白字串")
        row["person"] = row["person"].strip()
        if any(not isinstance(item, str) or not item.strip() for item in row["found"]):
            die(f"{at} 的 found 請填問題名稱，沒找到就寫 []")
        if row["person"] in people:
            die(f"{at}：{row['person']} 重複了")
        found = {x.strip() for x in row["found"]}
        fresh.append(len(found - seen))
        seen |= found
        people.append(row["person"])
        if len(people) == BASE:
            base = len(seen)
    n = len(people)
    print(f"{n} 位，共 {len(seen)} 種問題。每位帶來的新問題：" + "、".join(f"{p} {k}" for p, k in zip(people, fresh)))
    if n < BASE + RUN:
        print(f"還不能判斷：至少要 {BASE + RUN} 位，再補 {BASE + RUN - n} 位。")
        return
    new = sum(fresh[-RUN:])
    share = new / base if base else (1.0 if new else 0.0)
    said = f"最近 {RUN} 位帶來 {new} 個新問題，是前 {BASE} 位的 {share:.0%}"
    if share <= NEW:
        print(f"可以停：{said}。這種使用者再加人，多半也是重複的。")
        print("連點、重新整理、斷網、貼怪字這類問題，加人也不會出現，要靠破壞關、眼睛關和讀原始碼。")
    else:
        print(f"再加 {RUN} 位：{said}，還沒降到 {NEW:.0%} 以下。")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("enough", help="找問題：可以停了嗎 / finding problems: can we stop adding people?")
    e.add_argument("findings", help="每行一位的 JSON，照上場順序 / one person per line, in order")
    c = sub.add_parser("compare", help="比輸贏：要幾位才測得出顯著 / how many people a significant comparison needs")
    c.add_argument("--better", type=float, help="預期幾 %% 的人只有我們做得好 / %% who do better only with ours")
    c.add_argument("--worse", type=float, help="預期幾 %% 的人只有對手做得好 / %% who do better only with theirs")
    c.add_argument("--rivals", type=int, default=1, help="同時和幾款比，預設 1 / number of rivals")
    a = ap.parse_args()
    enough(a) if a.cmd == "enough" else compare(a)


if __name__ == "__main__":
    main()
