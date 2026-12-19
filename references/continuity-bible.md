# 连续性圣经（Continuity Bible）

> 何时读：开始写 `project.json`、新增/修改人物、服装、环境、道具、风格、镜头或声音锚点时。目标是把“漂移”在生成前消灭，而不是靠后期补救。

## 1. 为什么需要它

本 Skill 的单段上限由项目 JSON 的 `project.clip_limit_sec` 与 `muse.max_clip_sec` 声明，长视频由多段拼接而成；实际生成器的单次时长上限由使用者在自己界面确认，本仓库不验证外部产品的时长能力。模型每一段都是重新生成，不会记得你上一段写了什么。唯一稳定的办法是：

1. 在 `series_bible.identity_anchors` 里把每个实体写成**固定、可逐字粘贴**的 `identity_block`；
2. 每一段提示词都从同一锚点**逐字复用**（`scripts/muse_long_video.py prompts` 自动完成）；
3. 同一个项目内绝不临时改写措辞——“齐肩黑直发”和“黑色中长发”在模型看来就是两个不同的人。

## 2. 锚点结构（与 `project.json` 对应）

`series_bible.identity_anchors` 包含 6 类锚点：

| 键 | 类型 | 作用 |
|---|---|---|
| `characters` | 以人物 ID 为键的对象 | 人物脸型、发型、服装、声音锁定 |
| `environments` | 以环境 ID 为键的对象 | 空间结构、光线、色调、天气、环境声锁定 |
| `props` | 以道具 ID 为键的对象 | 道具外观、材质、比例锁定（可为空对象） |
| `style` | 单个锚点 | 画面风格、色调、胶片质感 |
| `camera` | 单个锚点 | 镜头语法、焦段、机位与轴线 |
| `sound` | 单个锚点 | 环境声、音乐、音效基调 |

每个锚点都必须有：

- `display_name`：给创作者看的名字（如“林夏”）；
- `identity_block`：**逐字复用**的锁定句（至少 12 个字符）；
- `lock_fields`：按类型必填的锁定字段表；
- 人物额外必须有 `costume_block`（服装独立成块，至少 8 个字符），不要把服装只塞进 `identity_block`。

### 必填 `lock_fields`

| 锚点类型 | 必填字段 |
|---|---|
| 人物 `characters.<id>` | `face_shape`、`hairstyle`、`clothing`、`voice`（可另加 `body` 等） |
| 环境 `environments.<id>` | `location`、`lighting`、`palette`、`ambience`（可另加 `weather` 等） |
| 道具 `props.<id>` | `appearance`、`material`、`scale`（可另加 `position_rule` 等） |
| 风格 `style` | `look`、`palette`、`film_texture` |
| 镜头 `camera` | `grammar`、`lens`、`movement` |
| 声音 `sound` | `ambience`、`music`、`sfx` |

`lock_fields` 是给你自己和 Agent 核对用的结构化清单；提示词里逐字带入的是 `identity_block` / `costume_block`，所以两者必须一致，不能字段写“圆脸”、identity_block 写“鹅蛋脸”。

### 自动校验边界（人工复核清单）

`validate` 只确认所需字段存在且为字符串/布尔等类型、枚举与引用合法、需要逐字相等的状态句确实相等；它**不验证自由文本的语义一致性**：脚本不理解自然语言，不能判断人物或道具的状态描述是否与 `identity_block` / `costume_block`、`lock_fields` 或片段首尾状态在语义上相容。以下项目必须由作者 / Agent 逐项人工（文本）复核，不能把 `validate` 通过当成语义审查：

- [ ] `characters[].state_start` 与同一片段 `clip.start_state` 中对同一人物的描述一致；
- [ ] `characters[].state_end` 与同一片段 `clip.end_state` 中对同一人物的描述一致；
- [ ] `presence` / `entrance` / `exit` 的说明与人物在首帧、尾帧是否入画一致（`continuing`/`exiting` 首帧已在画内；`exiting`/`entering_exiting` 结束时不在画内）；
- [ ] `lock_fields` 的每个字段逐项对照 `identity_block` / `costume_block`，措辞不得互相矛盾；
- [ ] 道具 `props[].state_start` / `props[].state_end` 与片段首尾状态、`props[].state` 的可见事实一致；`at_start=false` / `at_end=false` 的画外道具只核对“不在首帧/尾帧画面中”，其 `state_start` / `state_end`（如有）只写“尚未入画/仍在画外”等与不在画面一致的计划文案，不当作画面事实；首/尾帧提示词与 `qa-checklist.md` 按同一口径只标“不在画面中”。未填写端点字段时确认回退到 `state` 不会把一整段的变化混进静态帧；
- [ ] 片段 `start_state` / `end_state` 与人物状态、道具状态、环境锚点之间没有自然语言矛盾。

## 3. 写法规则

一个合格的 `identity_block` 应当：

- 只写**画面可见、跨片段稳定**的事实：年龄感、脸型、五官、发型、发色、身体特征、眼镜/疤痕/痣等；
- 40–80 个汉字为宜，最多一两句；越短越省预算，越具体越不容易漂移；
- 不写动作、情绪变化、相对位置（这些属于 `start_state` / `action_beats` / `end_state`）；
- 不使用“大约”“可能”“有点像”等模糊词；
- 同一实体只写一句，不要写成多段。

`costume_block` 应当独立描述**从第一段到结尾都穿在身上的服装**：上衣/外套、内搭、裤子/裙子、鞋、固定配饰与包。若剧情需要换装，必须把它当作新的连续性事件：显式写时间跳转并根据能力重生成之后所有片段，而不是让模型在某一段悄悄换掉。

### 好例子

```json
{
  "display_name": "林夏",
  "identity_block": "林夏：26岁东亚女性，鹅蛋脸，杏眼，齐肩黑色直发中分，左耳一颗小痣，神情沉静。",
  "costume_block": "林夏服装：月白色立领棉麻盘扣上衣，袖口挽起两折，深青色棉布长裙，米色布围裙。",
  "lock_fields": {
    "face_shape": "鹅蛋脸、杏眼、左耳一颗小痣",
    "hairstyle": "齐肩黑色直发，中分",
    "clothing": "月白立领盘扣棉麻上衣、袖口挽起两折、深青棉布长裙、米色布围裙",
    "voice": "低沉柔和的女中音"
  }
}
```

### 不合格写法

| 问题写法 | 问题 | 改法 |
|---|---|---|
| `"identity_block": "女主"` | 太短、无法锁定；校验会报至少 12 字符 | 写脸型/发型/服装等可见事实 |
| `"identity_block": "一个漂亮女孩，穿得很文艺"` | 抽象、无信息量 | 具体到年龄感、脸型、发型、服装 |
| `"identity_block": "林夏微笑着把杯子放下"` | 混入动作，下一段没有这个动作就漂移 | 动作写进 `action_beats`，锚点只写静态特征 |
| 同一人有时写“齐肩黑直发”，有时写“黑色中长发” | 同义改写等于换设定 | 全文只保留一个措辞 |
| 服装没有 `costume_block` | 校验报错，且服装最容易在段间变化 | 单独写服装块并逐字复用 |

## 4. 环境、道具、风格、镜头、声音

- **环境**：写清可辨认的建筑/家具锚点（例如“门口两盏暖黄纸灯笼、原木长桌、青砖地”）、主光方向与色调、窗外天气。环境状态如果会随剧情变化（如雨势转小），把它写进特定片段的 `end_state`，而不是修改锚点。
- **道具**：写清外观、材质与比例（例如“白瓷薄胎，杯沿一圈细青线”）。位置和状态放在每段 `props[].state`：它是该片段的全过程摘要，会被逐字写入视频提示词。用 `at_start` / `at_end`（缺省均为 `true`）标明该道具在片头/片尾是否在画面中。可选字段 `state_start` / `state_end` 分别描述首帧、尾帧时间点的道具状态（填写时必须是非空字符串）：首帧提示词只输出 `state_start`，尾帧提示词只输出 `state_end`，不会把全过程 `state` 写进静态帧。未填写时向后兼容回退为 `state`；若 `state` 描述了明显的时序变化（如“先撕开、随后平放”），应为该段补上 `state_start` / `state_end`——脚本不做中文语义判别，不会猜哪一句是先后状态。`at_start=false` / `at_end=false` 表示该道具不在首帧/尾帧画面中：对应静态帧提示词不包含它，`qa-checklist.md` 也只标“不在首帧/尾帧画面中”，不会把 `state_start` / `state_end` 或 `state` 当作该帧的画面事实；若仍填写该端点的 `state_start` / `state_end`，必须写成“尚未入画/仍在画外”等与不在画面一致的计划文案，或省略该字段。首/尾帧提示词与检查清单按同一口径判断道具是否在场。
- **风格**：写画风、色调、颗粒、景深与画幅；不要写具体某个导演名代替画面描述。
- **镜头**：写景别语法、机位高度、焦段与轴线规则（例如“林夏居画面右侧、周屿居画面左侧，不越轴”）。每段具体景别/运镜放在 `clips[].camera`。
- **声音**：写环境声、音乐基调、主要音效与是否有对白。每段具体声音放在 `clips[].sound`。

## 5. 逐字复用与修改纪律

1. 锚点写好后，先运行 `validate`，再运行 `prompts`；检查 `prompts.json` 中每一段都包含原文。
2. 不要在单段提示词里手改锚点措辞；要改就改 `project.json` 的锚点，再重新 `prompts`，并重生成所有使用了该锚点的片段。
3. 若必须修改主角 `identity_block`，受影响的是整条片，而不是一段；这是唯一需要“整条重来”的情形，应在 `repair_history` 中写明。
4. 全局负面约束写在 `series_bible.negative_constraints`，片段特殊负面约束写在 `clips[].negative`；两者都会逐字并入每段提示词的“负面约束”段落。
5. 连续性圣经不是文学设定集：只写能影响画面的信息，避免无关背景故事挤占提示词预算。
