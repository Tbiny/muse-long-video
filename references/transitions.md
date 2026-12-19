# 衔接与出入画模式

> 何时读：为相邻片段选择 `handoff.mode`、设计人物入画/退场、处理时间跳转或场景切换时。本文件里的模式名即 `project.json` 中 `handoff.mode` 的合法取值。

## 1. 两类边界

| 类型 | `handoff.mode` | 对 `start_state` 的要求 |
|---|---|---|
| 连续边界 | `action_match`、`camera_bridge`、`eyeline_match`、`direction_match`、`prop_handoff`、`insert_cut` | 下一段 `start_state` 必须**逐字等于**上一段 `end_state`，同时等于 `handoff.next_start_state` |
| 切镜边界 | `time_jump`、`scene_cut` | 允许下一段 `start_state` 与上一段 `end_state` 不同，但 `handoff.next_start_state` 必须逐字等于下一段 `start_state`；`carry_over` 要写清时间/空间如何变化并保留哪些锚点 |
| 收束 | `finale` | 只能是最后一段；`to=null`，`next_start_state=null` |

校验脚本会检查上述规则；`prompts` 会把上一段 `end_state`、边界模式说明、`carry_over` 与 `motion_vector` 写进下一段视频提示词。

静态首帧提示词的素材交接：连续边界会附带上一段 `end_state` 作为边界核对锚点；`time_jump` / `scene_cut` 切镜边界只描述切镜后的当前首帧（本段环境、当前段 `at_start=true` 的道具与本段 `start_state`），不会把旧场景、旧道具或旧人物锚点拼入首帧。切镜边界不能当作删除人物的豁免：上一段结束时仍在画内的人物仍按第 4、5 节处理。

## 2. 连续边界模式

### `action_match` 动作匹配

- **适用**：上一段结束在一个动作中间，下一段从同一动作的同一阶段继续。
- **写法**：上一段 `end_state` 描述动作做到哪一步（如“右手悬在信封封口上方”）；`carry_over` 写动作停点；`motion_vector` 写动作继续方向（如“右手向下捏住封口并沿封口线向右撕开”）。下一段 `action_beats` 的第 1 拍必须从该停点继续，不要重新起势。
- **注意**：不要选一个“动作已经做完”的静止画面做 action_match，否则下一段没有可承接的运动。

### `camera_bridge` 镜头运动桥接

- **适用**：上一段结尾在运镜（摇、推、拉、跟），下一段从同一运动方向与速度接上。
- **写法**：`motion_vector` 写清“方向 + 速度 + 落幅”。下一段 `camera.movement` 写相同方向起幅，不要突然变成固定机位或反向运动。

### `eyeline_match` 视线匹配

- **适用**：上一段人物看画面外某处，下一段切到他所看的目标（或人物入画方向与视线一致）。
- **写法**：`end_state` 写清“抬头望向画面左侧门口”；`carry_over` 写视线落点；`motion_vector` 写“视线朝画面左侧，下一段周屿由画面左侧入画”。下一段 `start_state` 必须保留同一视线方向。

### `direction_match` 方向匹配

- **适用**：人物或物体在画面中移动，下一段继续同方向运动。
- **写法**：保持 180 度轴线与画面左右关系（如“林夏居右、周屿居左”）。`motion_vector` 写明方向；“往左走”后下一段不能变成“往右走”。

### `prop_handoff` 道具交接

- **适用**：焦点道具是跨段的接力棒（递信、举照片、拿起伞）。
- **写法**：上一段 `end_state` 写清道具在谁手里、哪只手、什么状态（封口朝上 / 已拆开 / 伞面撑开）；`props[].state` 写该片段的全过程状态，`props[].state_start` / `state_end` 分别锁定首帧/尾帧时刻的端点状态（未填写时回退 `state`），`at_start` / `at_end` 标明首尾帧是否在画内；下一段 `start_state` 逐字继承。

### `insert_cut` 插入镜头

- **适用**：需要一个特写或空镜来调整节奏、掩盖动作幅度较大或难以连续生成的变化。
- **写法**：插入镜头本身也是独立片段（≤ 项目声明的单段上限）：上一段以动作起势结束；插入段只拍局部（茶盏热气、信封封口、檐角雨滴），可无主要人物，但必须写 `cast_note`；回到主镜头的那一段 `start_state` 需与上一段结束时的主镜头状态保持同一场景与人物位置，不突然改变服装与环境。
- **注意**：插入段仍要遵守人物连续性：上一段结束时仍在画内的人物必须在插入段继续交代（`continuing` 或 `exiting`），不能直接删掉人物或改变在场关系而不交代。

## 3. 切镜边界模式

### `time_jump` 时间跳转

- **适用**：同一场景、同一人物，但过了几分钟/几小时（雨势转小、茶凉了、灯光变化）。
- **写法**：最好在上一段 `end_state` 里先给出时间线索（如“窗外雨势转小”），`carry_over` 写明时间如何推移、哪些状态保持不变（人物位置、服装、道具位置）；`next_start_state` 写切镜后的新画面状态并等于下一段 `start_state`。
- **注意**：人物和道具不能因为时间跳转就换造型或换位置，除非在 `carry_over` 与下一段的 `entrance` / `props[].state` 中明确交代。上一段结束时仍在画内的人物，切镜后仍须在下一段 `characters` 中继续标记 `continuing`（或在上一段结束前安排可见退场，见第 5 节）；切镜不能作为删除人物的理由。

### `scene_cut` 场景切换

- **适用**：换到另一个地点。
- **写法**：`carry_over` 写明“从 A 到 B”的时间/空间过渡与仍要保留的锚点（人物身份、服装、随身道具）；下一段的 `environment` 可以换，但人物 `identity_block` / `costume_block` 仍逐字复用。上一段结束时仍在画内的人物必须继续列入下一段 `characters` 并标记 `continuing`（随身道具按新场景实际状态写入当前段 `props[]`，不能复制旧段道具锚点作首帧）。如果新场景本来就没有该人物，须在上一段结束前安排可见退场（`exit.type` 非 `stays_in_frame`，如 `walks_out`），使上一段记录不再是在画内结束，然后才能切镜；不能仅凭 `scene_cut` 把人物从记录中删除，也不能让他在无关新场景里先突然出现再离开。新人物进入新场景时仍用 `entering` 并写清可见入画方式。
- **注意**：`scene_cut` 仍需要 `handoff.next_start_state` 等于下一段 `start_state`；`prompts` 的视频提示词会标注切镜前后的状态，而静态首帧提示词只使用切镜后的本段起点，不继承旧场景/旧道具。

## 4. 人物入画（`presence` + `entrance.type`）

每个人物在 `clips[].characters[]` 里必须说明：

- `presence`：`continuing` / `entering` / `exiting` / `entering_exiting`
- `continuity_from`：第一段 `opening`（入场新人物用 `new`）；之后 `continuing`/`exiting` 必须填上一段 ID
- `entrance.type` + `entrance.note`（至少 6 字符，写清画面内原因）
- `exit.type` + `exit.note`（至少 6 字符）
- `state_start` / `state_end`

### 合法入画方式（仅用于 `entering` / `entering_exiting`）

| `entrance.type` | 含义 | 写法要点 |
|---|---|---|
| `walks_in` | 从画面边缘走入 | 写清从左/右侧或门口走入、走了几步到哪 |
| `door_opens` | 门被推开后入画 | 写清哪扇门、谁推门、入画方向 |
| `camera_reveal` | 镜头摇/移后揭示人物 | 写清镜头如何运动，人物原本就在空间中 |
| `rises_into_frame` | 从低处起身入画 | 写清从桌下/椅边/地面起身的可见过程 |
| `object_moves_reveal` | 前景物体移开露出人物 | 写清哪个物体如何移开 |

`entrance.type = already_in_frame` 只能用于 `continuing` 或 `exiting`（表示片段开头人物已在画内）。

规则：

- 上一段结束时仍在画内的人物，下一段（无论连续边界还是 `time_jump` / `scene_cut` 切镜边界）**不能**用 `entering`/`entering_exiting`，否则就是“突然消失再出现”；必须用 `continuing` 或 `exiting`。若新场景不含该人物，先在上一段安排可见退场，再切镜。
- 上一段不在画内的人物，今天要以 `entering` / `entering_exiting` 出现，并写清可见入画原因；不能 `continuing`。
- 新人物第一次出现时 `continuity_from` 填 `new`。

## 5. 人物退场与遮挡（`exit.type`）

| `exit.type` | 含义 | 写法要点 |
|---|---|---|
| `stays_in_frame` | 片段结束时仍在画内 | 只能用于 `continuing` / `entering` |
| `walks_out` | 走出画面边缘 | 写清从哪侧离开、走向哪里 |
| `turns_and_leaves` | 转身离开并出画 | 写清转身动作与离开路径 |
| `occluded` | 被前景物遮挡后不再入画 | 写清被什么遮挡、之后是否再出现 |
| `camera_leaves` | 镜头移开，人物留在画外 | 写清镜头怎样移开；不得暗示人物凭空消失 |

规则：

- `exiting` / `entering_exiting` 必须用可见退场类型，并写明画面内原因；人物不能在一个静止镜头中“凭空消失”。
- 上一段 `exit.type=stays_in_frame` 的人物，下一段必须继续交代（`continuing` 或 `exiting`），**即使边界是 `time_jump` / `scene_cut` 也一样**。若新场景确实没有他，必须先在上一段结束前安排可见退场（把上一段 `exit.type` 改为 `walks_out` / `turns_and_leaves` / `occluded` / `camera_leaves` 等非 `stays_in_frame`），再使用切镜；不能仅凭 `scene_cut` 将人物从记录中删除，也不能让人物在无关新场景先突然出现再离开。
- 被遮挡（`occluded`）后若下一段要再次出现，应使用 `entering`（并说明从遮挡物后走出/镜头揭示）而不是 `continuing`，因为上一段结束时他不在画内。
- `camera_leaves` 属于退场（片段结束时人物不在画内）：下一段如果镜头回到原处、人物仍在，应使用 `entering`（例如 `camera_reveal`）并写清揭示方式，不能直接写成 `continuing`。

## 6. 边界检查清单（写入 `qa-log.json` 的边界检查项）

- [ ] `end_matches_next_start`：上一段末帧与下一段首帧逐字对应（连续边界 `end_state == start_state`；切镜边界 `next_start_state == start_state`）。
- [ ] `character_presence`：人物位置、姿态、在场状态与上一段结束一致；切镜边界也要求上一段末仍在画内的人物在下一段继续被交代（`continuing`/`exiting`）。
- [ ] `costume_identity`：脸型、发型、服装没有在边界处换人。
- [ ] `environment`：环境结构、光线、色调连续。
- [ ] `props`：道具位置与状态连续，没有凭空出现或消失。
- [ ] `motion_eyeline_direction`：动作/视线/运动方向与 `handoff.mode`、`motion_vector` 匹配。
- [ ] `no_sudden_appear_or_disappear`：边界处没有人物突然出现或消失。

## 7. 选模式速查

| 你想让下一段怎么开始 | 用哪个 mode |
|---|---|
| 接着上一段没做完的动作 | `action_match` |
| 接着上一段的运镜 | `camera_bridge` |
| 切到上一段人物正在看的方向/目标 | `eyeline_match` |
| 人物继续朝同一方向移动 | `direction_match` |
| 焦点道具从一只手/一个位置交到下一段 | `prop_handoff` |
| 用特写/空镜过渡 | `insert_cut` |
| 同一场景过了几分钟/雨小了 | `time_jump` |
| 换地点 | `scene_cut` |
| 全片结束 | `finale`（仅最后一段） |
