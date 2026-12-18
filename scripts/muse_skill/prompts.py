"""把 project.json 编译为逐段可直接粘贴的 MuseAI 提示词包（Markdown + JSON）。

保护核心（永不截断）：角色 identity_block / costume_block、环境 identity_block、
道具 identity_block 与每件道具的本段状态（props[].state）、人物进出画说明、
上一段结束状态、本段起始/结束状态、边界交接说明、负面约束。
弹性段落（超预算时按优先级整段移除）：本段声音 → 本段镜头 → 声音锁定 → 镜头锁定 → 画面风格锁定。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .common import (
    CUT_MODES,
    SCHEMA_VERSION,
    TRANSITION_MODES,
    WORKFLOW_MODE_LABELS,
    fmt_num,
)


@dataclass
class Section:
    key: str
    label: str
    body: str
    tier: str = "core"  # core | flex
    drop_order: int = 0  # 数值越大越先被安全截断


@dataclass
class FittedPrompt:
    full: str
    text: str
    truncated: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    over_core: bool = False


def _trim_end(text: str) -> str:
    """去掉句尾标点，便于统一拼接句子；只用于非 identity_block 的描述字段。"""
    return text.rstrip("。；;，, ")


def _render(sections: list[Section]) -> str:
    return "\n".join(f"【{s.label}】{s.body}" for s in sections)


def _fit_prompt(sections: list[Section], budget: int, context: str) -> FittedPrompt:
    full_text = _render(sections)
    full_len = len(full_text)
    if full_len <= budget:
        return FittedPrompt(full_text, full_text)

    kept = list(sections)
    removed_labels: list[str] = []
    flex = sorted((s for s in sections if s.tier == "flex"), key=lambda s: s.drop_order, reverse=True)
    for section in flex:
        if len(_render(kept)) <= budget:
            break
        kept = [s for s in kept if s.key != section.key]
        removed_labels.append(section.label)

    text = _render(kept)
    warnings: list[str] = []
    over_core = False
    if removed_labels:
        warnings.append(
            f"{context}超出字符预算 {full_len}>{budget}，已安全截断移除：{'、'.join(removed_labels)}；"
            "人物/服装/环境/道具身份锚点、每件道具的本段状态、人物进出画、首尾状态、边界交接与负面约束全部保留。"
        )
    if len(text) > budget:
        over_core = True
        core_only = [s for s in sections if s.tier == "core"]
        text = _render(core_only)
        warnings.append(
            f"{context}受保护核心共 {len(text)} 字符，仍超过预算 {budget}；核心内容未截断"
            "（不能丢失身份、道具状态与首尾状态锁定），请提高 muse.prompt_char_budget 或精简 identity_block。"
        )
    return FittedPrompt(full_text, text, removed_labels, warnings, over_core)


def collect_negatives(project: dict[str, Any], clip: dict[str, Any]) -> str:
    items: list[str] = []
    for item in project["series_bible"].get("negative_constraints", []):
        items.append(_trim_end(item.strip()))
    for item in clip.get("negative", []):
        items.append(_trim_end(item.strip()))
    deduped: list[str] = []
    for item in items:
        if item and item not in deduped:
            deduped.append(item)
    return "；".join(deduped)


def _video_sections(project: dict[str, Any], idx: int, extend: bool = False) -> list[Section]:
    clips = project["clips"]
    clip = clips[idx]
    anchors = project["series_bible"]["identity_anchors"]
    aspect = project["project"]["aspect_ratio"]
    total = len(clips)
    sections: list[Section] = []

    if extend and idx > 0:
        task_body = (
            f"延长段：在上一段视频结尾的基础上继续生成第 {idx + 1}/{total} 段（{clip['id']}），"
            f"时长 {fmt_num(clip['duration_sec'])} 秒，画面比例 {aspect}；"
            "从上一段结束状态无缝续起，不要重新开场、不要改变人物服装与镜头轴线。"
        )
    elif extend:
        task_body = (
            f"连续长片基础段（第 1/{total} 段，{clip['id']}），时长 {fmt_num(clip['duration_sec'])} 秒，"
            f"画面比例 {aspect}；本段将作为后续延长的基础，结尾必须准确落在结束状态。"
        )
    else:
        task_body = (
            f"连续长片第 {idx + 1}/{total} 段（{clip['id']}），时长 {fmt_num(clip['duration_sec'])} 秒，"
            f"画面比例 {aspect}。"
        )
    sections.append(Section("task", "任务", task_body, "core"))

    style = anchors["style"]
    camera = anchors["camera"]
    sound = anchors["sound"]
    sections.append(Section("style", "画面风格（逐字复用）", style["identity_block"], "flex", 1))
    sections.append(Section("camera_anchor", "镜头锁定（逐字复用）", camera["identity_block"], "flex", 2))
    sections.append(Section("sound_anchor", "声音锁定（逐字复用）", sound["identity_block"], "flex", 3))

    for ch in clip["characters"]:
        anchor = anchors["characters"][ch["ref"]]
        sections.append(
            Section(
                f"char_{ch['ref']}",
                f"人物锁定·{anchor['display_name']}（逐字复用）",
                f"{anchor['identity_block']} {anchor['costume_block']}",
                "core",
            )
        )

    env = anchors["environments"][clip["environment"]]
    sections.append(Section("environment", "场景锁定（逐字复用）", env["identity_block"], "core"))

    for prop in clip.get("props", []):
        anchor = anchors["props"][prop["ref"]]
        sections.append(
            Section(
                f"prop_{prop['ref']}",
                f"道具锁定·{anchor['display_name']}（逐字复用）",
                f"{anchor['identity_block']} 本段状态：{_trim_end(prop['state'])}。",
                "core",
            )
        )

    cam = clip["camera"]
    sections.append(
        Section("clip_camera", "本段镜头", f"{cam['shot_size']}，{cam['angle']}，{cam['movement']}。", "flex", 4)
    )
    sections.append(Section("clip_sound", "本段声音", clip["sound"], "flex", 5))

    if idx > 0:
        prev = clips[idx - 1]
        prev_mode = prev["handoff"]["mode"]
        if prev_mode in CUT_MODES:
            prev_label = "上一段结束状态（切镜前，逐字复用）"
        else:
            prev_label = "上一段结束状态（逐字复用）"
        sections.append(Section("prev_end", prev_label, prev["end_state"], "core"))
        mode_info = TRANSITION_MODES[prev_mode]
        incoming = (
            f"边界模式：{mode_info['label']}（{prev_mode}）。{mode_info['instruction']} "
            f"上一段交接要点：{_trim_end(prev['handoff']['carry_over'])}；"
            f"运动/视线方向：{_trim_end(prev['handoff']['motion_vector'])}。"
        )
        sections.append(Section("incoming_handoff", "承接上一段", incoming, "core"))

    sections.append(Section("start_state", "本段起始状态（逐字复用）", clip["start_state"], "core"))
    beats = " ".join(f"{j + 1}. {beat}" for j, beat in enumerate(clip["action_beats"]))
    sections.append(Section("beats", "动作节拍", beats, "core"))

    blocking_lines: list[str] = []
    for ch in clip["characters"]:
        anchor = anchors["characters"][ch["ref"]]
        blocking_lines.append(
            f"{anchor['display_name']}（{ch['presence']}）：{_trim_end(ch['state_start'])} → {_trim_end(ch['state_end'])}；"
            f"入画说明：{_trim_end(ch['entrance']['note'])}；结束说明：{_trim_end(ch['exit']['note'])}。"
        )
    if blocking_lines:
        sections.append(Section("blocking", "人物进出画与状态", "\n".join(blocking_lines), "core"))
    else:
        sections.append(Section("blocking", "人物说明", clip["cast_note"], "core"))

    sections.append(Section("end_state", "本段结束状态（逐字复用）", clip["end_state"], "core"))

    handoff = clip["handoff"]
    if idx == total - 1:
        out_body = f"本段为全片结尾：{_trim_end(handoff['carry_over'])}；镜头收束：{_trim_end(handoff['motion_vector'])}。"
        sections.append(Section("outgoing_handoff", "收束", out_body, "core"))
    else:
        info = TRANSITION_MODES[handoff["mode"]]
        out_body = (
            f"边界模式：{info['label']}（{handoff['mode']}）。{info['instruction']} "
            f"交接要点：{_trim_end(handoff['carry_over'])}；运动/视线方向：{_trim_end(handoff['motion_vector'])}。"
        )
        sections.append(Section("outgoing_handoff", "本段结束后的衔接", out_body, "core"))

    sections.append(Section("negatives", "负面约束（不要出现）", collect_negatives(project, clip), "core"))
    return sections


def _frame_characters(clip: dict[str, Any], at_start: bool) -> list[dict[str, Any]]:
    result = []
    for ch in clip["characters"]:
        if at_start:
            # 片头已在画内：continuing / exiting
            if ch["presence"] in ("continuing", "exiting"):
                result.append(ch)
        else:
            # 片尾仍在画内：exit.type == stays_in_frame
            if ch["exit"]["type"] == "stays_in_frame":
                result.append(ch)
    return result


def _frame_props(clip: dict[str, Any], at_start: bool) -> list[dict[str, Any]]:
    key = "at_start" if at_start else "at_end"
    return [p for p in clip.get("props", []) if p.get(key, True) is True]


def _first_frame_sections(project: dict[str, Any], idx: int) -> list[Section]:
    clips = project["clips"]
    clip = clips[idx]
    anchors = project["series_bible"]["identity_anchors"]
    aspect = project["project"]["aspect_ratio"]
    total = len(clips)
    sections: list[Section] = [
        Section(
            "task",
            "任务",
            f"静态首帧画面，用于第 {idx + 1}/{total} 段（{clip['id']}）视频的起始帧；画面比例 {aspect}；不要生成连续动作。",
            "core",
        )
    ]
    sections.append(Section("style", "画面风格（逐字复用）", anchors["style"]["identity_block"], "flex", 1))

    start_chars = _frame_characters(clip, at_start=True)
    for ch in start_chars:
        anchor = anchors["characters"][ch["ref"]]
        sections.append(
            Section(
                f"char_{ch['ref']}",
                f"人物锁定·{anchor['display_name']}（逐字复用）",
                f"{anchor['identity_block']} {anchor['costume_block']}",
                "core",
            )
        )
    absent_names = []
    for ch in clip["characters"]:
        if ch not in start_chars:
            anchor = anchors["characters"][ch["ref"]]
            absent_names.append(f"{anchor['display_name']}（{_trim_end(ch['entrance']['note'])}）")
    if not clip["characters"]:
        sections.append(Section("frame_cast", "首帧人物说明", clip["cast_note"], "core"))
    elif absent_names:
        sections.append(
            Section(
                "frame_cast",
                "首帧人物提示",
                f"以下人物在本段开头尚未入画，首帧不要出现：{'；'.join(absent_names)}。",
                "core",
            )
        )

    env = anchors["environments"][clip["environment"]]
    sections.append(Section("environment", "场景锁定（逐字复用）", env["identity_block"], "core"))

    for prop in _frame_props(clip, at_start=True):
        anchor = anchors["props"][prop["ref"]]
        sections.append(
            Section(
                f"prop_{prop['ref']}",
                f"道具锁定·{anchor['display_name']}（逐字复用）",
                f"{anchor['identity_block']} 首帧状态：{_trim_end(prop.get('state_start', prop['state']))}。",
                "core",
            )
        )

    if idx > 0:
        prev = clips[idx - 1]
        prev_mode = prev["handoff"]["mode"]
        if prev_mode in CUT_MODES:
            label = TRANSITION_MODES[prev_mode]["label"]
            sections.append(
                Section(
                    "cut_first_frame",
                    "切镜首帧提示",
                    f"这是切镜后的当前首帧（{label} / {prev_mode}），不要画入切镜前场景；"
                    "只描绘本段起始状态、本段环境与当前段首帧道具。",
                    "core",
                )
            )
        else:
            sections.append(
                Section("prev_end", "上一段结束状态（逐字复用）", prev["end_state"], "core")
            )
    sections.append(Section("start_state", "本段起始状态（首帧逐字对应）", clip["start_state"], "core"))
    if start_chars:
        lines = []
        for ch in start_chars:
            anchor = anchors["characters"][ch["ref"]]
            lines.append(f"{anchor['display_name']}：{ch['state_start']}")
        sections.append(Section("char_states", "人物起始状态", "\n".join(lines), "core"))
    sections.append(Section("negatives", "负面约束（不要出现）", collect_negatives(project, clip), "core"))
    return sections


def _last_frame_sections(project: dict[str, Any], idx: int) -> list[Section]:
    clips = project["clips"]
    clip = clips[idx]
    anchors = project["series_bible"]["identity_anchors"]
    aspect = project["project"]["aspect_ratio"]
    total = len(clips)
    sections: list[Section] = [
        Section(
            "task",
            "任务",
            f"静态尾帧画面，用于第 {idx + 1}/{total} 段（{clip['id']}）视频的结束帧；画面比例 {aspect}；不要生成连续动作。",
            "core",
        )
    ]
    sections.append(Section("style", "画面风格（逐字复用）", anchors["style"]["identity_block"], "flex", 1))

    end_chars = _frame_characters(clip, at_start=False)
    for ch in end_chars:
        anchor = anchors["characters"][ch["ref"]]
        sections.append(
            Section(
                f"char_{ch['ref']}",
                f"人物锁定·{anchor['display_name']}（逐字复用）",
                f"{anchor['identity_block']} {anchor['costume_block']}",
                "core",
            )
        )
    absent_names = []
    for ch in clip["characters"]:
        if ch not in end_chars:
            anchor = anchors["characters"][ch["ref"]]
            absent_names.append(f"{anchor['display_name']}（退场说明：{_trim_end(ch['exit']['note'])}）")
    if not clip["characters"]:
        sections.append(Section("frame_cast", "尾帧人物说明", clip["cast_note"], "core"))
    elif absent_names:
        sections.append(
            Section(
                "frame_cast",
                "尾帧人物提示",
                f"以下人物在本段内已退场，尾帧不要出现：{'；'.join(absent_names)}。",
                "core",
            )
        )

    env = anchors["environments"][clip["environment"]]
    sections.append(Section("environment", "场景锁定（逐字复用）", env["identity_block"], "core"))

    for prop in _frame_props(clip, at_start=False):
        anchor = anchors["props"][prop["ref"]]
        sections.append(
            Section(
                f"prop_{prop['ref']}",
                f"道具锁定·{anchor['display_name']}（逐字复用）",
                f"{anchor['identity_block']} 尾帧状态：{_trim_end(prop.get('state_end', prop['state']))}。",
                "core",
            )
        )

    sections.append(Section("end_state", "本段结束状态（尾帧逐字对应）", clip["end_state"], "core"))
    if end_chars:
        lines = []
        for ch in end_chars:
            anchor = anchors["characters"][ch["ref"]]
            lines.append(f"{anchor['display_name']}：{ch['state_end']}")
        sections.append(Section("char_states", "人物结束状态", "\n".join(lines), "core"))

    if idx < total - 1:
        handoff = clip["handoff"]
        if handoff["mode"] in CUT_MODES:
            info = TRANSITION_MODES[handoff["mode"]]
            sections.append(
                Section(
                    "cut_note",
                    "切镜说明",
                    f"本段与下一段之间是{info['label']}（{handoff['mode']}）；尾帧只锁定本段结束状态，"
                    "不要强行把下一段画面画进尾帧。",
                    "core",
                )
            )
        else:
            sections.append(
                Section(
                    "next_start",
                    "下一段起始状态（与尾帧一致，逐字复用）",
                    handoff["next_start_state"],
                    "core",
                )
            )

    sections.append(Section("negatives", "负面约束（不要出现）", collect_negatives(project, clip), "core"))
    return sections


def _aux_prompt(sections: list[Section], budget: int, context: str) -> dict[str, Any]:
    fitted = _fit_prompt(sections, budget, context)
    return {
        "full_prompt": fitted.full,
        "prompt": fitted.text,
        "prompt_chars": len(fitted.text),
        "full_chars": len(fitted.full),
        "truncated_sections": fitted.truncated,
        "warnings": fitted.warnings,
        "over_budget_core": fitted.over_core,
    }


def compile_prompts(project: dict[str, Any], budget_override: int | None = None) -> dict[str, Any]:
    """编译提示词包。调用前应先通过 validate_project。"""
    muse = project["muse"]
    mode = muse["workflow_mode"]
    caps = muse["capabilities"]
    budget = budget_override if budget_override is not None else muse["prompt_char_budget"]
    neg_budget = muse["negative_char_budget"]
    anchors = project["series_bible"]["identity_anchors"]
    clips = project["clips"]

    records: list[dict[str, Any]] = []
    any_over_core = False

    for idx, clip in enumerate(clips):
        fitted = _fit_prompt(_video_sections(project, idx, extend=False), budget, f"片段 {clip['id']} 视频提示词")
        negatives = collect_negatives(project, clip)
        warnings = list(fitted.warnings)
        negative_over = len(negatives) > neg_budget
        if negative_over:
            warnings.append(
                f"片段 {clip['id']} 负面约束共 {len(negatives)} 字符，超过 negative_char_budget {neg_budget}；"
                "负面约束未截断，建议精简。"
            )

        mode_assets: dict[str, Any] = {}
        if mode in ("first_frame", "first_last_frame"):
            mode_assets["first_frame_prompt"] = _aux_prompt(
                _first_frame_sections(project, idx), budget, f"片段 {clip['id']} 首帧图提示词"
            )
        if mode == "first_last_frame":
            mode_assets["last_frame_prompt"] = _aux_prompt(
                _last_frame_sections(project, idx), budget, f"片段 {clip['id']} 尾帧图提示词"
            )
        if mode == "extend":
            mode_assets["extend_prompt"] = _aux_prompt(
                _video_sections(project, idx, extend=True), budget, f"片段 {clip['id']} 延长段提示词"
            )
        if caps.get("reference_image") is True:
            refs: list[dict[str, str]] = []
            env = anchors["environments"][clip["environment"]]
            refs.append(
                {
                    "kind": "environment",
                    "id": clip["environment"],
                    "display_name": env["display_name"],
                    "note": "场景参考图：锁定空间结构、光线与色调",
                }
            )
            for ch in clip["characters"]:
                anchor = anchors["characters"][ch["ref"]]
                refs.append(
                    {
                        "kind": "character",
                        "id": ch["ref"],
                        "display_name": anchor["display_name"],
                        "note": "人物参考图：锁定脸型、发型与服装",
                    }
                )
            for prop in clip.get("props", []):
                anchor = anchors["props"][prop["ref"]]
                refs.append(
                    {
                        "kind": "prop",
                        "id": prop["ref"],
                        "display_name": anchor["display_name"],
                        "note": "道具参考图：锁定外观、材质与比例",
                    }
                )
            mode_assets["reference_images"] = refs

        for asset_name, asset in mode_assets.items():
            if isinstance(asset, dict):
                warnings.extend(asset.get("warnings", []))
                if asset.get("over_budget_core"):
                    any_over_core = True
        if fitted.over_core:
            any_over_core = True

        prev = clips[idx - 1] if idx > 0 else None
        incoming = None
        if prev is not None:
            pm = prev["handoff"]["mode"]
            incoming = {
                "from": prev["id"],
                "mode": pm,
                "label": TRANSITION_MODES[pm]["label"],
                "carry_over": prev["handoff"]["carry_over"],
                "motion_vector": prev["handoff"]["motion_vector"],
            }
        handoff = clip["handoff"]
        hmode = handoff["mode"]
        record = {
            "clip_id": clip["id"],
            "index": idx + 1,
            "title": clip["title"],
            "duration_sec": clip["duration_sec"],
            "workflow_mode": mode,
            "characters": [
                {
                    "id": ch["ref"],
                    "display_name": anchors["characters"][ch["ref"]]["display_name"],
                    "presence": ch["presence"],
                    "identity_block": anchors["characters"][ch["ref"]]["identity_block"],
                    "costume_block": anchors["characters"][ch["ref"]]["costume_block"],
                    "state_start": ch["state_start"],
                    "state_end": ch["state_end"],
                    "entrance_note": ch["entrance"]["note"],
                    "exit_note": ch["exit"]["note"],
                }
                for ch in clip["characters"]
            ],
            "environment": {
                "id": clip["environment"],
                "display_name": anchors["environments"][clip["environment"]]["display_name"],
                "identity_block": anchors["environments"][clip["environment"]]["identity_block"],
            },
            "props": [
                {
                    "id": prop["ref"],
                    "display_name": anchors["props"][prop["ref"]]["display_name"],
                    "identity_block": anchors["props"][prop["ref"]]["identity_block"],
                    "state": prop["state"],
                    "state_start": prop.get("state_start"),
                    "state_end": prop.get("state_end"),
                    "at_start": prop.get("at_start", True),
                    "at_end": prop.get("at_end", True),
                }
                for prop in clip.get("props", [])
            ],
            "start_state": clip["start_state"],
            "previous_end_state": prev["end_state"] if prev is not None else None,
            "end_state": clip["end_state"],
            "incoming_handoff": incoming,
            "handoff": {
                "to": handoff["to"],
                "mode": hmode,
                "label": TRANSITION_MODES[hmode]["label"],
                "carry_over": handoff["carry_over"],
                "motion_vector": handoff["motion_vector"],
                "next_start_state": handoff["next_start_state"],
            },
            "negative_prompt": negatives,
            "negative_chars": len(negatives),
            "negative_over_budget": negative_over,
            "full_prompt": fitted.full,
            "safe_prompt": fitted.text,
            "prompt_chars": len(fitted.text),
            "full_chars": len(fitted.full),
            "prompt_budget": budget,
            "within_budget": len(fitted.text) <= budget,
            "truncated_sections": fitted.truncated,
            "over_budget_core": fitted.over_core,
            "warnings": warnings,
            "mode_assets": mode_assets,
        }
        records.append(record)

    return {
        "schema_version": SCHEMA_VERSION,
        "generator": "muse-long-video prompts",
        "project_id": project["project"]["id"],
        "project_title": project["project"]["title"],
        "language": project["project"]["language"],
        "aspect_ratio": project["project"]["aspect_ratio"],
        "workflow_mode": mode,
        "workflow_mode_label": WORKFLOW_MODE_LABELS[mode],
        "capabilities": caps,
        "prompt_budget": budget,
        "negative_char_budget": neg_budget,
        "clip_count": len(clips),
        "over_budget_core": any_over_core,
        "warnings": [],
        "clips": records,
    }


def _fence(text: str) -> list[str]:
    return ["~~~text", text, "~~~", ""]


def render_prompts_markdown(pack: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("# MuseAI 连续性提示词包")
    lines.append("")
    lines.append(f"- 项目：{pack['project_title']}（`{pack['project_id']}`）")
    lines.append(f"- 工作流模式：{pack['workflow_mode_label']}（`{pack['workflow_mode']}`）")
    lines.append(f"- 画面比例：{pack['aspect_ratio']}")
    lines.append(
        f"- 片段数：{pack['clip_count']}；提示词字符预算：{pack['prompt_budget']}；"
        f"负面约束预算：{pack['negative_char_budget']}"
    )
    lines.append(f"- 受保护核心超出预算：{'是（请查看各片段警告）' if pack['over_budget_core'] else '否'}")
    lines.append("")
    lines.append(
        "> 使用方法：一次只生成一段。生成第 1 段后立刻检查该片段（8 项全 `pass` 且 `decision=keep`）才生成第 2 段；"
        "生成第 N 段后先检查第 N 段本身，再检查 N-1→N 边界（均 `pass` 且 `keep`）才生成第 N+1 段；"
        "全部片段与边界通过后再做成片拼接检查；中间阶段 `qa-check` 退出 4 是预期（尚未 final_ready），不是结构错误。"
        "每个 `text` 代码块都可直接粘贴到 MuseAI，其中的锁定段落由 `project.json` 逐字带入，请勿改写成同义句。"
    )
    lines.append("> 说明：本工具只做规划、提示词编译与 QA 记录校验，不调用 MuseAI API，也不保证模型输出；能力模式来自项目配置 `muse.capabilities`，请按自己界面实际能力填写。")
    lines.append("")
    lines.append("## 片段总览")
    lines.append("")
    lines.append("| # | 片段 ID | 标题 | 时长 | 边界模式 | 字符数 / 预算 | 状态 |")
    lines.append("|---|---|---|---|---|---|---|")
    for rec in pack["clips"]:
        mode_label = rec["handoff"]["label"] if rec["handoff"]["to"] is None else f"{rec['handoff']['label']} → {rec['handoff']['to']}"
        if rec["over_budget_core"]:
            state = "核心超预算，需调整"
        elif rec["truncated_sections"]:
            state = "已安全截断"
        else:
            state = "完整"
        lines.append(
            f"| {rec['index']} | `{rec['clip_id']}` | {rec['title']} | {fmt_num(rec['duration_sec'])} 秒 | "
            f"{mode_label} | {rec['prompt_chars']} / {rec['prompt_budget']} | {state} |"
        )
    lines.append("")

    for rec in pack["clips"]:
        lines.append(f"## 片段 {rec['index']}：{rec['clip_id']} · {rec['title']}")
        lines.append("")
        lines.append(f"- 时长：{fmt_num(rec['duration_sec'])} 秒")
        chars_txt = "、".join(f"{c['display_name']}（{c['presence']}）" for c in rec["characters"]) or "无人物"
        lines.append(f"- 人物：{chars_txt}")
        lines.append(f"- 环境：{rec['environment']['display_name']}")
        props_txt = "、".join(p["display_name"] for p in rec["props"]) or "无"
        lines.append(f"- 道具：{props_txt}")
        lines.append(
            f"- 提示词字符：{rec['prompt_chars']} / {rec['prompt_budget']}（完整版 {rec['full_chars']}）"
            f"；负面约束字符：{rec['negative_chars']} / {pack['negative_char_budget']}"
        )
        if rec["incoming_handoff"] is None:
            lines.append(f"- 本段边界：开场 → `{rec['handoff']['to']}`（{rec['handoff']['label']} / `{rec['handoff']['mode']}`）"
                         if rec["handoff"]["to"] is not None
                         else "- 本段边界：单段成片收束")
        elif rec["handoff"]["to"] is None:
            lines.append(
                f"- 本段边界：`{rec['incoming_handoff']['from']}` → 本段（{rec['incoming_handoff']['label']} / "
                f"`{rec['incoming_handoff']['mode']}`）；本段为全片结尾（finale）"
            )
        else:
            lines.append(
                f"- 本段边界：承接 `{rec['incoming_handoff']['from']}`（{rec['incoming_handoff']['label']}）；"
                f"交棒 `{rec['handoff']['to']}`（{rec['handoff']['label']} / `{rec['handoff']['mode']}`）"
            )
        for warning in rec["warnings"]:
            lines.append(f"- 警告：{warning}")
        lines.append("")

        assets = rec["mode_assets"]
        if "reference_images" in assets:
            lines.append("### 参考图挂载清单")
            lines.append("")
            for ref in assets["reference_images"]:
                kind_label = {"environment": "环境", "character": "人物", "prop": "道具"}.get(ref["kind"], ref["kind"])
                lines.append(f"- {kind_label}参考图：{ref['display_name']}（`{ref['id']}`）—— {ref['note']}")
            lines.append("")
            lines.append("> 按上述清单在你自己的 MuseAI 界面中挂载已经准备好的参考图；本工具不描述也不假设任何按钮或参数名。")
            lines.append("")

        for key, heading in (
            ("first_frame_prompt", "首帧图提示词（静态图，用作本段首帧）"),
            ("last_frame_prompt", "尾帧图提示词（静态图，用作本段尾帧）"),
        ):
            if key in assets:
                asset = assets[key]
                lines.append(f"### {heading}")
                lines.append("")
                lines.append(f"字符：{asset['prompt_chars']} / {rec['prompt_budget']}")
                lines.append("")
                for warning in asset.get("warnings", []):
                    lines.append(f"> 警告：{warning}")
                    lines.append("")
                lines.extend(_fence(asset["prompt"]))
                if asset["prompt_chars"] != asset["full_chars"]:
                    lines.append("<details><summary>展开完整版（超出预算，仅供对照）</summary>")
                    lines.append("")
                    lines.extend(_fence(asset["full_prompt"]))
                    lines.append("</details>")
                    lines.append("")

        if "extend_prompt" in assets:
            asset = assets["extend_prompt"]
            heading = "延长段提示词（基础段，直接用视频提示词生成）" if rec["index"] == 1 else "延长段提示词（接在上一段结尾视频之后）"
            lines.append(f"### {heading}")
            lines.append("")
            lines.append(f"字符：{asset['prompt_chars']} / {rec['prompt_budget']}")
            lines.append("")
            for warning in asset.get("warnings", []):
                lines.append(f"> 警告：{warning}")
                lines.append("")
            lines.extend(_fence(asset["prompt"]))

        lines.append("### 视频提示词（可直接粘贴）")
        lines.append("")
        lines.append(f"字符：{rec['prompt_chars']} / {rec['prompt_budget']}（完整版 {rec['full_chars']}）")
        lines.append("")
        for warning in rec["warnings"]:
            lines.append(f"> 警告：{warning}")
            lines.append("")
        lines.extend(_fence(rec["safe_prompt"]))
        if rec["prompt_chars"] != rec["full_chars"]:
            lines.append("<details><summary>展开完整版视频提示词（超出预算，仅供对照或提高预算后使用）</summary>")
            lines.append("")
            lines.extend(_fence(rec["full_prompt"]))
            lines.append("</details>")
            lines.append("")

    return "\n".join(lines).rstrip("\n") + "\n"
