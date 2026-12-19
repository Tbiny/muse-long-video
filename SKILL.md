---
name: muse-long-video
description: 规划、编译提示词并质检多片段连续长视频（单段上限由项目 JSON 声明；不同生成器的实际单次时长请以你的界面实测为准）。当用户想把多个短片段拼成长视频、解决人物脸型/发型/服装/场景/道具漂移、相邻片段剧情动作镜头不衔接、人物突然出现或消失，或需要连续性圣经、分段与边界设计、可粘贴提示词、首帧/首尾帧/参考图/延长模式适配、QA 修复流程时使用。
metadata:
  keywords:
    - muse long video
    - long video continuity
    - continuity bible
    - clip handoff
    - prompt budget
---

# muse-long-video

给使用 MuseAI 的创作者与 Agent 一套可执行的“连续性长视频”工作流：先用连续性圣经锁定实体，再把长目标按项目声明的单段上限拆成片段并先设计边界，然后编译提示词、逐段生成与 QA、失败时只修复问题片段，最后拼接检查。

## 边界与诚实声明

- 本 Skill 是**未在 MuseAI 实测验证生成效果（含能力与时长）**的本地规划、提示词编译与 QA 记录校验工具：不调用 MuseAI API，也不保证模型输出。`examples/` 的 QA 是**演示记录**，不构成经实证有效的生成方案。
- `muse.capabilities` 与 `workflow_mode` 由创作者按自己界面**实际具备的能力**声明；本 Skill 不假设、不编造 MuseAI 的按钮、API 或参数名。能力开关只改变流程与提示词包结构。可按 `assets/capability-audit.template.md` 记录能力实测（未测=未测/false，只有亲测可用才填 true），并用 `assets/trial-run-record.template.md` 记录 2–3 段试跑；实测数据由创作者填写，仓库不预填。
- 脚本只用 Python 3.10+ 标准库；产物全部为 UTF-8。
- 单段上限由项目 JSON 的 `project.clip_limit_sec` 与 `muse.max_clip_sec` 声明（工具不设固定秒数上限），不表示已核实的 MuseAI 各版本/账号产品时长；实际生成器单次时长与能力以用户界面实测为准；本仓库未核实 MuseAI 时长能力。
- `validate` 只校验结构与规则；人物/道具自由文本状态、`lock_fields` 与锚点之间的语义一致性需要人工复核（见 `references/continuity-bible.md`）。
- QA 的 `pass` / `keep` 必须来自真实生成素材（视频/截图）的证据核查：未看到素材时对应项保持 `pending`，禁止凭提示词、文本或示例日志填 `pass`；证据记录约定见 `references/qa-and-repair.md`。
- `examples/` 里的 QA 日志是通过 `qa-check` 的**演示记录**，不是对真实 MuseAI 渲染画面的质检结论，也不构成经实证有效的生成方案。

## 何时读取哪个文件

| 场景 | 读取 / 运行 |
|---|---|
| 锁定人物/服装/环境/道具/风格/镜头/声音字段与逐字复用写法 | `references/continuity-bible.md` |
| 目标时长 → 片段数、每段 start/beats/end、边界优先与避免超载 | `references/shot-planning.md` |
| 提示词公式、完整版/精简版优先级、预算、负面约束、动作与镜头描述 | `references/muse-prompt-formula.md` |
| 边界模式、入画/退画、遮挡/插入镜头、时间跳转/场景切换 | `references/transitions.md` |
| 纯文生视频/首帧/首尾帧/参考图/延长的能力声明与降级 | `references/capabilities.md` |
| 逐段检查、边界检查、漂移修复决策、QA 日志字段 | `references/qa-and-repair.md` |
| 术语、退出码、常见报错排查 | `references/glossary-troubleshooting.md` |
| 新建项目 | `python scripts/muse_long_video.py init <dir>` |
| 校验项目 | `python scripts/muse_long_video.py validate <project.json>` |
| 生成可粘贴提示词包 | `python scripts/muse_long_video.py prompts <project.json> --out <dir>` |
| 生成 QA 日志与检查清单 | `python scripts/muse_long_video.py qa-init <project.json>` |
| 校验 QA 日志与 final_ready | `python scripts/muse_long_video.py qa-check <project.json> <qa-log.json>` |
| 完整 60 秒 / 6 段示例与修复示例 | `examples/60s-rain-tea-house/`、`examples/repair-boundary-drift/` |

## 工作流（必须按顺序执行）

1. **需求采集**：确认目标总时长、画幅、故事梗概、人物/服装/环境/道具清单、用户界面实际具备的能力（纯文生、首帧、首尾帧、参考图、延长）。把不确定的能力标为 `false`；建议先按 `assets/capability-audit.template.md` 在自己账号与界面实测并记录（未测=未测/false，只有亲测可用才填 `true`），再用 `assets/trial-run-record.template.md` 做 2–3 段试跑。
2. **连续性圣经**：为每个实体写 `identity_block`（服装另写 `costume_block`）与全部必填 `lock_fields`；写全局 `negative_constraints` 与硬性 `continuity_rules`。同一实体一旦锁定，后续只逐字复用原文。按需读 `references/continuity-bible.md`。
3. **分段与边界设计**：用 `ceil(目标时长 / 单段上限)` 估算最少片段数，每段 ≤ 项目声明的单段上限；先写每个边界的“接力棒”（`end_state` → 下一段 `start_state`），再填每段 `action_beats`（上限 `max(4, ceil(duration_sec / 2.5))`，每 10 秒 4 个、短片段至少 4 个）；写明人物 `presence`、`entrance`/`exit` 与画面内原因。按需读 `references/shot-planning.md` 与 `references/transitions.md`。
4. **提示词编译**：运行 `validate` 后再运行 `prompts`。工具把角色身份/服装、环境、道具身份锚点及每件道具的本段状态（`props[].state`）、上一段结束状态、本段起止状态、人物进出画、边界交接与负面约束逐字写入每一段提示词，并生成 Markdown + JSON；首帧/尾帧图提示词分别只使用道具的 `state_start` / `state_end`（未填写时回退 `state`）。超预算时先整段移除弹性段落；受保护核心仍超限则告警并以退出码 3 结束（绝不静默截断身份、道具状态与首尾状态）。按需读 `references/muse-prompt-formula.md` 与 `references/capabilities.md`。
5. **逐段生成并及时 QA**：一次只生成一段（或按能力模式先生成首/尾帧）。1) 生成第 1 段，立刻检查该片段：片段 8 项全 `pass` 且 `decision=keep` 后才生成第 2 段；2) 生成第 N 段（N≥2）后，先检查第 N 段本身，再检查 N-1→N 边界：两者均 `pass`/`keep` 后才生成第 N+1 段；3) 全部片段及边界通过后才做拼接 `final` 检查。**每次判定必须基于真实生成素材**：每段核查首帧、关键动作处、末帧，对照身份/服装/环境/道具状态（含端点与画外状态）、人物进出画与动作节拍完成；相邻边界把上一段末帧与下一段首帧并排对照（连续边界按 `end_state == start_state`，切镜边界按 `next_start_state`），核查脸与服装、环境、道具、运动视线、人物出现/消失。未看到视频/截图素材时对应项保持 `pending`，禁止凭提示词、文本或示例日志填 `pass`；在 `qa-log.json` 现有 `notes` 中记录素材路径、查看时间点（首帧/关键动作/末帧）、复核者与查看日期（边界记录并排对照的两张帧/截图），未查看素材写“未查看素材”。按 `references/qa-and-repair.md` 填 `qa-log.json`；`qa-check` 是对整项目 `final_ready` 的汇总门禁，中间阶段退出码 4 是预期，不是结构错误。
6. **失败局部修复**：定位是哪个片段、哪个检查项、哪条边界；优先修正 `project.json` 中对应字段并重新编译，只重生成问题片段；重生成后复检它两侧的边界。不要整条重来。
7. **按配置交接**：`text_only` 只粘贴视频提示词；`first_frame` 用首帧图提示词生成/准备本段首帧（连续边界优先取上一段末帧；`time_jump` / `scene_cut` 切镜边界只按本段新起点准备，不继承旧场景与旧道具）；`first_last_frame` 同时生成首帧与尾帧并让下一段首帧承接上一段尾帧；`extend` 用延长段提示词从上一段结束状态续起；声明了 `reference_image` 时按每段“参考图挂载清单”挂载已准备的参考图。
8. **最终拼接检查**：按顺序拼接后完整播放一遍，填写 `final` 四项布尔值并跑 `qa-check`；只有所有片段、所有边界、成片检查全部 `pass` 且 `decision=keep` 才应视为可发布的 `final_ready`。

## 硬性连续性规则

1. **同一实体同一措辞逐字复用**：同一人物、服装、环境、道具、风格、镜头、声音只使用锚点原文，不写同义改写。
2. **每段有可验证的 end state**：`end_state` 必须描述画面上可核对的末帧状态；连续边界下它逐字等于下一段 `start_state`，并由 `handoff.next_start_state` 再次锁定。`time_jump` / `scene_cut` 允许切镜后 `start_state` 变化，但 `next_start_state` 仍须逐字等于下一段 `start_state`。
3. **上一段结束时仍在画内的人物，下一段必须交代**：用 `continuing`（延续）或 `exiting`（有画面内原因地退场）；不能直接删掉，也不能改用 `entering`（会表现为突然消失又出现）。即使边界是 `time_jump` / `scene_cut` 也一样：若新场景不含该人物，须在上一段结束前安排可见退场（`exit.type` 非 `stays_in_frame`）后再切镜。
4. **人物进出必须有画面内原因**：`entering` / `entering_exiting` 的 `entrance.type` 必须是可见入画方式（如 `walks_in`、`door_opens`、`camera_reveal`），并写清 `note`；`exiting` / `entering_exiting` 的 `exit.type` 必须是可见退场方式并写清原因。无论连续边界还是 `time_jump` / `scene_cut`，上一段结束时仍在画内的人物都不能改用 `entering` / `entering_exiting` 重新入画。
5. **边界优先于单段炫技**：先保证边界两端状态、位置、轴线与光线可接，再考虑单段画面效果。
6. **先片段、再下一段、再边界**：生成第 1 段后先让该片段自身在 `qa-log.json` 中 `pass` 且 `decision=keep`，才生成第 2 段；生成第 N 段（N≥2）后先检查第 N 段自身，再检查 N-1→N 边界，两者都 `pass` 且 `decision=keep` 后才生成第 N+1 段；全部片段与边界通过后才做 `final` 检查。`qa-check` 汇总整项目 `final_ready`，中间阶段退出 4 是预期。
7. **单段不过载**：每段 1 到 `max(4, ceil(duration_sec / 2.5))` 个动作节拍（每 10 秒 4 个、按片长向上取整）、1 个主要动作变化；不在一段里塞入多场景、复杂对白或多人混战。
8. **任何片段/边界缺失、`pending`、`fail` 或 `decision != keep`，`qa-check` 都不得返回 `final_ready=true`**。
9. **`pass` / `keep` 必须有真实画面证据**：未看到视频/截图素材时对应检查项只能保持 `pending`，禁止凭提示词、文本或示例日志填 `pass`；每段看首帧、关键动作处、末帧，边界并排对照上一段末帧与下一段首帧，并按 `references/qa-and-repair.md` 在现有 `notes` 记录证据。

## 输入、输出与退出码

- **输入**：`project.json`（`project` + `muse` 能力/预算 + `series_bible` 连续性圣经 + `clips` 片段与 handoff）；`qa-log.json`（`qa-init` 生成后人工/Agent 填写）。
- **输出**：`prompts/prompts.md`（逐段可直接粘贴的提示词、能力模式附图提示词/参考图清单/警告）与 `prompts/prompts.json`（结构化记录，含 `full_prompt`、`safe_prompt`、`previous_end_state`、`start_state`、`end_state`、`prompt_chars`、`truncated_sections`）；`qa-log.json`、`qa-checklist.md`。
- **退出码**：`0` 成功；`2` 输入/结构/校验错误或输出文件无法写入（含 `prompts --check` 不一致）；`3` 提示词受保护核心超预算；`4` QA 日志结构合法但未达到 `final_ready`。

## 完成标准

- [ ] `validate` 退出码 0（无错误）。
- [ ] `prompts` 退出码 0；所有片段 `over_budget_core=false`，警告已阅读或已调整 `prompt_char_budget` / 锚点。
- [ ] `qa-log.json` 中每个片段、每条边界都有完整检查项，全部 `pass` + `decision=keep`，`final` 四项全为 `true` 且 `status=pass`。
- [ ] `qa-check` 退出码 0 且输出 `final_ready: true`。
- [ ] 如发生修复，`repair_history` 记录了症状、原因与局部重生成动作，并复检了相邻边界。
- [ ] 每个 `pass` / `keep` 都有真实生成素材（视频/截图）依据；各条目 `notes` 已按证据约定记录素材路径、查看时间点（首帧/关键动作/末帧）、复核者与查看日期，边界 `notes` 记录并排对照的两张帧/截图；未查看素材的项保持 `pending` 并在 `notes` 写“未查看素材”。
