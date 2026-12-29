# muse-long-video

[下载最新 ZIP](https://github.com/Tbiny/muse-long-video/releases/latest) · [快速开始](#快速开始) · [更新记录](CHANGELOG.md) · [English](README.en.md)

面向 MuseAI 创作者的 **连续性长视频 Agent Skill 与本地工具集**：**单段上限由项目 JSON 的 `project.clip_limit_sec` 与 `muse.max_clip_sec` 声明（工具不设固定秒数上限）；实际生成器单次时长与能力以用户界面实测为准；本仓库未核实 MuseAI 时长能力。** 它提供一套可执行的流程，把多个短片段组织成人物、服装、场景、道具、动作与镜头都尽量连贯的长视频。

> **诚实声明**：本仓库是**未在 MuseAI 实测验证生成效果（含能力与时长）**的本地规划、提示词编译与 QA 记录校验工具：**不调用 MuseAI API，不保证模型输出**，也不假设或编造 MuseAI 的具体按钮、API 或参数名。`muse.capabilities` 只是由创作者按实际界面声明、用于切换流程与提示词包结构的开关。`examples/` 中的 QA 日志是**演示记录**，不构成经实证有效的生成方案；界面能力与时长请用 `assets/capability-audit.template.md` 自行实测记录，2–3 段试跑用 `assets/trial-run-record.template.md`（实测数据由创作者填写，仓库不预填）。

## 要解决的痛点

1. **整体不连贯**：长视频由多个短片段拼接，每段都是重新生成，风格、光线与节奏容易断。
2. **实体漂移**：人物脸型、发型、衣着，以及环境与物品，在下一段被悄悄换掉。
3. **衔接不上**：相邻片段的剧情、动作、视线、镜头方向接不起来。
4. **人物突然出现或消失**：上一段还在画内，下一段凭空不见；或下一段毫无铺垫地冒出新人物。

## 解决思路

- **先锁实体，再写画面**：用 `series_bible`（连续性圣经）为每个人物、服装、环境、道具、风格、镜头、声音写 `identity_block` / `costume_block` 与必填 `lock_fields`；同一实体同一措辞逐字复用。
- **先设边界，再填片段**：每段都有可验证的 `start_state` → `action_beats` → `end_state`；连续边界下上一段 `end_state` 必须**逐字等于**下一段 `start_state`，并用 `handoff` 记录交接模式、`carry_over`、`motion_vector` 与 `next_start_state`。边界优先于单段炫技。
- **人物进出必须有画面内原因**：每段每人声明 `presence`（`continuing` / `entering` / `exiting` / `entering_exiting`）与 `entrance`/`exit` 说明；上一段仍在画内的人物，下一段不能直接删除或改为重新入画。
- **提示词自动编译且可审计**：`prompts` 把身份、服装、环境、道具身份锚点与每件道具的本段状态（`props[].state`）、上一段结束状态、本段起始/结束状态、边界衔接与负面约束逐字写进每段提示词；首帧/尾帧图提示词分别只使用道具的 `state_start` / `state_end`（未填写回退 `state`）。支持字符预算、明确告警与“绝不丢弃身份、道具状态与首尾状态”的安全截断。
- **逐段 QA 与局部修复**：每生成一段立即对照检查清单，把结果写入 `qa-log.json`；`qa-check` 只在全部片段、边界与成片检查通过且 `decision=keep` 时才返回 `final_ready: true`。发现漂移时优先只重生成问题片段并复检两侧边界，而不是整条重来。
- **按声明能力适配流程**：纯文生视频、首帧图、首尾帧、参考图、延长模式由 `muse.workflow_mode` 与 `muse.capabilities` 声明；工具据此生成对应的附加提示词（首帧/尾帧/延长段/参考图挂载清单）。

完整方法论在 [`SKILL.md`](SKILL.md) 与 [`references/`](references/)；一个完整的 60 秒 / 6 段中文示例在 [`examples/60s-rain-tea-house/`](examples/60s-rain-tea-house/)。

## 功能

| 能力 | 位置 |
|---|---|
| Agent Skill 主体：工作流、何时读哪个 reference、硬性规则、完成标准 | `SKILL.md` |
| 7 份中文可执行参考：连续性圣经、分段与镜头规划、Muse 提示词公式、衔接与出入画、能力分级与降级、QA 与修复、术语与排错 | `references/` |
| `init`：从模板创建项目（可覆盖 id/title/workflow_mode） | `scripts/muse_long_video.py init` |
| `validate`：时长 ≤ 项目声明上限、总时长、ID 引用、必填锁定字段、人物进出画、handoff 完整性、能力配置校验；只校验结构与规则，自由文本语义一致性需人工核对 | `scripts/muse_long_video.py validate` |
| `prompts`：生成逐段可直接粘贴的提示词包（Markdown + JSON）；逐字带入锚点、每件道具的本段状态与首尾状态；字符预算、告警、安全截断；`--check` 可复现性检查 | `scripts/muse_long_video.py prompts` |
| `qa-init` / `qa-check`：生成 QA 日志与检查清单（标注画外道具端点、列出真实画面证据要求）、校验 QA 日志、计算 `final_ready` | `scripts/muse_long_video.py qa-init` / `qa-check` |
| 项目模板与 QA 日志模板 | `assets/project.template.json`、`assets/qa-log.template.json` |
| 能力与时长实测空白模板（账号/界面、能力开关、单次最大时长、画幅、输入字符限制；实测数据由创作者填写，仓库不预填） | `assets/capability-audit.template.md` |
| 2–3 段试跑记录空白模板（逐段/边界是否通过、重生成次数、素材证据路径、边界并排对照；实测数据由创作者填写，仓库不预填） | `assets/trial-run-record.template.md` |
| 单元测试（标准库 `unittest`，覆盖成功与失败路径） | `tests/test_muse_long_video.py` |
| 完整 60 秒 / 6 段中文示例 + 边界漂移修复示例 | `examples/60s-rain-tea-house/`、`examples/repair-boundary-drift/` |
| CI（3.10 / 3.12：跑测试 + 示例校验 + 生成物可复现性检查） | `.github/workflows/ci.yml` |

脚本仅依赖 Python 3.10+ 标准库，无第三方依赖；所有文本文件为 UTF-8（无 BOM）。

## 仓库结构

```text
muse-long-video/
├── SKILL.md
├── README.md
├── README.en.md
├── CHANGELOG.md
├── LICENSE
├── CONTRIBUTING.md
├── .gitignore
├── .github/
│   └── workflows/
│       └── ci.yml
├── references/
│   ├── continuity-bible.md
│   ├── shot-planning.md
│   ├── muse-prompt-formula.md
│   ├── transitions.md
│   ├── capabilities.md
│   ├── qa-and-repair.md
│   └── glossary-troubleshooting.md
├── scripts/
│   ├── muse_long_video.py          # CLI 入口
│   └── muse_skill/
│       ├── __init__.py
│       ├── common.py
│       ├── validate.py
│       ├── prompts.py
│       └── qa.py
├── assets/
│   ├── project.template.json       # 2 段 20 秒清晨面包店模板
│   ├── qa-log.template.json        # QA 日志模板（与项目模板对应，全 pending）
│   ├── capability-audit.template.md # 能力与时长实测空白模板（未测=未测/false，由创作者填写）
│   └── trial-run-record.template.md # 2–3 段试跑记录空白模板（由创作者填写）
├── tests/
│   └── test_muse_long_video.py
└── examples/
    ├── 60s-rain-tea-house/
    │   ├── project.json
    │   ├── prompts/
    │   │   ├── prompts.md
    │   │   └── prompts.json
    │   ├── qa-log.json
    │   ├── qa-checklist.md
    │   └── README.md
    └── repair-boundary-drift/
        ├── REPAIR.md
        ├── qa-log-before.json
        ├── qa-log-after.json
        ├── qa-check-before.txt
        ├── qa-check-after.txt
        └── c04-repair-prompt.md
```

## 快速开始

1. 从 [GitHub Releases](https://github.com/Tbiny/muse-long-video/releases/latest) 下载附件 `muse-long-video-1.1.2.zip`，完整解压。在同时包含 `SKILL.md`、`scripts/`、`assets/` 的目录打开终端。
2. 需要 Python 3.10 或更新版本，无需安装第三方包。如果系统使用 `python3`（macOS / Linux）或 `py -3`（Windows），请相应替换下方的 `python`。
3. 先运行 `python scripts/muse_long_video.py --version`，此版本应显示 `muse-long-video 1.1.2`。再按下面的步骤创建自己的项目。

```bash
# 1. 从模板新建一个项目
python scripts/muse_long_video.py init my-video --id my-video-01 --title "我的连续短片"

# 2. 按模板字段与 references 说明修改 my-video/project.json 后校验
python scripts/muse_long_video.py validate my-video/project.json

# 3. 编译逐段可粘贴提示词包
python scripts/muse_long_video.py prompts my-video/project.json --out my-video/prompts

# 4. 生成 QA 日志与检查清单
python scripts/muse_long_video.py qa-init my-video/project.json

# 5. 每生成一段后填写 my-video/qa-log.json，然后校验 final_ready
python scripts/muse_long_video.py qa-check my-video/project.json my-video/qa-log.json
```

刚创建的 QA 日志全是 `pending`，此时第 5 步返回 `final_ready: false` 和退出码 `4` 属于预期。想先验证完整流程，可运行[完整示例](#完整示例)中的命令。示例 QA 仅为演示，自己的项目需逐段核查素材。

运行测试：

```bash
python -m unittest discover -s tests -v
```

## 在支持 SKILL.md 的 Agent 中如何使用

1. 把本仓库（至少 `SKILL.md`、`references/`、`scripts/`、`assets/`）放进 Agent 的 skills 目录，或将仓库克隆/下载后指向仓库根目录。
2. 触发示例（中文即可）：
   - “用 MuseAI 做 60 秒连续短片，但片段总不连贯，帮我规划分镜、写提示词并做 QA。”
   - “上一段结尾和下一段开头人物衣服和动作接不上，帮我定位并只修这一段。”
   - “帮我建一份连续性圣经，锁定人物脸型、发型、服装、环境和道具。”
3. Agent 读到 `SKILL.md` 后会按流程工作：采集需求 → 连续性圣经 → 分段与边界 → 调用 `scripts/muse_long_video.py` 校验/编译提示词/生成 QA 日志 → 逐段生成后填 QA → 局部修复 → 最终 `qa-check`。它会按需加载 `references/` 中对应文件。
4. 把生成的 `prompts.md` 中每一段“视频提示词（可直接粘贴）”逐段粘贴到 MuseAI；若项目声明了首帧/首尾帧/参考图/延长能力，`prompts.md` 会同时给出对应的首帧图提示词、尾帧图提示词、延长段提示词或参考图挂载清单。

> Agent 不会替你观看真实生成画面：`pass` / `keep` 必须来自真实生成素材（视频/截图）的证据核查；没有看到素材时对应项保持 `pending`，禁止凭提示词、文本或示例日志填 `pass`。每段需核查首帧、关键动作处、末帧三处，对照身份/服装/环境/道具状态（含端点与画外状态）、人物进出画与动作节拍完成；相邻段边界要把上一段末帧与下一段首帧并排对照（连续边界按 `end_state == start_state`，切镜边界按 `next_start_state`），核查脸与服装、环境、道具、运动视线、人物出现/消失。在 `qa-log.json` 现有 `notes` 中记录素材路径（视频/截图）、查看时间点（首帧/关键动作/末帧）、复核者与查看日期（边界记录并排对照的两张帧/截图），未查看素材保持 `pending` 并在 `notes` 写“未查看素材”。详见 `references/qa-and-repair.md`。

## 脚本用法

通用约定：

- 所有命令通过 `python scripts/muse_long_video.py <子命令>` 调用；输入/输出均为 UTF-8。
- 输出不能与本次命令的输入或另一个输出指向同一文件（包括符号链接和硬链接），即使加了 `--force` 也会在写入前拒绝并返回 `2`。请给模板、项目、提示词、QA 日志和报告各自保留独立路径。
- 退出码：`0` 成功；`2` 输入/结构/校验错误、输出文件无法写入（含 `prompts --check` 不一致）；`3` 提示词受保护核心超预算（文件仍写出）；`4` QA 日志结构合法但 `final_ready=false`。

### init

```bash
python scripts/muse_long_video.py init <目标目录> [--id ID] [--title 标题] [--workflow-mode MODE] [--template 路径] [--force]
```

- 从 `assets/project.template.json` 创建 `<目标目录>/project.json`。
- `--id` / `--title` / `--workflow-mode` 覆盖模板值，并先校验参数合法性（例如把模式改成 `first_frame` 而能力未开启会拒绝写入）。
- 目标已有 `project.json` 或非空目录时必须加 `--force`；`--force` 只覆盖 `project.json`，不删除目录中的其他文件。

### validate

```bash
python scripts/muse_long_video.py validate <project.json> [--strict] [--json]
```

校验内容：

- `schema_version`、顶层字段与类型；
- 单段 `duration_sec > 0` 且 `≤ project.clip_limit_sec ≤ muse.max_clip_sec`；
- 总时长等于 `target_duration_sec`；
- 片段 ID 唯一、`index` 连续、环境/人物/道具引用存在；
- 人物/服装/环境/道具/风格/镜头/声音的 `identity_block`、`costume_block`、`lock_fields` 必填字段；
- 人物 `presence` / `entrance.type` / `exit.type` 组合合法、`continuity_from` 正确、入画与退场说明非空（≥6 字符）、跨段连续性（不突然消失/重新出现）；
- `action_beats` 1 到 `max(4, ceil(duration_sec / 2.5))` 个（每 10 秒 4 个、按片长向上取整）；`start_state` / `end_state` 必填；
- 道具 `props[].state`、可选 `state_start` / `state_end`（存在时必须为非空字符串）、`at_start`/`at_end` 类型；
- `handoff` 完整性：`to`、`mode`、`carry_over`、`motion_vector`、`next_start_state`，连续边界状态逐字一致，切镜边界 `next_start_state == 下一段 start_state`，末段 `finale` 规则；
- `muse.workflow_mode` 与 `capabilities` 布尔开关匹配、`prompt_char_budget ≥ 100`、`negative_char_budget ≥ 20`、`aspect_ratios` 包含项目画幅；
- 校验只检查结构与规则（类型、必填、枚举、引用与逐字相等规则）；人物/道具自由文本状态、`lock_fields` 与锚点之间的语义一致性无法自动判断，需人工/Agent 对照 `references/continuity-bible.md` 复核。
- `--strict` 将警告（如首尾空白字符）视为错误；`--json` 输出机器可读报告。

失败时在 stderr 列出所有 `[path] 原因` 并返回退出码 `2`，不会静默通过。

### prompts

```bash
python scripts/muse_long_video.py prompts <project.json> --out <输出目录> [--budget N] [--check]
```

- 输出 `<输出目录>/prompts.md`（逐段可粘贴代码块 + 首帧/尾帧/延长提示词/参考图清单/警告）与 `<输出目录>/prompts.json`（结构化数据）。
- 每段视频提示词逐字带入：人物 `identity_block` + `costume_block`、环境锚点、每件道具的 `identity_block` 与 `state`（本段状态）、人物进出画说明、`action_beats`、上一段 `end_state`、本段 `start_state` / `end_state`、边界交接（`mode` / `carry_over` / `motion_vector`）与负面约束（全局 + 片段）。
- 首帧/尾帧图提示词中的道具分别只使用 `state_start` / `state_end`（未填写回退 `state`）；`at_start=false` / `at_end=false` 的道具不进入对应静态帧；`time_jump` / `scene_cut` 切镜边界首帧只锁本段新起点，不继承旧场景或旧道具锚点。
- 预算策略：`len(prompt) ≤ muse.prompt_char_budget`。超预算时按优先级整段移除弹性段落：本段声音 → 本段镜头 → 声音锁定 → 镜头锁定 → 画面风格；若受保护核心（身份锚点、每件道具的本段状态、人物进出画、首尾状态、边界交接、动作节拍、负面约束）仍超预算，**不截断核心**，输出告警并退出码 `3`（文件仍写出）。
- `--budget N` 可临时覆盖项目预算（`N ≥ 100`），用于测试或临时适配更小的输入框。
- `--check` 不写文件，只校验输出目录中现有 `prompts.md` / `prompts.json` 是否与当前 `project.json` 的编译结果完全一致。缺失、不可读、编码错误或内容不一致时返回 `2`。

### qa-init

```bash
python scripts/muse_long_video.py qa-init <project.json> [--out qa-log.json] [--checklist qa-checklist.md] [--force]
```

- 默认在 `project.json` 同目录生成 `qa-log.json`（全 `pending`；片段/边界条目、检查项、`final` 与空 `repair_history`）和 `qa-checklist.md`（逐段身份锚点、道具本段状态与首尾帧端点状态（`at_start=false` / `at_end=false` 的画外道具只标“不在画面中”，与首/尾帧提示词同口径）、首尾状态、进出画、全部检查项与真实画面证据要求）。生成器是唯一 source of truth：示例清单可由 `build_checklist(project)` 逐字重现，测试会校验两者一致。
- 已存在输出文件时默认拒绝覆盖（退出码 `2`）；确认重置时加 `--force`。不允许把输出写到 `project.json` 上。

### qa-check

```bash
python scripts/muse_long_video.py qa-check <project.json> <qa-log.json> [--report report.json] [--json]
```

- 校验 QA 日志与当前项目是否一一对应（缺失/多余片段或边界、检查项缺失、非法值、`mode` 与 `handoff.mode` 不一致、`status=pass` 与检查项矛盾等均为结构错误 → 退出码 `2`）。
- 即使结构合法，只要有片段/边界/成片项为 `fail`/`pending`/缺失，或片段/边界 `decision != keep`，判定 `final_ready: false` 并返回退出码 `4`；只有全部通过并保留、成片四项为 `true` 且 `final.status=pass` 才返回 `0`。
- `--report` 写入 JSON 报告；`--json` 在标准输出打印 JSON 报告。

## 完整示例

### 60 秒 / 6 段中文示例：`examples/60s-rain-tea-house/`

故事：雨夜老茶铺，林夏擦盏候客；周屿右手握收拢的红油纸伞从画面左侧木门入画，落座后取出牛皮纸旧信封；林夏撕开信封抽出泛黄旧照片；周屿为她续上热茶；最后周屿撑开红油纸伞从木门走入雨巷离开，林夏捧着茶盏目送，镜头后拉至茶铺门面。

- 2 个人物（林夏、周屿）、1 个环境（雨夜老茶铺）、5 件道具（白瓷茶盏、紫砂茶壶、红油纸伞、牛皮纸旧信封、泛黄旧照片）；
- 6 段 × 10 秒 = 60 秒；5 个边界：`eyeline_match` → `action_match` → `action_match` → `action_match` → `time_jump`；
- 覆盖人物入画（c02 周屿推门走入）与退场（c06 周屿撑伞从木门离开）；
- `muse.workflow_mode = "first_last_frame"`，并声明 `reference_image: true`，因此提示词包同时包含每段视频提示词、首帧图提示词、尾帧图提示词与参考图挂载清单（能力配置是示例项目声明，不代表对 MuseAI 实际界面的断言；如你的界面只支持文生视频，改 `workflow_mode` 与 `capabilities` 后重新 `prompts` 即可）；
- 所有片段完整版提示词均未超过声明的 2400 字符预算，无截断。

实跑命令与预期结果：

```bash
python scripts/muse_long_video.py validate examples/60s-rain-tea-house/project.json
# 退出码 0：6 段、60 秒、5 个边界、first_last_frame、预算 2400

python scripts/muse_long_video.py prompts examples/60s-rain-tea-house/project.json --out examples/60s-rain-tea-house/prompts
# 退出码 0：生成 prompts.md / prompts.json；6 段均完整、无截断

python scripts/muse_long_video.py prompts examples/60s-rain-tea-house/project.json --out examples/60s-rain-tea-house/prompts --check
# 退出码 0：提示词包与项目一致

python scripts/muse_long_video.py qa-check examples/60s-rain-tea-house/project.json examples/60s-rain-tea-house/qa-log.json
# 退出码 0：片段 6/6，边界 5/5，成片检查 pass，final_ready: true
```

详细说明见 [`examples/60s-rain-tea-house/README.md`](examples/60s-rain-tea-house/README.md)。样例 QA 日志是演示用验收记录，**不是对真实 MuseAI 渲染画面的质检结论**，也不构成经实证有效的生成方案。

### 边界漂移修复示例：`examples/repair-boundary-drift/`

展示边界 `c03->c04` 出现漂移（c04 首帧中周屿站在门边、旧信封已拆开）时如何定位、只重新编译并重生成 c04、复检 `c03->c04` 与 `c04->c05`，以及从 `final_ready: false`（退出码 4）到 `final_ready: true`（退出码 0）的过程。详见 [`examples/repair-boundary-drift/REPAIR.md`](examples/repair-boundary-drift/REPAIR.md)。

## 从源码运行

也可用 Git 下载源码，无需自行创建或发布仓库。运行下面的命令后，按[快速开始](#快速开始)操作。

```bash
git clone https://github.com/Tbiny/muse-long-video.git
cd muse-long-video
python -m unittest discover -s tests -v
```

提交改动前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。推送到 `main` 或提交 Pull Request 后，`.github/workflows/ci.yml` 会在 Python 3.10 与 3.12 上跑全部测试与示例校验。

## 已知限制

- **不调用 MuseAI API**：工具只在本地处理 JSON/Markdown；生成视频、制作首尾帧图、参考图与最终视频拼接都需要你在 MuseAI 或自己的剪辑工具中完成。
- **不保证模型输出**：提示词与能力适配只能降低漂移概率；MuseAI 的实际能力、输入长度上限与生成质量以你界面为准。
- **能力开关由你声明**：`muse.capabilities` 是流程配置，不代表本仓库验证过任何 MuseAI 套餐、按钮或参数名。
- **字符预算不是 token 预算**：按 Python 字符数 `len(prompt)` 统计；不同界面可能使用不同计数方式，请以实际输入限制校准 `prompt_char_budget`。
- **QA 是流程与记录校验**：`qa-check` 只能校验你填写的 QA 日志结构、完整性与一致性；画面是否真的符合 `identity_block`、动作是否完成，需要人或有视觉能力的 Agent 观看真实视频/截图后判断。未看到真实素材时只能保持 `pending` 并在 `notes` 写“未查看素材”，不能凭提示词、文本或示例日志填 `pass`；证据记录约定见 `references/qa-and-repair.md`。`examples/` 中的 `pass` 记录是演示数据，不构成经实证有效的生成方案。
- **`validate` 不是语义审查**：它只检查结构与规则，不理解自由文本含义；人物/道具状态、`lock_fields` 与锚点之间是否语义一致，要由作者或 Agent 按 `references/continuity-bible.md` 的复核清单人工核对。
- **示例能力配置**：60 秒示例声明了 `first_last_frame` 与 `reference_image` 以展示能力适配；若你的账号没有这些能力，按 `references/capabilities.md` 修改配置并重新编译。
- **单段上限**：由项目 JSON 的 `project.clip_limit_sec` 与 `muse.max_clip_sec` 声明（工具不设固定秒数上限），不是对 MuseAI 各版本/账号产品时长的断言；实际生成器单次时长与能力以用户界面实测为准，本仓库未核实 MuseAI 时长能力。
- **无对白/口型同步能力**：本工作流按“画面连续性 + 环境声”设计；对白与口型同步不在本工具保障范围。
- **自动拼接不包含**：`final` 检查项需要你自行拼接后确认；仓库不提供视频编码/拼接脚本。
