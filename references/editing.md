# 编辑指令与版本链说明

编辑能力的入口是 `scripts/edit_deck.py`。它**只修改页级计划 `deck_plan.json`**，成品 PPT 始终由 `build_pptx.py` 从计划重建，因此不会手改一页破坏母版。

## 指令格式

`case.json` 中可用 `edit_instructions` / `edits` / `operations` / `instructions`，值为数组或 `{instructions:[...]}`。也可在调用时传 `--edit-instructions <json文件>`。

单条指令字段：

| 字段 | 说明 |
|---|---|
| `page` | 页码（1 起）、页型或标题，必填（`reorder` 除外） |
| `action` | `compress` / `expand` / `replace_claim` / `replace_bullet` / `replace_title` / `audience` / `language` / `replace_figure` / `delete_bullet` / `reorder` |
| `target` | `claim` / `bullet` / `title` / `notes`，默认 `claim` |
| `index` | `bullet` 序号，默认 0 |
| `text` / `value` | 替换文本、受众名、语言码或图号 |
| `max_chars` | `compress` 的目标字数（软上限） |
| `quote` / `limit` | `expand` 的补充原文与长度，缺省时从该条目的 source locator 取 |

自然语言字符串也能解析，例如 `第3页主张压缩到30字`、`第5页引用图2`。

## 事实保留规则

每条编辑会抽取原文里的数值、百分比、统计符号与英文缩写（`fact tokens`）。若编辑后这些 token 缺失，指令被**拒绝**，页面恢复原状，并在 `edit_report.json` 写明原因。压缩时若字数上限放不下全部数值，会追加“保留原文数值：…”而不是删掉数值。语言切换只写备注提示，不自动翻译页面主张，避免改错术语。

## 版本链与回退

- 每次运行先写 `revisions/v001_plan.json`（编辑前快照）；
- 每条成功编辑写一个新版本 `v002_plan.json`、`v003_plan.json`…；被拒绝的编辑不产生新状态；
- `revision_diff.json` 给出逐页 `before` / `after` / `unified_diff`；
- 回退：`python scripts/edit_deck.py --deck-plan <plan> --rollback-to v001 --out-dir <dir>`。

## 图表来源判定

`chart_provenance.py` 把每张图分成：

- `reference_only`：论文原图、流程图、机制图、示意图，只能引用原图；
- `data_binding_allowed`：找到同题注的论文数值表，可按原表重绘，数值/单位/图号不得改；
- `placeholder_no_data`：无图源，保留标注占位图并记录原因。

判定同时写入 `chart_provenance.json` 和 `chart_manifest.json`，供逐页证据映射引用。

## 两种运行模式

- **生成模式**：`case.json` 给论文与模板，流水线抽取主线 → 生成计划 → （可选）编辑 → 建页；
- **编辑模式**：`case.json` 给 `starting_deck`，先由 `deck_to_plan.py` 解析起始稿为页级计划，再按指令编辑并重建。起始稿本身作为事实来源写入 `sources`，页级数值因此可核验。
