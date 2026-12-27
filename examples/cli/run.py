"""Run or verify the offline surname example. No third-party packages or network."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SCRIPTS = ROOT / "scripts"
PRODUCT = "surname"
LANGUAGES = ("zh", "en")
NEEDS = {"保留完整姓氏": "Complete surname", "程式正常結束": "Successful exit"}


def labels(needs, lang):
    if lang == "en":
        return {NEEDS[key]: value for key, value in needs.items()}
    return needs


def invoke(script, *args, stdin=""):
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-B", str(script), *map(str, args)], input=stdin,
                          encoding="utf-8", capture_output=True, env=env, timeout=20)


def tool(script, *args):
    result = invoke(SCRIPTS / script, *args)
    if result.returncode:
        raise SystemExit(result.stderr.strip() or f"{script} exited {result.returncode}")
    return result.stdout


def exercise(person, lang):
    key, name = person["id"], person["surname"]
    by_stdin = person["entry"] == "stdin"
    args, stdin = ([], name + "\n") if by_stdin else (["--surname", name], "")
    run = invoke(HERE / "surname.py", *args, stdin=stdin)
    # Remove only the line ending printed by the tool. Interior spaces matter.
    actual = run.stdout[:-1] if run.stdout.endswith("\n") else run.stdout
    done = run.returncode == 0 and actual == name
    found = [] if done else ["S-02" if run.returncode else "S-01"]
    trace = {"person": key, "argv": ["surname.py", *args], "stdin": stdin, "expected": name,
             "exit": run.returncode, "stdout": run.stdout, "stderr": run.stderr, "actual": actual}
    needs = {"保留完整姓氏": int(actual == name), "程式正常結束": int(run.returncode == 0)}
    result = {"person": key, "product": PRODUCT, "done": done, "steps": 1,
              "needs": labels(needs, lang),
              "flags": [] if done else ["error"], "evidence": "scripted",
              "note": "" if done else f"{found[0]} · trace.jsonl / {key}"}
    return trace, result, {"person": key, "found": found}


def records(people, lang):
    traces, results, findings = zip(*(exercise(p, lang) for p in people))
    return {"trace.jsonl": traces, "results.jsonl": results, "findings.jsonl": findings}


def encode(row):
    return json.dumps(row, ensure_ascii=False, sort_keys=True)


def score(out, lang):
    return tool("score.py", "run", out / "rubric.json", out / "panel.json",
                out / "results.jsonl", "--ours", PRODUCT, "--lang", lang)


def draw(destination, lang):
    # Localize the example before drawing and freezing. The input strings,
    # axis order, sampling weights and seed are identical for both runs.
    config = HERE / "panel.config.json"
    if lang == "en":
        data = json.loads(config.read_text(encoding="utf-8"))
        data["goals"][0].update(say="Register my surname", done_when="The output preserves my full surname")
        data["needs"] = labels(data["needs"], lang)
        with tempfile.TemporaryDirectory() as scratch:
            translated = Path(scratch) / "config.json"
            translated.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            tool("make_panel.py", translated, "-o", destination)
    else:
        tool("make_panel.py", config, "-o", destination)
    return json.loads(destination.read_text(encoding="utf-8"))


def create(out, lang):
    out.mkdir(parents=True, exist_ok=False)
    panel = draw(out / "panel.json", lang)
    shutil.copyfile(ROOT / "assets/rubric.default.json", out / "rubric.json")
    tool("score.py", "freeze", out / "rubric.json", out / "panel.json")
    for filename, rows in records(panel["people"], lang).items():
        with (out / filename).open("x", encoding="utf-8") as stream:
            for row in rows:
                print(encode(row), file=stream)
    report = score(out, lang)
    (out / "report.md").write_text(report, encoding="utf-8")
    print(report, end="")


def verify(out, requested_lang):
    # Determine the language by matching a complete, freshly generated panel.
    # Never run commands or load filenames from a saved trace.
    saved = encode(json.loads((out / "panel.json").read_text(encoding="utf-8")))
    with tempfile.TemporaryDirectory() as temp:
        for lang in ([requested_lang] if requested_lang else LANGUAGES):
            panel = draw(Path(temp) / (lang + ".json"), lang)
            if encode(panel) == saved:
                break
        else:
            raise SystemExit("panel.json differs from this example or the requested language")
    for filename, expected in records(panel["people"], lang).items():
        lines = (out / filename).read_text(encoding="utf-8").splitlines()
        if len(lines) != len(expected):
            raise SystemExit(f"{filename} expected {len(expected)} rows, got {len(lines)}")
        for line, (raw, row) in enumerate(zip(lines, expected), 1):
            try:
                matches = encode(json.loads(raw)) == encode(row)
            except json.JSONDecodeError:
                matches = False
            if not matches:
                raise SystemExit(f"{filename} line {line} differs for {row['person']}")
    if score(out, lang) != (out / "report.md").read_text(encoding="utf-8"):
        raise SystemExit("report.md differs from the recomputed score")
    print(f"Verified {len(panel['people'])} scripted cases and their report.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="create a new folder for this run")
    mode.add_argument("--verify", type=Path, help="replay and check a saved run without changing it")
    parser.add_argument("--lang", choices=LANGUAGES,
                        help="language of the example and report (default zh, auto-detect on --verify)")
    args = parser.parse_args()
    try:
        if args.out:
            create(args.out, args.lang or "zh")
        else:
            verify(args.verify, args.lang)
    except FileExistsError:
        parser.error("Choose a new --out directory to keep the earlier run.")
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
