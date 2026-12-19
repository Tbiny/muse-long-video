# 分段与镜头规划

> 何时读：确定目标总时长后，把故事拆成片段、写每段 `start_state` / `action_beats` / `end_state` / `handoff` 时。

## 1. 目标时长 → 片段数

本 Skill 的单段上限由项目 JSON 的 `project.clip_limit_sec` 与 `muse.max_clip_sec` 声明（`validate` 只拒绝超过项目声明上限的片段；实际生成器的单次时长上限请以你自己的界面实测为准）：

```
最少片段数 = ceil(目标总时长 ÷ 单段上限)
推荐单段时长 = 8–10 秒（留 0–2 秒给动作起止，减少截断漂移）
```

| 目标总时长 | 按项目单段上限算的最少片段数 | 推荐排法 |
|---|---|---|
| 15 秒 | 2 | 8 + 7 |
| 20 秒 | 2 | 10 + 10 |
| 30 秒 | 3 | 10 + 10 + 10 |
| 45 秒 | 5 | 9 × 5 |
| 60 秒 | 6 | 10 × 6 |
| 90 秒 | 9 | 10 × 9 |
| 120 秒 | 12 | 10 × 12 |

规则：`project.target_duration_sec` 必须等于所有 `clips[].duration_sec` 之和（误差不超过 0.01 秒），且每个片段 `duration_sec ≤ min(project.clip_limit_sec, muse.max_clip_sec)`。若你想拆得更碎（例如 8 秒一段做 60 秒 = 8 段），只要总时长、边界与逐段上限都合法即可；`validate` 不强制片段数恰好等于最小值。

## 2. 先设计边界，再填片段

长视频的连贯性主要不是由单段决定的，而是由**边界**决定的。推荐顺序：

1. 用一句话写下每个边界的“接力棒”：上一段最后一帧是什么画面，下一段第一帧必须是什么画面。
2. 把边界写成 `end_state`（上一段）与 `start_state`（下一段）。连续边界两者必须**逐字相同**；`time_jump` / `scene_cut` 允许切镜后 `start_state` 改变，但 `handoff.next_start_state` 仍必须逐字等于下一段 `start_state`。
3. 决定每个边界的 `handoff.mode`（动作匹配、视线匹配、镜头桥接、道具交接、时间跳转等，见 `references/transitions.md`），写清 `carry_over` 与 `motion_vector`。
4. 最后才给每段填 `action_beats`：从 `start_state` 出发，经过 1 到 `max(4, ceil(duration_sec / 2.5))` 个节拍，到达 `end_state`。

一句话：**先画接力棒，再设计跑步动作。**

## 3. 每段的必备内容

| 字段 | 要求 | 示例（摘自 60 秒示例 c01） |
|---|---|---|
| `start_state` | 可核对的画面状态，至少 8 字符；连续边界下逐字等于上一段 `end_state` | “雨夜老茶铺内，林夏坐在原木长桌右侧，双手捧着白瓷茶盏……” |
| `action_beats` | 1 到 `max(4, ceil(duration_sec / 2.5))` 个有先后顺序、能在单段内完成的动作节拍（每 10 秒 4 个、按片长向上取整）；每拍 2–4 秒 | 擦盏 → 放回茶盏 → 闻声抬头望向门口 |
| `end_state` | 可核对的末帧状态，至少 8 字符；必须包含下一段需要继承的信息 | “林夏坐在原木长桌右侧，双手停在刚放回桌面的白瓷茶盏旁，抬头望向画面左侧门口……” |
| `handoff` | `to`、`mode`、`carry_over`、`motion_vector`、`next_start_state`（最后一段：`to=null`、`mode=finale`、`next_start_state=null`） | 视线匹配：林夏望向左侧门口，下一段周屿从左侧木门入画 |
| `characters[]` | 每个人物 `ref`、`presence`、`continuity_from`、`entrance`、`exit`、`state_start`、`state_end` | 周屿 `presence=entering`，`entrance.type=walks_in` 并写明推门入画过程 |
| `props[]` | 每件道具 `ref`、`state`（全过程摘要）、可选 `state_start` / `state_end`（首帧/尾帧端点状态）、`at_start`、`at_end`（缺省均为 `true`） | 红油纸伞 `at_start=false`、`at_end=true`（由周屿带入并靠在木桶旁）：首帧不在画面中，首帧提示词不包含该道具；`state_end` 写靠在木桶旁并进入尾帧提示词 |
| `camera` / `sound` | 本段景别、角度、运镜；本段声音事件 | 中景，平视，固定机位带轻微手持呼吸感 |
| `negative` | 本段额外负面约束（可选） | “周屿不得在画面中凭空消失，必须从木门走入雨巷离开” |

> 状态描述必须“可验证”：写“右手悬在旧信封封口上方”，不要写“她若有所思”。前者你能在末帧看出对错，后者不能。
>
> 道具端点口径：`at_start=false` / `at_end=false` 表示该道具不在对应静态帧画面中——对应首/尾帧提示词不包含它，`qa-checklist.md` 也只标“不在首帧/尾帧画面中”，不会把 `state_start` / `state_end` 或 `state` 当作该帧的画面事实。若仍填写了该端点的 `state_start` / `state_end`，文案要写成“尚未入画/仍在画外”等与不在画面一致的计划状态，或省略该字段。`prompts` 的静态帧过滤与 `qa-checklist.md` 的在场判断完全同口径（`at_start` / `at_end` 缺省视为在场）。

## 4. 单段信息预算：避免超载

单段很短。一个片段只承担三件事：

- **1 个主要动作变化**（例如：撕开信封并抽出照片）；
- **至多 1 个次要变化**（例如：另一人轻轻点头）；
- **1 个镜头任务**（例如：固定机位，焦点从信封移到人物）。

检查清单：

- [ ] `action_beats` 数量 ≤ `max(4, ceil(duration_sec / 2.5))`（每 10 秒 4 个、按片长向上取整，短片段至少 4 个）；超过上限请拆段。
- [ ] 每段最多 1–2 个主要人物有动作；背景人物不要抢戏。
- [ ] 不在同一段里换场景、换服装、换时间；需要时用 `scene_cut` / `time_jump` 另起一段并在交接里写清。
- [ ] 不用抽象心理描写代替可见动作（“她很感动” → “眼眶微红，手指停在照片边缘”）。
- [ ] 不写复杂对白或字幕；本工作流面向无对白/环境声画面，如确需对白，必须写清谁说话、镜头停留与声音连续性，并准备承担口型不匹配风险。
- [ ] 不安排在单段内做不完的动作（如从柜台走到门口再返回坐下再倒茶）。
- [ ] 每段只声明本段**真正相关**的道具（出现在画面中或参与动作的），不要把全片道具清单都塞进每一段，否则挤占提示词预算。

## 5. 节奏建议

- **开场（第 1 段）**：建立地点、人物、氛围，并给出一个清晰的“初始状态”与一个朝向下一段的钩子（抬头看门、电话响起等）。
- **中段（第 2–n−1 段）**：每段推进一个新信息或关系变化（来客、旧物出现、情绪转折、动作完成）；相邻段用动作/视线/道具衔接。
- **结尾（最后一段）**：收束动作线，给出可停留的定格状态；`handoff.mode=finale`。

对于 60 秒 6 段，一个可复用的结构是：`候客 → 来客 → 落座/推进 → 转折物出现 → 关系回应 → 收束`。每段 10 秒。

## 6. 人物进出场规划

- 人物第一次出现：用 `presence=entering` + 可见入画方式（`walks_in`、`door_opens`、`camera_reveal`、`rises_into_frame`、`object_moves_reveal`）并在 `entrance.note` 写清来源与过程；`continuity_from` 填 `new`。
- 人物中途离开：用 `presence=exiting` + 可见退场方式（`walks_out`、`turns_and_leaves`、`occluded`、`camera_leaves`）并写清原因；该段结束时他不在画内。
- 人物在场跨段：用 `presence=continuing`，`continuity_from` 必须是上一段 ID（第一段用 `opening`），且上一段结束时该人物必须仍在画内。
- 同段进出（路人、送完东西离开）：`presence=entering_exiting`，入口与出口都要可见原因。
- 连续边界下，如果上一段结束时某人物仍在画内，下一段不能直接删除该人物，也不能改成 `entering`；必须 `continuing` 或 `exiting`。
- 即使边界是 `time_jump` / `scene_cut`，上一段结束时仍在画内的人物也必须在下一段 `characters` 中继续标记 `continuing`（或在该段 `exiting` 并有画面内退场原因）；若新场景不含该人物，须先在上一段结束前安排可见退场（上一段 `exit.type` 非 `stays_in_frame`）再切镜。切镜允许改变时间、环境与构图，但不能把仍在场的人物无记录删除，也不能让人物在无关新场景先突然出现再离开。

## 7. 写完后自检

```bash
python scripts/muse_long_video.py validate path/to/project.json
python scripts/muse_long_video.py prompts path/to/project.json --out path/to/prompts
```

`validate` 会检查：总时长、单段 ≤ 项目声明上限、ID/引用、必填锁定字段、人物进出画规则、handoff 完整性、状态逐字一致性与能力配置。它只校验结构与规则，不验证自由文本的语义一致性；人物/道具状态、`lock_fields` 与锚点是否语义一致，请按 `references/continuity-bible.md` 的复核清单人工核对。`prompts` 会检查字符预算并生成每段可粘贴提示词（视频提示词包含每件道具的本段状态；首帧/尾帧提示词使用 `state_start` / `state_end`）。

生成与 QA 顺序（与 `SKILL.md` 一致）：生成第 1 段 → 立刻检查该片段自身（8 项全 `pass` 且 `decision=keep`）→ 生成第 2 段 → 先检查第 2 段本身，再检查 1→2 边界（均 `pass` 且 `keep`）→ 生成第 3 段 → … → 全部片段与边界通过后再做成片拼接检查。中间阶段 `qa-check` 退出 4 是预期。
