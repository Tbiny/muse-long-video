# 能力分级与降级

> 何时读：填写 `project.json` 的 `muse` 配置、或发现自己的 MuseAI 界面能力与项目配置不一致时。**不要凭猜测填写能力开关；以你在 MuseAI 界面中实际看到、实际能用的功能为准。**

## 1. 配置字段

```json
"muse": {
  "workflow_mode": "first_last_frame",
  "capabilities": {
    "text_to_video": true,
    "first_frame": true,
    "reference_image": true,
    "first_last_frame": true,
    "extend": false
  },
  "max_clip_sec": 10,
  "prompt_char_budget": 2200,
  "negative_char_budget": 180,
  "aspect_ratios": ["9:16", "16:9", "1:1"]
}
```

- `workflow_mode`：项目要走的流程，取值 `text_only` / `first_frame` / `first_last_frame` / `extend`。
- `capabilities`：5 个布尔开关：
  - `text_to_video`：能否只靠文字提示词生成视频；
  - `first_frame`：能否提供一张首帧图并让它作为视频起始画面；
  - `reference_image`：能否挂载参考图来约束人物/环境/道具外观；
  - `first_last_frame`：能否同时提供首帧与尾帧来约束视频起止画面；
  - `extend`：能否在已有视频结尾基础上延长生成。
- 除 `capabilities` 外的字段：
  - `max_clip_sec`：项目声明的单段上限，必须 `≤ 10`（10 秒是本工具的单段设计上限与硬校验规则 `HARD_CLIP_LIMIT_SEC=10`，不代表 MuseAI 产品时长；实际生成器单次时长与能力以用户界面实测为准，本仓库未核实 MuseAI 时长能力）；
  - `prompt_char_budget`：视频/图片提示词的字符预算（整数，`≥ 100`），按你界面实际可输入长度填写；
  - `negative_char_budget`：负面约束字符预算（整数，`≥ 20`），超限只告警不截断；
  - `aspect_ratios`：你界面支持的画幅列表，必须包含 `project.aspect_ratio`；
  - `notes`：可选的说明，用于记录你的配置依据。

校验规则：

- `workflow_mode` 必须在其要求的能力为 `true` 时才能通过校验：
  - `text_only` 要求 `text_to_video=true`；
  - `first_frame` 要求 `first_frame=true`；
  - `first_last_frame` 要求 `first_last_frame=true`；
  - `extend` 要求 `extend=true`。
- 5 个能力键都必须存在且为布尔值；出现未知键会被判错（防止拼写错误）。
- 本工具不调用 MuseAI API，也不假设任何按钮、菜单或 API 参数名；能力开关只改变流程与提示词包结构。

## 2. 各模式生成什么

| `workflow_mode` | 需要能力 | `prompts` 额外产出 | 使用流程 |
|---|---|---|---|
| `text_only` | `text_to_video` | 无额外提示词（若 `reference_image=true` 仍会附参考图挂载清单） | 逐段粘贴视频提示词生成；用上一段末帧人工比对下一段首帧 |
| `first_frame` | `first_frame` | 每段 `first_frame_prompt`（静态首帧图提示词） | 第 1 段按起始状态准备首帧图；第 2 段起优先直接取上一段最后一帧作为首帧图（若取帧不可用，再用 `first_frame_prompt` 重新生成），然后粘贴视频提示词 |
| `first_last_frame` | `first_last_frame` | 每段 `first_frame_prompt` + `last_frame_prompt` | 为每段准备首帧图与尾帧图；连续边界下让下一段首帧承接上一段尾帧；视频提示词同时锁定首尾状态 |
| `extend` | `extend` | 每段 `extend_prompt`（第 1 段为基础段，第 2 段起为延长段） | 先生成第 1 段完整视频；之后每段用延长段提示词接在上一段结尾继续，并保留上一段结束状态、人物锚点与负面约束 |

`reference_image` 是**叠加能力**，可与其他模式同时开启：开启后每段 `mode_assets.reference_images` 会列出该段需要的环境、人物、道具参考图，`prompts.md` 也会显示“参考图挂载清单”。参考图文件需要你自己准备并挂载；工具不生成图片。

> 能力说明：这些开关是“流程适配”，不是对模型能力的增强或保证。开启首尾帧只代表你会按首尾帧流程准备素材，最终画面仍取决于 MuseAI 的输出。

## 3. 首帧 / 尾帧提示词如何生成

- **首帧提示词**只包含片头在画内的人物（`presence` 为 `continuing` 或 `exiting`）以及 `at_start=true` 的道具；对 `entering` / `entering_exiting` 的人物会写明“本段开头尚未入画，首帧不要出现”，避免首帧就把稍后才进门的人画出来。首帧提示词中的每件道具只输出 `state_start`（未填写时回退 `state`），不会把描述整段变化的 `state` 写进静态首帧；`at_start=false` 的道具不会出现在首帧。首帧始终锁定本段 `start_state` 与本段环境：连续边界可附带上一段 `end_state` 作为边界核对锚点；`time_jump` / `scene_cut` 切镜边界不得把旧环境、旧人物锚点或只属于上一段的道具锚点拼入首帧，只输出切镜后的当前首帧提示与本段起点。
- **尾帧提示词**只包含片尾仍在画内的人物（`exit.type=stays_in_frame`）以及 `at_end=true` 的道具；对 `exiting` / `entering_exiting` 的人物会写明“本段内已退场，尾帧不要出现”。尾帧提示词中的每件道具只输出 `state_end`（未填写时回退 `state`）；`at_end=false` 的道具不会出现在尾帧。
- 连续边界下，尾帧提示词会附带下一段起始状态（必须逐字等于 `handoff.next_start_state`）；切镜边界下改为“切镜说明”，提醒尾帧只锁定本段结束状态，不要强行画下一段场景。
- 首帧/尾帧/延长提示词同样受 `prompt_char_budget` 约束，同样遵守“身份、道具状态与首尾状态不可截断”的安全截断规则。
- 能力开关只改变提示词包结构与素材准备流程，不增强或保证模型能力；首帧/参考图的收益属于流程设计假设，需要使用者以自己的真实生成结果验证。

## 4. 降级路径（按实际能力调整）

当你发现某项能力实际不可用，按下面路径降级；每次改完 `project.json` 后运行 `validate` → `prompts`，并重新对照受影响的边界。

### 路径 A：`first_last_frame` → `first_frame`

1. `muse.workflow_mode` 改为 `first_frame`。
2. `muse.capabilities.first_last_frame` 改为 `false`（`first_frame` 保持 `true`）。
3. 重新 `prompts`：`last_frame_prompt` 不再生成，但每段视频提示词仍逐字包含 `end_state` 与 `上一段结束状态`。
4. 交接方式改为：生成第 1 段后截取（或按下一段 `first_frame_prompt` 生成）下一段首帧图，确保它与上一段 `end_state` 一致；不再依赖尾帧图。

### 路径 B：`first_frame` → `text_only`

1. `workflow_mode` 改为 `text_only`；将未确认的首帧/首尾帧/参考图/延长能力改为 `false`。
2. 重新 `prompts`，提示词包只保留完整文本提示词。
3. 流程上仍需在每段生成后暂停，人工/视觉模型比对首帧与 `start_state`、末帧与 `end_state`；边界检查不能省。

### 路径 C：`extend` → `text_only`（或 `first_frame`）

1. 如果延长功能不可用，不要假装它存在：把 `workflow_mode` 改为实际可用的模式并把 `extend` 设为 `false`。
2. 用普通逐段方式重新编译提示词；`extend_prompt` 不再生成，`start_state` / `上一段结束状态` 仍确保文本连续。
3. 若你只是**不想**用延长但界面有该能力，保留 `extend: true`、把 `workflow_mode` 改为 `text_only` 或 `first_frame` 也可（能力开关允许比当前模式更多）。

### 路径 D：参考图不可用

把 `capabilities.reference_image` 设为 `false`；`prompts` 不再生成参考图挂载清单。人物/环境/道具锁定完全依赖逐字复用的文本锚点，QA 时更要严格比对脸型、发型、服装与道具。

### 路径 E：预算调低

1. 把 `muse.prompt_char_budget` 改为你界面实际可输入的长度（不少于 100）。
2. 运行 `prompts`：
   - 如果只是移除了“本段声音/本段镜头/声音锁定/镜头锁定/画面风格”，属于安全截断，可接受（查看 `warnings` 与 `truncated_sections`）。
   - 如果退出码为 3（受保护核心超预算），不要硬删身份与首尾状态；应精简 `identity_block` / `costume_block` / 负面约束，或把全片锁定内容改写得更紧凑后重新校验并重生成所有受影响片段。
3. 不要通过降低 `negative_char_budget` 来“减少”负面约束——它只是预算提示，不会自动截断。

## 5. 配置自检与能力实测

```bash
python scripts/muse_long_video.py validate path/to/project.json
python scripts/muse_long_video.py prompts path/to/project.json --out path/to/prompts
```

- `validate` 会报 `muse.capabilities.<key>` 缺少/类型错误、`workflow_mode` 与能力不匹配、`max_clip_sec > 10`、`aspect_ratios` 不含项目画幅、预算过低等问题。
- `prompts.json` 的 `mode_assets` 可用来确认当前模式实际生成了哪些提示词；`warnings` 里会说明截断与预算情况。
- **先在界面上实测，再填能力开关**：按 `assets/capability-audit.template.md` 在你自己的账号与界面上逐项记录能力与限制（账号/套餐/界面入口可脱敏、测试日期、文生/首帧/首尾帧/参考图/延长是否可用、单次最大时长、可用画幅、提示词输入字符限制、测试方法、实际结果、对应写入 `project.json` 的 `muse` 字段）。未测项保持“未测”，写入 `project.json` 时未测或不可用按 `false` 处理，**只有亲测可用才填 `true`**；`muse.max_clip_sec` 也不得超过本工具设计上限 10 秒。**实测数据由创作者填写，仓库不预填**，`assets/capability-audit.template.md` 只是空白记录表。
- **用小故事试跑**：能力实测后，按 `assets/trial-run-record.template.md` 用 2–3 段小故事做端到端试跑，逐段/逐边界记录是否通过、重生成次数、遇到的限制、素材证据路径与边界并排对照，再决定是否展开正式长片。试跑记录同样**由创作者填写，仓库不预填**，示例 `examples/60s-rain-tea-house/qa-log.json` 是演示记录，不能充当你的实测证据。
