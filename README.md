# muse-consistency

> 让 MUSE 这类「一次只能出 5–10 秒单镜头」的模型，生成多段视频时**角色不换脸、衣服不换样、场景不跳变**。

**状态**：项目骨架（v0.0.1），功能待实现。

---

## 问题是什么

MUSE 一类网页式视频生成器有两个硬边界：

- 一次只出 **5 秒或 10 秒**，片内不能切镜（[muse-video.co](https://muse-video.co/ai-cinematic-video-generator)）
- **同一个角色在不同片段里长得不一样**——官方文档也这么写

于是做 30 秒以上的片子时，你会看到：脸型变了、衣服细节丢了、背景换了季节。

根因不复杂：**模型每次只看到 10 秒的上下文，它不知道「这个角色是谁」，也不知道上一段干了什么。**

## 打算怎么解

按投入从小到大，分三层（前两层不需要改模型、不需要训练）：

1. **提示词与流程层** —— 角色圣经（固定档案）+ 固定 seed + 首帧图生视频 + **末帧续接**（上一段最后一帧当下一段首帧）+ 分镜表
2. **参考图条件层** —— 能传参考图时用 IP-Adapter / 角色 LoRA（需自建 ComfyUI 后端）
3. **闭环校验层** —— 抽帧算人脸/CLIP 相似度，不达标就重生成该段

同类研究已存在，本项目不声称提出新方法，只做**工程化封装**：[MUSE (arXiv 2602.03028)](https://export.arxiv.org/abs/2602.03028)。

## 计划中的形态

```
muse-consistency/
├── SKILL.md              # 给 agent 用：何时触发、怎么调用
├── scripts/
│   ├── build_shots.py    # 剧本 → 分镜 JSON（每段 prompt 注入角色圣经）
│   ├── chain_last_frame.py  # 末帧抽取 → 下一段首帧
│   └── check_drift.py    # 抽帧 + 相似度打分 → 漂移报告
├── prompts/              # 角色圣经、分镜表模板
└── examples/             # 一个可复现的 demo
```

## 路线图

- [ ] v0.1 角色圣经 + 分镜模板（纯提示词，零依赖）
- [ ] v0.2 末帧续接脚本（ffmpeg）
- [ ] v0.3 漂移检测报告（给出「第 3 段脸相似度 0.62」这类数字）
- [ ] v0.4 接本地后端（可选）

## 做不到什么（先说清楚）

- 不能突破模型本身的 10 秒上限，只能让**段与段之间衔接得上**
- 特写镜头、大幅转头、快速动作下，一致性会明显下降
- 网页版 MUSE 如果不提供参考图或 API，本项目只能做到「生成好待粘贴的提示词」，无法端到端自动化

## 依赖

- Python 3.10+
- ffmpeg（v0.2 起）
- 可选：`face-recognition` / `open-clip-torch`（v0.3 起）

## 许可证

MIT，见 [LICENSE](LICENSE)。

## 致谢

方法层面参考 MUSE（Closed-Loop Story-State Orchestration for Long-Form Audio-Visual Storytelling）。
