# 参与贡献

欢迎改进 `muse-long-video`。本项目面向希望把多个短片拼成连续长视频的创作者与 Agent（单段上限由项目 JSON 的 `project.clip_limit_sec` 与 `muse.max_clip_sec` 声明，工具不设固定秒数上限；实际生成器单次时长与能力请以你自己的界面实测为准；本仓库未核实 MuseAI 时长能力），重点是**可执行的连续性工作流**，不是泛泛的提示词合集。

## 开发环境

- Python 3.10+（只用标准库，不引入第三方依赖）。
- 所有文本文件使用 UTF-8（无 BOM），换行使用 LF（`.editorconfig` 未强制，提交前请检查）。
- 不需要安装任何包；在仓库根目录直接运行命令即可。

## 运行测试与示例校验

```bash
python -m unittest discover -s tests -v

python scripts/muse_long_video.py validate examples/60s-rain-tea-house/project.json
python scripts/muse_long_video.py prompts examples/60s-rain-tea-house/project.json --out examples/60s-rain-tea-house/prompts --check
python scripts/muse_long_video.py qa-check examples/60s-rain-tea-house/project.json examples/60s-rain-tea-house/qa-log.json
```

`tests/test_muse_long_video.py` 会检查：

- 脚本成功与失败路径（init / validate / prompts / qa-init / qa-check 与退出码）；
- 示例提示词包是否与当前 `project.json` 的编译结果逐字一致（修改项目或脚本后记得重新生成并提交 `prompts.md` / `prompts.json`）；
- 示例 QA 日志、修复示例 before/after 状态；
- 必填仓库文件、SKILL.md frontmatter、全部文本文件为 UTF-8 无 BOM、无未完成标记。

## 修改规则

### 修改 `project.json` 结构或校验规则

1. 先更新 `references/` 中对应文档与 `assets/project.template.json`。
2. 同步更新 `scripts/muse_skill/validate.py`。
3. 更新 `examples/60s-rain-tea-house/project.json`（如涉及），并重新生成 `prompts/` 与 `qa-log.json`、`qa-checklist.md` 及修复示例。
4. 在 `tests/test_muse_long_video.py` 中补充成功与失败用例。
5. 不破坏 `schema_version: "1.0"` 的兼容性；不兼容改动应提升版本并说明迁移方式。

### 修改 QA 检查项

`assets/qa-log.template.json` 的检查项必须与 `scripts/muse_skill/common.py` 中 `CLIP_CHECK_KEYS` / `BOUNDARY_CHECK_KEYS` / `FINAL_BOOL_KEYS` 保持一致，并同步更新 `scripts/muse_skill/qa.py` 的标签、`references/qa-and-repair.md` 与示例 QA 日志。测试会直接校对这一点。

### 修改提示词编译

- 保留安全截断原则：**受保护核心（身份锚点、人物进出画、上一段结束状态、本段起始/结束状态、边界交接、动作节拍、负面约束）永不删除、永不改写**；弹性段落只能整段移除。
- 保持输出确定性：不要写入时间戳、随机数或本机绝对路径，确保 `prompts --check` 与 CI 可复现。
- 更新 `references/muse-prompt-formula.md`、重新生成示例提示词包，并更新测试。

### 修改能力模式

- 不假设、不编造 MuseAI 的按钮、API 或参数名；能力仅通过 `muse.capabilities` 与 `muse.workflow_mode` 声明。
- 新能力必须同时更新：`common.py` 常量与校验、`prompts.py` 产出、`validate.py` 校验、`references/capabilities.md` 与测试。

### 文档与 reference

- 中文为主，命令与字段名保持英文原样；说明要可直接执行（给出命令、字段名、预期输出）。
- 不写虚构的远程地址、徽章、链接、参数名或“已实测”结论。
- 单段上限只能表述为由项目 JSON 的 `project.clip_limit_sec` 与 `muse.max_clip_sec` 声明，并提示实际生成器单次时长与能力以用户界面实测为准；不要写成 MuseAI 产品事实或固定秒数上限。
- 示例中的 QA `pass` 记录必须明确标注为演示数据，不代表真实 MuseAI 渲染质检结论；不得伪造真实视频路径、复核者或实测证据。

## 提交前检查清单

- [ ] `python -m unittest discover -s tests -v` 全部通过。
- [ ] 示例 `validate`、`prompts --check`、`qa-check`（主示例 0；修复示例 before=4、after=0）结果符合预期。
- [ ] 没有未完成标记或占位符；所有文本为 UTF-8 无 BOM。
- [ ] 没有引入第三方依赖，脚本保持 Python 3.10 兼容。
- [ ] 若改了示例项目，已重新生成对应的提示词包、QA 日志、检查清单与修复示例文件。

## 报告问题

提交 issue 或 PR 时，请附上：`python --version`、复现命令、完整的 stderr/stdout 输出、脱敏后的 `project.json`（或最小复现 JSON）。不要提交 MuseAI 账号信息、Cookie 或令牌。
