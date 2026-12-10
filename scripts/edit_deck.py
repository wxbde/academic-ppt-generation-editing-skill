#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""edit_deck.py — 按指令编辑页级计划（不是手改成品 PPT），并留下版本链与逐页 diff。

设计约束：
1. 只改 deck_plan.json 中的文本/页序/图号，PPTX 永远由 build_pptx.py 从计划重建；
2. 任何改写都不得丢失原文中的数值、单位、统计符号与缩写（fact tokens）；
3. 每一步编辑保存一个 vNNN 快照，revision_diff.json 给出逐页 before/after 与 unified diff；
4. 支持回退到任意快照（--rollback-to v001）。
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common import read_json, utc_now, write_json

VER_RE = re.compile(r"^v(\d{3})$")
FACT_PATTERNS = [
    re.compile(r"\d+(?:\.\d+)?\s*%"),
    re.compile(r"95\s*%?\s*CI\s*[=:：]?\s*[\d.\-~～]+", re.I),
    re.compile(r"\b(?:OR|RR|HR|P|I²|χ²|I2|X2)\s*[=<>≥≤]?\s*[\d.]+", re.I),
    re.compile(r"\b[A-Z][A-Z0-9]{1,}(?:-[A-Z0-9]+)*\b"),
    re.compile(r"\d+(?:\.\d+)?"),
]
CLAUSE_SPLIT = re.compile(r"[，,；;。！？!?]")


def _fact_tokens(text: str) -> List[str]:
    out: List[str] = []
    for pat in FACT_PATTERNS:
        out.extend(m.group(0).strip() for m in pat.finditer(str(text)))
    # 保序去重
    seen, uniq = set(), []
    for t in out:
        key = re.sub(r"\s+", "", t).lower()
        if key not in seen:
            seen.add(key)
            uniq.append(t)
    return uniq


def _missing_facts(before: str, after: str) -> List[str]:
    norm = re.sub(r"\s+", "", str(after)).lower()
    return [t for t in _fact_tokens(before) if re.sub(r"\s+", "", t).lower() not in norm]


def _snap(plan: Dict[str, Any]) -> Dict[str, Any]:
    return json.loads(json.dumps(plan, ensure_ascii=False))


def _page_by_ref(plan: Dict[str, Any], ref: Any) -> Optional[Dict[str, Any]]:
    if ref is None:
        return None
    if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
        no = int(ref)
        for p in plan.get("pages", []):
            if int(p.get("page_no", -1)) == no:
                return p
        return None
    key = str(ref).lower()
    for p in plan.get("pages", []):
        if key in (str(p.get("page_no")), str(p.get("page_type", "")).lower(), str(p.get("title", "")).lower()):
            return p
    return None


def _field_text(page: Dict[str, Any], target: str, index: int = 0) -> Optional[str]:
    if target in ("claim", "主张"):
        return str((page.get("claim") or {}).get("text", ""))
    if target in ("title", "标题"):
        return str(page.get("title", ""))
    if target in ("notes", "备注"):
        return str(page.get("notes", ""))
    bullets = page.get("bullets") or []
    if target in ("bullet", "要点") and 0 <= index < len(bullets):
        return str(bullets[index].get("text", ""))
    return None


def _set_field_text(page: Dict[str, Any], target: str, text: str, index: int = 0) -> bool:
    if target in ("claim", "主张"):
        page.setdefault("claim", {})["text"] = text
        page["claim"].setdefault("edit_history", []).append(text)
        return True
    if target in ("title", "标题"):
        page["title"] = text
        return True
    if target in ("notes", "备注"):
        page["notes"] = text
        return True
    bullets = page.get("bullets") or []
    if target in ("bullet", "要点") and 0 <= index < len(bullets):
        bullets[index]["text"] = text
        return True
    return False


def _source_quote(page: Dict[str, Any], target: str, index: int = 0) -> str:
    if target in ("claim", "主张"):
        sources = (page.get("claim") or {}).get("sources", [])
    elif target in ("bullet", "要点"):
        bullets = page.get("bullets") or []
        sources = bullets[index].get("sources", []) if 0 <= index < len(bullets) else []
    else:
        sources = page.get("sources", [])
    for s in sources or []:
        loc = s.get("locator") or {}
        q = str(loc.get("quote") or s.get("quote") or "")
        if len(q) >= 16:
            return q
    return ""


def _compress(text: str, max_chars: int) -> str:
    text = str(text)
    if len(text) <= max_chars:
        return text
    clauses = [c.strip() for c in CLAUSE_SPLIT.split(text) if c.strip()]
    kept: List[str] = []
    used = 0
    # 先确保含数值/符号的分句留下，再按原顺序补其他分句
    prioritized = sorted(enumerate(clauses), key=lambda pair: (0 if _fact_tokens(pair[1]) else 1, pair[0]))
    chosen_idx = set()
    for idx, clause in prioritized:
        if used + len(clause) + (1 if kept else 0) <= max_chars:
            chosen_idx.add(idx)
            used += len(clause) + (1 if kept else 0)
    ordered = [c for i, c in enumerate(clauses) if i in chosen_idx]
    out = "，".join(ordered).strip("，")
    missing = _missing_facts(text, out)
    if missing:
        out += "（保留原文数值：%s）" % " ".join(missing)
    return out


def _expand(text: str, quote: str, limit: int = 72) -> str:
    if not quote:
        return str(text)
    addition = quote.strip()
    if len(addition) > limit:
        cut = addition[:limit]
        # 不在数值中间截断
        m = list(re.finditer(r"\d+(?:\.\d+)?", cut))
        if m and m[-1].end() == len(cut):
            cut = cut[: m[-1].start()]
        addition = cut.rstrip("，,；; ") + "…"
    if addition in str(text):
        return str(text)
    return str(text).rstrip("。") + "；原文补充：" + addition


AUDIENCE_MAP = {
    "评审": [("我们", "本研究"), ("本文", "本研究")],
    "导师": [("我们", "本研究"), ("本文", "本研究")],
    "同行": [("本研究", "我们"), ("本文", "我们")],
    "公众": [("Meta 分析", "综合已有研究"), ("OR", "比值比")],
}
LANGUAGE_HINT = {
    "en": "术语按论文原词保留；英文稿请人工核对翻译，数值与符号不变。",
    "zh": "术语按论文原词保留；中文稿保持原文术语一致。",
}


def parse_instructions(raw: Any) -> List[Dict[str, Any]]:
    if raw is None:
        return []
    if isinstance(raw, dict):
        items = raw.get("instructions") or raw.get("edits") or raw.get("operations") or []
    elif isinstance(raw, list):
        items = raw
    else:
        items = [raw]
    out: List[Dict[str, Any]] = []
    for item in items:
        if isinstance(item, dict):
            op = dict(item)
        else:
            s = str(item).strip()
            m = re.search(r"(?:第|page\s*)(\d+)\s*(?:页|slide)?", s, re.I)
            page = int(m.group(1)) if m else None
            target = "claim"
            if "要点" in s or "bullet" in s.lower():
                target = "bullet"
            if "标题" in s or "title" in s.lower():
                target = "title"
            if "图" in s and "引用" in s:
                action = "replace_figure"
            elif "压缩" in s or "缩短" in s or "compress" in s.lower():
                action = "compress"
            elif "扩写" in s or "补充" in s or "expand" in s.lower():
                action = "expand"
            elif "回退" in s or "rollback" in s.lower():
                action = "rollback"
            else:
                action = "replace_claim"
            n = re.search(r"(\d+)\s*(?:字|chars?)", s, re.I)
            out.append({"page": page, "action": action, "target": target,
                        "max_chars": int(n.group(1)) if n else 40, "raw": s})
            continue
        if "page" not in op and "slide" in op:
            op["page"] = op.pop("slide")
        if "page_no" in op and "page" not in op:
            op["page"] = op.pop("page_no")
        out.append(op)
    return out


def _refresh_sources(page: Dict[str, Any]) -> None:
    """页面级 sources 必须包含编辑后文本用到的所有原文引用，否则数值会被判不可追溯。"""
    merged: List[Dict[str, Any]] = []
    seen = set()

    def add(src: Dict[str, Any]) -> None:
        s = dict(src)
        key = json.dumps(s, ensure_ascii=False, sort_keys=True)
        if key not in seen:
            seen.add(key)
            merged.append(s)
        # 不要把 quote 替换成 locator.quote：claim 的 quote 常含该句特有数值，
        # locator.quote 则是整个原文块，两者都保留才能覆盖所有可核验 token。
        loc = s.get("locator") or {}
        raw = str(loc.get("quote") or "")
        if raw and raw != str(s.get("quote") or ""):
            expanded = dict(s, quote=raw)
            k2 = json.dumps(expanded, ensure_ascii=False, sort_keys=True)
            if k2 not in seen:
                seen.add(k2)
                merged.append(expanded)

    for s in (page.get("claim") or {}).get("sources", []) or []:
        add(s)
    for b in page.get("bullets") or []:
        for s in b.get("sources", []) or []:
            add(s)
    for s in page.get("sources", []) or []:
        add(s)
    page["sources"] = merged


def _apply_one_inner(plan: Dict[str, Any], op: Dict[str, Any]) -> Dict[str, Any]:
    action = str(op.get("action") or op.get("type") or "").strip().lower()
    rec: Dict[str, Any] = {"instruction": op, "action": action, "status": "skipped", "page_changes": []}
    page = _page_by_ref(plan, op.get("page"))
    target = str(op.get("target") or "claim")
    index = int(op.get("index") or 0)

    def change(before: str, after: str, field: str) -> None:
        rec["page_changes"].append({
            "page_no": page.get("page_no") if page else None,
            "field": field,
            "before": before,
            "after": after,
            "unified_diff": "\n".join(difflib.unified_diff(
                before.splitlines(), after.splitlines(), lineterm="", n=1
            )),
        })

    if action == "reorder":
        order = op.get("order") or []
        pages = plan.get("pages", [])
        by_no = {int(p.get("page_no")): p for p in pages}
        if order and all(int(n) in by_no for n in order) and len(order) == len(pages):
            new_pages = [by_no[int(n)] for n in order]
            for i, p in enumerate(new_pages, 1):
                before_no = int(p.get("page_no", i))
                p["page_no"] = i
                change(str(before_no), str(i), "page_order")
            plan["pages"] = new_pages
            rec["status"] = "applied"
        else:
            rec["status"] = "rejected"
            rec["reason"] = "order 必须覆盖全部页且页码有效"
        return rec

    if page is None:
        rec["status"] = "rejected"
        rec["reason"] = "未定位到目标页"
        return rec

    if action in ("replace_claim", "replace_bullet", "replace_title", "rename_title"):
        new_text = str(op.get("text") or op.get("value") or "")
        field = "claim" if action == "replace_claim" else ("title" if "title" in action else "bullet")
        before = _field_text(page, field, index) or ""
        missing = _missing_facts(before, new_text)
        if missing:
            rec["status"] = "rejected"
            rec["reason"] = "替换文本丢失原文数值/符号：" + "、".join(missing)
            rec["page_changes"].append({"page_no": page.get("page_no"), "field": field,
                                        "before": before, "after": before,
                                        "unified_diff": "", "rejected_facts": missing})
            return rec
        if field == "claim":
            page.setdefault("claim", {})["text"] = new_text
            page["claim"].setdefault("edit_history", []).append(new_text)
        else:
            _set_field_text(page, field, new_text, index)
        if "source" not in op:
            page.setdefault("uncertainties", []).append("本次文字按编辑指令改写，需人工确认与论文原文一致")
        change(before, new_text, field)
        rec["status"] = "applied"
        return rec

    if action == "compress":
        before = _field_text(page, target, index) or ""
        if not before:
            rec["status"] = "rejected"
            rec["reason"] = "目标字段为空"
            return rec
        limit = int(op.get("max_chars") or op.get("limit") or 40)
        after = _compress(before, limit)
        _set_field_text(page, target, after, index)
        change(before, after, target)
        rec["status"] = "applied"
        rec["preserved_facts"] = _fact_tokens(before)
        return rec

    if action == "expand":
        before = _field_text(page, target, index) or ""
        quote = str(op.get("quote") or "") or _source_quote(page, target, index)
        if not quote:
            rec["status"] = "rejected"
            rec["reason"] = "未找到可用原文补充，拒绝扩写以免编造"
            return rec
        after = _expand(before, quote, int(op.get("limit") or 72))
        _set_field_text(page, target, after, index)
        change(before, after, target)
        rec["status"] = "applied"
        return rec

    if action == "audience":
        audience = str(op.get("audience") or op.get("value") or "评审")
        replacements = AUDIENCE_MAP.get(audience, AUDIENCE_MAP["评审"])
        notes = str(page.get("notes", ""))
        claim_before = _field_text(page, "claim") or ""
        claim_after = claim_before
        for a, b in replacements:
            claim_after = claim_after.replace(a, b)
        missing = _missing_facts(claim_before, claim_after)
        if missing:
            rec["status"] = "rejected"
            rec["reason"] = "受众改写丢失数值/符号"
            return rec
        _set_field_text(page, "claim", claim_after)
        page["notes"] = notes.rstrip() + "\n【受众适配】面向%s讲述；术语与数值保持论文原样。" % audience
        change(claim_before, claim_after, "claim")
        rec["status"] = "applied"
        return rec

    if action == "language":
        lang = str(op.get("language") or op.get("value") or "zh")
        notes = str(page.get("notes", ""))
        page["notes"] = notes.rstrip() + "\n【语言提示】%s" % LANGUAGE_HINT.get(lang, LANGUAGE_HINT["zh"])
        page.setdefault("uncertainties", []).append("语言切换仅写入备注提示，页面主张未自动翻译，以免改写术语与数值")
        change(notes, str(page["notes"]), "notes")
        rec["status"] = "applied"
        rec["scope"] = "notes_only"
        return rec

    if action in ("replace_figure", "set_figure"):
        fig = str(op.get("figure") or op.get("value") or "")
        before = ",".join(page.get("figure_refs") or [])
        if not fig:
            rec["status"] = "rejected"
            rec["reason"] = "缺少 figure 参数"
            return rec
        page["figure_refs"] = [fig]
        change(before, fig, "figure_refs")
        rec["status"] = "applied"
        return rec

    if action == "delete_bullet":
        bullets = page.get("bullets") or []
        if not (0 <= index < len(bullets)):
            rec["status"] = "rejected"
            rec["reason"] = "要点序号越界"
            return rec
        before = str(bullets[index].get("text", ""))
        removed = bullets.pop(index)
        change(before, "", "bullet[%d]" % index)
        page.setdefault("body_items_dropped", []).append(before)
        rec["status"] = "applied"
        rec["removed"] = removed.get("text", "")
        return rec

    rec["reason"] = "不支持的编辑动作"
    rec["status"] = "rejected"
    return rec


def _apply_one(plan: Dict[str, Any], op: Dict[str, Any]) -> Dict[str, Any]:
    rec = _apply_one_inner(plan, op)
    if rec["status"] == "applied":
        page = _page_by_ref(plan, op.get("page"))
        if page is not None:
            _refresh_sources(page)
    return rec


def run(args: argparse.Namespace) -> Dict[str, Any]:
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    rev_dir = out_dir / "revisions"
    rev_dir.mkdir(exist_ok=True)
    plan = read_json(args.deck_plan, {})
    if not plan.get("pages"):
        raise RuntimeError("deck_plan 中没有 pages，无法编辑")

    ops = parse_instructions(read_json(args.instructions, []) if args.instructions else [])
    records: List[Dict[str, Any]] = []

    # v001 永远是编辑前快照，便于一键回退
    write_json(rev_dir / "v001_plan.json", plan)
    if args.rollback_to:
        target = args.rollback_to if args.rollback_to.startswith("v") else "v%03d" % int(args.rollback_to)
        src = rev_dir / (target + "_plan.json")
        if not src.exists():
            raise FileNotFoundError("回退版本不存在：%s" % src)
        plan = read_json(src, {})
        write_json(args.out_plan or args.deck_plan, plan)
        write_json(out_dir / "edit_report.json", {
            "mode": "rollback", "rollback_to": target, "status": "applied",
            "at": utc_now(), "instructions": len(ops),
        })
        write_json(out_dir / "revision_diff.json", {
            "versions": ["v001"], "changes": [{"action": "rollback", "status": "applied", "to": target}],
            "at": utc_now(),
        })
        return {"status": "rollback", "version": target, "plan": str(args.out_plan or args.deck_plan)}

    for i, op in enumerate(ops, 1):
        before = _snap(plan)
        rec = _apply_one(plan, op)
        version = "v%03d" % (i + 1)
        rec["from_version"] = "v%03d" % i
        rec["to_version"] = version
        write_json(rev_dir / (version + "_plan.json"), plan)
        if rec["status"] == "rejected":
            # 拒绝的编辑不落盘：恢复快照，保证版本链里每一步都是可执行状态
            plan = before
            write_json(rev_dir / (version + "_plan.json"), plan)
        records.append(rec)

    final_plan = args.out_plan or args.deck_plan
    write_json(final_plan, plan)
    applied = sum(1 for r in records if r["status"] == "applied")
    report = {
        "mode": "edit",
        "at": utc_now(),
        "instructions_total": len(ops),
        "applied": applied,
        "rejected": len(ops) - applied,
        "snapshot_dir": str(rev_dir),
        "final_plan": str(final_plan),
        "rollback_hint": "python scripts/edit_deck.py --deck-plan %s --rollback-to v001 --out-dir %s" % (final_plan, out_dir),
        "records": records,
    }
    write_json(out_dir / "edit_report.json", report)
    write_json(out_dir / "revision_diff.json", {
        "at": utc_now(),
        "versions": ["v%03d" % i for i in range(1, len(ops) + 2)],
        "changes": records,
        "page_diff_count": sum(len(r.get("page_changes", [])) for r in records),
    })
    print("[edit_deck] applied=%d/%d plan=%s" % (applied, len(ops), final_plan))
    return report


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="按指令编辑页级计划并生成版本链")
    ap.add_argument("--deck-plan", required=True)
    ap.add_argument("--instructions", help="编辑指令 JSON（list 或 {instructions:[...]}）")
    ap.add_argument("--out-plan", help="编辑后计划输出，默认原地覆盖 deck_plan")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--rollback-to", help="回退到指定版本，如 v001")
    args = ap.parse_args(argv)
    run(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
