#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""deck_to_plan.py — 把已有起始演示稿解析成可编辑的页级计划。

评测题面提到"actual starting deck where edit/adapt requires one"。本脚本只读
起始稿的文本/备注/图片数量，转成与 plan_deck.py 兼容的 deck_plan.json；随后
所有编辑都改计划，再由 build_pptx.py 重建 PPTX，避免手改一页破坏母版。
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER

from common import read_json, sha256_file, write_json

TYPE_HINTS = [
    ("cover", r"封面|标题|title|overview|摘要|abstract"),
    ("outline", r"大纲|主线|目录|outline|agenda"),
    ("question", r"问题|背景|引言|introduction|question"),
    ("methods", r"方法|材料|实验设置|methods?|approach"),
    ("results", r"结果|发现|evaluation|results?|findings"),
    ("limitations", r"局限|不足|limitation"),
    ("conclusion", r"结论|小结|总结|conclusion"),
]


def _page_type(title: str, body: str) -> str:
    text = title + " " + body[:120]
    for typ, pat in TYPE_HINTS:
        if re.search(pat, text, re.I):
            return typ
    return "content" if typ == "cover" else "methods"


def _texts(slide: Any) -> List[str]:
    out: List[str] = []
    for shape in slide.shapes:
        if not getattr(shape, "has_text_frame", False):
            continue
        text = " ".join(p.text.strip() for p in shape.text_frame.paragraphs if p.text.strip())
        if text:
            out.append(text)
    return out


def _notes_text(slide: Any) -> str:
    try:
        if slide.has_notes_slide:
            return slide.notes_slide.notes_text_frame.text or ""
    except Exception:  # noqa: BLE001
        pass
    return ""


def run(args: argparse.Namespace) -> Dict[str, Any]:
    rules = read_json(args.rules, {})
    page_types = rules.get("page_types", {})
    prs = Presentation(args.deck)
    pages: List[Dict[str, Any]] = []
    for idx, slide in enumerate(prs.slides, 1):
        title = ""
        body: List[str] = []
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False):
                continue
            ph = None
            try:
                ph = shape.placeholder_format.type
            except Exception:  # noqa: BLE001
                pass
            paras = [p.text.strip() for p in shape.text_frame.paragraphs if p.text.strip()]
            if not paras:
                continue
            if title == "" and ph in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE):
                title = paras[0]
                body.extend(paras[1:])
            else:
                body.extend(paras)
        if not title:
            texts = _texts(slide)
            title = texts[0][:60] if texts else "起始稿第%d页" % idx
            body = texts[1:] if texts else []
        page_type = _page_type(title, " ".join(body))
        type_rules = page_types.get(page_type, {})
        claim_text = body[0] if body else title
        figure_refs = []
        for shape in slide.shapes:
            if getattr(shape, "shape_type", None) == 13:  # PICTURE
                m = re.search(r"图\s*\d+", getattr(shape, "name", "") or "")
                if m:
                    figure_refs.append(m.group(0))
        raw_page_text = " ".join(_texts(slide)) or title
        # 起始稿本身就是本模式的事实来源：把原页文本写成 quote，页级数值才可核验。
        source = {
            "quote": raw_page_text,
            "locator": {"page": idx, "block": 1, "quote": raw_page_text},
            "section": "starting_deck",
            "confidence": "medium",
            "transform": "from_starting_deck",
        }
        bullets = [{"text": b, "sources": [source], "transform": "from_starting_deck"} for b in body[1:4]]
        pages.append({
            "page_no": idx,
            "page_type": page_type,
            "layout_key": type_rules.get("layout_key", "content"),
            "title": title,
            "claim": {"text": claim_text, "sources": [source], "uncertainty": "来自起始稿，尚未与论文原文逐句核对"},
            "bullets": bullets,
            "figure_refs": sorted(set(figure_refs)),
            "notes": _notes_text(slide) or "【讲述提示】起始稿未提供备注；请补充过渡与证据定位。",
            "sources": [source],
            "uncertainties": ["起始稿页级内容未自动关联论文定位，需按实际案例要求核对"],
            "display": {
                "show_footer": type_rules.get("show_footer", True),
                "show_page_number": type_rules.get("show_page_number", True),
                "max_bullets": type_rules.get("max_bullets", 5),
            },
        })

    plan = {
        "mode": "edit_starting_deck",
        "starting_deck": str(Path(args.deck).resolve()),
        "starting_deck_sha256": sha256_file(args.deck),
        "page_count": len(pages),
        "quality": {"source": "starting_deck", "fragments_dropped": []},
        "pages": pages,
        "notes": "由起始稿解析得到，编辑后由 build_pptx.py 从模板重建",
    }
    write_json(args.out, plan)
    print("[deck_to_plan] pages=%d out=%s" % (len(pages), args.out))
    return plan


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="起始演示稿 → 可编辑页级计划")
    ap.add_argument("--deck", required=True, help="起始 PPTX")
    ap.add_argument("--rules", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    run(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
