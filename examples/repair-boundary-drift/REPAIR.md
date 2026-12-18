# 修复示例：边界 `c03->c04` 漂移后只重生成 c04

本目录演示：在生成 `c04` 后发现它与 `c03` 结尾接不上，如何**定位问题、只重新编译并重生成 `c04`**、复检相邻边界，以及 `qa-check` 从 `final_ready: false`（退出码 4）变为 `final_ready: true`（退出码 0）。

> 本目录的 QA 日志是与 `examples/60s-rain-tea-house/` 配套的演示用验收记录，用一个假设的失败/修复过程展示校验流程，不代表真实 MuseAI 渲染画面的质检结论。

## 1. 发现的问题（before）

`c04` 第一次生成后，把 **c03 末帧**与 **c04 首帧**并排检查，发现：

- c03 结束状态（`c03.end_state`，也是 `c04.start_state`）：
  「林夏坐在原木长桌右侧，右手悬在牛皮纸旧信封封口上方低头凝视，周屿坐在长桌左侧双手放在桌面，白瓷茶盏在她面前，紫砂茶壶在桌面中央偏后，红油纸伞靠在门边木桶旁，窗外细雨。」（见 `examples/60s-rain-tea-house/project.json`）
- 实际 c04 首帧：周屿站在门边、红油纸伞在手里；林夏已经拿着拆开的信封和旧照片。

对照 `qa-checklist.md`：

| 检查项 | 结果 | 依据 |
|---|---|---|
| c04 `start_state` | fail | 首帧与 c04 `start_state` 不一致 |
| c04 `props` | fail | 旧信封已拆开，且不在桌面封口朝上的状态 |
| 边界 `c03->c04` `end_matches_next_start` | fail | 周屿位置、信封状态都与 c03 末帧不同 |
| 边界 `c03->c04` `character_presence` | fail | 周屿从坐姿变成站在门边 |
| 边界 `c03->c04` `props` | fail | 信封状态跳变 |
| 边界 `c03->c04` `motion_eyeline_direction` | fail | 没有延续 `action_match` 的“右手向下捏住封口并沿封口线向右撕开” |

其余检查项（脸型/服装/环境等）为 pass。

## 2. 根因定位

- 查看 `examples/60s-rain-tea-house/prompts/prompts.json` 中 `c04` 的 `full_prompt`：已包含 `【上一段结束状态（逐字复用）】`、`【本段起始状态（逐字复用）】` 与 `【承接上一段】`（`action_match`，motion_vector 指向“先捏住封口再向右撕开”）。
- 结论：`project.json` 本身没有错；问题出在 **第一次生成 c04 时用了旧版/转述提示词或没有使用 `prompts.md` 中 c04 的完整提示词**，导致跳过了“从封口朝上的桌面状态开始”的边界锁定。
- 因此不需要修改 `project.json`，也不需要重生成 c01–c03、c05–c06。

QA 日志 `qa-log-before.json` 中把 `c04` 标为 `status=fail`、`decision=regenerate`，边界 `c03->c04` 标为 `status=fail`、`decision=repair_boundary`；`c05`、`c06` 与边界 `c04->c05`、`c05->c06` 保持 `pending`（先通过再下一段）。

## 3. 修复动作

```bash
# 1) 确认项目与提示词包是一致的
python scripts/muse_long_video.py validate examples/60s-rain-tea-house/project.json
python scripts/muse_long_video.py prompts examples/60s-rain-tea-house/project.json --out examples/60s-rain-tea-house/prompts --check

# 2) 只取 c04 的提示词重生成 c04（首尾帧模式：先用首帧图提示词准备首帧，再粘贴“视频提示词（可直接粘贴）”，可选尾帧图提示词）
#    可直接使用本目录的 c04-repair-prompt.md（内容与 prompts/prompts.md 的 c04 完全一致）
```

- c01–c03、c05–c06 的视频保持不变。
- 重生成 c04 后，把 **c03 末帧 vs 新 c04 首帧**、**新 c04 末帧 vs c05 首帧**重新并排检查。
- 更新 `qa-log.json`：c04 与边界 c03->c04 复检通过；因为 c04 变了，边界 c04->c05 与 c05 的起始必须重新确认，c05/c06 与后续边界在确认后才改为 `pass`、`keep`。
- 在 `repair_history` 记录根因与动作（见 `qa-log-after.json`）。

## 4. 结果（after）

- `qa-log-before.json`：合法但 `final_ready: false`（预期退出码 4）——片段 3/6、边界 2/5；未就绪原因列出 c04、c05、c06、边界 c03->c04、c04->c05、c05->c06 与成片检查。
- `qa-log-after.json`：全部片段与边界 `pass` + `decision=keep`，成片检查四项全 `true` 且 `status=pass`，`final_ready: true`（退出码 0）。
- 实际输出存档：`qa-check-before.txt`、`qa-check-after.txt`。

复现命令：

```bash
python scripts/muse_long_video.py qa-check examples/60s-rain-tea-house/project.json examples/repair-boundary-drift/qa-log-before.json
# 预期：final_ready: false，退出码 4

python scripts/muse_long_video.py qa-check examples/60s-rain-tea-house/project.json examples/repair-boundary-drift/qa-log-after.json
# 预期：final_ready: true，退出码 0
```

## 5. 从这个示例学到的规则

1. 发现边界漂移时，先确认 `project.json` 的状态与 handoff 是否本来就写对了，再判断是提示词使用问题还是项目配置问题。
2. 优先只重新编译/重生成问题片段；不要因为一个边界失败就整条重来。
3. c04 重生成后，**它后面的边界 c04->c05 也必须重新检查**，不能沿用旧结论。
4. 修复历史写入 `repair_history`，方便复盘与团队协作。
5. 任何片段/边界没有全部通过并 `keep` 时，`qa-check` 不会给出 `final_ready: true`。
