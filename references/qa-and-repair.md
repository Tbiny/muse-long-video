# QA 与修复

> 何时读：每生成完一段、准备生成下一段、或发现漂移需要决定“修哪一段”时。

## 1. 四条原则

1. **先片段、再下一段、再边界**：生成第 1 段 → 立刻检查第 1 段自身（8 项全 `pass` 且 `decision=keep`）→ 才生成第 2 段；生成第 N 段（N≥2）后 → 先检查第 N 段本身 → 再检查 N-1→N 边界；两者均 `pass` 且 `decision=keep` 才生成第 N+1 段；全部片段与边界通过后才做成片拼接检查。第 1 段没有前置边界，不要在下一段生成前先判定尚不存在的边界。
2. **边界优先于单段炫技**：单段再好看，只要和上一段末帧接不上就必须重生成；不要用“后面再补”。
3. **优先重生成问题片段，而不是整条重来**：只有当问题出在连续性圣经锚点本身（所有片段都会漂移）时才需要改锚点并重生成受影响片段。
4. **先看真实素材，再填 `pass`**：`pass` / `keep` 必须来自真实生成素材（视频/截图）的证据核查；未看到素材时对应项只能保持 `pending`，禁止凭提示词、文本或示例日志填 `pass`。

## 2. 生成并填写 QA 日志

```bash
# 1) 生成检查清单与全 pending 的 QA 日志（默认写到 project.json 同目录的 qa-log.json / qa-checklist.md）
python scripts/muse_long_video.py qa-init path/to/project.json

# 2) 生成一段后立刻对照 qa-checklist.md 观看真实视频/截图填写 qa-log.json（未看到素材的项保持
#    pending，并在 notes 写“未查看素材”）；先检查当前片段，再生成下一段；下一段生成后先查它本身，再查 N-1→N 边界

# 3) 校验
python scripts/muse_long_video.py qa-check path/to/project.json path/to/qa-log.json
```

`qa-check` 退出码：

- `0`：所有片段、边界、成片检查通过且 `decision=keep` → `final_ready: true`。
- `4`：QA 日志结构合法，但仍有片段/边界/成片项未通过、`pending` 或 `decision != keep` → `final_ready: false`，并列出未就绪原因。
- `2`：QA 日志结构错误（缺片段/缺边界/缺检查项/枚举值非法/`status=pass` 与检查项矛盾/项目 ID 或边界模式不匹配等）。

**任何片段或边界未通过/缺失/`pending`/`decision != keep` 时，`qa-check` 都不会判定 `final_ready=true`。** `qa-check` 是对整项目 `final_ready` 的汇总门禁，不做增量放行；生成到中间阶段时它返回退出码 `4`（结构合法但尚未全部通过）是预期结果，不代表结构错误。

**真实画面证据（不扩 `qa-log.json` 结构）**：`pass` / `keep` 必须来自真实生成素材（视频/截图）的证据核查；未看到素材时对应项保持 `pending`，禁止凭提示词、文本或示例日志填 `pass`。每段至少查看并记录首帧、关键动作处、末帧，对照身份/服装/环境/道具状态（含端点与画外状态）、人物进出画与动作节拍完成；边界把上一段末帧与下一段首帧并排对照。证据写在现有 `notes` 里：素材路径（视频/截图）、查看时间点（首帧/关键动作/末帧）、复核者、查看日期；边界 `notes` 记录并排对照的两张帧/截图；未查看素材时保持 `pending` 并在 `notes` 写“未查看素材”。示例格式：

- 片段 `notes`：`素材：out/c01.mp4（首帧 c01-first.png、关键动作 c01-mid.png、末帧 c01-last.png）；查看时间点：首帧、约 2.5s 关键动作、末帧；复核者：小林；查看日期：2025-01-31。`
- 边界 `notes`：`并排对照：out/c01-last.png ↔ out/c02-first.png；复核者：小林；查看日期：2025-01-31。`
- 未查看素材：保持 `pending`，`notes` 写 `未查看素材`。

**能力实测与试跑记录**：动手前先按 `assets/capability-audit.template.md` 记录自己账号与界面的能力/时长实测（未测=未测/false，只有亲测可用才填 true），再用 `assets/trial-run-record.template.md` 记录 2–3 段试跑与素材证据路径；两份模板均由创作者填写，仓库不预填。示例 `examples/60s-rain-tea-house/qa-log.json` 及修复示例日志是演示记录，不是实测证据。

## 3. 逐段检查（片段生成后立刻做；本段 8 项全 `pass` 且 `decision=keep` 才生成下一段）

**证据要求**：每一项判定必须来自真实生成素材（视频或截图）的核查；未看到素材时对应项保持 `pending`，禁止凭提示词、文本或示例日志填 `pass`。每段至少查看并记录三个时间点：**首帧、关键动作处、末帧**，逐项对照身份/服装/环境/道具状态（含首帧/末帧端点与画外状态）、人物进出画与动作节拍完成。

| 检查项（`checks` 键） | 怎么检查 |
|---|---|
| `identity_face_hair` | 暂停画面，逐字对照人物 `identity_block`：脸型、发型、五官、年龄感、痣/疤/眼镜等 |
| `costume` | 对照人物 `costume_block`：上衣、内搭、裤/裙、围裙、包、配饰；是否换色/少件/多件 |
| `environment` | 对照环境 `identity_block`：空间结构、门窗/家具位置、主光方向、色调、窗外天气 |
| `props` | 逐件核对 `props[].state` 与道具 `identity_block`：外观、位置、手中/桌面状态；是否有道具凭空出现或消失；对 `at_start=true` / `at_end=true` 的道具分别核对 `state_start` / `state_end` 与对应静态帧一致（未填写时回退 `state`）；`at_start=false` / `at_end=false` 的画外道具只核对“不在首帧/尾帧画面中”，`qa-checklist.md` 也只标“不在首帧/尾帧画面中”，计划状态不是画面事实；首/尾帧提示词与清单同口径 |
| `action_beats` | 按顺序核对 `action_beats` 是否都完成、是否跳步或插入额外主要动作 |
| `start_state` | 首帧是否与 `start_state` 逐字对应（人物位置、姿态、道具状态、光线） |
| `end_state` | 末帧是否与 `end_state` 逐字对应；是否留有下一段要继承的姿势/视线/道具状态 |
| `no_sudden_appear_or_disappear` | 人物入画是否有画面内原因；退场是否可见且合理；有没有人物在静止镜头里凭空出现/消失 |

每段还要填：

- `status`：`pass` / `fail` / `pending`。三项及以上检查失败，或任一项关键项失败，都应填 `fail`；`status=pass` 要求全部 8 项为 `pass`（否则 `qa-check` 报结构错误）。
- `decision`：`keep` / `regenerate` / `repair_boundary` / `pending`。只有 `status=pass` 且 `decision=keep` 才算通过并保留；`decision=keep` 但 `status!=pass` 会被判结构错误。
- `issues`：字符串数组，记录具体问题（如“右手没有悬在封口上方，直接拿起了信封”）。
- `notes`：可选备注，同时也是**证据记录位**（不扩 `qa-log.json` 结构）：记录素材路径（视频/截图）、查看时间点（首帧/关键动作/末帧）、复核者与查看日期，示例格式见 §2；未查看素材时保持 `pending` 并在 `notes` 写“未查看素材”。

## 4. 边界检查（下一段生成后立刻做：上一段 end state ↔ 下一段 start state，7 项）

每次生成下一段后、生成第三段之前，先检查新片段自身，再把**上一段末帧**与**下一段首帧**并排对照（两侧都必须是真实生成素材的截图/暂停帧）：连续边界按 `end_state == start_state`，切镜边界（`time_jump` / `scene_cut`）按 `next_start_state`（并对照下一段 `start_state`）核查。并排对照时逐项查看脸与服装、环境、道具、运动/视线方向、人物出现/消失。切镜边界的首帧只锁定本段新起点，不应把旧场景或旧道具锚点混进来。

| 检查项（`checks` 键） | 怎么检查 |
|---|---|
| `end_matches_next_start` | 连续边界：上一段末帧与下一段首帧是否同一画面状态；切镜边界：下一段首帧是否等于 `next_start_state` |
| `character_presence` | 人物位置、坐/站姿态、在场状态是否与上一段结束一致 |
| `costume_identity` | 边界两侧是否同一张脸、同一发型、同一套服装（最容易被模型换掉） |
| `environment` | 空间结构、家具位置、光线方向、色调是否连续 |
| `props` | 道具在谁手里、在桌面什么位置、处于什么状态，是否与上一段结束时一致 |
| `motion_eyeline_direction` | 是否延续了 `handoff.mode` 对应的动作/视线/运镜方向与 `motion_vector` |
| `no_sudden_appear_or_disappear` | 边界处有没有人物突然出现或消失 |

**证据要求**：边界 7 项必须基于并排对照真实素材后再判定；未看到两侧素材时对应项保持 `pending`，禁止凭提示词或示例日志填 `pass`。在边界现有 `notes` 中记录并排对照的两张帧/截图路径、查看时间点与复核者/查看日期（示例：`并排对照：out/c02-last.png ↔ out/c03-first.png；复核者：小林；查看日期：2025-01-31。`）；未查看素材保持 `pending` 并在 `notes` 写“未查看素材”。

边界记录里还包含 `id`（`c01->c02`）、`from`、`to`、`mode`。`mode` 必须与当前 `project.json` 中上一段的 `handoff.mode` 一致；若你修改了边界模式，必须重新 `qa-init` 并复检该边界，否则 `qa-check` 报结构错误。

## 5. 成片检查（全部片段与边界通过后）

成片检查同样必须基于真实生成的成片视频：按顺序拼接后实际完整播放核对；未查看成片时保持 `pending`，在 `final.notes` 写“未查看素材”，禁止凭片段日志或示例填 `pass`。`final.notes` 记录成片路径、实际播放查看时间点（各段首帧/关键动作/末帧与整片顺序）、复核者与查看日期，以及任何遗留问题。

`final` 必须填写：

- `status`：`pass` / `fail` / `pending`；`pass` 要求下面四项全为 `true`，否则结构错误。
- `stitched_playback_checked`：按顺序拼接后完整播放检查过一遍。
- `total_duration_checked`：成片总时长与 `project.target_duration_sec` 一致。
- `audio_continuity_checked`：各段声音基调连续，无明显突变（若你的生成没有声音，可在 `notes` 说明并按“静音/环境声”核对）。
- `no_missing_or_duplicate_clip`：没有缺段、重段、错序或多余片段。
- `notes`：检查方式、成片素材路径、查看时间点、复核者、查看日期与任何遗留问题；未查看素材时写“未查看素材”。

## 6. 常见漂移的修复决策表

| 现象 | 最可能原因 | 优先修复动作 | 影响范围 |
|---|---|---|---|
| 脸型/发型/年龄感变了 | 该段提示词漏掉或改写了 `identity_block`；首帧/参考图没挂载 | 查 `prompts.json` 该段是否逐字含锚点；重新 `prompts`；如开了参考图/首帧模式则重新挂载；只重生成该段 | 单段 |
| 服装/配饰变色或少件 | `costume_block` 被省略或被同义改写 | 重新 `prompts` 并只重生成该段；在片段级 `negative` 补“不得更换服装” | 单段 |
| 环境结构/光线/色调突变 | 环境锚点太短或缺失；该段生成了新场景 | 补强 `environments.<id>.identity_block`（结构、光源、色调）；只重生成该段，并复检两侧边界 | 单段（若改锚点则影响使用该环境的所有段） |
| 道具变形/位置不对/凭空出现 | 该道具未列入本段 `props`，或 `state` 与 `at_start`/`at_end` 不准 | 补/改 `props[]` 条目与状态；重新 `prompts`；只重生成该段并复检它出现的边界 | 单段或相邻两段 |
| 相邻段动作接不上 | 下一段 `start_state` 没有逐字复用上一段 `end_state`，或上一段 `end_state` 不是可验证的动作停点 | 修改上一段 `end_state` 与下一段 `start_state` 为同一句；必要时重生成上一段和下一段；重新 `validate` | 两段 + 该边界 |
| 人物突然出现 | 用了 `continuing` 但上一段没有他，或 `entering` 没带入画原因/入画过程被剪掉 | 改 `presence=entering`、`entrance.type` 为 `walks_in`/`door_opens` 等并写清入画路径；重新编译并重生成该段 | 单段 |
| 人物突然消失 | 上一段结束时仍在画内，下一段漏掉该人物或改成 `entering` | 在下一段补回该人物：`continuing`（继续在场）或 `exiting`（写清退场），不能直接删除 | 下一段（必要时重生成上一段退场动作） |
| 边界处人物位置/姿态跳变 | 下一段首帧没锁住上一段末帧（首帧图不是上一段末帧，或提示词没带上一段 `end_state`） | 用 `prompts.md` 中该段提示词（含 `上一段结束状态`）重生成；首帧模式取上一段末帧；首尾帧模式核对尾帧 → 首帧；重检边界 | 下一段 + 边界 |
| 视线/运动方向反了 | `eyeline_match` / `direction_match` 未写清方向，或违反 180 度轴线 | 修正 `motion_vector`、`camera.identity_block` 的左右关系；重新编译并重生成该段 | 单段（或两段） |
| 人物入画太突兀但确实在画面外开始 | `entering` 的入画方式选成 `camera_reveal` 等，但画面没有相应运动 | 改成 `walks_in`/`door_opens` 并在 `action_beats` 第 1 拍描述完整入画过程，重新生成 | 单段 |
| 提示词超预算 | 锚点/负面约束过长或预算太低 | 先看 `prompts` 警告：若只是移除 P1 弹性段落可接受；若退出码 3（核心超预算），精简锚点或提高 `prompt_char_budget` | 项目配置 |
| 全片每段都漂 | 锚点本身写得模糊/互相矛盾，或模型忽视了锚点 | 重写 `identity_block`/`costume_block`/环境锚点为具体可见事实；重新 `validate` → `prompts`，重生成所有受影响段；在 `repair_history` 记录 | 全片（唯一应整条重来的情况） |

> 局部修复时：保留已通过且与问题无关的片段，只重生成表中“影响范围”指定的片段；重生成后必须复检它两侧的边界，并把 `qa-log.json` 里旧检查项改回 `pending` 后再逐项确认。

## 7. 修复流程（标准步骤）

1. 在边界检查中并排对照真实素材后发现失败（例如 `c03->c04` 的 `end_matches_next_start` = `fail`）。
2. 在 `qa-log.json` 中把受影响的片段/边界标记为 `fail` 或 `pending`，写清 `issues`，并把片段 `decision` 设为 `regenerate`、边界设为 `repair_boundary`。下游片段/边界改为 `pending`，直到复检。
3. **先判断根因在不在 `project.json`**：
   - 提示词漏项/转述 → 无需改项目，直接用 `prompts` 重新编译并重生成问题片段；
   - `end_state`/`start_state`、人物进出画、handoff 写得不对 → 改 `project.json` → `validate` → `prompts`；
   - 锚点本身不好 → 改锚点并记录影响范围。
4. 只重生成问题片段，保存新视频；保留其他片段。
5. 重新查看重生成后的真实视频/截图：先检查重生成片段自身（首帧、关键动作处、末帧），再把上一段末帧与新片段首帧、新片段末帧与下一段首帧分别并排对照；更新 `qa-log.json` 对应检查项与 `notes` 证据（素材路径、查看时间点、并排对照的两张帧/截图、复核者、查看日期）。未重新查看素材前保持 `pending` 并在 `notes` 写“未查看素材”。
6. 在 `qa-log.json` 的 `repair_history` 追加记录（示例）：

```json
{
  "clip_id": "c04",
  "boundary": "c03->c04",
  "symptom": "c04 首帧中周屿站在门边、旧信封已被拆开，与 c03 结束状态不符。",
  "root_cause": "首次生成 c04 时使用了旧版/转述提示词，未逐字带入 c03 end_state 与 action_match 交接说明。",
  "action": "只重新编译并重新生成 c04；c01–c03、c05–c06 保持不变。",
  "result": "c04 首帧与 c03 末帧一致；c03->c04 与 c04->c05 复检通过。"
}
```

7. 再次运行 `qa-check`，直到所有片段、边界与成片检查通过；退出码应为 `0` 且 `final_ready: true`。

> 修复流程中的每次 `pass` 仍必须基于真实生成素材核查；修复示例 `examples/repair-boundary-drift/` 的日志是演示用验收记录，不是你的实测证据。

完整可运行的修复示例见 `examples/repair-boundary-drift/REPAIR.md`。

## 8. Agent 使用提示

- 不要替用户编造检查结果；没有真实画面时只能生成 `pending` 日志，不能写 `pass`，并在 `notes` 写“未查看素材”；不得把示例 `qa-log.json` 或修复示例日志当作实测证据。按证据约定在现有 `notes` 记录素材路径、查看时间点、复核者与日期（边界记录并排对照的两张帧/截图）。
- 用户在对话中描述画面问题时，把它映射到具体检查项与具体片段/边界，再决定 `decision`。
- 每次修复后跑 `validate`、`prompts`（如项目有改动）与 `qa-check`，把命令输出摘要给用户。
