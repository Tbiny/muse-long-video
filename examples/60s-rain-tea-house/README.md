# 雨夜茶铺 · 60 秒 / 6 段连续性示例

一个完整可跑通的中文示例：目标 60 秒、9:16 竖屏、6 段 × 10 秒，使用 `first_last_frame`（首尾帧）+ `reference_image`（参考图）能力模式生成提示词包。

> **诚实声明**：本目录的 `qa-log.json` 是通过 `qa-check` 校验的**演示用验收记录**（结构与判定流程真实跑通），**不是**对真实 MuseAI 渲染画面的质检结论，也不构成经实证有效的生成方案；它不含真实视频路径、复核者或实测证据。`muse.capabilities` 是本示例项目声明的配置，不代表对 MuseAI 实际界面、按钮或参数名的断言。请用 `assets/capability-audit.template.md` 记录你自己账号与界面的能力/时长实测（未测=未测/false，只有亲测可用才填 true），并用 `assets/trial-run-record.template.md` 做 2–3 段试跑；实测数据由创作者填写，仓库不预填。

## 故事与连续性设计

雨夜老茶铺，林夏独自擦盏候客；周屿右手握收拢的红油纸伞从画面左侧木门入画，落座后取出牛皮纸旧信封；林夏撕开信封抽出泛黄旧照片；周屿为她续上热茶；最后周屿起身拿起红油纸伞走入雨巷离开，林夏捧着茶盏目送，镜头后拉至茶铺门面，雨停灯暖。

| # | 片段 | 时长 | 人物与进出画 | 关键道具 | 边界（mode） |
|---|---|---|---|---|---|
| 1 | `c01` 雨夜候客 | 10s | 林夏（continuing，开场已在画内，结束时仍在画内） | 白瓷茶盏、紫砂茶壶 | → `c02`：`eyeline_match` 视线匹配（林夏望向左侧门口） |
| 2 | `c02` 来客入画 | 10s | 林夏（continuing）；周屿（**entering**，`walks_in`：左侧木门被推开走入，全程可见） | + 红油纸伞（`at_start=false`，入画时带入，靠在门边木桶旁） | → `c03`：`action_match` 动作匹配（周屿准备落座） |
| 3 | `c03` 落座与旧信 | 10s | 林夏、周屿（均 continuing 且结束时在画内） | + 牛皮纸旧信封（`at_start=false`，从帆布包取出平推到桌面） | → `c04`：`action_match`（林夏右手悬在封口上方） |
| 4 | `c04` 信里的旧照片 | 10s | 林夏、周屿（continuing） | + 泛黄旧照片（`at_start=false`，从信封抽出） | → `c05`：`action_match`（放照片、周屿伸手向茶壶） |
| 5 | `c05` 一盏热茶 | 10s | 林夏、周屿（continuing） | 五件道具全部在场；窗外雨势转小 | → `c06`：`time_jump` 时间跳转（雨势转小，数分钟后） |
| 6 | `c06` 雨歇送客 | 10s | 林夏（continuing，结尾仍在画内目送）；周屿（**exiting**，`walks_out`：拿起红油纸伞撑开走入雨巷出画） | 五件道具全部在场 | `finale` 全片收束 |

连续性要点：

- **身份逐字复用**：林夏、周屿的 `identity_block` 与 `costume_block`；雨夜老茶铺；5 件道具；风格、镜头、声音锚点。
- **状态严格交接**：`c01.end_state` = `c02.start_state` = `c01.handoff.next_start_state`，依此类推；`time_jump` 的 `c05->c06` 也保持 `next_start_state == c06.start_state`。
- **人物进出有画面内原因**：周屿 c02 从左侧木门走入；c06 撑伞从左侧木门走入雨巷离开。
- **道具不凭空出现**：红油纸伞、旧信封、旧照片在首次进入画面的那一段用可见动作交代，并用 `at_start` / `at_end` 控制首尾帧提示词是否包含它们（`at_start=false` 时首帧提示词不包含该道具，`qa-checklist.md` 也只显示“首帧：不在画面中（at_start=false，首帧提示词不包含本道具）”，计划中的 `state_start` 不是画面事实；示例中这三件道具的 `state_start` 均写成“尚未入画…”）。

## 文件

| 文件 | 说明 |
|---|---|
| `project.json` | 完整项目：`project`、`muse` 能力/预算、`series_bible` 连续性圣经、6 个 `clips` 与 `handoff` |
| `prompts/prompts.md` | `prompts` 生成的提示词包：每段首帧图提示词、尾帧图提示词、视频提示词（可直接粘贴）、参考图挂载清单与预算状态 |
| `prompts/prompts.json` | 同一提示词包的结构化数据（含 `full_prompt`、`safe_prompt`、`previous_end_state`、`prompt_chars`、`truncated_sections`、`mode_assets` 等） |
| `qa-log.json` | 已填写并通过 `qa-check` 的示例 QA 日志（全部 `pass` + `decision=keep`，成片四项 `true`） |
| `qa-checklist.md` | `qa-init` 生成的逐段/逐边界检查清单（含需要逐字核对的身份锚点、道具本段状态与首尾帧端点状态（画外道具标注“不在画面中”）、状态、检查项与真实画面证据要求） |
| `README.md` | 本文件 |

相关的修复示例在 [`../repair-boundary-drift/`](../repair-boundary-drift/REPAIR.md)：展示边界 `c03->c04` 漂移时如何只重生成 `c04`。

## 实跑命令与结果摘要

在仓库根目录执行（以下为实际运行输出摘要，路径分隔符随操作系统不同）：

```bash
python scripts/muse_long_video.py validate examples/60s-rain-tea-house/project.json
```

预期输出（退出码 0）：

```text
校验通过：雨夜茶铺 · 60 秒连续性短片（rain-tea-house-60s）
片段数：6；总时长：60 秒 / 目标 60 秒；单段上限：10 秒
边界数：5；工作流模式：first_last_frame；比例：9:16；提示词预算：2400 字符；负面约束预算：180 字符
连续性圣经：人物 2 / 环境 1 / 道具 5
```

```bash
python scripts/muse_long_video.py prompts examples/60s-rain-tea-house/project.json --out examples/60s-rain-tea-house/prompts
```

预期输出（退出码 0）：

```text
提示词包已生成：examples/60s-rain-tea-house/prompts/prompts.md
提示词包已生成：examples/60s-rain-tea-house/prompts/prompts.json
模式：首尾帧交接（first_last_frame）；预算：2400 字符；片段：6
- c01：1287/2400 字符（完整版 1287，完整）；负面约束 132/180
- c02：1876/2400 字符（完整版 1876，完整）；负面约束 130/180
- c03：1955/2400 字符（完整版 1955，完整）；负面约束 132/180
- c04：2140/2400 字符（完整版 2140，完整）；负面约束 138/180
- c05：2258/2400 字符（完整版 2258，完整）；负面约束 133/180
- c06：2197/2400 字符（完整版 2197，完整）；负面约束 147/180
```

```bash
python scripts/muse_long_video.py prompts examples/60s-rain-tea-house/project.json --out examples/60s-rain-tea-house/prompts --check
```

预期输出（退出码 0）：

```text
提示词包与项目一致：examples/60s-rain-tea-house/prompts/prompts.md，examples/60s-rain-tea-house/prompts/prompts.json
```

```bash
python scripts/muse_long_video.py qa-init examples/60s-rain-tea-house/project.json
```

该命令会生成全 `pending` 的 `qa-log.json` 与 `qa-checklist.md`（本目录已提交填写后的 `qa-log.json`；重新运行 `qa-init` 需 `--force`，会覆盖已填写的记录，请先备份）。

```bash
python scripts/muse_long_video.py qa-check examples/60s-rain-tea-house/project.json examples/60s-rain-tea-house/qa-log.json
```

预期输出（退出码 0）：

```text
QA 校验：雨夜茶铺 · 60 秒连续性短片（rain-tea-house-60s）
片段：6/6 通过并保留
边界：5/5 通过并保留
成片检查：pass（全部完成）
final_ready: true
```

## 使用这份示例的提示词

1. 打开 `prompts/prompts.md`，从片段 1 开始，一次只生成一段。
2. `first_last_frame` 模式：按每段“首帧图提示词 / 尾帧图提示词”准备静态图；连续边界下让下一段首帧承接上一段尾帧；然后粘贴“视频提示词（可直接粘贴）”。若你的界面没有首尾帧能力，可按下面“切换为纯文生视频”操作。
3. 参考图挂载：每段有“参考图挂载清单”（环境、人物、道具）；把提前准备好的参考图按清单挂载到你的 MuseAI 界面。
4. 每生成一段立刻按 `qa-checklist.md` 逐项检查并更新 `qa-log.json`：`pass` / `keep` 必须来自真实生成素材（视频/截图）的核查；每段查看首帧、关键动作处、末帧，对照身份/服装/环境/道具状态（含端点与画外状态）、人物进出画与动作节拍完成；边界把上一段末帧与下一段首帧并排对照（连续边界按 `end_state == start_state`，切镜边界按 `next_start_state`），核查脸与服装、环境、道具、运动视线、人物出现/消失，并在现有 `notes` 中记录素材路径、查看时间点（首帧/关键动作/末帧）、复核者与查看日期（边界记录并排对照的两张帧/截图）。未看到素材的项保持 `pending` 并在 `notes` 写“未查看素材”，禁止凭提示词、文本或示例日志填 `pass`。生成第 1 段后先检查该片段（8 项全 `pass` 且 `decision=keep`）再生成第 2 段；生成第 N 段后先检查第 N 段本身，再检查 N-1→N 边界（均 `pass` 且 `keep`）才生成第 N+1 段；全部片段与边界通过后再做成片拼接检查。中间阶段运行 `qa-check` 返回退出码 4（`final_ready: false`）是预期。
5. 全部生成后按顺序拼接，完成 `final` 四项检查，再运行 `qa-check` 确认 `final_ready: true`。

## 切换为纯文生视频（无首尾帧 / 参考图能力时）

编辑 `project.json`：

```json
"muse": {
  "workflow_mode": "text_only",
  "capabilities": {
    "text_to_video": true,
    "first_frame": false,
    "reference_image": false,
    "first_last_frame": false,
    "extend": false
  }
}
```

然后重新校验并编译（提示词包将只保留逐段视频提示词）：

```bash
python scripts/muse_long_video.py validate examples/60s-rain-tea-house/project.json
python scripts/muse_long_video.py prompts examples/60s-rain-tea-house/project.json --out examples/60s-rain-tea-house/prompts
```

其他能力组合（如 `first_frame`、`extend`）见 `references/capabilities.md`。

## 关于 `qa-log.json` 的说明

- 该文件由 `qa-init` 的 pending 骨架填写而来，片段 8 项检查、边界 7 项检查与成片 4 项均按“示例全部通过”填写。
- 它真实通过了 `qa-check`（结构、完整性、一致性检查）并给出 `final_ready: true`，用于演示“全部通过时日志长什么样”。
- 它**不**证明任何一次真实的 MuseAI 生成结果，也不构成经实证有效的生成方案；真正使用时请按 `qa-checklist.md` 逐段观看真实视频/截图，按证据约定填写 `notes`，未查看素材的项保持 `pending` 并在 `notes` 写“未查看素材”。
