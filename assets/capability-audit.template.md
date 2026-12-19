# 能力与时长实测表（空白模板）

> 用途：在你自己账号的 MuseAI 界面上逐项实测生成能力与限制，并把结论对应写入 `project.json` 的 `muse` 字段。
> 填写原则：**未测试的项写“未测”**；写入 `project.json` 时，未测或不可用的能力开关按 `false` 处理，**只有亲测可用的能力才填 `true`**。
> 本模板是空白记录表：实测数据由创作者填写，仓库不预填任何结果，也不代表对 MuseAI 界面、按钮、参数名或时长的断言。请按你界面的实际名称与结果填写，不要照抄示例项目 `examples/` 的声明。
> 本工具的单段上限由项目 JSON 的 `project.clip_limit_sec` 与 `muse.max_clip_sec` 声明（工具不设固定秒数上限）；当前界面实际单次最大时长请在本表如实实测记录，不要填写推测值。

## 1. 实测环境（可脱敏）

| 项目 | 记录 |
|---|---|
| 账号（可脱敏，如昵称/尾号） |  |
| 套餐 / 订阅层级（按界面可见内容填写） |  |
| 界面入口（页面或功能区名称，按实际界面填写） |  |
| 客户端 / 浏览器与版本 |  |
| 测试日期 |  |
| 复核者 |  |

## 2. 能力开关实测

| 能力 | 是否可用（可用 / 不可用 / 未测） | 测试方法（输入了什么、点了哪里） | 实际结果（界面反馈与生成物） | 对应写入 `project.json` 的 `muse` 字段 |
|---|---|---|---|---|
| 文生视频 | 未测 |  |  | `muse.capabilities.text_to_video` |
| 首帧图生视频 | 未测 |  |  | `muse.capabilities.first_frame` |
| 首尾帧图生视频 | 未测 |  |  | `muse.capabilities.first_last_frame` |
| 参考图 | 未测 |  |  | `muse.capabilities.reference_image` |
| 视频延长 | 未测 |  |  | `muse.capabilities.extend` |

填写说明：

- “可用”必须对应上方“测试方法”和“实际结果”都已记录的真实操作；只有亲测可用，才把对应 `muse.capabilities` 开关填 `true`。
- “不可用”或“未测”一律按 `false` 写入 `project.json`；`workflow_mode` 所需的能力为 `false` 时，`validate` 会拒绝该模式，请先降级模式或改用已验证可用的能力（见 `references/capabilities.md`）。

## 3. 界面限制实测

| 项目 | 实测记录（未测写“未测”） | 对应配置 |
|---|---|---|
| 单次最大时长 | 未测 | `muse.max_clip_sec`（按本表实测结果填写，工具不设固定秒数上限） |
| 可用画幅 | 未测 | `muse.aspect_ratios`、`project.aspect_ratio` |
| 提示词输入字符限制 | 未测 | `muse.prompt_char_budget` |
| 负面约束输入字符限制（若界面单独限制） | 未测 | `muse.negative_char_budget` |
| 其他限制（时长档位、队列、水印、审核等） | 未测 | `muse.notes` |

## 4. 逐项测试方法记录

- 文生视频：测试日期 ___；界面入口 ___；输入提示词 ___；期望结果 ___；实际结果 ___。
- 首帧图生视频：测试日期 ___；界面入口 ___；上传的首帧图 ___；输入提示词 ___；实际结果 ___。
- 首尾帧图生视频：测试日期 ___；界面入口 ___；首帧图 ___；尾帧图 ___；输入提示词 ___；实际结果 ___。
- 参考图：测试日期 ___；界面入口 ___；挂载的参考图类型与数量 ___；实际结果 ___。
- 视频延长：测试日期 ___；界面入口 ___；被延长的基础视频 ___；延长时长 ___；实际结果 ___。
- 时长 / 画幅 / 字符限制：测试日期 ___；逐项输入到界面报错或上限的实测值 ___；界面提示原文（可摘录）___。

## 5. 写入 `project.json` 前的自检

- [ ] 每个准备写成 `true` 的能力开关，都能在本表“可用”行追溯到测试方法、实际结果与测试日期。
- [ ] 所有未测或不可用的能力开关按 `false` 填写，没有凭猜测填 `true`。
- [ ] `muse.workflow_mode` 所需能力已经亲测可用。
- [ ] `muse.max_clip_sec`、`muse.aspect_ratios`、`muse.prompt_char_budget`、`muse.negative_char_budget` 来自本表实测，且 `muse.max_clip_sec` 为正数并 `≥ project.clip_limit_sec`。
- [ ] `muse.notes` 写明了测试日期与账号/入口摘要（可脱敏）。
- [ ] 如界面能力与示例不同，已按 `references/capabilities.md` 选择降级路径并重新 `validate` → `prompts`。
