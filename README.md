# 学术 PPT 生成与编辑 Skill

可被 Agent 加载的技能：从论文生成主线成立、页级主张清晰、证据可回溯的学术演示稿，并支持按指令局部编辑、逐页 diff/版本回退、图表来源分类与真实导出渲染。

## 核心能力

- 生成模式：研究问题/方法/结果/限制/小结抽取，页级单句主张，原文 locator + quote 证据映射，备注与页面文字分离
- 编辑模式：以起始 PPT 为事实来源解析成页级计划，按指令压缩/扩写/换受众/换图/删要点后从版式重建
- 版本链：每次编辑写 `revisions/vNNN_plan.json`，`revision_diff.json` 给出逐页 before/after 与 unified diff，可 `--rollback-to`
- 事实保留：编辑丢失原文数值、百分比、统计符号或缩写时拒绝该条编辑并写明原因
- 图表来源：`reference_only`（原图/示意图只能引用）、`data_binding_allowed`（按原表数值重绘）、`placeholder_no_data`
- 模板与导出：占位符真实继承、手工排版页套版、字号阶梯、PDF/PNG 真实渲染与偏差记录

## 使用

```bash
python -m pip install -r requirements.txt
python scripts/run_pipeline.py \
  --paper <论文.pdf/.docx/.txt> --template <模板.pptx> \
  --out-dir <项目内运行目录> --edit-instructions <指令.json> --max-figures 3
```

评测入口：

```bash
python /skills/weekly-skill/scripts/harbor_run.py \
  --case-json /input/case.json --out-dir /app/output
```

## 自测与版本

`examples/minimal_example/` 含最小示例、编辑指令样例与文本自测记录。最近复跑：生成+编辑 98/98；真实中文期刊 PDF 128/128；起始稿编辑 101/101；Harbor 生成/编辑均 completed。

版本 3.0.0 — 详见 `docs/CHANGELOG.md`。提交包只含纯文本文件，不含预生成 PPT/PDF/PNG。
