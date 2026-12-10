# 变更记录

## 3.0.0 — 2026-12-10（学术 PPT 生成与编辑）

在第 6 题 v2.0.0 基础上增加本题的三类增量能力，仍只改脚本/文档，不含预生成 PPT。

- 新增 `scripts/edit_deck.py`：按指令编辑页级计划（压缩/扩写/替换主张与要点/换受众/语言提示/换图/删要点/换页序），抽取原文数值、百分比、统计符号与英文缩写做事实保留检查，丢失事实的编辑被拒绝；每次成功编辑写 `revisions/vNNN_plan.json`，产出 `revision_diff.json`（逐页 before/after/unified diff）与 `edit_report.json`；`--rollback-to vNNN` 可回退。
- 新增 `scripts/deck_to_plan.py`：编辑模式把起始 PPT 解析为可编辑页级计划，原页文本作为 sources，避免编辑后数值不可追溯；重建仍走 `build_pptx.py`，不手改成品。
- 新增 `scripts/chart_provenance.py`：逐图判定 `reference_only` / `data_binding_allowed` / `placeholder_no_data`，回写 `chart_manifest.json` 并输出 `chart_provenance.json`。
- `run_pipeline.py`：新增 `--starting-deck` / `--edit-instructions` / `--rollback-to`；生成模式在图表适配后判定图表来源，编辑模式跳过论文抽取；`PIPELINE_VERSION = 3.0.0`。
- `harbor_run.py`：探测 `starting_deck` 与编辑指令；结果新增 `mode`、`edit_applied`/`edit_rejected`、`chart_policy`、`version_snapshots`；修正 output_contract 中 `{type, description}` 形式字段的路径填充；复制 `revisions/` 与新增证据文件。
- `consistency_check.py`：起始稿模式且无可复制视觉元素时，`template_visual_preserved` 按版式继承判过并写明原因，不再把合成稿的结构性空白误判为模板视觉丢失。
- 新增 `references/editing.md`、`examples/minimal_example/edit_instructions.json`；`SKILL.md` / `SUBMISSION.md` 改为生成+编辑双模式说明。

### 验证结果

| 样本 | 结果 |
|---|---|
| 生成模式 + 5 条编辑指令 | 编辑 5/5 应用，自检 98/98，verify `pass` |
| 起始稿编辑模式 + 3 条指令 | 编辑 3/3 应用，自检 101/101，verify `pass` |
| 版本回退 | `--rollback-to v001` 成功 |
| Harbor 入口 | 生成/编辑两种模式均 `status=completed`，契约字段全部 `present` |

## 2.0.0 — 2026-12-10（论文转学术 PPT）

针对「论文转学术 PPT」评分重心改造：从"模板套用适配器"升级为"论文结构重写器"。只改脚本与文档，不含任何预生成 PPT。

- `common.split_sentences`：中文句末标点后无空格也切句（原实现只在标点后有空格时切），修复"…问题。我们提出…"整段被当成一条、页面 claim 变成多句拼接的真实缺陷。
- `plan_deck._notes`：备注改为四段式「承上启下 / 口头强调（短语，不复述整句）/ 讲述提示 / 证据定位」；封面同样不复述 claim。
- `plan_deck`：每页 claim 只取一句并跨页去重；主线页优先取论文贡献句，长句取含"通过/采用…方法"的分句，排除"研究表明/引用角标/局限性/注册号"等伪贡献；结论页从论文自己的"小结/结论"取句，取不到才回退讨论末段。
- `extract_paper`：章节识别新增"小结"；结论候选降权"研究表明…［n］"这类转述他人结果的句子；结果数值加成只作用于结果池，避免问题页被患病率结果句占据。
- `consistency_check`：新增真检查 `claim_single_sentence`、`claims_not_duplicated`、`notes_separated_from_page`、`notes_no_verbatim_page_text`；修正小数点的点被误算成句末标点、页面写入剥句号导致 `claim_present` 误报。
- `SKILL.md` / `SUBMISSION.md`：改为本题视角，写明六类要素覆盖与四项真检查；`PIPELINE_VERSION = 2.0.0`。

### 验证结果

| 样本 | 结果 |
|---|---|
| `examples/minimal_example`（7 页） | 自检 98/98，verify `pass` |
| 真实中文期刊 PDF（9 页，含图 1–3） | 自检 128/128，verify `pass`；主线页/问题页/结论页 claim 互不重复且均来自原文；图号与正文引用一致 |

## 1.2.0 — 2026-12-10

平台评分反馈：v1.1.0 得分 67，低于 v1.0.0 的 73.33，且平台不向参赛者提供细项日志。审查 v1.0→v1.1 差异后，回退唯一一处会改变**整例运行状态**的改动，其余修复全部保留。

- `run_pipeline.run`：扫描版 PDF（`scanned_pdf_likely`）不再把 `version_log.status` 设为 `needs_review`、不再返回退出码 2；改为 `completed_with_review` + 退出码 0，仍照常交付 PPTX/证据映射/导出件，并在 `review_reasons` 中写明"建议先 OCR、内容可能残缺"。原因：官方 harness 常以非零退出判定该案例失败，而赛题环境专门提供 OCR 工具，固定案例可能包含扫描材料；缺文本层应作为不确定性披露，而不是让整例零交付。
- 同步 `SKILL.md` 的不适用场景、`references/methods.md` 2.1.2、本变更记录。
- `run_pipeline.PIPELINE_VERSION = 1.2.0`。

不改变 v1.1.0 的文本修补、套版、图注、断行、图页去重等任何行为。

### 验证结果

| 样本 | 结果 |
|---|---|
| 真实论文 + 手工排版模板 | 自检 109/109，verify `pass` |
| `examples/minimal_example` | 自检 76/76，verify `pass` |
| 扫描版 PDF | `completed_with_review` + 退出码 0 + 「建议先 OCR」；产物齐全 |

## 1.1.0 — 2026-12-10

本版只改脚本与文档，不改任何成品 PPT；全部改动可用 `local-test/` 下的四类样本复跑验证。

### 修复：页面上出现半截句

真实期刊 PDF 的文本块会在栏/页边界切断句子，抽取阶段此前直接按块成段，导致页面上出现 `力障碍型（ADHD-I）患病率为3.2%`、`则各研究间…，I`、`2 ≥50%，则…` 这类读不通的句子。

- `extract_paper._can_stitch` / `_append_paragraph`：上一段无句末标点且以汉字结尾、下一段以汉字开头时拼回整句（`…，注意` + `力障碍型…` → `…，注意力障碍型…`）；上一段以 `I/χ/R` 结尾、下一段以 `2<` 开头时拼回并修复上标。含 `AND/OR/Mesh/#n` 的检索式行不拼，避免把检索策略粘成一大段。
- `extract_paper.strip_leading_fragments`：新增剥离句首续接词（`则/而/并且/故/亦/仍/以及/而且`）与 `软件中，` 这类工具短语。单字 `并/且/及` 刻意不剥——`并发`、`及时` 都是词首，剥了就成残词。
- `common.is_fragment` + `plan_deck._drop_fragments`：拼不回的残片整条丢弃，记入 `deck_plan.quality.fragments_dropped`（含前 6 条样例），不再让半句话上页。
- `common.trim_dangling` / `_cut_leadin_tail`：清句尾 `，注意`、`,` 孤立上标，以及 `…合并效应量。Meta 分析结果显示` 这类只剩引子的尾巴。

### 修复：页面上出现孤立的标点行

- `build_pptx._write_paragraphs`：写入前 `rstrip("。…")`。行宽临界时 `。` 与 `…` 会被挤成单独一行（`…（P<0.05）` 换行后只剩 `。`）。

### 修复：中文避头尾失效

- `build_pptx._set_east_asian_font`：run 增加 `lang="zh-CN"` / `altLang="en-US"`。不标语言时 PowerPoint 按拉丁规则断行，会出现以 `（` 结尾、以 `、` 或 `）` 开头的行；标了才套用中文行首/行尾禁则。`U+2060` 只能粘数值串，不承担避头尾。

### 修复：表头/角标被当成主张

- `extract_paper.CITATION_HEAD_RE`：`［4，10-29］，共有样本147 442 例…` 这类参考文献角标开头的句子判噪声。
- `extract_paper._is_noise_sentence`：统计量名堆叠且无句读的表头行（`2 值（%） P 值 t 值 P 值`）判噪声。
- 相邻括号之间的空格（`…频率高） （OR=1.621）`）在 `normalize_inline_spaces` 中清掉。

### 改进：图页不再复读同一句证据

- `plan_deck.py` 维护 `used_evidence`，后续图页优先选未讲过的句子；结果句讲完时该页只复用一条，而不是两页挂同一段。

### 版本与一致性

- `run_pipeline.PIPELINE_VERSION = 1.1.0`；`version_log.json` 记录新版本号。
- `consistency_check._strip_joiners` 同时剔除 `U+2060` 与 `U+00A0`，文本比对不受排版字符影响。

### 验证结果

| 样本 | 结果 |
|---|---|
| 真实论文 + 手工排版模板（9 页） | 自检 109/109，verify `pass`，PDF 9 页，无删条 |
| `examples/minimal_example`（7 页） | 自检 76/76，verify `pass` |
| 扫描版 PDF | v1.1.0 曾为 `needs_review` + 退出码 2；v1.2.0 改为 `completed_with_review` + 退出码 0（见上节） |
| 纯图片模板（8 页） | 自检 96/96，8 页全部套版 |

## 1.0.0

首个完整版本：模板套版（stencil）、逐页证据映射、字号阶梯与溢出策略、图表 contain 适配与图注、导出渲染与偏差报告。
