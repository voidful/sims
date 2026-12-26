"""讀檔、寫檔、檢查數值。錯誤一律說清楚是哪個檔、哪一行、怎麼改。"""
import json, os, sys


def die(msg):
    sys.exit("錯誤：" + msg)


def parse(text, where):
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        spot = where if "第" in where else f"{where} 第 {e.lineno} 行第 {e.colno} 個字"
        die(f"{spot} 不是正確的 JSON（{e.msg}）。常見原因：多了註解、結尾多一個逗號、用了全形的「，」「：」或引號。")


def read(path):
    try:
        return open(path, encoding="utf-8-sig").read()  # 記事本存檔會多一個 BOM
    except FileNotFoundError:
        die(f"找不到 {path}")
    except UnicodeDecodeError:
        die(f"{path} 不是 UTF-8 編碼，請另存成 UTF-8")


def load(path):
    data = parse(read(path), path)
    if not isinstance(data, dict):
        die(f"{path} 最外層要是 {{ }}")
    return data


def save(path, text, inputs=(), force=False):
    """不蓋掉輸入檔；目標已存在而且內容不同時，要明講 --force 才蓋。"""
    if any(os.path.exists(i) and os.path.realpath(i) == os.path.realpath(path) for i in inputs):
        die(f"輸出 {path} 和輸入是同一個檔案，換一個檔名")
    if os.path.exists(path) and not force and open(path, encoding="utf-8", errors="replace").read() != text:
        die(f"{path} 已經存在而且內容不同。換一個檔名，或加 --force 覆蓋。")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def number(value, where, low=0, high=None):
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and value >= low and (high is None or value <= high)
    if not ok:
        die(f"{where} 要是{f' {low} 到 {high} 之間' if high is not None else f'不小於 {low} '}的數字，現在是 {json.dumps(value, ensure_ascii=False)}")
    return value
