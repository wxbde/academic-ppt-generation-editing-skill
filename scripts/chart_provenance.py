#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""chart_provenance.py — 判定每张图是「只能引用原图」还是「可基于数据表重绘」。

题面明确要求"明确哪些图可以重绘、哪些只能引用原图"。脚本不猜测图形内容：
- 位图/矢量栅格化的论文原图 → reference_only（严禁凭空重绘曲线）；
- 流程图/机制图/示意图 → reference_only；
- 能从论文表格中找到同编号/同题注的数值表 → data_binding_allowed，并记录表格定位；
- 占位图 → placeholder，必须写明原因。

输出 chart_provenance.json，并把同样的字段回写进 chart_manifest.json，
让逐页证据映射和 result.json 都能引用同一份判定。
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from common import read_json, write_json

REFERENCE_HINTS = ("流程", "示意", "机制", "架构", "框架", "流程图", "schematic", "flowchart", "workflow")
NUMERIC_RE = re.compile(r"\d+(?:\.\d+)?\s*%|OR\s*=|95\s*%\s*CI|P\s*[<=>]|\d+(?:\.\d+)?\s*[（(]")


def _tables(profile: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for t in (profile.get("tables") or []):
        if isinstance(t, dict):
            out.append(t)
    return out


def _match_table(fig_id: str, caption: str, tables: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    tokens = [t for t in re.findall(r"[\u4e00-\u9fffA-Za-z]{2,}", caption) if len(t) >= 2][:6]
    best = None
    best_score = 0
    for t in tables:
        text = json_text(t)
        score = 0
        if fig_id and fig_id in text:
            score += 3
        score += sum(1 for tok in tokens if tok in text)
        if score > best_score:
            best, best_score = t, score
    return best if best_score >= 2 else None


def json_text(obj: Any) -> str:
    import json
    return json.dumps(obj, ensure_ascii=False)


def classify(chart: Dict[str, Any], tables: List[Dict[str, Any]]) -> Dict[str, Any]:
    fid = str(chart.get("id") or chart.get("number") or "")
    caption = str(chart.get("caption") or "")
    origin = str(chart.get("source_origin") or "")
    warnings = chart.get("warnings") or []
    text = caption + " " + origin + " " + " ".join(str(w) for w in warnings)

    if "placeholder" in origin.lower() or any("占位" in str(w) for w in warnings):
        source_class, policy = "placeholder", "placeholder_no_data"
        reason = "图源缺失，已生成标注占位图；不得据此重绘数据"
    elif any(h in text.lower() for h in REFERENCE_HINTS):
        source_class, policy = "original_figure", "reference_only"
        reason = "流程图/机制图/示意图只能引用原图，重绘会改变语义"
    elif any(h in origin.lower() for h in ("vector", "raster", "pdf_image", "embedded")):
        tbl = _match_table(fid, caption, tables)
        if tbl and NUMERIC_RE.search(json_text(tbl)):
            source_class, policy = "data_table", "data_binding_allowed"
            reason = "论文表格含同题注数值，可基于原表绑定数据重绘；不得改动数值与单位"
        else:
            source_class, policy = "original_figure", "reference_only"
            reason = "论文原图（位图或矢量栅格化），未找到可绑定数据表，只能引用原图"
    else:
        source_class, policy = "unknown", "reference_only"
        reason = "图源类型不明，保守按只能引用原图处理"

    out = {
        "id": fid,
        "caption": caption,
        "source_class": source_class,
        "redraw_policy": policy,
        "reason": reason,
        "source_origin": origin or None,
        "caption_locator": chart.get("caption_locator"),
    }
    if source_class == "data_table":
        tbl = _match_table(fid, caption, tables)
        out["data_table_locator"] = (tbl or {}).get("locator")
        out["unit_checked"] = bool(re.search(r"%|CI|OR|RR|P\s*[<=>]|例|岁", json_text(tbl or {})))
    return out


def run(args: argparse.Namespace) -> Dict[str, Any]:
    manifest = read_json(args.chart_manifest, {})
    profile = read_json(args.paper_profile, {})
    tables = _tables(profile)
    charts = manifest.get("charts") or []
    results = [classify(c, tables) for c in charts]
    doc = {
        "policy": {
            "reference_only": "只能使用论文原图/原文题注；禁止凭空生成曲线或改写图形",
            "data_binding_allowed": "允许按原表数值重绘，须保留数值、单位、图号与来源定位",
            "placeholder_no_data": "无图源时保留标注占位图并披露原因",
        },
        "charts": results,
        "summary": {
            "total": len(results),
            "reference_only": sum(1 for r in results if r["redraw_policy"] == "reference_only"),
            "data_binding_allowed": sum(1 for r in results if r["redraw_policy"] == "data_binding_allowed"),
            "placeholder": sum(1 for r in results if r["source_class"] == "placeholder"),
        },
    }
    write_json(args.out, doc)

    # 回写 manifest，使 build_pptx / evidence_map 可按同一判定核对
    by_id = {r["id"]: r for r in results}
    for c in charts:
        r = by_id.get(str(c.get("id")))
        if r:
            c["source_class"] = r["source_class"]
            c["redraw_policy"] = r["redraw_policy"]
            c["provenance_reason"] = r["reason"]
    write_json(args.chart_manifest, manifest)
    print("[chart_provenance] %d charts: %s" % (len(results), doc["summary"]))
    return doc


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="图表来源分类与重绘策略")
    ap.add_argument("--chart-manifest", required=True)
    ap.add_argument("--paper-profile", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    run(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
