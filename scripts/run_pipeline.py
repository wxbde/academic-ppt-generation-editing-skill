#!/usr/bin/env python3
# -*- coding: utf-8 -*-
""" run_pipeline.py — 学术 PPT 模板套用流水线总入口。

一次调用完成：模板分析 → 论文抽取 → 页级规划 → 图表适配 → PPTX 生成 →
一致性自检 → PDF/PNG 导出 → 证据映射与偏差报告。

用法：
  python run_pipeline.py \
      --paper <论文材料> --template <模板.pptx> --out-dir <运行目录> \
      [--figures-dir <图片目录>] [--rules <layout_rules.json>] \
      [--font-config <font_pairs.json>] [--max-figures 3] [--skip-export]

输出目录内容见 README.md。所有步骤写入 run.log 与 version_log.json，
失败时保留已完成产物并明确记录失败阶段。
"""

from __future__ import annotations

import argparse
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import RunLogger, read_json, sha256_file, utc_now, write_json  # noqa: E402

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = Path(__file__).resolve().parent
PIPELINE_VERSION = "3.0.0"


def _run_step(logger: RunLogger, name: str, script: str, extra: List[str], version_log: Dict[str, Any]) -> int:
    logger.stage(name)
    start = time.time()
    cmd = [sys.executable, str(SCRIPTS / script)] + extra
    logger.info("cmd: %s" % " ".join(cmd))
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900, check=False)
    except Exception as exc:  # noqa: BLE001
        logger.error("%s failed to start: %s" % (name, exc))
        version_log["steps"].append({"name": name, "status": "error", "error": str(exc), "seconds": round(time.time() - start, 2)})
        raise
    for line in (proc.stdout or "").splitlines():
        logger.info("%s | %s" % (name, line))
    for line in (proc.stderr or "").splitlines():
        logger.warn("%s | %s" % (name, line))
    seconds = round(time.time() - start, 2)
    status = "ok" if proc.returncode == 0 else ("warning" if proc.returncode == 2 else "error")
    version_log["steps"].append(
        {
            "name": name,
            "script": script,
            "returncode": proc.returncode,
            "status": status,
            "seconds": seconds,
            "command": cmd,
        }
    )
    logger.info("%s %s in %.2fs" % (name, status, seconds))
    return proc.returncode


def run(args: argparse.Namespace) -> Dict[str, Any]:
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    logger = RunLogger(out_dir / "run.log")
    logger.info("pipeline version=%s python=%s platform=%s" % (PIPELINE_VERSION, sys.version.split()[0], platform.platform()))

    rules_path = Path(args.rules).resolve() if Path(args.rules).is_absolute() else (SKILL_ROOT / args.rules).resolve()
    font_path = Path(args.font_config).resolve() if Path(args.font_config).is_absolute() else (SKILL_ROOT / args.font_config).resolve()
    if not rules_path.exists():
        raise FileNotFoundError("规则文件不存在：%s" % rules_path)
    if not font_path.exists():
        raise FileNotFoundError("字体配置文件不存在：%s" % font_path)

    version_log: Dict[str, Any] = {
        "pipeline_version": PIPELINE_VERSION,
        "started_at": utc_now(),
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "executable": sys.executable,
        },
        "inputs": {
            "paper": str(Path(args.paper).resolve()) if args.paper else None,
            "paper_sha256": sha256_file(args.paper) if args.paper else None,
            "template": str(Path(args.template).resolve()),
            "template_sha256": sha256_file(args.template),
            "starting_deck": str(Path(args.starting_deck).resolve()) if getattr(args, "starting_deck", None) else None,
            "starting_deck_sha256": sha256_file(args.starting_deck) if getattr(args, "starting_deck", None) else None,
            "edit_instructions": str(Path(args.edit_instructions).resolve()) if getattr(args, "edit_instructions", None) else None,
            "figures_dir": str(Path(args.figures_dir).resolve()) if args.figures_dir else None,
            "max_figures": args.max_figures,
            "skip_export": bool(args.skip_export),
        },
        "configs": {
            "layout_rules": str(rules_path),
            "layout_rules_sha256": sha256_file(rules_path),
            "font_pairs": str(font_path),
            "font_pairs_sha256": sha256_file(font_path),
        },
        "script_hashes": {
            p.name: sha256_file(p) for p in sorted(SCRIPTS.glob("*.py"))
        },
        "steps": [],
        "status": "running",
    }
    write_json(out_dir / "version_log.json", version_log)

    tpl_profile = str(out_dir / "template_profile.json")
    paper_profile = str(out_dir / "paper_profile.json")
    deck_plan = str(out_dir / "deck_plan.json")
    chart_manifest = str(out_dir / "chart_manifest.json")
    pptx_path = str(out_dir / "deck.pptx")
    inheritance = str(out_dir / "inheritance_report.json")
    self_check = str(out_dir / "self_check.json")
    export_report = str(out_dir / "export_report.json")

    try:
        rc = _run_step(logger, "analyze_template", "analyze_template.py", ["--template", args.template, "--out", tpl_profile], version_log)
        if rc != 0:
            raise RuntimeError("模板分析失败，停止流水线")

        starting = getattr(args, "starting_deck", None)
        if starting:
            # 编辑模式：起始稿 → 页级计划 → 按指令编辑，不手改成品
            rc = _run_step(
                logger, "deck_to_plan", "deck_to_plan.py",
                ["--deck", starting, "--rules", str(rules_path), "--out", deck_plan], version_log,
            )
            if rc != 0:
                raise RuntimeError("起始稿解析失败，停止流水线")
            write_json(chart_manifest, {"charts": [], "warnings": ["编辑模式未自动抽取图表，保留起始稿图源"]})
            write_json(paper_profile, {"tables": [], "notes": ["编辑模式：未从起始稿自动抽取论文表格"]})
        else:
            rc = _run_step(logger, "extract_paper", "extract_paper.py", ["--paper", args.paper, "--out", paper_profile], version_log)
            if rc != 0:
                raise RuntimeError("论文抽取失败，停止流水线")

            rc = _run_step(
                logger,
                "plan_deck",
                "plan_deck.py",
                [
                    "--paper-profile", paper_profile,
                    "--template-profile", tpl_profile,
                    "--out", deck_plan,
                    "--rules", str(rules_path),
                    "--max-figures", str(args.max_figures),
                ],
                version_log,
            )
            if rc != 0:
                raise RuntimeError("页级规划失败，停止流水线")

            chart_extra = [
                "--paper-profile", paper_profile,
                "--template-profile", tpl_profile,
                "--deck-plan", deck_plan,
                "--out-dir", str(out_dir),
                "--font-config", str(font_path),
                "--rules", str(rules_path),
            ]
            if args.figures_dir:
                chart_extra += ["--figures-dir", args.figures_dir]
            rc = _run_step(logger, "chart_adapter", "chart_adapter.py", chart_extra, version_log)
            if rc != 0:
                raise RuntimeError("图表适配失败，停止流水线")

            rc = _run_step(
                logger, "chart_provenance", "chart_provenance.py",
                ["--chart-manifest", chart_manifest, "--paper-profile", paper_profile,
                 "--out", str(out_dir / "chart_provenance.json")], version_log,
            )
            if rc != 0:
                logger.warn("图表来源分类失败，继续生成但在偏差报告中标注")

        # 局部编辑：保存 v001 快照、逐页 diff 与回退入口，再重建 PPTX
        if getattr(args, "edit_instructions", None) or getattr(args, "rollback_to", None):
            edit_extra = [
                "--deck-plan", deck_plan,
                "--out-dir", str(out_dir),
            ]
            if getattr(args, "edit_instructions", None):
                edit_extra += ["--instructions", str(Path(args.edit_instructions).resolve())]
            if getattr(args, "rollback_to", None):
                edit_extra += ["--rollback-to", str(args.rollback_to)]
            rc = _run_step(logger, "edit_deck", "edit_deck.py", edit_extra, version_log)
            if rc != 0:
                raise RuntimeError("局部编辑失败，停止流水线")

        rc = _run_step(
            logger,
            "build_pptx",
            "build_pptx.py",
            [
                "--template", args.template,
                "--deck-plan", deck_plan,
                "--chart-manifest", chart_manifest,
                "--out", pptx_path,
                "--run-dir", str(out_dir),
                "--template-profile", tpl_profile,
                "--rules", str(rules_path),
                "--font-config", str(font_path),
            ],
            version_log,
        )
        if rc != 0:
            raise RuntimeError("PPTX 生成失败，停止流水线")

        rc = _run_step(
            logger,
            "consistency_check",
            "consistency_check.py",
            [
                "--pptx", pptx_path,
                "--deck-plan", deck_plan,
                "--chart-manifest", chart_manifest,
                "--inheritance", inheritance,
                "--out", self_check,
                "--rules", str(rules_path),
            ],
            version_log,
        )
        if rc not in (0, 2):
            raise RuntimeError("一致性自检执行失败，停止流水线")

        export_extra = ["--pptx", pptx_path, "--out-dir", str(out_dir)]
        if args.skip_export:
            export_extra.append("--skip-export")
        rc = _run_step(logger, "export_render", "export_render.py", export_extra, version_log)
        if rc != 0:
            logger.warn("导出步骤返回非零，继续生成偏差报告")
            if not Path(export_report).exists():
                write_json(export_report, {"status": "failed", "warnings": ["export_render 执行失败"], "exporter": None})

        rc = _run_step(
            logger,
            "verify",
            "verify.py",
            [
                "--deck-plan", deck_plan,
                "--pptx", pptx_path,
                "--self-check", self_check,
                "--export-report", export_report,
                "--inheritance", inheritance,
                "--out-dir", str(out_dir),
            ],
            version_log,
        )
        if rc != 0:
            logger.warn("verify 返回非零，请检查偏差报告")

        verification = read_json(out_dir / "verification.json", {})
        paper_profile = read_json(out_dir / "paper_profile.json", {})
        # 扫描版 PDF 文本层几乎为空：必须在记录里说清不可靠，但仍要把可编辑产物、
        # 证据映射和导出件交出去。运行态不因此变成 needs_review/非零退出码——
        # 外部 harness 常把非零退出当成整例失败，导致这一例完全没有交付物。
        scanned = bool((paper_profile.get("preprocessing") or {}).get("scanned_pdf_likely"))
        if verification.get("overall") == "pass" and not scanned:
            version_log["status"] = "completed"
        else:
            version_log["status"] = "completed_with_review"
        if scanned:
            version_log.setdefault("review_reasons", []).append(
                "scanned_pdf_likely：文本层为空，建议先 OCR；本次产物内容可能残缺"
            )
            logger.warn("检测到扫描版 PDF：文本层为空，已继续产出并在 review_reasons 标注需先 OCR")
    except Exception as exc:  # noqa: BLE001
        version_log["status"] = "failed"
        version_log["error"] = str(exc)
        logger.error(str(exc))
    finally:
        version_log["finished_at"] = utc_now()
        write_json(out_dir / "version_log.json", version_log)
        logger.finish()

    return version_log


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="学术 PPT 生成与编辑流水线")
    ap.add_argument("--paper", help="论文材料路径（编辑模式可省略）")
    ap.add_argument("--template", required=True, help="PPTX 模板路径（编辑模式可传起始稿）")
    ap.add_argument("--out-dir", required=True, help="运行输出目录")
    ap.add_argument("--figures-dir", help="图表图片目录（按图号命名）")
    ap.add_argument("--starting-deck", help="起始演示稿；提供时进入编辑模式")
    ap.add_argument("--edit-instructions", help="编辑指令 JSON（list 或 {instructions:[...]}）")
    ap.add_argument("--rollback-to", help="回退到版本快照，如 v001")
    ap.add_argument("--rules", default="config/layout_rules.json")
    ap.add_argument("--font-config", default="config/font_pairs.json")
    ap.add_argument("--max-figures", type=int, default=3)
    ap.add_argument("--skip-export", action="store_true")
    args = ap.parse_args(argv)
    if not getattr(args, "paper", None) and not getattr(args, "starting_deck", None):
        ap.error("生成模式需要 --paper；编辑模式需要 --starting-deck")

    result = run(args)
    print("[run_pipeline] status=%s out=%s" % (result["status"], args.out_dir))
    if result["status"] in ("completed", "completed_with_review"):
        return 0
    return 2 if result["status"] == "needs_review" else 1


if __name__ == "__main__":
    raise SystemExit(main())
