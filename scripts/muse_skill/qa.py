"""QA 日志模板生成、检查清单生成与 QA 日志校验。"""

from __future__ import annotations

from typing import Any

from .common import (
    BOUNDARY_CHECK_KEYS,
    CLIP_CHECK_KEYS,
    FINAL_BOOL_KEYS,
    QA_DECISION_VALUES,
    QA_STATUS_VALUES,
    QA_TEMPLATE,
    SCHEMA_VERSION,
    TRANSITION_MODES,
    Issue,
    fmt_num,
    is_nonempty_str,
    load_template,
)

CLIP_CHECK_LABELS = {
    "identity_face_hair": "脸型、发型、五官与年龄感同人物 identity_block 一致",
    "costume": "服装、配饰与 costume_block 一致",
    "environment": "场景结构、光线、色调与环境锚点一致",
    "props": "道具外观、位置、状态与道具锚点及本段描述一致",
    "action_beats": "动作节拍按顺序完成，没有跳步或新增主要动作",
    "start_state": "首帧与本段 start_state 一致",
    "end_state": "末帧与本段 end_state 一致",
    "no_sudden_appear_or_disappear": "人物入画/退场有画面内原因，没有突然出现或消失",
}
BOUNDARY_CHECK_LABELS = {
    "end_matches_next_start": "上一段末帧与下一段首帧逐字对应（连续边界要求 end_state == start_state）",
    "character_presence": "人物位置、姿态、在场状态与上一段结束一致",
    "costume_identity": "人物脸型、发型、服装没有在边界处换人",
    "environment": "环境结构、光线、色调连续",
    "props": "道具位置与状态连续，没有凭空出现或消失",
    "motion_eyeline_direction": "动作、视线、运动方向与 handoff.mode / motion_vector 匹配",
    "no_sudden_appear_or_disappear": "边界处没有人物突然出现或消失",
}
FINAL_BOOL_LABELS = {
    "stitched_playback_checked": "按顺序拼接后完整播放检查过一遍",
    "total_duration_checked": "成片总时长与 project.target_duration_sec 一致",
    "audio_continuity_checked": "各段声音基调连续，无明显突变",
    "no_missing_or_duplicate_clip": "没有缺段、重段、错序或多余片段",
}


def _qa_template() -> dict[str, Any]:
    template = load_template(QA_TEMPLATE, "QA 日志模板")
    if not isinstance(template, dict):
        raise ValueError("QA 日志模板顶层必须是对象")
    return template


def build_qa_log(project: dict[str, Any]) -> dict[str, Any]:
    """根据 project.json 与 QA 模板生成全 pending 的 QA 日志。"""
    template = _qa_template()
    clip_checks = template.get("clips", [{}])[0].get("checks", {})
    boundary_checks = template.get("boundaries", [{}])[0].get("checks", {})
    if list(clip_checks.keys()) != list(CLIP_CHECK_KEYS):
        raise ValueError("assets/qa-log.template.json 的片段检查项与脚本内置检查项不一致")
    if list(boundary_checks.keys()) != list(BOUNDARY_CHECK_KEYS):
        raise ValueError("assets/qa-log.template.json 的边界检查项与脚本内置检查项不一致")

    clips = project["clips"]
    log: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "project_id": project["project"]["id"],
        "project_title": project["project"]["title"],
        "clips": [
            {
                "clip_id": clip["id"],
                "status": "pending",
                "checks": {key: "pending" for key in CLIP_CHECK_KEYS},
                "decision": "pending",
                "issues": [],
                "notes": "",
            }
            for clip in clips
        ],
        "boundaries": [],
        "final": {
            "status": "pending",
            **{key: False for key in FINAL_BOOL_KEYS},
            "notes": "",
        },
        "repair_history": [],
    }
    for idx in range(len(clips) - 1):
        prev, cur = clips[idx], clips[idx + 1]
        log["boundaries"].append(
            {
                "id": f"{prev['id']}->{cur['id']}",
                "from": prev["id"],
                "to": cur["id"],
                "mode": prev["handoff"]["mode"],
                "status": "pending",
                "checks": {key: "pending" for key in BOUNDARY_CHECK_KEYS},
                "decision": "pending",
                "issues": [],
                "notes": "",
            }
        )
    return log


def _prop_frame_endpoint(prop: dict[str, Any], at_start: bool) -> str:
    """与 prompts._frame_props 完全同口径地描述道具在首帧/尾帧的在场与有效状态。

    在场判断：prop.get("at_start", True) is True / prop.get("at_end", True) is True
    （缺省视为在场），与静态首帧/尾帧提示词的过滤条件一致。
    """
    if at_start:
        flag, state_key, frame_label = "at_start", "state_start", "首帧"
    else:
        flag, state_key, frame_label = "at_end", "state_end", "尾帧"
    if prop.get(flag, True) is not True:
        return f"{frame_label}：不在画面中（{flag}=false，{frame_label}提示词不包含本道具）"
    if state_key in prop:
        return f"{frame_label}状态：{prop[state_key]}"
    return f"{frame_label}状态：{prop['state']}（未填写 {state_key}，沿用本段状态）"


def build_checklist(project: dict[str, Any]) -> str:
    """生成给创作者逐段/逐边界打印或对照的 Markdown 检查清单。"""
    p = project["project"]
    muse = project["muse"]
    anchors = project["series_bible"]["identity_anchors"]
    clips = project["clips"]
    lines: list[str] = []
    lines.append(f"# MuseAI 连续性 QA 检查清单 · {p['title']}")
    lines.append("")
    lines.append(f"- 项目 ID：`{p['id']}`")
    lines.append(
        f"- 总时长：{fmt_num(p['target_duration_sec'])} 秒 / {len(clips)} 段；单段上限：{fmt_num(p['clip_limit_sec'])} 秒；"
        f"工作流模式：`{muse['workflow_mode']}`；比例：{p['aspect_ratio']}"
    )
    lines.append(f"- 提示词字符预算：{muse['prompt_char_budget']}；负面约束预算：{muse['negative_char_budget']}")
    lines.append("")
    lines.append(
        "> 使用方法：先检查当前片段，再生成下一段；下一段生成后检查它本身与该边界，两者通过后再继续。"
        "顺序：生成第 1 段 → 立刻检查该片段（8 项全 `pass` 且 `decision=keep`）→ 生成第 2 段 → "
        "先检查第 2 段本身，再检查 1→2 边界（均 `pass` 且 `keep`）→ 生成第 3 段 → … → 全部片段与边界通过后再做成片拼接检查。"
    )
    lines.append(
        "> 把结果填写到 `qa-log.json`，然后运行 `qa-check`：它汇总整项目是否 `final_ready`；"
        "中间阶段退出码 4 是预期（尚未全部通过），不代表结构错误。边界优先于单段炫技。"
    )
    lines.append(
        "> 道具首帧/尾帧在场判断与首/尾帧提示词同口径（`at_start` / `at_end` 缺省视为在场）："
        "标注“不在画面中”的道具只表示对应静态帧提示词不包含它，计划状态不是画面事实。"
    )
    lines.append("")
    lines.append("## 逐段检查（每段生成后立刻做；本段 8 项全 pass 且 decision=keep 才生成下一段）")
    lines.append("")
    for idx, clip in enumerate(clips):
        lines.append(f"### 片段 {idx + 1}：{clip['id']} · {clip['title']}（{fmt_num(clip['duration_sec'])} 秒）")
        lines.append("")
        lines.append("**身份锚点（逐字核对）**")
        if clip["characters"]:
            for ch in clip["characters"]:
                a = anchors["characters"][ch["ref"]]
                lines.append(f"- {a['display_name']}（`{ch['ref']}`，{ch['presence']}）身份：{a['identity_block']}")
                lines.append(f"  - 服装：{a['costume_block']}")
        else:
            lines.append(f"- 本段无人物：{clip.get('cast_note', '')}")
        env = anchors["environments"][clip["environment"]]
        lines.append(f"- 环境（`{clip['environment']}`）：{env['identity_block']}")
        if clip.get("props"):
            for prop in clip["props"]:
                a = anchors["props"][prop["ref"]]
                state_line = f" 本段状态：{prop['state']}"
                state_line += f" {_prop_frame_endpoint(prop, at_start=True)}"
                state_line += f" {_prop_frame_endpoint(prop, at_start=False)}"
                lines.append(f"- 道具（`{prop['ref']}`）：{a['identity_block']}{state_line}")
        else:
            lines.append("- 道具：本段未声明道具")
        lines.append("")
        lines.append(f"**起始状态（首帧）**：{clip['start_state']}")
        lines.append("")
        lines.append(f"**结束状态（末帧）**：{clip['end_state']}")
        lines.append("")
        if clip["characters"]:
            lines.append("**人物进出画**")
            for ch in clip["characters"]:
                a = anchors["characters"][ch["ref"]]
                entrance_note = ch["entrance"]["note"].rstrip("。；;，, ")
                exit_note = ch["exit"]["note"].rstrip("。；;，, ")
                lines.append(f"- {a['display_name']}：入画说明：{entrance_note}；结束说明：{exit_note}")
            lines.append("")
        lines.append("**检查项**")
        for key in CLIP_CHECK_KEYS:
            lines.append(f"- [ ] `{key}`：{CLIP_CHECK_LABELS[key]}")
        lines.append("")

    lines.append("## 边界检查（下一段生成后立刻做：上一段 end state → 下一段 start state）")
    lines.append("")
    for idx in range(len(clips) - 1):
        prev, cur = clips[idx], clips[idx + 1]
        handoff = prev["handoff"]
        mode = handoff["mode"]
        lines.append(
            f"### 边界 {idx + 1}：{prev['id']} → {cur['id']}（{TRANSITION_MODES[mode]['label']} / `{mode}`）"
        )
        lines.append("")
        lines.append(
            "- 上一段结束状态：" + ("（切镜前）" if mode in ("time_jump", "scene_cut") else "") + prev["end_state"]
        )
        lines.append(f"- 下一段起始状态：{cur['start_state']}")
        lines.append(f"- 交接要点：{handoff['carry_over']}")
        lines.append(f"- 运动/视线方向：{handoff['motion_vector']}")
        lines.append(f"- 规则提示：{TRANSITION_MODES[mode]['instruction']}")
        lines.append("")
        lines.append("**检查项**")
        for key in BOUNDARY_CHECK_KEYS:
            lines.append(f"- [ ] `{key}`：{BOUNDARY_CHECK_LABELS[key]}")
        lines.append("")

    lines.append("## 成片检查（所有片段与边界通过后）")
    lines.append("")
    for key in FINAL_BOOL_KEYS:
        lines.append(f"- [ ] `{key}`：{FINAL_BOOL_LABELS[key]}")
    lines.append("- [ ] `status=pass`：以上四项全部为 true，并在 `final.notes` 写明检查方式")
    lines.append("")
    lines.append("## 记录与判定")
    lines.append("")
    lines.append(
        "- **真实画面证据**：填 `pass` 前必须已看过真实生成素材（视频/截图）；未看到素材时对应项保持 `pending`，"
        "禁止凭提示词、文本或示例日志填 `pass`。"
    )
    lines.append("- 逐段核查首帧、关键动作处、末帧，对照身份/服装/环境/道具状态（含端点与画外状态）、人物进出画与动作节拍完成。")
    lines.append(
        "- 相邻边界把上一段末帧与下一段首帧并排对照（连续边界按 `end_state == start_state`；切镜边界按 `next_start_state`），"
        "核查脸与服装、环境、道具、运动视线、人物出现/消失。"
    )
    lines.append(
        "- 在 `qa-log.json` 现有 `notes` 中记录证据（不扩结构）：素材路径（视频/截图）、查看时间点（首帧/关键动作/末帧）、"
        "复核者、查看日期；边界 `notes` 记录并排对照的两张帧/截图。未查看素材保持 `pending` 并在 `notes` 写“未查看素材”。"
    )
    lines.append("- 在 `qa-log.json` 中，每项检查结果填 `pass` / `fail` / `pending`。")
    lines.append("- 片段或边界 `decision` 填 `keep` / `regenerate` / `repair_boundary` / `pending`；只有 `status=pass` 且 `decision=keep` 才算通过并保留。")
    lines.append("- 任何片段或边界未通过、缺失、`pending` 或 `decision != keep` 时，`qa-check` 都不会判定 `final_ready=true`。")
    lines.append("- 修复时只重生成有问题的片段，并在 `repair_history` 记录原因与动作；重生成后必须复检它两侧的边界。")
    lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def _validate_checks(
    errors: list[Issue],
    warnings: list[Issue],
    path: str,
    checks: Any,
    expected_keys: tuple[str, ...],
) -> dict[str, str]:
    if not isinstance(checks, dict):
        errors.append(Issue(f"{path}.checks", "缺少 checks 对象"))
        return {}
    result: dict[str, str] = {}
    for key in expected_keys:
        if key not in checks:
            errors.append(Issue(f"{path}.checks.{key}", "缺少检查项；缺失即视为未通过"))
            continue
        value = checks[key]
        if value not in QA_STATUS_VALUES:
            errors.append(
                Issue(f"{path}.checks.{key}", f"检查结果必须为 {' / '.join(QA_STATUS_VALUES)} 之一（当前 {value!r}）")
            )
            continue
        result[key] = value
    for key in checks:
        if key not in expected_keys:
            warnings.append(Issue(f"{path}.checks.{key}", "未知检查项，已忽略"))
    return result


def check_qa_log(project: dict[str, Any], log: Any) -> dict[str, Any]:
    """校验 QA 日志。任何片段/边界/成片项未通过或缺失时 final_ready 必为 false。"""
    errors: list[Issue] = []
    warnings: list[Issue] = []
    clips = project["clips"]
    p = project["project"]

    def err(path: str, message: str) -> None:
        errors.append(Issue(path, message))

    clip_reports: list[dict[str, Any]] = []
    boundary_reports: list[dict[str, Any]] = []
    reasons: list[str] = []
    final_report: dict[str, Any] = {"ready": False, "status": None, "missing_or_false": list(FINAL_BOOL_KEYS)}
    clip_ready_count = 0
    boundary_ready_count = 0

    if not isinstance(log, dict):
        err("qa_log", "顶层必须是 JSON 对象")
        return {
            "final_ready": False,
            "structural_errors": [e.as_dict() for e in errors],
            "warnings": [],
            "summary": {
                "project_id": p["id"],
                "project_title": p["title"],
                "clip_total": len(clips),
                "clip_ready": 0,
                "boundary_total": max(len(clips) - 1, 0),
                "boundary_ready": 0,
                "final_status": None,
                "final_checks_ok": False,
            },
            "unready_reasons": ["QA 日志不是 JSON 对象"],
            "clips": [],
            "boundaries": [],
            "final": final_report,
        }

    if log.get("schema_version") != SCHEMA_VERSION:
        err("schema_version", f"必须为 {SCHEMA_VERSION!r}（当前 {log.get('schema_version')!r}）")
    if log.get("project_id") != p["id"]:
        err("project_id", f"与 project.json 不一致（QA={log.get('project_id')!r}，project={p['id']!r}）")
    if "project_title" in log and log.get("project_title") != p["title"]:
        warnings.append(Issue("project_title", "与当前项目标题不一致（可能项目已改名，请确认 QA 对应关系）"))

    # ---------- clips ----------
    expected_ids = [clip["id"] for clip in clips]
    raw_clips = log.get("clips")
    clip_entries: dict[str, tuple[int, dict[str, Any]]] = {}
    if not isinstance(raw_clips, list):
        err("clips", "必须是数组")
        raw_clips = []
    for j, item in enumerate(raw_clips):
        path = f"clips[{j}]"
        if not isinstance(item, dict):
            err(path, "必须是对象")
            continue
        cid = item.get("clip_id")
        if cid not in expected_ids:
            err(f"{path}.clip_id", f"未知片段 ID {cid!r}（project.json 中没有该片段）")
            continue
        if cid in clip_entries:
            err(f"{path}.clip_id", f"片段 {cid} 在 QA 日志中重复出现")
            continue
        clip_entries[cid] = (j, item)
    for cid in expected_ids:
        if cid not in clip_entries:
            err("clips", f"缺少片段 {cid} 的 QA 记录；缺失即视为未通过，final_ready 不得为 true")

    for clip in clips:
        cid = clip["id"]
        report: dict[str, Any] = {
            "clip_id": cid,
            "ready": False,
            "status": None,
            "decision": None,
            "failed_checks": [],
            "pending_checks": [],
        }
        if cid in clip_entries:
            j, item = clip_entries[cid]
            path = f"clips[{j}]"
            status = item.get("status")
            if status not in QA_STATUS_VALUES:
                err(f"{path}.status", f"必须为 {' / '.join(QA_STATUS_VALUES)} 之一（当前 {status!r}）")
                status = None
            checks = _validate_checks(errors, warnings, path, item.get("checks"), CLIP_CHECK_KEYS)
            decision = item.get("decision")
            if decision not in QA_DECISION_VALUES:
                err(f"{path}.decision", f"必须为 {' / '.join(QA_DECISION_VALUES)} 之一（当前 {decision!r}）")
                decision = None
            issues = item.get("issues", [])
            if not isinstance(issues, list) or any(not isinstance(x, str) for x in issues):
                err(f"{path}.issues", "必须是字符串数组")
            if "notes" in item and not isinstance(item["notes"], str):
                err(f"{path}.notes", "必须是字符串")

            not_pass = [key for key in CLIP_CHECK_KEYS if checks.get(key) != "pass"]
            failed = [key for key in CLIP_CHECK_KEYS if checks.get(key) == "fail"]
            pending = [key for key in CLIP_CHECK_KEYS if checks.get(key) != "fail" and checks.get(key) != "pass"]
            if status == "pass" and not_pass:
                err(
                    f"{path}.status",
                    "status=pass 但存在未通过或缺失的检查项：" + "、".join(not_pass),
                )
            if decision == "keep" and status != "pass":
                err(f"{path}.decision", "decision=keep 要求 status=pass")
            ready = status == "pass" and decision == "keep" and not not_pass and len(checks) >= len(CLIP_CHECK_KEYS)
            report.update(
                {"ready": ready, "status": status, "decision": decision, "failed_checks": failed, "pending_checks": pending}
            )
            if not ready:
                reasons.append(
                    f"片段 {cid}：status={status}；decision={decision}；"
                    f"失败检查：{'、'.join(failed) or '无'}；待检查：{'、'.join(pending) or '无'}"
                )
        else:
            reasons.append(f"片段 {cid}：缺少 QA 记录")
        if report["ready"]:
            clip_ready_count += 1
        clip_reports.append(report)

    # ---------- boundaries ----------
    expected_boundaries: list[dict[str, str]] = []
    for idx in range(len(clips) - 1):
        prev, cur = clips[idx], clips[idx + 1]
        expected_boundaries.append(
            {
                "id": f"{prev['id']}->{cur['id']}",
                "from": prev["id"],
                "to": cur["id"],
                "mode": prev["handoff"]["mode"],
            }
        )
    expected_boundary_ids = [b["id"] for b in expected_boundaries]
    raw_boundaries = log.get("boundaries")
    boundary_entries: dict[str, tuple[int, dict[str, Any]]] = {}
    if not isinstance(raw_boundaries, list):
        err("boundaries", "必须是数组")
        raw_boundaries = []
    for j, item in enumerate(raw_boundaries):
        path = f"boundaries[{j}]"
        if not isinstance(item, dict):
            err(path, "必须是对象")
            continue
        bid = item.get("id")
        if bid not in expected_boundary_ids:
            err(f"{path}.id", f"未知边界 ID {bid!r}（project.json 中不存在该边界）")
            continue
        if bid in boundary_entries:
            err(f"{path}.id", f"边界 {bid} 在 QA 日志中重复出现")
            continue
        boundary_entries[bid] = (j, item)
    for bid in expected_boundary_ids:
        if bid not in boundary_entries:
            err("boundaries", f"缺少边界 {bid} 的 QA 记录；缺失即视为未通过，final_ready 不得为 true")

    for expected in expected_boundaries:
        bid = expected["id"]
        report = {
            "id": bid,
            "from": expected["from"],
            "to": expected["to"],
            "mode": expected["mode"],
            "ready": False,
            "status": None,
            "decision": None,
            "failed_checks": [],
            "pending_checks": [],
        }
        if bid in boundary_entries:
            j, item = boundary_entries[bid]
            path = f"boundaries[{j}]"
            if item.get("from") != expected["from"] or item.get("to") != expected["to"]:
                err(f"{path}.from/to", f"与边界 ID {bid} 不一致（from={item.get('from')!r}，to={item.get('to')!r}）")
            if item.get("mode") != expected["mode"]:
                err(
                    f"{path}.mode",
                    f"与 project.json 的 handoff.mode 不一致（QA={item.get('mode')!r}，project={expected['mode']!r}）；"
                    "修改边界模式后请重新 qa-init 并复检该边界",
                )
            status = item.get("status")
            if status not in QA_STATUS_VALUES:
                err(f"{path}.status", f"必须为 {' / '.join(QA_STATUS_VALUES)} 之一（当前 {status!r}）")
                status = None
            checks = _validate_checks(errors, warnings, path, item.get("checks"), BOUNDARY_CHECK_KEYS)
            decision = item.get("decision")
            if decision not in QA_DECISION_VALUES:
                err(f"{path}.decision", f"必须为 {' / '.join(QA_DECISION_VALUES)} 之一（当前 {decision!r}）")
                decision = None
            issues = item.get("issues", [])
            if not isinstance(issues, list) or any(not isinstance(x, str) for x in issues):
                err(f"{path}.issues", "必须是字符串数组")
            if "notes" in item and not isinstance(item["notes"], str):
                err(f"{path}.notes", "必须是字符串")

            not_pass = [key for key in BOUNDARY_CHECK_KEYS if checks.get(key) != "pass"]
            failed = [key for key in BOUNDARY_CHECK_KEYS if checks.get(key) == "fail"]
            pending = [key for key in BOUNDARY_CHECK_KEYS if checks.get(key) != "fail" and checks.get(key) != "pass"]
            if status == "pass" and not_pass:
                err(
                    f"{path}.status",
                    "status=pass 但存在未通过或缺失的检查项：" + "、".join(not_pass),
                )
            if decision == "keep" and status != "pass":
                err(f"{path}.decision", "decision=keep 要求 status=pass")
            ready = status == "pass" and decision == "keep" and not not_pass and len(checks) >= len(BOUNDARY_CHECK_KEYS)
            report.update(
                {"ready": ready, "status": status, "decision": decision, "failed_checks": failed, "pending_checks": pending}
            )
            if not ready:
                reasons.append(
                    f"边界 {bid}：status={status}；decision={decision}；"
                    f"失败检查：{'、'.join(failed) or '无'}；待检查：{'、'.join(pending) or '无'}"
                )
        else:
            reasons.append(f"边界 {bid}：缺少 QA 记录")
        if report["ready"]:
            boundary_ready_count += 1
        boundary_reports.append(report)

    # ---------- final ----------
    final = log.get("final")
    final_status = None
    final_ok = False
    missing_or_false: list[str] = list(FINAL_BOOL_KEYS)
    if not isinstance(final, dict):
        err("final", "缺少 final 对象")
    else:
        final_status = final.get("status")
        if final_status not in QA_STATUS_VALUES:
            err("final.status", f"必须为 {' / '.join(QA_STATUS_VALUES)} 之一（当前 {final_status!r}）")
            final_status = None
        missing_or_false = []
        for key in FINAL_BOOL_KEYS:
            if key not in final:
                err(f"final.{key}", "缺少必填布尔项；缺失视为未通过")
                missing_or_false.append(key)
            elif not isinstance(final[key], bool):
                err(f"final.{key}", "必须为 true 或 false")
                missing_or_false.append(key)
            elif final[key] is not True:
                missing_or_false.append(key)
        if "notes" in final and not isinstance(final["notes"], str):
            err("final.notes", "必须是字符串")
        if final_status == "pass" and missing_or_false:
            err("final.status", "status=pass 但成片检查存在缺失或 false 项：" + "、".join(missing_or_false))
        final_ok = final_status == "pass" and not missing_or_false
        if not final_ok:
            reasons.append(
                f"成片检查：status={final_status}；未完成或为 false 的项：{'、'.join(missing_or_false) or '无'}"
            )
    final_report = {"ready": final_ok, "status": final_status, "missing_or_false": missing_or_false}

    # ---------- repair_history ----------
    repair_history = log.get("repair_history", [])
    if not isinstance(repair_history, list):
        err("repair_history", "必须是数组")
    else:
        for j, entry in enumerate(repair_history):
            path = f"repair_history[{j}]"
            if not isinstance(entry, dict):
                err(path, "必须是对象")
                continue
            if not is_nonempty_str(entry.get("clip_id")):
                err(f"{path}.clip_id", "必填：被修复片段的 ID")
            if not is_nonempty_str(entry.get("action")):
                err(f"{path}.action", "必填：修复动作说明")

    final_ready = (
        not errors
        and clip_ready_count == len(clips)
        and boundary_ready_count == len(expected_boundaries)
        and final_ok
    )

    return {
        "final_ready": final_ready,
        "structural_errors": [e.as_dict() for e in errors],
        "warnings": [w.as_dict() for w in warnings],
        "summary": {
            "project_id": p["id"],
            "project_title": p["title"],
            "clip_total": len(clips),
            "clip_ready": clip_ready_count,
            "boundary_total": len(expected_boundaries),
            "boundary_ready": boundary_ready_count,
            "final_status": final_status,
            "final_checks_ok": final_ok,
        },
        "unready_reasons": reasons,
        "clips": clip_reports,
        "boundaries": boundary_reports,
        "final": final_report,
    }


def format_qa_report(report: dict[str, Any]) -> str:
    summary = report["summary"]
    errors = report["structural_errors"]
    warnings = report["warnings"]
    lines: list[str] = []
    if errors:
        lines.append(
            f"QA 日志校验失败：{summary['project_title']}（{summary['project_id']}）存在 {len(errors)} 项结构错误；final_ready: false"
        )
        for item in errors:
            lines.append(f"- [{item['path']}] {item['message']}")
        if warnings:
            lines.append("警告：")
            for item in warnings:
                lines.append(f"- [{item['path']}] {item['message']}")
        return "\n".join(lines)
    lines.append(f"QA 校验：{summary['project_title']}（{summary['project_id']}）")
    lines.append(f"片段：{summary['clip_ready']}/{summary['clip_total']} 通过并保留")
    lines.append(f"边界：{summary['boundary_ready']}/{summary['boundary_total']} 通过并保留")
    lines.append(
        f"成片检查：{summary['final_status']}（{'全部完成' if summary['final_checks_ok'] else '未完成'}）"
    )
    lines.append(f"final_ready: {'true' if report['final_ready'] else 'false'}")
    if report["unready_reasons"]:
        lines.append("未就绪原因：")
        for reason in report["unready_reasons"]:
            lines.append(f"- {reason}")
    for item in warnings:
        lines.append(f"警告：[{item['path']}] {item['message']}")
    return "\n".join(lines)
