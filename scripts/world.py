#!/usr/bin/env python3
"""本地零依賴的模擬世界記憶、時序演化、多工具檢索、事後訪談與防捏造稽核工具。

受 MiroFish 五階段架構啟發，全部以 Python 標準函式庫實作，不需外部資料庫或金鑰：
  python3 world.py sample reviews.txt tickets.md -o sims/seed.md
  python3 world.py init sims/world.json --product "山腳下露營" --goal "檢查訂位流程"
  python3 world.py ingest sims/world.json --panel sims/panel.json --events sims/shots --results sims/results.jsonl --findings sims/findings.jsonl --round 1 --channel web
  python3 world.py inject sims/world.json --round 2 --kind revision --summary "改版：移動送出鈕" --claims-fixed S-01,S-02
  python3 world.py panorama sims/world.json
  python3 world.py trace sims/world.json S-01
  python3 world.py search sims/world.json "Cookie"
  python3 world.py timeline sims/world.json
  python3 world.py stats sims/world.json
  python3 world.py interview-brief sims/world.json --filter failed --question "你在哪一步決定放棄？"
  python3 world.py barrier sims/world.json --rubric sims/rubric.json --panel sims/panel.json
  python3 world.py audit sims/world.json sims/report-2026-12-27.md
  python3 world.py export-html sims/world.json --report sims/report-2026-12-27.md -o sims/explorer.html
"""
import argparse
import collections
import datetime
import hashlib
import html
import json
import math
import os
import pathlib
import re
import sys

sys.dont_write_bytecode = True
from common import die, load, number, parse, read, save

SCHEMA_VERSION = 1
WORLD_STATUSES = ("created", "running", "completed", "failed")
INTERVENTION_KINDS = ("revision", "policy", "price", "outage", "social", "event")
ENTITY_KINDS = ("person", "organization", "product", "screen", "finding", "intervention", "channel")
EVIDENCE_KINDS = ("operated", "scripted", "public", "estimated", "interview", "injected")


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def file_digest(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()[:12]


def strip_fake_tool_results(text):
    """移除模型可能自行捏造的 <tool_result>...</tool_result> 區塊（含巢狀與未閉合標籤）。"""
    if not isinstance(text, str):
        return ""
    pattern = re.compile(r"</?tool_result\b[^>]*>", flags=re.IGNORECASE)
    parts, cursor, depth = [], 0, 0
    for match in pattern.finditer(text):
        if depth == 0:
            parts.append(text[cursor:match.start()])
        if match.group(0).lstrip().startswith("</"):
            depth = max(0, depth - 1)
        else:
            depth += 1
        cursor = match.end()
    if depth == 0:
        parts.append(text[cursor:])
    cleaned = "".join(parts)
    cleaned = re.sub(r"<tool_result\b.*$", "", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def unwrap_tool_call_text(text):
    """若角色訪談回覆不小心包了 JSON tool_name/arguments，抽出實際自然語言文字。"""
    cleaned = strip_fake_tool_results(text)
    stripped = cleaned.strip()
    if not stripped.startswith("{") or "tool_name" not in stripped[:100]:
        return cleaned
    try:
        obj = json.loads(stripped)
        if isinstance(obj, dict) and isinstance(obj.get("arguments"), dict):
            for key in ("content", "text", "answer", "reply", "message", "body"):
                val = obj["arguments"].get(key)
                if isinstance(val, str) and val.strip():
                    return strip_fake_tool_results(val)
    except json.JSONDecodeError:
        match = re.search(r'"(?:content|text|answer|reply|message)"\s*:\s*"((?:[^"\\]|\\.)*)"', stripped)
        if match:
            try:
                return strip_fake_tool_results(json.loads('"' + match.group(1) + '"'))
            except json.JSONDecodeError:
                pass
    return cleaned


def split_chunks(text, chunk_size=4000, overlap=200):
    """將長文本切塊，盡量在段落或句子邊界切割。"""
    text = text.strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [(0, len(text), text)]
    chunks, start, n = [], 0, len(text)
    step_floor = max(1, chunk_size - overlap)
    while start < n:
        end = min(n, start + chunk_size)
        if end < n:
            window = text[start + chunk_size // 2:end]
            cut = max(window.rfind("\n\n"), window.rfind("\n"), window.rfind("。"), window.rfind(". "))
            if cut > 0:
                end = start + chunk_size // 2 + cut + 1
        chunk = text[start:end].strip()
        if chunk:
            chunks.append((start, end, chunk))
        if end >= n:
            break
        start = max(start + 1, end - overlap if end - overlap > start else start + step_floor)
    return chunks


def excerpt_head_tail(text, limit):
    """單塊過長時保留頭尾，避免只看到開頭。"""
    text = text.strip()
    if len(text) <= limit:
        return text
    marker = "\n...(中間省略)...\n"
    if limit <= len(marker) + 20:
        return text[:limit]
    keep = limit - len(marker)
    head = keep // 2
    tail = keep - head
    return f"{text[:head].rstrip()}{marker}{text[-tail:].lstrip()}"


def sample_documents(paths, max_chars=30000, max_chunks=24, chunk_size=4000, overlap=200, lang="zh"):
    """跨文件全域等距抽樣，涵蓋開頭、中段與結尾，避免只截取前幾百行。"""
    if overlap >= chunk_size:
        die(f"--overlap（{overlap}）必須小於 --chunk-size（{chunk_size}）")
    en = lang == "en"
    all_chunks, total_chars = [], 0
    for file_idx, p in enumerate(paths, 1):
        content = read(p)
        total_chars += len(content)
        doc_chunks = split_chunks(content, chunk_size=chunk_size, overlap=overlap)
        for chunk_idx, (start, end, chunk) in enumerate(doc_chunks, 1):
            all_chunks.append({
                "file": os.path.basename(p),
                "path": str(p),
                "doc_index": file_idx,
                "chunk_index": chunk_idx,
                "doc_total_chunks": len(doc_chunks),
                "start": start,
                "end": end,
                "text": chunk,
            })
    if not all_chunks:
        return ("No readable content found in input files." if en else "輸入檔案沒有可讀取的內容。")

    # Dynamically cap chunk count when max_chars is tight so start, middle, and end all fit
    budget_chunks = max(2, (max_chars - 180) // 220)
    eff_chunks = min(max_chunks, budget_chunks) if max_chunks > 1 else 1

    if len(all_chunks) <= eff_chunks:
        selected = all_chunks
    elif eff_chunks <= 1:
        selected = [all_chunks[0]]
    else:
        last = len(all_chunks) - 1
        idxs = sorted({round(i * last / (eff_chunks - 1)) for i in range(eff_chunks)})
        selected = [all_chunks[i] for i in idxs]

    header_budget = 220 + 95 * len(selected)
    per_chunk = max(80, (max_chars - header_budget) // max(1, len(selected)))

    def render(limit):
        if en:
            lines = [
                f"# Seed Corpus Sample ({len(paths)} file(s), {total_chars:,} chars total)",
                f"Equidistantly sampled {len(selected)}/{len(all_chunks)} chunks across start, middle, and end.",
                "",
            ]
        else:
            lines = [
                f"# 種子資料全域抽樣摘要（共 {len(paths)} 份檔案、{total_chars:,} 字）",
                f"已從 {len(all_chunks)} 個區塊中等距抽取 {len(selected)} 塊，涵蓋開頭、中段與結尾。",
                "",
            ]
        for c in selected:
            body = excerpt_head_tail(c["text"], limit)
            if en:
                lines.append(f"## [{c['file']}] Chunk {c['chunk_index']}/{c['doc_total_chunks']} (chars {c['start']}-{c['end']})")
            else:
                lines.append(f"## [{c['file']}] 區塊 {c['chunk_index']}/{c['doc_total_chunks']}（字元 {c['start']}-{c['end']}）")
            lines.append(body)
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    out = render(per_chunk)
    while len(out) > max_chars and per_chunk > 40:
        per_chunk = max(40, int(per_chunk * 0.8))
        out = render(per_chunk)
    if len(out) > max_chars:
        marker = "\n...(truncated to max_chars)...\n" if en else "\n...(已依 max_chars 上限截斷)...\n"
        out = out[:max_chars - len(marker)] + marker
    return out


def empty_world(product="", goal=""):
    now = utc_now()
    return {
        "schema_version": SCHEMA_VERSION,
        "product": product.strip(),
        "goal": goal.strip(),
        "status": "created",
        "created_at": now,
        "updated_at": now,
        "lock": {},
        "rounds": [],
        "channels": [],
        "entities": {},
        "edges": [],
        "events": [],
        "results": [],
        "findings_history": [],
        "finding_verdicts": {},
        "interventions": [],
        "interviews": [],
        "sources": [],
    }


def load_world(path):
    w = load(path)
    if w.get("schema_version") != SCHEMA_VERSION or "entities" not in w or "edges" not in w:
        die(f"{path} 不是有效的 world.json（請先用 world.py init 建立）")
    for k, default in (
        ("rounds", []), ("channels", []), ("events", []), ("results", []),
        ("findings_history", []), ("finding_verdicts", {}), ("interventions", []),
        ("interviews", []), ("sources", []), ("lock", {}),
    ):
        w.setdefault(k, default)
    return w


def save_world(path, w, inputs=(), force=True):
    w["updated_at"] = utc_now()
    w["rounds"] = sorted({int(r) for r in w["rounds"]})
    w["channels"] = sorted({str(c) for c in w["channels"] if c})
    save(path, json.dumps(w, ensure_ascii=False, indent=1) + "\n", inputs, force=force)


def ensure_entity(w, entity_id, kind, name=None, round_num=None, **extra):
    ent = w["entities"].get(entity_id)
    if ent is None:
        ent = {
            "id": entity_id,
            "kind": kind,
            "name": name or entity_id,
            "role": extra.pop("role", ""),
            "summary": extra.pop("summary", ""),
            "attributes": extra.pop("attributes", {}),
            "relations": extra.pop("relations", []),
            "first_round": round_num,
            "last_round": round_num,
        }
        w["entities"][entity_id] = ent
    else:
        if name and ent["name"] == entity_id:
            ent["name"] = name
        if extra.get("role"):
            ent["role"] = extra.pop("role")
        if extra.get("summary"):
            ent["summary"] = extra.pop("summary")
        if extra.get("attributes"):
            ent.setdefault("attributes", {}).update(extra.pop("attributes"))
        if extra.get("relations"):
            seen = {(r.get("relation"), r.get("target")) for r in ent.setdefault("relations", [])}
            for r in extra.pop("relations"):
                key = (r.get("relation"), r.get("target"))
                if key not in seen:
                    ent["relations"].append(r)
                    seen.add(key)
        if round_num is not None:
            ent["first_round"] = round_num if ent["first_round"] is None else min(ent["first_round"], round_num)
            ent["last_round"] = round_num if ent["last_round"] is None else max(ent["last_round"], round_num)
    for k, v in extra.items():
        if v is not None and v != "":
            ent[k] = v
    return ent


def add_edge(w, source, relation, target, fact, round_num, channel, evidence, refs=(), status="active"):
    fp = hashlib.sha256(
        json.dumps([source, relation, target, fact, round_num, channel, evidence], ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:12]
    for e in w["edges"]:
        if e.get("fp") == fp:
            merged = list(dict.fromkeys(list(e.get("refs", [])) + list(refs)))
            e["refs"] = merged
            return e
    edge = {
        "id": f"E{len(w['edges']) + 1:04d}",
        "fp": fp,
        "source": source,
        "relation": relation,
        "target": target,
        "fact": fact,
        "round": round_num,
        "channel": channel,
        "evidence": evidence,
        "status": status,
        "valid_at": f"round:{round_num}",
        "invalid_at": None,
        "refs": list(dict.fromkeys(refs)),
    }
    w["edges"].append(edge)
    return edge


def record_source(w, kind, path):
    rel = str(path)
    sha = file_digest(path)
    for s in w["sources"]:
        if s["kind"] == kind and s["path"] == rel and s["sha256"] == sha:
            return
    w["sources"].append({"kind": kind, "path": rel, "sha256": sha, "ingested_at": utc_now()})


def _normalize_round(val, where):
    if isinstance(val, bool) or not isinstance(val, int) or val < 1:
        die(f"{where} 必須是 1 以上的整數")
    return val


def _ingest_panel(w, path, round_num):
    panel = load(path)
    people = panel.get("people")
    if not isinstance(people, list):
        die(f"{path} 缺少 people 陣列")
    if panel.get("product") and not w["product"]:
        w["product"] = str(panel["product"]).strip()
    goals_by_id = {g["id"]: g for g in panel.get("goals", []) if isinstance(g, dict) and g.get("id")}
    if w["product"]:
        ensure_entity(w, f"product:{w['product']}", "product", name=w["product"], round_num=round_num)
    for actor in panel.get("actors", []):
        if isinstance(actor, dict) and actor.get("id"):
            ensure_entity(
                w, actor["id"], actor.get("kind", "organization"),
                name=actor.get("name", actor["id"]), round_num=round_num,
                role=actor.get("role", ""), summary=actor.get("summary", ""),
                relations=actor.get("relations", []),
            )
    for p in people:
        if not isinstance(p, dict) or not isinstance(p.get("id"), str) or not p["id"].strip():
            die(f"{path} 的 people 裡有缺少 id 的項目")
        pid = p["id"].strip()
        kind = p.get("entity_kind") or p.get("kind") or "person"
        if kind not in ("person", "organization"):
            kind = "person"
        attrs = {k: v for k, v in p.items() if k not in ("id", "relations", "entity_kind", "kind")}
        g = goals_by_id.get(p.get("goal"))
        if g:
            attrs["goal_say"] = g.get("say", "")
            if g.get("budget") is not None:
                attrs["goal_budget"] = g.get("budget")
        ensure_entity(
            w, pid, kind, name=p.get("name", pid), round_num=round_num,
            role=p.get("role", ""), summary=p.get("summary", ""),
            attributes=attrs, relations=p.get("relations", []),
        )
        if w["product"]:
            add_edge(
                w, pid, "EVALUATES", f"product:{w['product']}",
                f"{pid} 參與評估 {w['product']}（任務：{attrs.get('goal_say') or p.get('goal', '')}）",
                round_num, "panel", "operated", refs=[f"{path}#{pid}"],
            )
        for rel in p.get("relations", []):
            if isinstance(rel, dict) and rel.get("relation") and rel.get("target"):
                add_edge(
                    w, pid, str(rel["relation"]).upper(), str(rel["target"]),
                    f"{pid} {rel['relation']} {rel['target']}",
                    round_num, "panel", "injected", refs=[f"{path}#{pid}"],
                )
    w["lock"].setdefault("panel_hashes", [])
    ph = digest(panel)
    if ph not in w["lock"]["panel_hashes"]:
        w["lock"]["panel_hashes"].append(ph)
    record_source(w, "panel", path)
    return len(people)


def _discover_event_files(paths):
    found = []
    for raw in paths:
        p = pathlib.Path(raw)
        if p.is_dir():
            found.extend(sorted(str(x) for x in p.rglob("events.jsonl")))
        elif p.is_file():
            found.append(str(p))
        else:
            die(f"找不到事件紀錄：{raw}")
    return list(dict.fromkeys(found))


def _ingest_events(w, paths, default_round, default_channel):
    files = _discover_event_files(paths)
    existing_fps = {e.get("fp") for e in w["events"]}
    added = 0
    for fpath in files:
        for no, line in enumerate(read(fpath).splitlines(), 1):
            if not line.strip():
                continue
            at = f"{fpath} 第 {no} 行"
            row = parse(line, at)
            if not isinstance(row, dict) or not row.get("event_type"):
                die(f"{at} 必須包含 event_type")
            pid = str(row.get("person") or "").strip()
            if not pid:
                die(f"{at} 缺少 person")
            rnd = _normalize_round(row["round"], f"{at} 的 round") if row.get("round") is not None else default_round
            ch = str(row.get("channel") or default_channel).strip() or default_channel
            w["rounds"].append(rnd)
            w["channels"].append(ch)
            ensure_entity(w, pid, "person", round_num=rnd)
            ensure_entity(w, f"channel:{ch}", "channel", name=ch, round_num=rnd)
            fp = hashlib.sha256(
                json.dumps([fpath, no, pid, rnd, ch, row.get("event_type"), row.get("step"), row.get("timestamp")], ensure_ascii=False).encode("utf-8")
            ).hexdigest()[:12]
            if fp in existing_fps:
                continue
            existing_fps.add(fp)
            rec = dict(row, person=pid, round=rnd, channel=ch, fp=fp, source=f"{fpath}:{no}")
            w["events"].append(rec)
            added += 1

            url = row.get("url")
            if url:
                ensure_entity(w, f"screen:{url}", "screen", name=url, round_num=rnd)
            if row.get("event_type") == "action":
                for err in row.get("js_errors") or []:
                    add_edge(
                        w, pid, "HIT_JS_ERROR", f"screen:{url or 'unknown'}",
                        f"{pid} 在第 {rnd} 輪（{ch}）第 {row.get('step')} 步遇到網頁錯誤：{err}",
                        rnd, ch, "operated", refs=[f"{fpath}:{no}"] + ([row["screenshot"]] if row.get("screenshot") else []),
                    )
                for blk in row.get("blocked_submits") or []:
                    add_edge(
                        w, pid, "BLOCKED_SUBMIT", f"screen:{blk.get('url', url or 'unknown')}",
                        f"{pid} 在第 {rnd} 輪（{ch}）被安全規則擋下送出：{blk.get('method', 'POST')} {blk.get('url', '')}",
                        rnd, ch, "operated", refs=[f"{fpath}:{no}"],
                    )
                for note in row.get("notes") or []:
                    if "蓋住" in note:
                        add_edge(
                            w, pid, "OBSTRUCTED_BY", f"screen:{url or 'unknown'}",
                            f"{pid} 在第 {rnd} 輪（{ch}）遇到元件被遮蔽：{note}",
                            rnd, ch, "operated", refs=[f"{fpath}:{no}"] + ([row["screenshot"]] if row.get("screenshot") else []),
                        )
                if row.get("patience_exhausted"):
                    add_edge(
                        w, pid, "PATIENCE_EXHAUSTED", f"screen:{url or 'unknown'}",
                        f"{pid} 在第 {rnd} 輪（{ch}）第 {row.get('step')} 步耐心用完（{row.get('patience_used')}/{row.get('patience_limit')}）",
                        rnd, ch, "operated", refs=[f"{fpath}:{no}"],
                    )
        record_source(w, "events", fpath)
    return added


def _ingest_results(w, path, round_num, channel):
    existing_fps = {r.get("fp") for r in w["results"]}
    added = 0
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
        pid = str(row["person"]).strip()
        prod = str(row["product"]).strip()
        ev = str(row["evidence"]).strip()
        if not pid or not prod:
            die(f"{at} 的 person / product 不能是空白")
        if not isinstance(row["done"], bool):
            die(f"{at} 的 done 必須是 true 或 false")
        if ev not in EVIDENCE_KINDS:
            die(f"{at} 的 evidence 不支援：{ev}")
        rnd = _normalize_round(row["round"], f"{at} 的 round") if row.get("round") is not None else round_num
        ch = str(row.get("channel") or channel).strip() or channel
        w["rounds"].append(rnd)
        w["channels"].append(ch)
        ensure_entity(w, pid, "person", round_num=rnd)
        ensure_entity(w, f"product:{prod}", "product", name=prod, round_num=rnd)
        fp = hashlib.sha256(json.dumps([rnd, ch, prod, pid, row["done"], row.get("steps"), row.get("note", "")], ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
        if fp in existing_fps:
            continue
        existing_fps.add(fp)
        rec = dict(row, product=prod, person=pid, round=rnd, channel=ch, fp=fp, source=f"{path}:{no}")
        w["results"].append(rec)
        added += 1
        rel = "COMPLETED" if row["done"] else "FAILED_TASK"
        note_part = f"：{row['note']}" if row.get("note") else ""
        add_edge(
            w, pid, rel, f"product:{prod}",
            f"{pid} 在第 {rnd} 輪（{ch}）使用 {prod}：{'完成' if row['done'] else '未完成'}{note_part}",
            rnd, ch, ev, refs=[f"{path}:{no}"],
        )
    record_source(w, "results", path)
    return added


def _ingest_findings(w, path, round_num, channel):
    existing_fps = {f.get("fp") for f in w["findings_history"]}
    added = 0
    for no, line in enumerate(read(path).splitlines(), 1):
        if not line.strip():
            continue
        at = f"{path} 第 {no} 行"
        row = parse(line, at)
        if not isinstance(row, dict) or "person" not in row or not isinstance(row.get("found"), list):
            die(f"{at} 要寫成 {{\"person\": \"U1\", \"found\": [\"S-01\"]}}")
        pid = str(row["person"]).strip()
        if not pid:
            die(f"{at} 的 person 不能是空白")
        found_items = []
        for item in row["found"]:
            if not isinstance(item, str) or not item.strip():
                die(f"{at} 的 found 裡有空白或非字串項目")
            found_items.append(item.strip())
        rnd = _normalize_round(row["round"], f"{at} 的 round") if row.get("round") is not None else round_num
        ch = str(row.get("channel") or channel).strip() or channel
        w["rounds"].append(rnd)
        w["channels"].append(ch)
        ensure_entity(w, pid, "person", round_num=rnd)
        fp = hashlib.sha256(json.dumps([rnd, ch, pid, sorted(found_items)], ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
        if fp in existing_fps:
            continue
        existing_fps.add(fp)
        w["findings_history"].append({
            "round": rnd, "channel": ch, "person": pid, "found": found_items,
            "fp": fp, "source": f"{path}:{no}",
        })
        added += 1
        for fid in found_items:
            ensure_entity(w, f"finding:{fid}", "finding", name=fid, round_num=rnd)
            add_edge(
                w, pid, "REPORTED", f"finding:{fid}",
                f"{pid} 在第 {rnd} 輪（{ch}）發現問題「{fid}」",
                rnd, ch, row.get("evidence", "operated"), refs=[f"{path}:{no}"],
            )
    record_source(w, "findings", path)
    return added


def _ingest_interviews(w, path, round_num, channel):
    existing_fps = {iv.get("fp") for iv in w["interviews"]}
    added = 0
    for no, line in enumerate(read(path).splitlines(), 1):
        if not line.strip():
            continue
        at = f"{path} 第 {no} 行"
        row = parse(line, at)
        if not isinstance(row, dict):
            die(f"{at} 要是一個 {{ }}")
        for k in ("person", "question", "answer"):
            if not isinstance(row.get(k), str) or not row[k].strip():
                die(f"{at} 少了非空白的 {k}")
        pid = row["person"].strip()
        question = row["question"].strip()
        answer = unwrap_tool_call_text(row["answer"])
        rnd = _normalize_round(row["round"], f"{at} 的 round") if row.get("round") is not None else round_num
        ch = str(row.get("channel") or channel).strip() or channel
        w["rounds"].append(rnd)
        w["channels"].append(ch)
        ensure_entity(w, pid, "person", round_num=rnd)
        quotes = []
        for q in row.get("quotes") or []:
            if isinstance(q, str):
                cq = strip_fake_tool_results(q).strip()
                if cq:
                    quotes.append(cq)
        fp = hashlib.sha256(json.dumps([rnd, ch, pid, question, answer], ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
        if fp in existing_fps:
            continue
        existing_fps.add(fp)
        iv_id = f"IV{len(w['interviews']) + 1:03d}"
        w["interviews"].append({
            "id": iv_id,
            "round": rnd,
            "channel": ch,
            "person": pid,
            "question": question,
            "answer": answer,
            "quotes": quotes,
            "evidence": "interview",
            "timestamp": row.get("timestamp") or utc_now(),
            "fp": fp,
            "source": f"{path}:{no}",
        })
        added += 1
        snippet = answer[:160] + ("…" if len(answer) > 160 else "")
        add_edge(
            w, pid, "INTERVIEWED", f"interview:{iv_id}",
            f"{pid} 在第 {rnd} 輪（{ch}）事後訪談回答「{question}」：{snippet}",
            rnd, ch, "interview", refs=[f"{path}:{no}"],
        )
    record_source(w, "interviews", path)
    return added


def compute_finding_states(w):
    """根據各輪發現、改版宣稱與明確重測狀態，計算每個問題的時序狀態。"""
    rounds = sorted({int(r) for r in w["rounds"]})
    latest = rounds[-1] if rounds else None
    seen = collections.defaultdict(lambda: {"rounds": set(), "channels": set(), "people": set(), "refs": []})
    for row in w["findings_history"]:
        for fid in row["found"]:
            info = seen[fid]
            info["rounds"].add(int(row["round"]))
            info["channels"].add(row["channel"])
            info["people"].add(row["person"])
            info["refs"].append(row["source"])

    claimed_fixed = collections.defaultdict(set)
    for iv in w["interventions"]:
        for fid in iv.get("claims_fixed") or []:
            claimed_fixed[fid].add(int(iv["round"]))
            seen[fid]  # ensure tracked

    verdicts = w.get("finding_verdicts") or {}
    for fid in verdicts:
        seen[fid]

    states = {}
    for fid in sorted(seen):
        info = seen[fid]
        seen_rounds = sorted(info["rounds"])
        vmap = {int(k): v for k, v in (verdicts.get(fid) or {}).items()}
        claimed = sorted(claimed_fixed.get(fid, set()))
        resolved_rounds = sorted(r for r, st in vmap.items() if st == "resolved" and r not in info["rounds"])
        broken_rounds = sorted(info["rounds"] | {r for r, st in vmap.items() if st == "still_broken"})
        first_r = seen_rounds[0] if seen_rounds else (broken_rounds[0] if broken_rounds else None)
        last_r = seen_rounds[-1] if seen_rounds else None
        last_broken = broken_rounds[-1] if broken_rounds else None
        last_resolved = resolved_rounds[-1] if resolved_rounds else None
        latest_verdict = vmap.get(latest) if latest is not None else None

        if latest is None:
            status = "active"
        elif last_resolved is not None and (last_broken is None or last_resolved > last_broken):
            status = "resolved"
        elif last_resolved is not None and last_broken is not None and last_broken > last_resolved and last_broken == latest:
            status = "regressed"
        elif claimed and last_broken is not None and any(last_broken >= cr for cr in claimed):
            status = "false_fix"
        elif latest_verdict == "untested":
            status = "untested"
        elif first_r == latest and len(rounds) > 1:
            status = "new_in_round"
        elif last_broken == latest:
            status = "active"
        else:
            status = "absent_unverified"

        states[fid] = {
            "id": fid,
            "status": status,
            "first_round": first_r,
            "last_round": last_r,
            "seen_rounds": seen_rounds,
            "claimed_fixed_rounds": claimed,
            "resolved_rounds": resolved_rounds,
            "channels": sorted(info["channels"]),
            "people": sorted(info["people"]),
            "refs": list(dict.fromkeys(info["refs"])),
        }

    # Synchronize temporal edge status with finding states
    for e in w["edges"]:
        if e["relation"] == "REPORTED" and e["target"].startswith("finding:"):
            fid = e["target"].split(":", 1)[1]
            st = states.get(fid)
            if not st:
                continue
            if st["status"] == "resolved" and st["resolved_rounds"]:
                e["status"] = "historical"
                e["invalid_at"] = f"round:{st['resolved_rounds'][-1]}"
            elif st["status"] in ("active", "false_fix", "regressed", "new_in_round"):
                e["status"] = "active"
                e["invalid_at"] = None
    return states


def cmd_sample(a):
    text = sample_documents(
        a.files,
        max_chars=number(a.max_chars, "--max-chars", 1000),
        max_chunks=int(number(a.chunks, "--chunks", 1)),
        chunk_size=int(number(a.chunk_size, "--chunk-size", 400)),
        overlap=int(number(a.overlap, "--overlap", 0)),
        lang=a.lang,
    )
    if a.out:
        save(a.out, text, a.files, a.force)
        print(f"已輸出全域抽樣摘要 → {a.out}（{len(text)} 字）" if a.lang == "zh" else f"Saved global sample -> {a.out} ({len(text)} chars)")
    else:
        print(text, end="")


def cmd_init(a):
    w = empty_world(a.product or "", a.goal or "")
    save(a.world, json.dumps(w, ensure_ascii=False, indent=1) + "\n", force=a.force)
    print(f"已建立模擬世界 {a.world}" if a.lang == "zh" else f"Initialized world {a.world}")


def cmd_ingest(a):
    w = load_world(a.world)
    rnd = _normalize_round(a.round, "--round")
    ch = (a.channel or "default").strip()
    if not ch:
        die("--channel 不能是空白")
    summary = []
    if a.panel:
        w["rounds"].append(rnd)
        count = _ingest_panel(w, a.panel, rnd)
        summary.append(f"panel:{count}")
    if a.events:
        count = _ingest_events(w, a.events, rnd, ch)
        summary.append(f"events:+{count}")
    if a.results:
        count = _ingest_results(w, a.results, rnd, ch)
        summary.append(f"results:+{count}")
    if a.findings:
        count = _ingest_findings(w, a.findings, rnd, ch)
        summary.append(f"findings:+{count}")
    if a.interviews:
        count = _ingest_interviews(w, a.interviews, rnd, ch)
        summary.append(f"interviews:+{count}")
    if a.actor:
        for spec in a.actor:
            parts = [p.strip() for p in spec.split(":", 3)]
            if len(parts) < 3 or not parts[0] or parts[1] not in ENTITY_KINDS:
                die(f"--actor 格式應為 id:kind:role[:summary]，其中 kind 為 {'/'.join(ENTITY_KINDS)}；收到：{spec}")
            aid, kind, role = parts[0], parts[1], parts[2]
            desc = parts[3] if len(parts) > 3 else ""
            w["rounds"].append(rnd)
            ensure_entity(w, aid, kind, name=aid, round_num=rnd, role=role, summary=desc)
            summary.append(f"actor:{aid}")
    for flag_items, status_name in ((a.resolved, "resolved"), (a.still_broken, "still_broken"), (a.untested, "untested")):
        for raw in flag_items or []:
            for fid in [x.strip() for x in raw.split(",") if x.strip()]:
                w["rounds"].append(rnd)
                ensure_entity(w, f"finding:{fid}", "finding", name=fid, round_num=rnd)
                w["finding_verdicts"].setdefault(fid, {})[str(rnd)] = status_name
                if status_name == "resolved":
                    add_edge(
                        w, f"round:{rnd}", "RESOLVED", f"finding:{fid}",
                        f"第 {rnd} 輪（{ch}）重測確認問題「{fid}」已修復",
                        rnd, ch, "operated", refs=[f"verdict:round:{rnd}"],
                    )
                summary.append(f"{status_name}:{fid}")
    if a.rubric:
        rub = load(a.rubric)
        w["lock"]["rubric_hash"] = digest(rub)
        lock_path = a.rubric + ".lock"
        if os.path.exists(lock_path):
            lock_data = load(lock_path)
            w["lock"]["lock_file"] = lock_path
            w["lock"]["locked_at"] = lock_data.get("at")
            w["lock"]["lock_rubric_hash"] = lock_data.get("rubric")
        record_source(w, "rubric", a.rubric)
        summary.append("rubric")
    if a.status:
        w["status"] = a.status
    elif w["status"] == "created" and summary:
        w["status"] = "running"

    compute_finding_states(w)
    save_world(a.world, w, inputs=(), force=True)
    if a.lang == "en":
        print(f"Ingested into {a.world} (round={rnd}, channel={ch}, status={w['status']}): {', '.join(summary) or 'no changes'}")
    else:
        print(f"已寫入 {a.world}（第 {rnd} 輪、渠道 {ch}、狀態 {w['status']}）：{'、'.join(summary) or '無變更'}")


def cmd_inject(a):
    w = load_world(a.world)
    rnd = _normalize_round(a.round, "--round")
    ch = (a.channel or "default").strip()
    summary = (a.summary or "").strip()
    if not summary:
        die("--summary 不能是空白")
    affects = [x.strip() for x in (a.affects or "all").split(",") if x.strip()]
    claims_fixed = [x.strip() for x in (a.claims_fixed or "").split(",") if x.strip()]
    w["rounds"].append(rnd)
    w["channels"].append(ch)
    iv_id = f"INJ{len(w['interventions']) + 1:03d}"
    entry = {
        "id": iv_id,
        "round": rnd,
        "channel": ch,
        "kind": a.kind,
        "summary": summary,
        "target": (a.target or w.get("product") or "").strip(),
        "source_actor": (a.source_actor or "").strip() or None,
        "affects": affects,
        "claims_fixed": claims_fixed,
        "timestamp": utc_now(),
    }
    w["interventions"].append(entry)
    ensure_entity(w, f"intervention:{iv_id}", "intervention", name=f"{iv_id} ({a.kind})", round_num=rnd, summary=summary)
    if entry["source_actor"]:
        ensure_entity(w, entry["source_actor"], "person", round_num=rnd)
        add_edge(
            w, entry["source_actor"], "TRIGGERED", f"intervention:{iv_id}",
            f"{entry['source_actor']} 在第 {rnd} 輪（{ch}）觸發 {a.kind} 事件：{summary}",
            rnd, ch, "injected", refs=[f"intervention:{iv_id}"],
        )
    for target_actor in affects:
        if target_actor == "all":
            target_node = f"product:{entry['target']}" if entry["target"] else f"channel:{ch}"
        else:
            ensure_entity(w, target_actor, "person", round_num=rnd)
            target_node = target_actor
        add_edge(
            w, f"intervention:{iv_id}", "AFFECTS", target_node,
            f"第 {rnd} 輪注入變數 [{a.kind}]：{summary}",
            rnd, ch, "injected", refs=[f"intervention:{iv_id}"],
        )
    for fid in claims_fixed:
        ensure_entity(w, f"finding:{fid}", "finding", name=fid, round_num=rnd)
        add_edge(
            w, f"intervention:{iv_id}", "CLAIMS_FIXED", f"finding:{fid}",
            f"第 {rnd} 輪改版宣稱已修復「{fid}」：{summary}",
            rnd, ch, "injected", refs=[f"intervention:{iv_id}"],
        )
    compute_finding_states(w)
    save_world(a.world, w, force=True)
    if a.lang == "en":
        print(f"Injected {iv_id} [{a.kind}] at round {rnd} ({ch}): {summary}")
    else:
        print(f"已於第 {rnd} 輪（{ch}）注入變數 {iv_id} [{a.kind}]：{summary}")


def _tokenize(text):
    text = text.lower()
    words = re.findall(r"[a-z0-9_-]+|[\u4e00-\u9fff]{1,}", text)
    tokens = set(words)
    for w in words:
        if re.fullmatch(r"[\u4e00-\u9fff]{3,}", w):
            for i in range(len(w) - 1):
                tokens.add(w[i:i + 2])
    return tokens


def _score_match(query, text):
    if not text:
        return 0
    ql, tl = query.lower().strip(), text.lower()
    if not ql:
        return 1
    score = 0
    if ql in tl:
        score += 100
    for tok in _tokenize(ql):
        if tok in tl:
            score += 12 if len(tok) >= 2 else 4
    return score


def cmd_search(a):
    w = load_world(a.world)
    q = a.query.strip()
    if not q:
        die("搜尋關鍵字不能是空白")
    limit = _normalize_round(a.limit, "--limit")
    en = a.lang == "en"
    scope = a.scope
    hits = []

    if scope in ("all", "facts"):
        for e in w["edges"]:
            if a.round and e["round"] != a.round:
                continue
            if a.channel and e["channel"] != a.channel:
                continue
            blob = f"{e['source']} {e['relation']} {e['target']} {e['fact']}"
            sc = _score_match(q, blob)
            if sc > 0:
                hits.append((sc, "fact", e["round"], e["channel"], f"[{e['status']}|R{e['round']}|{e['channel']}|{e['evidence']}] {e['fact']} ({', '.join(e['refs'])})"))

    if scope in ("all", "entities"):
        for ent in w["entities"].values():
            blob = f"{ent['id']} {ent['kind']} {ent['name']} {ent.get('role', '')} {ent.get('summary', '')} {json.dumps(ent.get('attributes', {}), ensure_ascii=False)}"
            sc = _score_match(q, blob)
            if sc > 0:
                hits.append((sc, "entity", ent.get("last_round") or 0, "", f"[{ent['kind']}] {ent['id']} ({ent.get('role') or ent['name']}) {ent.get('summary', '')}".strip()))

    if scope in ("all", "events"):
        for ev in w["events"]:
            if a.round and ev["round"] != a.round:
                continue
            if a.channel and ev["channel"] != a.channel:
                continue
            blob = json.dumps({k: ev.get(k) for k in ("person", "url", "actions", "notes", "js_errors", "blocked_submits", "dialog")}, ensure_ascii=False)
            sc = _score_match(q, blob)
            if sc > 0:
                detail = "; ".join(ev.get("notes") or []) or ev.get("event_type")
                shot = f" shot={ev['screenshot']}" if ev.get("screenshot") else ""
                hits.append((sc, "event", ev["round"], ev["channel"], f"[event|R{ev['round']}|{ev['channel']}|{ev['person']}|step={ev.get('step', 0)}] {detail}{shot} ({ev['source']})"))

    if scope in ("all", "interviews"):
        for iv in w["interviews"]:
            if a.round and iv["round"] != a.round:
                continue
            if a.channel and iv["channel"] != a.channel:
                continue
            blob = f"{iv['person']} {iv['question']} {iv['answer']} {' '.join(iv.get('quotes', []))}"
            sc = _score_match(q, blob)
            if sc > 0:
                hits.append((sc, "interview", iv["round"], iv["channel"], f"[interview|R{iv['round']}|{iv['channel']}|{iv['person']}] Q: {iv['question']} -> A: {iv['answer'][:180]} ({iv['source']})"))

    hits.sort(key=lambda x: (x[0], x[2]), reverse=True)
    top = hits[:limit]
    if en:
        lines = [f"Search query: {q} ({len(top)}/{len(hits)} matches)"]
    else:
        lines = [f"檢索「{q}」（顯示 {len(top)}/{len(hits)} 筆）"]
    for i, (_, kind, _, _, text) in enumerate(top, 1):
        lines.append(f"{i}. ({kind}) {text}")
    if not top:
        lines.append("No matching records found." if en else "沒有找到相符紀錄。")
    print("\n".join(lines))


STATUS_LABELS_ZH = {
    "false_fix": "沒修好（說修了但還在）",
    "regressed": "復發（修過又壞）",
    "new_in_round": "本輪新出現（疑改版弄壞）",
    "active": "還在",
    "resolved": "修好了（歷史）",
    "untested": "這次沒重跑",
    "absent_unverified": "本輪未見（未確認是否重測）",
}
STATUS_LABELS_EN = {
    "false_fix": "False fix (claimed fixed, still present)",
    "regressed": "Regressed (reappeared after resolution)",
    "new_in_round": "New in latest round (possible regression)",
    "active": "Active",
    "resolved": "Resolved (historical)",
    "untested": "Not retested",
    "absent_unverified": "Absent in latest round (retest unconfirmed)",
}


def cmd_panorama(a):
    w = load_world(a.world)
    en = a.lang == "en"
    states = compute_finding_states(w)
    labels = STATUS_LABELS_EN if en else STATUS_LABELS_ZH

    by_kind = collections.Counter(e["kind"] for e in w["entities"].values())
    if en:
        lines = [
            f"# World Panorama: {w['product'] or '(unnamed product)'}",
            f"- Status: `{w['status']}` | Rounds: {w['rounds'] or [0]} | Channels: {', '.join(w['channels']) or 'none'}",
            f"- Entities: {len(w['entities'])} ({', '.join(f'{k}={v}' for k, v in sorted(by_kind.items())) or 'none'}) | Edges: {len(w['edges'])} | Events: {len(w['events'])} | Interviews: {len(w['interviews'])}",
        ]
    else:
        lines = [
            f"# 模擬世界全景：{w['product'] or '（未命名產品）'}",
            f"- 狀態：`{w['status']}`｜輪次：{w['rounds'] or [0]}｜渠道：{'、'.join(w['channels']) or '無'}",
            f"- 實體：{len(w['entities'])}（{'、'.join(f'{k}={v}' for k, v in sorted(by_kind.items())) or '無'}）｜關係事實：{len(w['edges'])}｜操作事件：{len(w['events'])}｜事後訪談：{len(w['interviews'])}",
        ]

    if w["interventions"]:
        lines.append("")
        lines.append("## Injected Variables & Revisions" if en else "## 注入變數與改版紀錄")
        for iv in w["interventions"]:
            claimed = f" | claims_fixed={','.join(iv['claims_fixed'])}" if iv.get("claims_fixed") else ""
            lines.append(f"- [{iv['id']}] R{iv['round']} ({iv['channel']}) `{iv['kind']}`: {iv['summary']}{claimed}")

    lines.append("")
    lines.append("## Findings Evolution (Active vs Historical)" if en else "## 問題時序演化（現行 vs 歷史）")
    order = ("false_fix", "regressed", "new_in_round", "active", "untested", "absent_unverified", "resolved")
    shown = 0
    for st_key in order:
        if st_key == "resolved" and not a.include_historical:
            continue
        group = [v for v in states.values() if v["status"] == st_key]
        if a.query:
            group = [v for v in group if _score_match(a.query, f"{v['id']} {' '.join(v['people'])} {' '.join(v['channels'])}") > 0]
        if not group:
            continue
        lines.append(f"### {labels[st_key]} ({len(group)})")
        for item in group:
            shown += 1
            rs = ",".join(f"R{r}" for r in item["seen_rounds"]) or "—"
            chs = ",".join(item["channels"]) or "—"
            ppl = ",".join(item["people"]) or "—"
            lines.append(f"- `{item['id']}` | rounds={rs} | channels={chs} | people={ppl}")
    if not shown:
        lines.append("No findings recorded yet." if en else "尚無問題紀錄。")

    # Cross-channel comparison if >1 channel
    if len(w["channels"]) > 1:
        lines.append("")
        lines.append("## Cross-Channel Breakdown" if en else "## 跨渠道對照")
        ch_findings = collections.defaultdict(set)
        ch_errors = collections.Counter()
        for row in w["findings_history"]:
            ch_findings[row["channel"]].update(row["found"])
        for ev in w["events"]:
            ch_errors[ev["channel"]] += len(ev.get("js_errors") or [])
        for ch in w["channels"]:
            fset = sorted(ch_findings[ch])
            lines.append(f"- `{ch}`: findings={len(fset)} ({', '.join(fset) or 'none'}), js_errors={ch_errors[ch]}")

    print("\n".join(lines))


def cmd_trace(a):
    """深度多維度追蹤（受 InsightForge 啟發）：跨角色、輪次、渠道與因果鏈彙整證據。"""
    w = load_world(a.world)
    q = a.target.strip()
    en = a.lang == "en"
    states = compute_finding_states(w)

    finding = states.get(q)
    person = w["entities"].get(q) if q in w["entities"] and w["entities"][q]["kind"] in ("person", "organization") else None

    lines = [f"# Deep Trace: {q}" if en else f"# 深度證據追蹤：{q}"]

    if finding:
        labels = STATUS_LABELS_EN if en else STATUS_LABELS_ZH
        lines += [
            f"- Type: `finding` | Status: **{labels[finding['status']]}**" if en else f"- 類型：`finding`｜狀態：**{labels[finding['status']]}**",
            f"- Seen rounds: {finding['seen_rounds']} | Claimed fixed: {finding['claimed_fixed_rounds'] or 'none'} | Resolved: {finding['resolved_rounds'] or 'none'}" if en
            else f"- 出現輪次：{finding['seen_rounds']}｜宣稱已修：{finding['claimed_fixed_rounds'] or '無'}｜確認修復：{finding['resolved_rounds'] or '無'}",
            f"- Affected actors ({len(finding['people'])}): {', '.join(finding['people']) or 'none'}" if en
            else f"- 受影響角色（{len(finding['people'])} 位）：{'、'.join(finding['people']) or '無'}",
            f"- Channels: {', '.join(finding['channels']) or 'none'}" if en else f"- 涉及渠道：{'、'.join(finding['channels']) or '無'}",
        ]
    elif person:
        attrs = json.dumps(person.get("attributes", {}), ensure_ascii=False)
        lines += [
            f"- Type: `{person['kind']}` | Role: {person.get('role') or '—'} | Rounds: {person.get('first_round')}–{person.get('last_round')}" if en
            else f"- 類型：`{person['kind']}`｜角色：{person.get('role') or '—'}｜參與輪次：{person.get('first_round')}–{person.get('last_round')}",
            f"- Profile attributes: {attrs}" if en else f"- 角色屬性：{attrs}",
        ]

    # Related edges & causal chains
    rel_edges = []
    for e in w["edges"]:
        if finding:
            if e["target"] == f"finding:{q}" or e["source"] == f"finding:{q}":
                rel_edges.append(e)
            elif e["target"].startswith("finding:"):
                continue  # skip CLAIMS_FIXED/REPORTED/RESOLVED edges pointing to other findings
            elif _score_match(q, e["fact"]) >= 12:
                rel_edges.append(e)
        elif q in (e["source"], e["target"], e["target"].split(":")[-1]) or _score_match(q, e["fact"]) >= 12:
            rel_edges.append(e)
    lines.append("")
    lines.append(f"## Causal Chains & Facts ({len(rel_edges)})" if en else f"## 因果關聯與事實（{len(rel_edges)} 條）")
    for e in rel_edges[:40]:
        inv = f" (invalid_at={e['invalid_at']})" if e.get("invalid_at") else ""
        lines.append(f"- [R{e['round']}|{e['channel']}|{e['status']}|{e['evidence']}] `{e['source']}` --[{e['relation']}]--> `{e['target']}`: {e['fact']}{inv} `refs={','.join(e['refs'])}`")
    if not rel_edges:
        lines.append("- (none)" if en else "- （無）")

    # Related browser events & screenshots
    target_people = set(finding["people"]) if finding else ({q} if person else set())
    rel_events = []
    for ev in w["events"]:
        if ev.get("event_type") != "action":
            continue
        blob = json.dumps({k: ev.get(k) for k in ("person", "url", "notes", "js_errors", "blocked_submits", "dialog")}, ensure_ascii=False)
        if ev["person"] in target_people or _score_match(q, blob) >= 12:
            rel_events.append(ev)
    lines.append("")
    lines.append(f"## Behavioral Evidence & Screenshots ({len(rel_events)})" if en else f"## 操作紀錄與截圖證據（{len(rel_events)} 筆）")
    for ev in rel_events[:30]:
        acts = " ".join(f"{act['name']}({' '.join(map(str, act.get('args', [])))})" for act in ev.get("actions") or [])
        note_str = " | ".join(ev.get("notes") or [])
        shot = f" | shot={ev['screenshot']}" if ev.get("screenshot") else ""
        lines.append(f"- [R{ev['round']}|{ev['channel']}|{ev['person']}|step={ev.get('step')}] {acts or 'look'} @ {ev.get('url', '')}{(' :: ' + note_str) if note_str else ''}{shot}")
    if not rel_events:
        lines.append("- (none)" if en else "- （無）")

    # Related interviews (explicitly separated from behavioral evidence!)
    rel_ivs = [
        iv for iv in w["interviews"]
        if iv["person"] in target_people or _score_match(q, f"{iv['question']} {iv['answer']}") >= 12
    ]
    if rel_ivs:
        lines.append("")
        lines.append(f"## Post-Run Interview Notes (simulated opinion, not behavioral proof) ({len(rel_ivs)})" if en
                     else f"## 事後訪談紀錄（模擬角色口述，非行為證據）（{len(rel_ivs)} 筆）")
        for iv in rel_ivs:
            lines.append(f"- [{iv['id']}|R{iv['round']}|{iv['channel']}|{iv['person']}] Q: {iv['question']} / A: {iv['answer']}")

    print("\n".join(lines))


def cmd_timeline(a):
    w = load_world(a.world)
    en = a.lang == "en"
    rounds = [a.round] if a.round else sorted({int(r) for r in w["rounds"]})
    if not rounds:
        print("No rounds recorded." if en else "尚無任何輪次紀錄。")
        return
    lines = ["# Simulation Timeline" if en else "# 模擬時序時間線", ""]
    header = ("| Round | Channels | Active actors | Actions | JS errors | Blocked submits | Interventions | Findings |" if en
              else "| 輪次 | 渠道 | 活躍角色 | 操作步數 | 網頁錯誤 | 擋下送出 | 注入變數 | 回報問題 |")
    lines += [header, "| ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    for rnd in rounds:
        evs = [e for e in w["events"] if e["round"] == rnd and (not a.channel or e["channel"] == a.channel)]
        res = [r for r in w["results"] if r["round"] == rnd and (not a.channel or r["channel"] == a.channel)]
        fnds = [f for f in w["findings_history"] if f["round"] == rnd and (not a.channel or f["channel"] == a.channel)]
        injs = [i for i in w["interventions"] if i["round"] == rnd and (not a.channel or i["channel"] == a.channel)]
        chs = sorted({x["channel"] for x in evs + res + fnds + injs})
        actors = {x["person"] for x in evs + res + fnds}
        act_steps = sum(1 for e in evs if e.get("event_type") == "action")
        js_errs = sum(len(e.get("js_errors") or []) for e in evs)
        blocked = sum(len(e.get("blocked_submits") or []) for e in evs)
        fset = sorted({fid for f in fnds for fid in f["found"]})
        lines.append(f"| R{rnd} | {', '.join(chs) or '—'} | {len(actors)} | {act_steps} | {js_errs} | {blocked} | {len(injs)} | {', '.join(fset) or '—'} |")
    print("\n".join(lines))


def cmd_stats(a):
    w = load_world(a.world)
    en = a.lang == "en"
    people = sorted(eid for eid, e in w["entities"].items() if e["kind"] in ("person", "organization"))
    if not people:
        print("No actors recorded." if en else "尚無角色紀錄。")
        return
    lines = ["# Actor & Channel Statistics" if en else "# 角色與渠道統計", ""]
    header = ("| Actor | Kind | Channels | Steps | JS errors | Blocked | Patience out | Done | Findings | Interviews |" if en
              else "| 角色 | 類型 | 渠道 | 步數 | 網頁錯誤 | 擋下送出 | 耐心用完 | 完成 | 回報問題 | 訪談次數 |")
    lines += [header, "| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | ---: |"]
    for pid in people:
        ent = w["entities"][pid]
        evs = [e for e in w["events"] if e["person"] == pid and (not a.channel or e["channel"] == a.channel)]
        res = [r for r in w["results"] if r["person"] == pid and (not a.channel or r["channel"] == a.channel)]
        fnds = [f for f in w["findings_history"] if f["person"] == pid and (not a.channel or f["channel"] == a.channel)]
        ivs = [iv for iv in w["interviews"] if iv["person"] == pid and (not a.channel or iv["channel"] == a.channel)]
        chs = sorted({x["channel"] for x in evs + res + fnds + ivs})
        steps = sum(1 for e in evs if e.get("event_type") == "action")
        js_errs = sum(len(e.get("js_errors") or []) for e in evs)
        blocked = sum(len(e.get("blocked_submits") or []) for e in evs)
        pat_out = sum(1 for e in evs if e.get("patience_exhausted"))
        done_str = f"{sum(r['done'] for r in res)}/{len(res)}" if res else "—"
        fset = sorted({fid for f in fnds for fid in f["found"]})
        lines.append(f"| {pid} | {ent['kind']} | {', '.join(chs) or '—'} | {steps} | {js_errs} | {blocked} | {pat_out} | {done_str} | {', '.join(fset) or '—'} | {len(ivs)} |")
    print("\n".join(lines))


def _select_interview_people(w, person=None, persons=None, filt=None):
    all_actors = sorted(eid for eid, e in w["entities"].items() if e["kind"] in ("person", "organization"))
    if person:
        if person not in w["entities"]:
            die(f"世界檔裡沒有角色「{person}」")
        return [person]
    if persons:
        chosen = [x.strip() for x in persons.split(",") if x.strip()]
        for pid in chosen:
            if pid not in w["entities"]:
                die(f"世界檔裡沒有角色「{pid}」")
        return chosen
    filt = (filt or "all").strip()
    if filt == "all":
        return all_actors
    if filt in ("failed", "stuck"):
        failed = {r["person"] for r in w["results"] if not r["done"]}
        pat = {e["person"] for e in w["events"] if e.get("patience_exhausted")}
        return sorted(failed | pat)
    if filt == "completed":
        return sorted({r["person"] for r in w["results"] if r["done"]})
    if filt == "patience_out":
        return sorted({e["person"] for e in w["events"] if e.get("patience_exhausted")})
    if filt == "has_errors":
        return sorted({e["person"] for e in w["events"] if e.get("js_errors") or e.get("blocked_submits")})
    if filt.startswith("finding:"):
        target = filt.split(":", 1)[1].strip()
        return sorted({f["person"] for f in w["findings_history"] if target in f["found"]})
    die(f"不支援的 --filter：{filt}（可用：all、failed、stuck、completed、patience_out、has_errors、finding:<ID>）")


def build_interview_prompt(w, pid, questions, channel=None, lang="zh"):
    """只注入該角色自己的設定、實際操作紀錄與指向他的變數事件，嚴格維持角色隔離。"""
    en = lang == "en"
    ent = w["entities"][pid]
    evs = [e for e in w["events"] if e["person"] == pid and e.get("event_type") == "action" and (not channel or e["channel"] == channel)]
    res = [r for r in w["results"] if r["person"] == pid and (not channel or r["channel"] == channel)]
    fnds = [f for f in w["findings_history"] if f["person"] == pid and (not channel or f["channel"] == channel)]
    injs = [iv for iv in w["interventions"] if ("all" in iv.get("affects", []) or pid in iv.get("affects", [])) and (not channel or iv["channel"] == channel)]

    trace_lines = []
    for ev in evs[-25:]:
        acts = " ".join(f"{act['name']} {' '.join(map(str, act.get('args', [])))}" for act in ev.get("actions") or []).strip()
        notes = "；".join(ev.get("notes") or [])
        trace_lines.append(f"- [R{ev['round']} step {ev.get('step')}] {acts or 'look'} @ {ev.get('url', '')}" + (f" → {notes}" if notes else ""))
    for r in res:
        trace_lines.append(f"- [R{r['round']} result] product={r['product']} done={r['done']} steps={r.get('steps')} note={r.get('note', '')}")
    for f in fnds:
        if f["found"]:
            trace_lines.append(f"- [R{f['round']} findings] {', '.join(f['found'])}")

    inj_lines = [f"- [R{iv['round']} {iv['kind']}] {iv['summary']}" for iv in injs]
    q_block = "\n".join(f"{i}. {q}" for i, q in enumerate(questions, 1))
    profile_json = json.dumps({"id": pid, "kind": ent["kind"], "role": ent.get("role", ""), "attributes": ent.get("attributes", {})}, ensure_ascii=False)

    if en:
        return "\n".join([
            f"### Post-Run Interview Prompt · {pid}",
            "You are continuing as the exact simulated user below, immediately after your own session.",
            f"Persona profile: {profile_json}",
            "",
            "Your own recorded session trace (do NOT invent actions outside this trace):",
            *(trace_lines or ["- (no recorded steps)"]),
            *(["", "Events/context visible to you:", *inj_lines] if inj_lines else []),
            "",
            "Rules:",
            "1. Answer in plain text only. Do NOT call any tools, inspect source code, or output <tool_result> tags.",
            "2. Ground every explanation in your own recorded trace above; if you did not experience something, say so.",
            "3. Answer each question numbered Q1:, Q2:, ... concisely and honestly (no politeness inflation).",
            "",
            "Questions:",
            q_block,
            "",
            'Record format for interviews.jsonl: {"person":"' + pid + '","round":' + str(w["rounds"][-1] if w["rounds"] else 1) + ',"question":"...","answer":"...","quotes":["..."]}',
        ])
    return "\n".join([
        f"### 事後追問提示詞 · {pid}",
        "你現在仍是下面這位剛操作完產品的模擬使用者，只擁有你自己的記憶與操作紀錄。",
        f"人物設定：{profile_json}",
        "",
        "你剛才實際留下的操作紀錄（禁止捏造沒做過的步驟）：",
        *(trace_lines or ["- （無紀錄步驟）"]),
        *(["", "你看到的外部事件／情境變化：", *inj_lines] if inj_lines else []),
        "",
        "規則：",
        "1. 只用純文字自然語言回答，不要呼叫任何工具、不看原始碼，也不要輸出 JSON 工具包裹或 <tool_result> 標籤。",
        "2. 每個說法都要對照你自己的操作紀錄；沒遇過的事就直接說沒遇過。",
        "3. 依問題編號以「問題1：」「問題2：」分段作答，不必客氣、不要誇獎。",
        "",
        "問題：",
        q_block,
        "",
        '收回後寫入 interviews.jsonl（證據等級自動標為 interview）：{"person":"' + pid + '","round":' + str(w["rounds"][-1] if w["rounds"] else 1) + ',"question":"...","answer":"...","quotes":["..."]}',
    ])


def cmd_interview_brief(a):
    w = load_world(a.world)
    questions = [q.strip() for q in a.question if q.strip()]
    if not questions:
        die("至少要提供一個 --question")
    targets = _select_interview_people(w, a.person, a.persons, a.filter)
    if not targets:
        die("沒有符合條件的角色可訪談")
    briefs = [{"person": pid, "prompt": build_interview_prompt(w, pid, questions, a.channel, a.lang)} for pid in targets]
    if a.json:
        output = json.dumps({"product": w["product"], "questions": questions, "briefs": briefs}, ensure_ascii=False, indent=2) + "\n"
    else:
        output = "\n\n---\n\n".join(b["prompt"] for b in briefs) + "\n"
    if a.out:
        save(a.out, output, [a.world], a.force)
        print(f"已產生 {len(briefs)} 份事後訪談提示詞 → {a.out}" if a.lang == "zh" else f"Generated {len(briefs)} interview brief(s) -> {a.out}")
    else:
        print(output, end="")


def check_barrier(w, rubric_path=None, panel_path=None, lang="zh"):
    """報告前完整性屏障（受 MiroFish report/simulation barrier 啟發）：防止讀取未完成或遭竄改的模擬。"""
    en = lang == "en"
    blockers, warnings = [], []

    if w["status"] != "completed":
        blockers.append(
            f"World status is '{w['status']}' (must be 'completed' before finalizing report)" if en
            else f"世界狀態目前是「{w['status']}」（必須先完成並標記為 completed 才能出最終報告）"
        )

    # Check unclosed or crashed browser sessions
    starts = collections.Counter()
    ends = collections.Counter()
    crashed = []
    for ev in w["events"]:
        key = (ev["round"], ev["channel"], ev["person"])
        if ev.get("event_type") == "session_start":
            starts[key] += 1
        elif ev.get("event_type") == "session_end":
            ends[key] += 1
            if ev.get("crashed"):
                crashed.append(key)
    for key, cnt in starts.items():
        if ends[key] < cnt:
            blockers.append(
                f"Unclosed browser session: R{key[0]} {key[1]} {key[2]} ({ends[key]}/{cnt} closed)" if en
                else f"有未關閉的瀏覽器工作階段：第 {key[0]} 輪 {key[1]} {key[2]}（已關 {ends[key]}/{cnt}）"
            )
    for key in crashed:
        warnings.append(
            f"Browser session crashed: R{key[0]} {key[1]} {key[2]}" if en
            else f"瀏覽器工作階段曾異常中止：第 {key[0]} 輪 {key[1]} {key[2]}"
        )

    # Check panel coverage
    if panel_path:
        panel = load(panel_path)
        expected = [p["id"] for p in panel.get("people", [])]
        expected_set = set(expected) | {a["id"] for a in panel.get("actors", []) if isinstance(a, dict) and a.get("id")}
        observed = {r["person"] for r in w["results"]} | {e["person"] for e in w["events"]} | {f["person"] for f in w["findings_history"]}
        missing = [pid for pid in expected if pid not in observed]
        if missing:
            blockers.append(
                f"Untested panel members ({len(missing)}/{len(expected)}): {', '.join(missing[:10])}" if en
                else f"名單內尚有 {len(missing)}/{len(expected)} 位未測到：{'、'.join(missing[:10])}"
            )
        extra_event_actors = sorted({e["person"] for e in w["events"]} - expected_set)
        if extra_event_actors:
            warnings.append(
                f"Browser event actor IDs not in panel ({len(extra_event_actors)}): {', '.join(extra_event_actors[:10])}" if en
                else f"瀏覽器事件裡有不在名單中的角色代號（{len(extra_event_actors)} 位，請確認代號是否一致）：{'、'.join(extra_event_actors[:10])}"
            )

    # Check rubric & lockfile consistency
    if rubric_path:
        rub = load(rubric_path)
        lock_path = rubric_path + ".lock"
        if not os.path.exists(lock_path):
            blockers.append(
                f"Rubric is not locked ({lock_path} missing)" if en
                else f"評分標準尚未鎖定（找不到 {lock_path}）"
            )
        else:
            lock = load(lock_path)
            if lock.get("rubric") != digest(rub):
                blockers.append(
                    f"Rubric {rubric_path} was modified after locking" if en
                    else f"評分標準 {rubric_path} 在鎖定後曾被修改"
                )
            if panel_path:
                panel = load(panel_path)
                if digest(panel) not in {p.get("hash") for p in lock.get("panels", {}).values()}:
                    blockers.append(
                        f"Panel {panel_path} is not locked under {lock_path}" if en
                        else f"名單 {panel_path} 尚未鎖定於 {lock_path}，或鎖定後被修改"
                    )

    if not w["events"] and not w["results"] and not w["findings_history"]:
        blockers.append(
            "World has no ingested events, results, or findings" if en
            else "模擬世界尚未匯入任何操作事件、結果或問題"
        )

    return blockers, warnings


def cmd_barrier(a):
    w = load_world(a.world)
    en = a.lang == "en"
    blockers, warnings = check_barrier(w, a.rubric, a.panel, a.lang)
    if not blockers:
        print("Barrier PASSED: ready for reporting." if en else "屏障通過：資料完整，可以產生最終報告。")
    else:
        print(("Barrier BLOCKED:" if en else "屏障擋下（尚未就緒）："))
        for b in blockers:
            print(f"- [BLOCK] {b}")
    for warn in warnings:
        print(f"- [WARN] {warn}")
    if blockers and not a.allow_provisional:
        sys.exit(1)


OVERCLAIM_RULES = [
    (re.compile(r"真人顯著(?:比較)?喜歡|real users? significantly prefer", re.IGNORECASE),
     "模擬結果不可宣稱真人偏好（應寫「在這批模擬使用者裡」）",
     "Do not extrapolate simulated significance to real human preference"),
    (re.compile(r"(?:所有|全部|\d+\s*位)使用者都滿意|all (?:real )?users are satisfied", re.IGNORECASE),
     "不可將腳本或模擬結果宣稱為「使用者都滿意」",
     "Do not claim all simulated users are 'satisfied' as human sentiment"),
    (re.compile(r"可以上架了|ready to launch without human testing", re.IGNORECASE),
     "模擬通過不等於可以直接上架（應註明實機／真人未測）",
     "Do not claim ready-to-launch from simulated checks alone"),
]
NEGATION_PREFIX = re.compile(r"(?:不|非|未|沒|別|切勿|不能說?|不可|先不要|不是|not|never|cannot|can't|don't|do not)\s*[「『\"']?\s*$", re.IGNORECASE)


def audit_report(w, report_path, lang="zh"):
    """對 Markdown 報告執行防捏造與證據接地稽核。"""
    en = lang == "en"
    text = read(report_path)
    report_dir = pathlib.Path(report_path).resolve().parent
    errors, warnings, info = [], [], []

    known_people = {eid for eid, e in w["entities"].items() if e["kind"] in ("person", "organization")}
    known_people |= {r["person"] for r in w["results"]} | {e["person"] for e in w["events"]} | {f["person"] for f in w["findings_history"]} | {iv["person"] for iv in w["interviews"]}
    finding_states = compute_finding_states(w)
    known_findings = set(finding_states)

    # Strip fenced code blocks when checking citations/overclaims so examples don't false-trigger
    lines = text.splitlines()
    in_code = False
    body_lines = 0
    in_appendix = False
    cited_people, cited_findings = set(), set()

    for no, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if stripped.startswith("## ") and ("附錄" in stripped or "Appendix" in stripped):
            in_appendix = True
        if stripped and not in_appendix:
            body_lines += 1

        # 1. Fabricated tool_result tags
        if re.search(r"</?tool_result\b", line, flags=re.IGNORECASE):
            errors.append(
                f"line {no}: raw <tool_result> tag found in report" if en
                else f"第 {no} 行：報告中混入未清除的 <tool_result> 標籤"
            )

        # 2. Persona ID citations (e.g. U001, U1)
        if known_people:
            for m in re.finditer(r"(?<![A-Za-z0-9_-])(U\d{1,4})(?![A-Za-z0-9_-])", line):
                pid = m.group(1)
                cited_people.add(pid)
                if pid not in known_people:
                    errors.append(
                        f"line {no}: cited persona '{pid}' does not exist in world.json" if en
                        else f"第 {no} 行：引用的角色「{pid}」不在模擬世界紀錄裡"
                    )

        # 3. Finding ID citations (e.g. S-01) & descriptive finding names
        if known_findings:
            for m in re.finditer(r"(?<![A-Za-z0-9_-])(S-\d{2,3})(?![A-Za-z0-9_-])", line):
                fid = m.group(1)
                cited_findings.add(fid)
                if fid not in known_findings:
                    errors.append(
                        f"line {no}: cited finding '{fid}' does not exist in world.json" if en
                        else f"第 {no} 行：引用的問題編號「{fid}」不在模擬世界紀錄裡"
                    )
            for fid in known_findings:
                if fid not in cited_findings and fid in line:
                    cited_findings.add(fid)

        # 4. Relative markdown image/file links (supporting <path with spaces> syntax)
        for m in re.finditer(r"!?\[[^\]]*\]\(([^)]+)\)", line):
            raw_dest = m.group(1).strip()
            if raw_dest.startswith("<") and ">" in raw_dest:
                target = raw_dest[1:raw_dest.index(">")].strip()
            else:
                target = raw_dest.split()[0] if raw_dest else ""
            if not target or target.startswith(("#", "http://", "https://", "mailto:", "file://", "data:")):
                continue
            clean_target = target.split("#", 1)[0].split("?", 1)[0]
            if not clean_target or "..." in clean_target or "…" in clean_target:
                continue
            resolved = (report_dir / clean_target).resolve()
            if not resolved.exists():
                errors.append(
                    f"line {no}: linked artifact/screenshot not found: {clean_target}" if en
                    else f"第 {no} 行：引用的截圖或檔案不存在：{clean_target}"
                )

        # 5. Epistemic honesty ("說話要準")
        for pat, zh_msg, en_msg in OVERCLAIM_RULES:
            for m in pat.finditer(line):
                prefix = line[max(0, m.start() - 16):m.start()]
                if not NEGATION_PREFIX.search(prefix):
                    warnings.append(f"line {no}: {en_msg}" if en else f"第 {no} 行：{zh_msg}")
                    break

    if body_lines > 100:
        info.append(
            f"Report body is {body_lines} non-empty lines before Appendix (guideline: <=100 lines)" if en
            else f"正文（附錄前非空行）共 {body_lines} 行，超過建議的 100 行上限"
        )
    if known_findings:
        uncited = sorted(f for f, st in finding_states.items() if st["status"] in ("active", "false_fix", "regressed", "new_in_round") and f not in cited_findings)
        if uncited:
            warnings.append(
                f"Active findings not mentioned in report: {', '.join(uncited)}" if en
                else f"有尚未解決的問題未出現在報告中：{'、'.join(uncited)}"
            )
    return errors, warnings, info


def cmd_audit(a):
    w = load_world(a.world)
    en = a.lang == "en"
    errors, warnings, info = audit_report(w, a.report, a.lang)
    failed = bool(errors) or (a.strict and bool(warnings))
    if not failed:
        print("Audit PASSED." if en else "報告稽核通過。")
    else:
        print("Audit FAILED:" if en else "報告稽核未通過：")
    for e in errors:
        print(f"- [ERROR] {e}")
    for warn in warnings:
        print(f"- [WARN] {warn}")
    for note in info:
        print(f"- [INFO] {note}")
    if failed:
        sys.exit(1)


def render_html_explorer(w, report_md=""):
    """產出單檔零依賴的互動式 HTML 探索器（含報告、全景演化、關聯圖、時間線與角色訪談檢視）。"""
    states = compute_finding_states(w)
    priority = {"false_fix": 0, "regressed": 1, "new_in_round": 2, "active": 3, "untested": 4, "absent_unverified": 5, "resolved": 6}
    ordered_states = sorted(states.values(), key=lambda s: (priority.get(s["status"], 99), s["id"]))
    payload = {
        "product": w.get("product") or "Sims World",
        "goal": w.get("goal") or "",
        "status": w.get("status", "created"),
        "rounds": w.get("rounds", []),
        "channels": w.get("channels", []),
        "entities": list(w.get("entities", {}).values()),
        "edges": w.get("edges", []),
        "events": w.get("events", []),
        "results": w.get("results", []),
        "interventions": w.get("interventions", []),
        "interviews": w.get("interviews", []),
        "finding_states": ordered_states,
        "report_md": report_md,
    }
    safe_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    title = html.escape(payload["product"])
    return f"""<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · Sims Explorer</title>
<style>
:root {{ --bg:#f8f7f4; --card:#ffffff; --fg:#1d241c; --muted:#5c665a; --line:#e0ddd3; --accent:#2d6a4f; --accent-fg:#ffffff; --danger:#b91c1c; --warn:#b45309; --ok:#15803d; }}
@media (prefers-color-scheme: dark) {{
  :root {{ --bg:#131712; --card:#1c221b; --fg:#ebefe8; --muted:#9aa597; --line:#2e372d; --accent:#74c69d; --accent-fg:#0c1710; --danger:#f87171; --warn:#fbbf24; --ok:#4ade80; }}
}}
* {{ box-sizing:border-box }}
body {{ margin:0; font:14px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang TC",sans-serif; background:var(--bg); color:var(--fg); }}
header {{ padding:20px 24px; border-bottom:1px solid var(--line); background:var(--card); display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; }}
h1 {{ margin:0; font-size:20px; }}
.meta {{ color:var(--muted); font-size:13px; }}
nav {{ display:flex; gap:8px; padding:12px 24px; border-bottom:1px solid var(--line); background:var(--card); flex-wrap:wrap; }}
nav button {{ border:1px solid var(--line); background:transparent; color:var(--fg); padding:6px 14px; border-radius:999px; cursor:pointer; font:inherit; font-weight:500; }}
nav button.active {{ background:var(--accent); color:var(--accent-fg); border-color:var(--accent); font-weight:600; }}
main {{ max-width:1200px; margin:20px auto; padding:0 20px 40px; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); gap:12px; margin-bottom:20px; }}
.card {{ background:var(--card); border:1px solid var(--line); border-radius:12px; padding:16px; margin-bottom:14px; }}
.kpi {{ font-size:26px; font-weight:700; margin-top:4px; }}
.badge {{ display:inline-block; padding:2px 8px; border-radius:999px; font-size:12px; font-weight:600; border:1px solid var(--line); margin-right:6px; }}
.b-false_fix,.b-regressed {{ color:var(--danger); border-color:var(--danger); }}
.b-active,.b-new_in_round {{ color:var(--warn); border-color:var(--warn); }}
.b-resolved {{ color:var(--ok); border-color:var(--ok); }}
.toolbar {{ display:flex; gap:10px; flex-wrap:wrap; margin-bottom:12px; align-items:center; }}
select,input {{ font:inherit; padding:6px 10px; border-radius:8px; border:1px solid var(--line); background:var(--card); color:var(--fg); }}
pre {{ white-space:pre-wrap; word-break:break-word; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:13px; background:var(--bg); padding:14px; border-radius:8px; border:1px solid var(--line); }}
.graph-wrap {{ overflow-x:auto; -webkit-overflow-scrolling:touch; border-radius:8px; border:1px solid var(--line); background:var(--bg); }}
svg {{ width:100%; min-width:680px; height:auto; aspect-ratio:1000 / 460; display:block; }}
.hide {{ display:none; }}
.item {{ border-top:1px solid var(--line); padding:10px 0; }}
.item:first-child {{ border-top:0; padding-top:0; }}
.small {{ font-size:12px; color:var(--muted); }}
</style>
</head>
<body>
<header>
  <div>
    <h1 id="title"></h1>
    <div class="meta" id="subtitle"></div>
  </div>
  <div class="meta" id="statusBadge"></div>
</header>
<nav id="tabs" role="tablist"></nav>
<main>
  <section id="tab-overview"></section>
  <section id="tab-graph" class="hide"></section>
  <section id="tab-timeline" class="hide"></section>
  <section id="tab-actors" class="hide"></section>
  <section id="tab-report" class="hide"></section>
</main>
<script>
const DATA = {safe_json};
const el = (tag, cls, text) => {{ const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }};
document.getElementById('title').textContent = DATA.product + ' · Sims Explorer';
document.getElementById('subtitle').textContent = (DATA.goal || '') + ' · Rounds: ' + (DATA.rounds.join(', ') || '—') + ' · Channels: ' + (DATA.channels.join(', ') || '—');
document.getElementById('statusBadge').textContent = 'Status: ' + DATA.status + ' · Simulated data (not human evaluation)';

const TABS = [
  ['overview', 'Panorama & Evolution'],
  ['graph', 'Entity Graph'],
  ['timeline', 'Timeline'],
  ['actors', 'Personas & Interviews'],
  ['report', 'Report'],
];
const nav = document.getElementById('tabs');
function showTab(id) {{
  for (const [k] of TABS) {{
    document.getElementById('tab-' + k).classList.toggle('hide', k !== id);
  }}
  [...nav.children].forEach((b, i) => {{
    const active = TABS[i][0] === id;
    b.classList.toggle('active', active);
    b.setAttribute('aria-selected', String(active));
  }});
}}
for (const [k, label] of TABS) {{
  const b = el('button', '', label);
  b.setAttribute('role', 'tab');
  b.setAttribute('aria-selected', 'false');
  b.onclick = () => showTab(k);
  nav.appendChild(b);
}}

// 1. Overview
(function renderOverview() {{
  const root = document.getElementById('tab-overview');
  const grid = el('div', 'grid');
  const actors = DATA.entities.filter(e => e.kind === 'person' || e.kind === 'organization');
  const kpis = [
    ['Actors', actors.length],
    ['Findings', DATA.finding_states.length],
    ['Events', DATA.events.length],
    ['Interventions', DATA.interventions.length],
    ['Interviews', DATA.interviews.length],
  ];
  for (const [label, val] of kpis) {{
    const c = el('div', 'card');
    c.appendChild(el('div', 'small', label));
    c.appendChild(el('div', 'kpi', String(val)));
    grid.appendChild(c);
  }}
  root.appendChild(grid);

  const fcard = el('div', 'card');
  fcard.appendChild(el('h2', '', 'Findings Evolution'));
  if (!DATA.finding_states.length) fcard.appendChild(el('div', 'small', 'No findings recorded.'));
  for (const f of DATA.finding_states) {{
    const row = el('div', 'item');
    row.appendChild(el('span', 'badge b-' + f.status, f.status));
    row.appendChild(el('strong', '', f.id));
    row.appendChild(el('div', 'small', 'Rounds: ' + (f.seen_rounds.map(r => 'R' + r).join(', ') || '—') + ' · Channels: ' + (f.channels.join(', ') || '—') + ' · Actors: ' + (f.people.join(', ') || '—')));
    fcard.appendChild(row);
  }}
  root.appendChild(fcard);

  if (DATA.interventions.length) {{
    const icard = el('div', 'card');
    icard.appendChild(el('h2', '', 'Injected Variables & Revisions'));
    for (const iv of DATA.interventions) {{
      const row = el('div', 'item');
      row.appendChild(el('span', 'badge', iv.kind));
      row.appendChild(el('strong', '', iv.id + ' (R' + iv.round + ' · ' + iv.channel + ') '));
      row.appendChild(el('span', '', iv.summary));
      icard.appendChild(row);
    }}
    root.appendChild(icard);
  }}
}})();

// 2. Layered SVG Graph
(function renderGraph() {{
  const root = document.getElementById('tab-graph');
  const card = el('div', 'card');
  card.appendChild(el('h2', '', 'Actor · Intervention · Finding Graph'));
  const wrap = el('div', 'graph-wrap');
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', '0 0 1000 460');
  const columns = [
    ['person', 'organization'],
    ['intervention', 'product', 'screen', 'channel'],
    ['finding'],
  ];
  const pos = new Map();
  const colors = {{ person: '#2d6a4f', organization: '#1d4ed8', intervention: '#7c3aed', product: '#0f766e', screen: '#64748b', channel: '#475569', finding: '#b91c1c' }};
  columns.forEach((kinds, colIdx) => {{
    const nodes = DATA.entities.filter(e => kinds.includes(e.kind)).slice(0, 24);
    const x = 150 + colIdx * 350;
    nodes.forEach((n, idx) => {{
      const y = 40 + (idx + 0.5) * (380 / Math.max(1, nodes.length));
      pos.set(n.id, {{ x, y, node: n }});
    }});
  }});
  const detail = el('div', 'small', 'Click any node to inspect its edges.');
  detail.style.marginTop = '10px';
  for (const edge of DATA.edges.slice(0, 200)) {{
    const a = pos.get(edge.source), b = pos.get(edge.target);
    if (!a || !b) continue;
    const line = document.createElementNS(ns, 'line');
    line.setAttribute('x1', a.x); line.setAttribute('y1', a.y);
    line.setAttribute('x2', b.x); line.setAttribute('y2', b.y);
    line.setAttribute('stroke', edge.status === 'historical' ? '#94a3b8' : '#64748b');
    line.setAttribute('stroke-opacity', edge.status === 'historical' ? '0.35' : '0.6');
    line.setAttribute('stroke-dasharray', edge.status === 'historical' ? '4 4' : '');
    svg.appendChild(line);
  }}
  for (const [id, info] of pos.entries()) {{
    const g = document.createElementNS(ns, 'g');
    g.style.cursor = 'pointer';
    const c = document.createElementNS(ns, 'circle');
    c.setAttribute('cx', info.x); c.setAttribute('cy', info.y); c.setAttribute('r', 10);
    c.setAttribute('fill', colors[info.node.kind] || '#334155');
    const t = document.createElementNS(ns, 'text');
    t.setAttribute('x', info.x + 14); t.setAttribute('y', info.y + 4);
    t.setAttribute('fill', 'currentColor'); t.setAttribute('font-size', '12');
    t.textContent = (info.node.name || id).slice(0, 28);
    g.onclick = () => {{
      const rels = DATA.edges.filter(e => e.source === id || e.target === id);
      detail.textContent = id + ' [' + info.node.kind + '] — ' + rels.length + ' edges: ' + rels.slice(0, 5).map(e => e.fact).join(' | ');
    }};
    g.appendChild(c); g.appendChild(t); svg.appendChild(g);
  }}
  wrap.appendChild(svg);
  card.appendChild(wrap);
  card.appendChild(detail);
  root.appendChild(card);
}})();

// 3. Timeline
(function renderTimeline() {{
  const root = document.getElementById('tab-timeline');
  const bar = el('div', 'toolbar');
  const selR = el('select');
  selR.appendChild(el('option', '', 'All rounds')).value = '';
  for (const r of DATA.rounds) selR.appendChild(el('option', '', 'R' + r)).value = String(r);
  const selC = el('select');
  selC.appendChild(el('option', '', 'All channels')).value = '';
  for (const c of DATA.channels) selC.appendChild(el('option', '', c)).value = c;
  const search = el('input');
  search.placeholder = 'Filter actor / note / error...';
  bar.appendChild(selR); bar.appendChild(selC); bar.appendChild(search);
  root.appendChild(bar);
  const list = el('div', 'card');
  root.appendChild(list);

  function paint() {{
    list.textContent = '';
    const rVal = selR.value, cVal = selC.value, q = search.value.trim().toLowerCase();
    const rows = DATA.events.filter(ev =>
      (!rVal || String(ev.round) === rVal) &&
      (!cVal || ev.channel === cVal) &&
      (!q || JSON.stringify(ev).toLowerCase().includes(q))
    );
    if (!rows.length) {{ list.appendChild(el('div', 'small', 'No matching events.')); return; }}
    for (const ev of rows.slice(0, 200)) {{
      const row = el('div', 'item');
      row.appendChild(el('span', 'badge', 'R' + ev.round + ' · ' + ev.channel));
      row.appendChild(el('strong', '', ev.person + ' · ' + ev.event_type + (ev.step ? ' #' + ev.step : '')));
      const acts = (ev.actions || []).map(a => a.name + '(' + (a.args || []).join(' ') + ')').join(' ');
      const notes = (ev.notes || []).join(' | ');
      row.appendChild(el('div', 'small', [ev.url, acts, notes, ev.screenshot ? 'shot: ' + ev.screenshot : ''].filter(Boolean).join(' · ')));
      list.appendChild(row);
    }}
  }}
  selR.onchange = selC.onchange = search.oninput = paint;
  paint();
}})();

// 4. Personas & Interviews
(function renderActors() {{
  const root = document.getElementById('tab-actors');
  const actors = DATA.entities.filter(e => e.kind === 'person' || e.kind === 'organization');
  if (!actors.length) {{ root.appendChild(el('div', 'card', 'No personas loaded.')); return; }}
  for (const a of actors) {{
    const card = el('div', 'card');
    card.appendChild(el('span', 'badge', a.kind));
    card.appendChild(el('strong', '', a.id + (a.role ? ' · ' + a.role : '')));
    card.appendChild(el('div', 'small', JSON.stringify(a.attributes || {{}})));
    const ivs = DATA.interviews.filter(iv => iv.person === a.id);
    for (const iv of ivs) {{
      const box = el('div', 'item');
      box.appendChild(el('div', 'small', 'Interview [' + iv.id + ' · R' + iv.round + ' · simulated opinion] Q: ' + iv.question));
      box.appendChild(el('div', '', iv.answer));
      card.appendChild(box);
    }}
    root.appendChild(card);
  }}
}})();

// 5. Report
(function renderReport() {{
  const root = document.getElementById('tab-report');
  const card = el('div', 'card');
  card.appendChild(el('h2', '', 'Report Markdown'));
  card.appendChild(el('pre', '', DATA.report_md || '(No report attached. Pass --report report.md when exporting.)'));
  root.appendChild(card);
}})();

showTab('overview');
</script>
</body>
</html>
"""


def cmd_export_html(a):
    w = load_world(a.world)
    report_md = read(a.report) if a.report else ""
    out = render_html_explorer(w, report_md)
    inputs = [a.world] + ([a.report] if a.report else [])
    save(a.out, out, inputs, a.force)
    print(f"已輸出互動探索器 → {a.out}" if a.lang == "zh" else f"Exported interactive explorer -> {a.out}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("sample", help="跨長文本等距抽樣種子資料 / equidistant global chunk sampling for large seed docs")
    sp.add_argument("files", nargs="+", help="文字或 Markdown 檔案 / input text files")
    sp.add_argument("--max-chars", type=int, default=30000, help="最大輸出字數 / max output chars (default 30000)")
    sp.add_argument("--chunks", type=int, default=24, help="最多抽取幾塊 / max sampled chunks (default 24)")
    sp.add_argument("--chunk-size", type=int, default=4000, help="每塊字數 / chunk size (default 4000)")
    sp.add_argument("--overlap", type=int, default=200, help="重疊字數 / chunk overlap (default 200)")
    sp.add_argument("--lang", choices=("zh", "en"), default="zh")
    sp.add_argument("-o", "--out", help="輸出檔路徑 / output path")
    sp.add_argument("--force", action="store_true")

    ip = sub.add_parser("init", help="建立新的模擬世界記憶檔 / initialize world.json")
    ip.add_argument("world", help="world.json 路徑")
    ip.add_argument("--product", default="", help="產品名稱 / product name")
    ip.add_argument("--goal", default="", help="測試目的 / evaluation goal")
    ip.add_argument("--lang", choices=("zh", "en"), default="zh")
    ip.add_argument("--force", action="store_true")

    ig = sub.add_parser("ingest", help="匯入名單、操作事件、結果、問題或訪談 / ingest artifacts into world.json")
    ig.add_argument("world", help="world.json 路徑")
    ig.add_argument("--panel", help="panel.json")
    ig.add_argument("--events", nargs="+", help="events.jsonl 檔案或含它的資料夾 / events.jsonl files or dirs")
    ig.add_argument("--results", help="results.jsonl")
    ig.add_argument("--findings", help="findings.jsonl")
    ig.add_argument("--interviews", help="interviews.jsonl")
    ig.add_argument("--rubric", help="rubric.json（順便記錄鎖定雜湊）")
    ig.add_argument("--actor", action="append", help="額外角色或機構 id:kind:role[:summary]")
    ig.add_argument("--resolved", action="append", help="本輪確認修好的問題編號（逗號分隔）")
    ig.add_argument("--still-broken", action="append", help="本輪確認仍在的問題編號（逗號分隔）")
    ig.add_argument("--untested", action="append", help="本輪未重測的問題編號（逗號分隔）")
    ig.add_argument("--round", type=int, default=1, help="輪次（預設 1）")
    ig.add_argument("--channel", default="default", help="渠道／版本標籤（預設 default）")
    ig.add_argument("--status", choices=WORLD_STATUSES, help="更新模擬生命週期狀態")
    ig.add_argument("--lang", choices=("zh", "en"), default="zh")

    ij = sub.add_parser("inject", help="注入動態變數、改版或社群事件 / inject variable, revision, or social event")
    ij.add_argument("world", help="world.json 路徑")
    ij.add_argument("--round", type=int, required=True, help="注入輪次")
    ij.add_argument("--kind", choices=INTERVENTION_KINDS, required=True, help="事件類型")
    ij.add_argument("--summary", required=True, help="事件內容描述")
    ij.add_argument("--target", default="", help="作用對象（預設產品名）")
    ij.add_argument("--source-actor", default="", help="觸發角色（例如發出負評的 U001）")
    ij.add_argument("--affects", default="all", help="受影響角色（all 或逗號分隔 ID）")
    ij.add_argument("--claims-fixed", default="", help="改版宣稱已修好的問題編號（逗號分隔）")
    ij.add_argument("--channel", default="default", help="渠道標籤")
    ij.add_argument("--lang", choices=("zh", "en"), default="zh")

    sr = sub.add_parser("search", help="快速檢索事實、實體、操作事件與訪談 / quick search across world memory")
    sr.add_argument("world", help="world.json 路徑")
    sr.add_argument("query", help="關鍵字")
    sr.add_argument("--scope", choices=("all", "facts", "entities", "events", "interviews"), default="all")
    sr.add_argument("--round", type=int)
    sr.add_argument("--channel")
    sr.add_argument("--limit", type=int, default=15)
    sr.add_argument("--lang", choices=("zh", "en"), default="zh")

    pn = sub.add_parser("panorama", help="全景時序檢視（現行／假修復／復發／歷史／跨渠道）/ temporal panorama view")
    pn.add_argument("world", help="world.json 路徑")
    pn.add_argument("--query", default="", help="可選過濾關鍵字")
    pn.add_argument("--include-historical", action="store_true", default=True, help="包含已修復的歷史問題（預設開啟）")
    pn.add_argument("--active-only", action="store_false", dest="include_historical", help="只看未解決問題")
    pn.add_argument("--lang", choices=("zh", "en"), default="zh")

    tr = sub.add_parser("trace", help="多維度深度追蹤單一問題、角色或關鍵字 / deep causal trace")
    tr.add_argument("world", help="world.json 路徑")
    tr.add_argument("target", help="問題編號（如 S-01）、角色 ID（如 U001）或關鍵字")
    tr.add_argument("--lang", choices=("zh", "en"), default="zh")

    tl = sub.add_parser("timeline", help="按輪次彙整模擬時間線 / round-by-round timeline")
    tl.add_argument("world", help="world.json 路徑")
    tl.add_argument("--round", type=int)
    tl.add_argument("--channel")
    tl.add_argument("--lang", choices=("zh", "en"), default="zh")

    st = sub.add_parser("stats", help="依角色與渠道統計操作與問題 / per-actor telemetry stats")
    st.add_argument("world", help="world.json 路徑")
    st.add_argument("--channel")
    st.add_argument("--lang", choices=("zh", "en"), default="zh")

    ib = sub.add_parser("interview-brief", help="產出隔離且帶個人記憶的事後訪談／批量問卷提示詞 / generate memory-grounded interview prompts")
    ib.add_argument("world", help="world.json 路徑")
    ib.add_argument("--question", action="append", required=True, help="訪談問題（可重複多次組成問卷）")
    ib.add_argument("--person", help="單一角色 ID")
    ib.add_argument("--persons", help="多位角色 ID（逗號分隔）")
    ib.add_argument("--filter", default="all", help="篩選群組：all|failed|stuck|completed|patience_out|has_errors|finding:<ID>")
    ib.add_argument("--channel")
    ib.add_argument("--lang", choices=("zh", "en"), default="zh")
    ib.add_argument("--json", action="store_true")
    ib.add_argument("-o", "--out")
    ib.add_argument("--force", action="store_true")

    br = sub.add_parser("barrier", help="報告前完整性屏障檢查 / pre-report completeness & lock barrier")
    br.add_argument("world", help="world.json 路徑")
    br.add_argument("--rubric", help="rubric.json（驗證鎖定檔）")
    br.add_argument("--panel", help="panel.json（驗證名單覆蓋率）")
    br.add_argument("--allow-provisional", action="store_true", help="即使未通過也回傳 0（用於暫時報告）")
    br.add_argument("--lang", choices=("zh", "en"), default="zh")

    au = sub.add_parser("audit", help="稽核報告引用的角色、問題、截圖與用語誠實度 / anti-fabrication report audit")
    au.add_argument("world", help="world.json 路徑")
    au.add_argument("report", help="report.md 路徑")
    au.add_argument("--strict", action="store_true", help="將警告也視為失敗")
    au.add_argument("--lang", choices=("zh", "en"), default="zh")

    eh = sub.add_parser("export-html", help="匯出單檔離線互動探索器 / export self-contained HTML explorer")
    eh.add_argument("world", help="world.json 路徑")
    eh.add_argument("--report", help="可選的 report.md")
    eh.add_argument("-o", "--out", required=True, help="輸出 HTML 路徑")
    eh.add_argument("--lang", choices=("zh", "en"), default="zh")
    eh.add_argument("--force", action="store_true")

    a = ap.parse_args()
    dispatch = {
        "sample": cmd_sample, "init": cmd_init, "ingest": cmd_ingest, "inject": cmd_inject,
        "search": cmd_search, "panorama": cmd_panorama, "trace": cmd_trace,
        "timeline": cmd_timeline, "stats": cmd_stats, "interview-brief": cmd_interview_brief,
        "barrier": cmd_barrier, "audit": cmd_audit, "export-html": cmd_export_html,
    }
    dispatch[a.cmd](a)


if __name__ == "__main__":
    main()
