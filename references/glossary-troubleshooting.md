# 术语表与故障排查

## 1. 术语表

| 术语 | 含义 |
|---|---|
| 连续性圣经（series bible） | `project.json` 中 `series_bible`：全局规则、负面约束与 6 类 `identity_anchors` |
| 锚点（anchor） | 一个实体的锁定定义：`display_name`、`identity_block`、`lock_fields`（人物另有 `costume_block`） |
| `identity_block` | 角色的脸型/发型等身份句，或环境/道具/风格/镜头/声音的锁定句；提示词逐字复用 |
| `costume_block` | 人物服装的独立锁定句；与 `identity_block` 分开、逐字复用 |
| 动作节拍（`action_beats`） | 单段内按时间顺序发生的主要动作，1 到 `max(4, ceil(duration_sec / 2.5))` 个（每 10 秒 4 个、按片长向上取整） |
| `start_state` / `end_state` | 片段首帧/末帧可核对的画面状态；连续边界下上一段 `end_state` 必须逐字等于下一段 `start_state` |
| `handoff` | 片段结束时交给下一段的接力信息：`to`、`mode`、`carry_over`、`motion_vector`、`next_start_state` |
| 连续边界 | `handoff.mode` 属于 `action_match` / `camera_bridge` / `eyeline_match` / `direction_match` / `prop_handoff` / `insert_cut` |
| 切镜边界 | `handoff.mode` 为 `time_jump` 或 `scene_cut`：允许 `start_state` 变化，但 `next_start_state` 必须等于下一段 `start_state` |
| `presence` | 人物在一段中的在场类型：`continuing` / `entering` / `exiting` / `entering_exiting` |
| `continuity_from` | 人物从哪来：`opening`（第一段在场）、`new`（首次入画）、上一段 ID（延续/退场）或更早出现过的片段 ID（再次入画） |
| `at_start` / `at_end` | 道具在片段开头/结尾是否在画面中（默认 `true`）；用于首尾帧提示词过滤道具 |
| `state_start` / `state_end` | 道具在片段首帧/尾帧时间点的状态（可选，非空字符串）；首帧提示词只用 `state_start`，尾帧提示词只用 `state_end`，未填写时回退 `state` |
| 能力配置（capabilities） | `muse.capabilities` 的 5 个布尔开关与 `muse.workflow_mode`，由创作者按实际界面声明 |
| 能力模式（`workflow_mode`） | `text_only` / `first_frame` / `first_last_frame` / `extend` |
| 提示词字符预算 | `muse.prompt_char_budget`，按字符数 `len(prompt)` 计，不等于 token 数 |
| 受保护核心（P0） | 身份锚点、每件道具的本段状态（`props[].state`）、人物进出画、上一段结束状态、本段起止状态、边界交接、动作节拍、负面约束；超预算也不截断 |
| 弹性段落（P1） | 本段声音、本段镜头、声音锁定、镜头锁定、画面风格；超预算时按顺序整段移除 |
| `final_ready` | `qa-check` 的最终判定：仅当结构无错误、所有片段与边界 `pass` 且 `decision=keep`、成片四项为 `true` 且 `status=pass` |
| QA 检查项 | `assets/qa-log.template.json` 中固定的 8 个片段检查项、7 个边界检查项与 4 个成片布尔项 |

## 2. 退出码

| 退出码 | 含义 | 处理 |
|---|---|---|
| `0` | 成功（校验通过 / 提示词已生成 / QA 达到 `final_ready`） | 继续下一步 |
| `2` | 输入、结构或校验错误；输出文件无法写入（目标为目录、父路径不可创建、权限不足等）；`prompts --check` 不一致；`qa-init` 拒绝覆盖已有日志 | 按 stderr 错误列表修复后重跑；写入错误会指出目标路径 |
| `3` | 提示词受保护核心超过字符预算（文件仍写出，供检查） | 提高 `muse.prompt_char_budget` 或精简锚点/负面约束；不要手删身份与首尾状态 |
| `4` | QA 日志结构合法，但存在未通过/待检查项或 `decision != keep`，`final_ready=false` | 按 `未就绪原因` 修复/复检 |

## 3. `validate` 常见错误

| 错误路径/信息 | 原因 | 修复 |
|---|---|---|
| `clips[i].duration_sec`：`超过 project.clip_limit_sec=… 秒` / `超过 muse.max_clip_sec=… 秒` | 单段超过项目 JSON 声明的单段上限（工具规则，不代表外部产品时长） | 拆分片段或按实际界面能力调整项目声明；同步修改 `target_duration_sec` 与后续 `index`/handoff；实际生成器时长以你的界面为准 |
| `project.target_duration_sec`：`目标总时长 ... 与片段时长之和 ... 不一致` | 时长加总不等于目标 | 调整片段时长或目标时长，保持一致 |
| `muse.capabilities.<key>`：`缺少能力开关` / `workflow_mode=... 需要该能力为 true` | 能力声明缺失或与工作流模式不匹配 | 按实际界面填写 5 个布尔开关，或按 `references/capabilities.md` 降级 `workflow_mode` |
| `muse.max_clip_sec`：`不能超过 …` | 声明上限不合法 | 改为正数，且 `≥ project.clip_limit_sec` |
| `project.clip_limit_sec`：`不能大于 muse.max_clip_sec` | 两处上限冲突 | 让 `clip_limit_sec ≤ max_clip_sec` |
| `muse.aspect_ratios`：`必须包含 project.aspect_ratio` | 画幅不在支持列表 | 把项目画幅加入 `aspect_ratios`，或改项目画幅 |
| `series_bible.identity_anchors.characters.<id>.lock_fields.<field>`：`缺少必填字段` | 锁定字段不全 | 补齐 `face_shape`/`hairstyle`/`clothing`/`voice` 等 |
| `...identity_block`：`至少需要 12 个字符` | 锚点太短或为空 | 写具体可见特征；不要写占位词 |
| `...costume_block`：`缺少必填字段` | 人物没有服装块 | 添加 `costume_block`（至少 8 字符） |
| `clips[i].characters[j].entrance.note`：`至少需要 6 个字符` | 没有写清入画原因/状态 | 写“画面左侧木门被推开，周屿右手握收拢的红油纸伞由门外走入……”，或延续说明 |
| `clips[i].characters[j].presence`：`上一段结束时人物 'x' 仍在画内，本段不能使用 presence=entering...` | 上一段人物还在画内，本段却重新入画（`time_jump` / `scene_cut` 也一样） | 改为 `continuing` 或在本段写 `exiting`（有画面内退场原因）；若新场景不含该人物，先在上一段结束前安排可见退场再切镜 |
| `clips[i].characters`：`上一段结束时人物 'x' 仍在画内，本段必须交代其延续或退场...` | 在任何边界（含 `time_jump` / `scene_cut`）下删除上一段末仍在画内的人物 = 突然消失 | 把该人物加回 `characters` 并写 `continuing` 或 `exiting`；若新场景本来没有他，先修改上一段 `exit.type` 为非 `stays_in_frame` 的可见退场再切镜 |
| `clips[i].props[k].state_start` / `state_end`：`至少需要 2 个字符...` / `必须是字符串` | 可选端点字段存在但为空或不是字符串 | 填写该端点的非空状态，或删除该字段以回退到 `state` |
| `...presence`：`上一段结束时人物 'x' 不在画内，不能使用 presence=continuing` | 上一段已退场或未出现，本段却写延续 | 改为 `entering`（可见入画方式 + 说明），或修正上一段 `exit.type` |
| `...continuity_from`：`必须等于上一段 ID` / `第一段...必须填 'opening'` | 来源引用写错 | 按规则填 `opening` / `new` / 上一段 ID / 上次出现片段 ID |
| `clips[i+1].start_state`：`连续边界（mode=...）要求下一段 start_state 逐字复用上一段 end_state` | 下一段起始状态被改写/不同 | 让 `next.start_state`、上一段 `end_state`、`handoff.next_start_state` 三处逐字一致 |
| `clips[i].handoff.next_start_state`：`必须与下一段 start_state 逐字一致` | 三处状态不一致 | 复制同一句到 `end_state`、`next_start_state`、下一段 `start_state`（切镜边界只要求后两者一致） |
| `clips[i].handoff.mode`：`必须是字符串并且为 ... 之一` | `handoff.mode` 不是字符串（如数组/数字）或不在合法枚举内 | 改为字符串模式名（如 `action_match`、`time_jump`、`scene_cut`）；不要写数组或对象 |
| `clips[i].handoff.mode`：`只有最后一段可以使用 'finale'` / `最后一段的 handoff.mode 必须为 'finale'` | 边界模式用错 | 非末段改用实际衔接模式；末段设为 `finale` |
| `clips[i].handoff.to`：`必须等于下一段 ID` / `最后一段...必须为 null` | handoff 指向错误 | 按顺序修正 `to`；末段为 `null` |
| `clips[i].action_beats`：`必须包含 1 到 {max_beats} 个动作节拍`（`max_beats = max(4, ceil(duration_sec / 2.5))`） | 节拍数为 0 或超过 `max_beats` | 精简/拆分片段 |
| `clips[i].index`：`必须等于 N` | 片段编号不连续 | 按数组顺序从 1 开始重排 `index` |
| `clips[i].id`：`与 clips[j] 重复` | 片段 ID 重复 | 使用唯一 ID |
| `clips[i].environment` / `characters[j].ref` / `props[k].ref`：`引用了不存在...` | ID 引用错误 | 与 `identity_anchors` 中的键对齐 |
| `muse.prompt_char_budget`：`必须是不小于 100 的整数` | 预算太低或不是整数 | 改为整数且 `≥100`（建议按实际输入上限设置） |
| `clips[i].cast_note`：`characters 为空时必填` | 无人物片段没有说明 | 写明“纯环境空镜，无人物出场”等 |

> `--strict` 会把“首尾包含空白字符”等警告升级为错误；用于发布前严格检查。
>
> 注意：`validate` 只做结构与规则校验（类型、必填、枚举、引用、逐字相等规则等），不判断自由文本的语义一致性；`characters[].state_start/state_end`、`props[].state_start/state_end`、`lock_fields` 是否与锚点及片段首尾状态语义一致，必须由作者 / Agent 按 `references/continuity-bible.md` 的复核清单人工核对。

## 4. `prompts` 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| 警告 `超出字符预算 X>Y，已安全截断移除：...`，退出码 `0` | 完整版超过 `prompt_char_budget`，但移除 P1 弹性段落后可容纳 | 阅读移除列表；身份锚点、每件道具的本段状态与首尾状态仍完整；如不想丢失“本段镜头/声音/风格”可提高预算或精简锚点 |
| 警告 `受保护核心共 X 字符，仍超过预算 Y；核心内容未截断`，退出码 `3` | 身份锚点 + 状态 + 负面约束本身就超预算 | 提高 `prompt_char_budget`，或精简 `identity_block`/`costume_block`/负面约束后重新 `validate` → `prompts`，并重生成受影响片段 |
| 警告 `negative_char_budget` 超限 | 负面约束太长（只告警不截断） | 合并重复条目、删除与主线无关的约束 |
| 警告 `首尾包含空白字符` | 锚点或状态字符串首尾有空格/换行 | 清理首尾空白后重新编译，避免逐字比对失败 |
| `prompts --check` 退出码 `2` | 输出目录缺失或文件与当前 `project.json` 不一致 | 不带 `--check` 重新生成 |
| `mode_assets` 里没有 `first_frame_prompt` | `workflow_mode` 不是 `first_frame`/`first_last_frame` | 按 `references/capabilities.md` 调整模式与能力 |
| 首帧提示词写“某人首帧不要出现” | 该人物 `presence` 是 `entering`/`entering_exiting`，或道具 `at_start=false` | 正常行为：首帧完成后由视频提示词描述入画过程；若首帧确实要有人，请检查 `presence`/`at_start` 是否写错 |
| 尾帧提示词写“某人已退场，尾帧不要出现” | 该人物 `exit.type != stays_in_frame`，或道具 `at_end=false` | 正常行为；若尾帧要有人，请检查 `exit.type`/`at_end` |
| 首帧/尾帧提示词里道具状态像“整段状态” | 该道具没有填写 `state_start` / `state_end`，工具按兼容规则回退到 `state` | 若 `state` 描述时序变化，为该段道具补 `state_start`（首帧状态）与 `state_end`（尾帧状态）后重新 `prompts` |
| `错误：无法写入文件：<路径>（...）` / `无法创建输出目录`，退出码 `2` | 目标文件路径已被同名目录占用、父路径无法创建或权限不足；不是 traceback 崩溃 | 换可写目录或移除同名目录后重跑。已知路径冲突（目标为目录、父路径不可创建/不可写等）会在写入前预检并报错（退出码 2），不写入任何目标；输出文件仍按顺序写入，磁盘满、权限中途变化等中途 I/O 故障无法保证绝不留下部分输出，失败后应删除残留文件重跑。 |

## 5. `qa-init` / `qa-check` 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `qa-init` 退出码 `2`：`已存在...请加 --force` | 保护已填写的 QA 日志 | 确认要重置时加 `--force`（会覆盖 QA 日志与检查清单） |
| `qa-check` 退出码 `2`：`缺少片段 c0X 的 QA 记录` / `缺少边界 ...` | 日志不是按当前项目生成的，或手工删了条目 | 重新 `qa-init`（保留旧日志备份），逐项重填；缺失即视为未通过 |
| `qa-check` 退出码 `2`：`未知片段 ID` / `未知边界 ID` | 项目改过片段 ID，QA 日志过期 | 重新 `qa-init` |
| `qa-check` 退出码 `2`：`边界 mode 与 project.json 的 handoff.mode 不一致` | 修改了边界模式但没复检 | 重新 `qa-init` 并复检该边界 |
| `qa-check` 退出码 `2`：`status=pass 但存在未通过或缺失的检查项` | 误把片段/边界标成 `pass` | 逐项确认检查项；要么全 `pass`，要么把 `status` 改成 `fail`/`pending` |
| `qa-check` 退出码 `2`：`decision=keep 要求 status=pass` | 状态未通过却标保留 | 改为 `regenerate`/`repair_boundary`/`pending`，或完成检查后再 `keep` |
| `qa-check` 退出码 `2`：`final.status=pass 但成片检查存在缺失或 false 项` | 成片检查未做完就标 `pass` | 四项布尔值全部确认 `true` 后再填 `final.status=pass` |
| `qa-check` 退出码 `4`：`final_ready: false` | 合法但尚未全部通过 | 按“未就绪原因”逐条处理：失败的检查项、`pending` 项、`decision != keep` 的条目 |
| `qa-check` 退出码 `4`：`成片检查：status=pending` | 还没做成片检查 | 拼接后完整播放一遍，填写 `final` 四项布尔值 |
| `qa-check` 退出码 `2`：`project_id` 不一致 | QA 日志对应的是另一个项目 | 使用对应项目的 QA 日志，或重新 `qa-init` |

## 6. 如何确认没有“假通过”

- `qa-check` 只有在 `structural_errors` 为空、每个片段和边界都 `ready=true`、`final_ready=true` 时才返回退出码 `0`。
- 不要手动修改 `qa-check` 的结论字段——`final_ready` 是由 `qa-check` 计算输出的，不在 `qa-log.json` 中。
- 任何检查项缺失、未知枚举值、状态与检查项矛盾都会使退出码变为 `2`，不会静默通过。
- 没有真实观看生成画面时，只能保持 `pending`；示例中的 `pass` 记录是演示数据，不能当作真实渲染的质检证据。
