"""project.json 的结构与连续性校验。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .common import (
    CAMERA_LOCK_FIELDS,
    CAPABILITY_KEYS,
    CHARACTER_LOCK_FIELDS,
    CUT_MODES,
    ENTRANCE_ALREADY,
    ENTRANCE_VISIBLE,
    ENVIRONMENT_LOCK_FIELDS,
    EXIT_STAY,
    EXIT_VISIBLE,
    HARD_CLIP_LIMIT_SEC,
    ID_RE,
    ID_RE_TEXT,
    MODE_REQUIRED_CAPABILITY,
    PRESENCE_VALUES,
    PROP_LOCK_FIELDS,
    SCHEMA_VERSION,
    SOUND_LOCK_FIELDS,
    STYLE_LOCK_FIELDS,
    TRANSITION_MODES,
    WORKFLOW_MODES,
    Issue,
    fmt_num,
    is_int,
    is_nonempty_str,
    is_number,
)


@dataclass
class ValidationReport:
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


class _Collector:
    def __init__(self) -> None:
        self.errors: list[Issue] = []
        self.warnings: list[Issue] = []

    def err(self, path: str, message: str) -> None:
        self.errors.append(Issue(path, message))

    def warn(self, path: str, message: str) -> None:
        self.warnings.append(Issue(path, message))


def _text(
    c: _Collector,
    obj: dict[str, Any],
    key: str,
    path: str,
    min_len: int = 1,
    required: bool = True,
) -> str | None:
    """读取必填字符串并做最小长度检查；返回原始值（不做裁剪，保留逐字内容）。"""
    field_path = f"{path}.{key}"
    if key not in obj:
        if required:
            c.err(field_path, "缺少必填字段")
        return None
    value = obj[key]
    if not isinstance(value, str):
        c.err(field_path, "必须是字符串")
        return None
    if len(value.strip()) < min_len:
        if min_len > 1:
            c.err(field_path, f"至少需要 {min_len} 个字符，且不能只包含空白")
        else:
            c.err(field_path, "不能为空")
        return None
    if value != value.strip():
        c.warn(field_path, "首尾包含空白字符；逐字复用比对可能因空白差异失败")
    return value


def _number(
    c: _Collector,
    obj: dict[str, Any],
    key: str,
    path: str,
) -> float | None:
    field_path = f"{path}.{key}"
    if key not in obj:
        c.err(field_path, "缺少必填字段")
        return None
    value = obj[key]
    if not is_number(value):
        c.err(field_path, "必须是有限数字")
        return None
    if value <= 0:
        c.err(field_path, "必须大于 0")
        return None
    return float(value) if isinstance(value, float) else value


def _positive_int(c: _Collector, obj: dict[str, Any], key: str, path: str, minimum: int) -> int | None:
    field_path = f"{path}.{key}"
    if key not in obj:
        c.err(field_path, "缺少必填字段")
        return None
    value = obj[key]
    if not is_int(value):
        c.err(field_path, "必须是整数")
        return None
    if value < minimum:
        c.err(field_path, f"必须是不小于 {minimum} 的整数（当前 {value}）")
        return None
    return value


def _validate_anchor(
    c: _Collector,
    anchor: Any,
    path: str,
    lock_fields: tuple[str, ...],
    require_costume: bool = False,
) -> None:
    if not isinstance(anchor, dict):
        c.err(path, "必须是对象")
        return
    _text(c, anchor, "display_name", path)
    _text(c, anchor, "identity_block", path, 12)
    if require_costume:
        _text(c, anchor, "costume_block", path, 8)
    lock = anchor.get("lock_fields")
    if not isinstance(lock, dict):
        c.err(f"{path}.lock_fields", "缺少 lock_fields 对象")
        return
    for key in lock_fields:
        _text(c, lock, key, f"{path}.lock_fields")


def _validate_anchor_group(
    c: _Collector,
    group: Any,
    path: str,
    lock_fields: tuple[str, ...],
    label: str,
    allow_empty: bool = False,
    require_costume: bool = False,
) -> dict[str, Any]:
    if not isinstance(group, dict):
        c.err(path, "必须是对象（以锚点 ID 为键）")
        return {}
    if not group and not allow_empty:
        c.err(path, f"至少需要一个{label}锚点")
        return {}
    valid: dict[str, Any] = {}
    for anchor_id, anchor in group.items():
        anchor_path = f"{path}.{anchor_id}"
        if not isinstance(anchor_id, str) or not ID_RE.match(anchor_id):
            c.err(anchor_path, f"锚点 ID {ID_RE_TEXT}")
            continue
        _validate_anchor(c, anchor, anchor_path, lock_fields, require_costume=require_costume)
        valid[anchor_id] = anchor
    return valid


def validate_project(project: Any, strict: bool = False) -> ValidationReport:
    """完整校验 project.json。返回所有可读错误与警告，不抛异常。"""
    c = _Collector()
    summary: dict[str, Any] = {}

    if not isinstance(project, dict):
        c.err("project", "顶层必须是 JSON 对象")
        return ValidationReport(c.errors, c.warnings, summary)

    if project.get("schema_version") != SCHEMA_VERSION:
        c.err("schema_version", f"必须为 {SCHEMA_VERSION!r}（当前 {project.get('schema_version')!r}）")

    # ---------- project ----------
    project_obj = project.get("project")
    project_id = None
    target_duration = None
    clip_limit = None
    aspect_ratio = None
    if not isinstance(project_obj, dict):
        c.err("project", "缺少 project 对象")
    else:
        project_id = _text(c, project_obj, "id", "project", 1)
        if project_id is not None and not ID_RE.match(project_id):
            c.err("project.id", f"项目 ID {ID_RE_TEXT}")
        _text(c, project_obj, "title", "project", 1)
        _text(c, project_obj, "language", "project", 2)
        _text(c, project_obj, "logline", "project", 8)
        target_duration = _number(c, project_obj, "target_duration_sec", "project")
        clip_limit = _number(c, project_obj, "clip_limit_sec", "project")
        if clip_limit is not None and clip_limit > HARD_CLIP_LIMIT_SEC:
            c.err(
                "project.clip_limit_sec",
                f"单段上限 {fmt_num(clip_limit)} 秒超过 {HARD_CLIP_LIMIT_SEC} 秒；"
                f"本工具按单段最多 {HARD_CLIP_LIMIT_SEC} 秒设计，必须切分",
            )
        aspect_ratio = _text(c, project_obj, "aspect_ratio", "project", 2)

    # ---------- muse ----------
    muse = project.get("muse")
    workflow_mode = None
    max_clip = None
    budget = None
    negative_budget = None
    if not isinstance(muse, dict):
        c.err("muse", "缺少 muse 对象（能力配置与提示词预算）")
    else:
        workflow_mode = muse.get("workflow_mode")
        if workflow_mode not in WORKFLOW_MODES:
            c.err("muse.workflow_mode", f"必须是 {' / '.join(WORKFLOW_MODES)} 之一（当前 {workflow_mode!r}）")
            workflow_mode = None
        caps = muse.get("capabilities")
        caps_ok = isinstance(caps, dict)
        if not caps_ok:
            c.err("muse.capabilities", "缺少 capabilities 对象")
        else:
            for key in CAPABILITY_KEYS:
                if key not in caps:
                    c.err(f"muse.capabilities.{key}", "缺少能力开关（true/false，由创作者按 MuseAI 实际界面声明）")
                elif not isinstance(caps[key], bool):
                    c.err(f"muse.capabilities.{key}", "必须是布尔值 true 或 false")
            for key in caps:
                if key not in CAPABILITY_KEYS:
                    c.err(f"muse.capabilities.{key}", f"未知能力开关；只允许：{', '.join(CAPABILITY_KEYS)}")
            if workflow_mode is not None:
                required = MODE_REQUIRED_CAPABILITY[workflow_mode]
                if caps.get(required) is not True:
                    c.err(
                        f"muse.capabilities.{required}",
                        f"workflow_mode={workflow_mode} 需要该能力为 true；若实际不具备，请按 references/capabilities.md 降级",
                    )
        max_clip = _number(c, muse, "max_clip_sec", "muse")
        if max_clip is not None and max_clip > HARD_CLIP_LIMIT_SEC:
            c.err("muse.max_clip_sec", f"不能超过 {HARD_CLIP_LIMIT_SEC} 秒（本工具单段设计上限）")
        if clip_limit is not None and max_clip is not None and clip_limit > max_clip:
            c.err(
                "project.clip_limit_sec",
                f"不能大于 muse.max_clip_sec（{fmt_num(clip_limit)} > {fmt_num(max_clip)}）",
            )
        budget = _positive_int(c, muse, "prompt_char_budget", "muse", 100)
        negative_budget = _positive_int(c, muse, "negative_char_budget", "muse", 20)
        ratios = muse.get("aspect_ratios")
        if not isinstance(ratios, list) or not ratios or any(not is_nonempty_str(r) for r in ratios):
            c.err("muse.aspect_ratios", "必须是非空字符串数组，至少包含 project.aspect_ratio")
        elif aspect_ratio is not None and aspect_ratio not in ratios:
            c.err(
                "muse.aspect_ratios",
                f"必须包含 project.aspect_ratio={aspect_ratio!r}（当前：{', '.join(ratios)}）",
            )
        if "notes" in muse and not isinstance(muse["notes"], str):
            c.err("muse.notes", "必须是字符串")

    # ---------- series_bible ----------
    bible = project.get("series_bible")
    characters_anchors: dict[str, Any] = {}
    environments_anchors: dict[str, Any] = {}
    props_anchors: dict[str, Any] = {}
    if not isinstance(bible, dict):
        c.err("series_bible", "缺少 series_bible 对象（连续性圣经）")
    else:
        rules = bible.get("continuity_rules")
        if not isinstance(rules, list) or not rules:
            c.err("series_bible.continuity_rules", "必须是非空字符串数组（至少 1 条硬性连续性规则）")
        else:
            for i, rule in enumerate(rules):
                if not is_nonempty_str(rule):
                    c.err(f"series_bible.continuity_rules[{i}]", "必须是非空字符串")
        negatives = bible.get("negative_constraints")
        if not isinstance(negatives, list) or not negatives:
            c.err("series_bible.negative_constraints", "必须是非空字符串数组（全局负面约束）")
        else:
            for i, item in enumerate(negatives):
                if not is_nonempty_str(item):
                    c.err(f"series_bible.negative_constraints[{i}]", "必须是非空字符串")

        anchors = bible.get("identity_anchors")
        if not isinstance(anchors, dict):
            c.err("series_bible.identity_anchors", "缺少 identity_anchors 对象")
        else:
            for key, fields in (
                ("style", STYLE_LOCK_FIELDS),
                ("camera", CAMERA_LOCK_FIELDS),
                ("sound", SOUND_LOCK_FIELDS),
            ):
                if key not in anchors:
                    c.err(f"series_bible.identity_anchors.{key}", "缺少该锚点（含 identity_block 与 lock_fields）")
                else:
                    _validate_anchor(c, anchors[key], f"series_bible.identity_anchors.{key}", fields)
            characters_anchors = _validate_anchor_group(
                c,
                anchors.get("characters"),
                "series_bible.identity_anchors.characters",
                CHARACTER_LOCK_FIELDS,
                "人物",
                require_costume=True,
            )
            environments_anchors = _validate_anchor_group(
                c,
                anchors.get("environments"),
                "series_bible.identity_anchors.environments",
                ENVIRONMENT_LOCK_FIELDS,
                "环境",
            )
            props_anchors = _validate_anchor_group(
                c,
                anchors.get("props"),
                "series_bible.identity_anchors.props",
                PROP_LOCK_FIELDS,
                "道具",
                allow_empty=True,
            )

    # ---------- clips ----------
    clips = project.get("clips")
    clip_infos: list[dict[str, Any]] = []
    all_durations_valid = True
    durations: list[float] = []

    if not isinstance(clips, list) or not clips:
        c.err("clips", "必须是非空数组（至少 1 个片段）")
        clips = []
    else:
        seen_ids: dict[str, int] = {}
        for idx, clip in enumerate(clips):
            cpath = f"clips[{idx}]"
            info: dict[str, Any] = {"id": None, "chars": {}, "start": None, "end": None, "handoff": None, "checked": False}
            clip_infos.append(info)
            if not isinstance(clip, dict):
                c.err(cpath, "必须是对象")
                all_durations_valid = False
                continue
            info["checked"] = True

            clip_id = _text(c, clip, "id", cpath, 1)
            if clip_id is not None:
                if not ID_RE.match(clip_id):
                    c.err(f"{cpath}.id", f"片段 ID {ID_RE_TEXT}")
                if clip_id in seen_ids:
                    c.err(f"{cpath}.id", f"片段 ID '{clip_id}' 与 clips[{seen_ids[clip_id]}] 重复")
                else:
                    seen_ids[clip_id] = idx
                info["id"] = clip_id
            index_val = clip.get("index")
            if not is_int(index_val):
                c.err(f"{cpath}.index", f"必填整数，且必须等于片段顺序号 {idx + 1}")
            elif index_val != idx + 1:
                c.err(f"{cpath}.index", f"必须等于 {idx + 1}（当前 {index_val}）；片段需从 1 开始连续编号")
            _text(c, clip, "title", cpath, 1)

            dur = _number(c, clip, "duration_sec", cpath)
            if dur is None:
                all_durations_valid = False
            else:
                durations.append(float(dur))
                if dur > HARD_CLIP_LIMIT_SEC:
                    c.err(f"{cpath}.duration_sec", f"{fmt_num(dur)} 秒超过 {HARD_CLIP_LIMIT_SEC} 秒上限；请拆成多个片段")
                if clip_limit is not None and dur > clip_limit:
                    c.err(f"{cpath}.duration_sec", f"{fmt_num(dur)} 秒超过 project.clip_limit_sec={fmt_num(clip_limit)} 秒")
                if max_clip is not None and dur > max_clip:
                    c.err(f"{cpath}.duration_sec", f"{fmt_num(dur)} 秒超过 muse.max_clip_sec={fmt_num(max_clip)} 秒")

            # 环境引用
            env_ref = _text(c, clip, "environment", cpath, 1)
            if env_ref is not None and env_ref not in environments_anchors:
                c.err(f"{cpath}.environment", f"引用了不存在的环境锚点 '{env_ref}'")

            # 人物
            prev_info = clip_infos[idx - 1] if idx > 0 else None
            prev_chars: dict[str, Any] = prev_info["chars"] if prev_info is not None else {}

            chars_raw = clip.get("characters")
            if not isinstance(chars_raw, list):
                c.err(f"{cpath}.characters", "必填数组（可为空数组，但空数组时必须填写 cast_note）")
                chars_raw = []
            if not chars_raw:
                if "cast_note" not in clip:
                    c.err(f"{cpath}.cast_note", "characters 为空时必填：说明本段为何没有人物（如纯环境空镜或空镜过渡）")
                else:
                    _text(c, clip, "cast_note", cpath, 6)
            elif "cast_note" in clip and not isinstance(clip["cast_note"], str):
                c.err(f"{cpath}.cast_note", "必须是字符串")

            seen_chars: set[str] = set()
            char_map: dict[str, Any] = {}
            for j, ch in enumerate(chars_raw):
                chpath = f"{cpath}.characters[{j}]"
                if not isinstance(ch, dict):
                    c.err(chpath, "必须是对象")
                    continue
                ref = _text(c, ch, "ref", chpath, 1)
                if ref is not None:
                    if ref not in characters_anchors:
                        c.err(f"{chpath}.ref", f"引用了不存在的人物锚点 '{ref}'")
                    if ref in seen_chars:
                        c.err(f"{chpath}.ref", f"同一片段内人物 '{ref}' 重复出现")
                    seen_chars.add(ref)

                presence = ch.get("presence")
                presence_valid = presence in PRESENCE_VALUES
                if not presence_valid:
                    c.err(f"{chpath}.presence", f"必须是 {' / '.join(PRESENCE_VALUES)} 之一（当前 {presence!r}）")

                entrance = ch.get("entrance")
                entrance_type = None
                if not isinstance(entrance, dict):
                    c.err(f"{chpath}.entrance", "缺少 entrance 对象（type + note：如何出现在画面中）")
                else:
                    entrance_type = entrance.get("type")
                    if entrance_type not in (ENTRANCE_ALREADY, *ENTRANCE_VISIBLE):
                        c.err(
                            f"{chpath}.entrance.type",
                            f"必须是 {ENTRANCE_ALREADY} 或 {', '.join(ENTRANCE_VISIBLE)} 之一（当前 {entrance_type!r}）",
                        )
                        entrance_type = None
                    _text(c, entrance, "note", f"{chpath}.entrance", 6)

                exit_obj = ch.get("exit")
                exit_type = None
                if not isinstance(exit_obj, dict):
                    c.err(f"{chpath}.exit", "缺少 exit 对象（type + note：片段结束时在场状态/退场原因）")
                else:
                    exit_type = exit_obj.get("type")
                    if exit_type not in (EXIT_STAY, *EXIT_VISIBLE):
                        c.err(
                            f"{chpath}.exit.type",
                            f"必须是 {EXIT_STAY} 或 {', '.join(EXIT_VISIBLE)} 之一（当前 {exit_type!r}）",
                        )
                        exit_type = None
                    _text(c, exit_obj, "note", f"{chpath}.exit", 6)

                if presence_valid and entrance_type is not None and exit_type is not None:
                    if presence in ("continuing", "exiting") and entrance_type != ENTRANCE_ALREADY:
                        c.err(
                            f"{chpath}.entrance.type",
                            f"presence={presence} 表示片段开头人物已在画内，entrance.type 必须为 {ENTRANCE_ALREADY}",
                        )
                    if presence in ("entering", "entering_exiting") and entrance_type not in ENTRANCE_VISIBLE:
                        c.err(
                            f"{chpath}.entrance.type",
                            f"presence={presence} 必须有可见入画方式：{', '.join(ENTRANCE_VISIBLE)}；人物不能凭空出现",
                        )
                    if presence in ("continuing", "entering") and exit_type != EXIT_STAY:
                        c.err(
                            f"{chpath}.exit.type",
                            f"presence={presence} 表示片段结束时人物仍在画内，exit.type 必须为 {EXIT_STAY}",
                        )
                    if presence in ("exiting", "entering_exiting") and exit_type not in EXIT_VISIBLE:
                        c.err(
                            f"{chpath}.exit.type",
                            f"presence={presence} 要求在片段内退场并给出画面内原因：exit.type 必须是 {', '.join(EXIT_VISIBLE)} 之一",
                        )

                _text(c, ch, "state_start", chpath, 1)
                _text(c, ch, "state_end", chpath, 1)

                continuity_from = ch.get("continuity_from")
                if continuity_from is not None and not isinstance(continuity_from, str):
                    c.err(f"{chpath}.continuity_from", "必须是字符串或省略")
                    continuity_from = None

                if presence in ("continuing", "exiting"):
                    if idx == 0:
                        if continuity_from != "opening":
                            c.err(f"{chpath}.continuity_from", "第一段使用 continuing/exiting 时必须填 'opening'")
                    else:
                        prev_id = prev_info.get("id") if prev_info is not None else None
                        if prev_id is not None and continuity_from != prev_id:
                            c.err(
                                f"{chpath}.continuity_from",
                                f"必须等于上一段 ID '{prev_id}'（当前 {continuity_from!r}），表示从上一段连续下来",
                            )
                        prev_entry = prev_chars.get(ref) if ref else None
                        if prev_entry is None or prev_entry.get("exit_type") != EXIT_STAY:
                            c.err(
                                f"{chpath}.presence",
                                f"上一段结束时人物 '{ref}' 不在画内，不能使用 presence={presence}；"
                                "请改为 entering 并写明画面内入画原因，或先修正上一段退场。",
                            )
                elif presence in ("entering", "entering_exiting"):
                    if idx == 0 and continuity_from not in (None, "new", "opening"):
                        c.err(f"{chpath}.continuity_from", "第一段只能填 'new' 或 'opening'（或省略）")
                    if idx > 0 and continuity_from is not None and continuity_from not in ("new", "opening"):
                        earlier = [ci for ci in clip_infos[:idx] if ci.get("id") == continuity_from]
                        if not earlier:
                            c.err(
                                f"{chpath}.continuity_from",
                                f"'{continuity_from}' 不是更早的片段 ID；可填 'new'、'opening' 或上次出现过的片段 ID",
                            )
                        elif ref is not None and ref not in earlier[0]["chars"]:
                            c.err(
                                f"{chpath}.continuity_from",
                                f"引用的片段 '{continuity_from}' 中没有人物 '{ref}'",
                            )
                    if idx > 0:
                        prev_entry = prev_chars.get(ref) if ref else None
                        if prev_entry is not None and prev_entry.get("exit_type") == EXIT_STAY:
                            c.err(
                                f"{chpath}.presence",
                                f"上一段结束时人物 '{ref}' 仍在画内，本段不能使用 presence={presence}；"
                                "本段应使用 continuing 或 exiting，否则会表现为突然消失又重新出现。"
                                "即使边界是 time_jump/scene_cut 也不能只凭切镜删掉仍在画内的人物；"
                                "若新场景不含该人物，请先在上一段结束前安排可见退场（exit.type 非 stays_in_frame）后再切镜。",
                            )

                if ref is not None and presence_valid and exit_type is not None:
                    char_map[ref] = {
                        "presence": presence,
                        "exit_type": exit_type,
                        "entrance_type": entrance_type,
                        "continuity_from": continuity_from,
                    }

            # 上一段末仍在画内的人物不能在本段凭空消失：time_jump/scene_cut 也不例外
            if idx > 0:
                for prev_ref, prev_entry in prev_chars.items():
                    if prev_entry.get("exit_type") == EXIT_STAY and prev_ref not in seen_chars:
                        c.err(
                            f"{cpath}.characters",
                            f"上一段结束时人物 '{prev_ref}' 仍在画内，本段必须交代其延续或退场"
                            "（在 characters 中加入该人物并使用 continuing 或 exiting），不能突然消失；"
                            "即使边界是 time_jump/scene_cut 也一样：若新场景不含该人物，请先在上一段结束前安排可见退场"
                            "（exit.type 非 stays_in_frame）后再切镜，不能仅凭 scene cut 将人物从记录中删除，"
                            "也不能让人物在无关新场景先突然出现再离开。",
                        )

            # 道具
            props_raw = clip.get("props")
            if not isinstance(props_raw, list):
                c.err(f"{cpath}.props", "必填数组（没有道具时写空数组 []）")
                props_raw = []
            seen_props: set[str] = set()
            for k, prop in enumerate(props_raw):
                ppath = f"{cpath}.props[{k}]"
                if not isinstance(prop, dict):
                    c.err(ppath, "必须是对象（ref + state + 可选 at_start/at_end）")
                    continue
                pref = _text(c, prop, "ref", ppath, 1)
                if pref is not None:
                    if pref not in props_anchors:
                        c.err(f"{ppath}.ref", f"引用了不存在的道具锚点 '{pref}'")
                    if pref in seen_props:
                        c.err(f"{ppath}.ref", f"同一片段内道具 '{pref}' 重复出现")
                    seen_props.add(pref)
                _text(c, prop, "state", ppath, 2)
                for flag in ("at_start", "at_end"):
                    if flag in prop and not isinstance(prop[flag], bool):
                        c.err(f"{ppath}.{flag}", "必须为布尔值 true 或 false")
                for endpoint_field in ("state_start", "state_end"):
                    if endpoint_field in prop:
                        _text(c, prop, endpoint_field, ppath, 2)

            # 动作节拍
            beats = clip.get("action_beats")
            if not isinstance(beats, list):
                c.err(f"{cpath}.action_beats", "必填数组（1-4 个动作节拍）")
            elif not (1 <= len(beats) <= 4):
                c.err(
                    f"{cpath}.action_beats",
                    f"必须包含 1 到 4 个动作节拍（当前 {len(beats)} 个）；10 秒片段超过 4 个节拍容易超载",
                )
            else:
                for b, beat in enumerate(beats):
                    if not is_nonempty_str(beat) or len(beat.strip()) < 2:
                        c.err(f"{cpath}.action_beats[{b}]", "必须是非空字符串，且至少 2 个字符")

            # 镜头与声音
            camera = clip.get("camera")
            if not isinstance(camera, dict):
                c.err(f"{cpath}.camera", "缺少 camera 对象（shot_size / angle / movement）")
            else:
                for key in ("shot_size", "angle", "movement"):
                    _text(c, camera, key, f"{cpath}.camera")
            _text(c, clip, "sound", cpath, 2)

            start_text = _text(c, clip, "start_state", cpath, 8)
            end_text = _text(c, clip, "end_state", cpath, 8)
            info["start"] = start_text if isinstance(start_text, str) else None
            info["end"] = end_text if isinstance(end_text, str) else None

            if "negative" in clip:
                neg = clip["negative"]
                if not isinstance(neg, list):
                    c.err(f"{cpath}.negative", "必须是字符串数组")
                else:
                    for k, item in enumerate(neg):
                        if not is_nonempty_str(item):
                            c.err(f"{cpath}.negative[{k}]", "必须是非空字符串")
            if "notes" in clip and not isinstance(clip["notes"], str):
                c.err(f"{cpath}.notes", "必须是字符串")

            # handoff
            handoff = clip.get("handoff")
            hpath = f"{cpath}.handoff"
            if not isinstance(handoff, dict):
                c.err(hpath, "缺少 handoff 对象（to / mode / carry_over / motion_vector / next_start_state）")
                handoff = {}
            info["handoff"] = handoff
            is_last = idx == len(clips) - 1
            if is_last:
                if handoff.get("to") is not None:
                    c.err(f"{hpath}.to", "最后一段的 handoff.to 必须为 null")
                if handoff.get("mode") != "finale":
                    c.err(f"{hpath}.mode", "最后一段的 handoff.mode 必须为 'finale'")
                _text(c, handoff, "carry_over", hpath, 4)
                _text(c, handoff, "motion_vector", hpath, 4)
                if "next_start_state" not in handoff:
                    c.err(f"{hpath}.next_start_state", "最后一段也必须显式写 next_start_state: null")
                elif handoff.get("next_start_state") is not None:
                    c.err(f"{hpath}.next_start_state", "最后一段的 next_start_state 必须为 null")
            else:
                next_clip = clips[idx + 1] if isinstance(clips[idx + 1], dict) else None
                next_id = next_clip.get("id") if next_clip is not None else None
                next_start = next_clip.get("start_state") if next_clip is not None else None
                to_val = handoff.get("to")
                if to_val != next_id or not is_nonempty_str(to_val):
                    c.err(f"{hpath}.to", f"必须等于下一段 ID {next_id!r}（当前 {to_val!r}）")
                mode_val = handoff.get("mode")
                mode_valid = isinstance(mode_val, str) and mode_val in TRANSITION_MODES
                if not mode_valid:
                    c.err(
                        f"{hpath}.mode",
                        f"必须是字符串并且为 {', '.join(TRANSITION_MODES)} 之一（当前 {mode_val!r}）",
                    )
                elif mode_val == "finale":
                    c.err(f"{hpath}.mode", "只有最后一段可以使用 'finale'")
                    mode_valid = False
                _text(c, handoff, "carry_over", hpath, 4)
                _text(c, handoff, "motion_vector", hpath, 4)
                nss = _text(c, handoff, "next_start_state", hpath, 8)
                if nss is not None and isinstance(next_start, str) and nss != next_start:
                    c.err(
                        f"{hpath}.next_start_state",
                        "必须与下一段 start_state 逐字一致（状态描述需整句复用，不要改写同义句）",
                    )
                if mode_valid and mode_val not in CUT_MODES:
                    if (
                        isinstance(end_text, str)
                        and isinstance(next_start, str)
                        and end_text != next_start
                    ):
                        c.err(
                            f"clips[{idx + 1}].start_state",
                            f"连续边界（mode={mode_val}）要求下一段 start_state 逐字复用上一段 end_state；"
                            f"上一段 end_state 为：{end_text!r}",
                        )
                    if nss is not None and isinstance(end_text, str) and nss != end_text:
                        c.err(
                            f"{hpath}.next_start_state",
                            "连续边界要求 next_start_state 同时逐字等于本段 end_state",
                        )

            info["chars"] = char_map

    # ---------- 总时长 ----------
    total_duration: float | None = None
    if clips and all_durations_valid and len(durations) == len(clips):
        total_duration = sum(durations)
        if target_duration is not None and abs(total_duration - float(target_duration)) > 0.01:
            c.err(
                "project.target_duration_sec",
                f"目标总时长 {fmt_num(target_duration)} 秒与片段时长之和 {fmt_num(total_duration)} 秒不一致"
                f"（差 {total_duration - float(target_duration):+g} 秒）",
            )

    summary = {
        "project_id": project_id,
        "title": project_obj.get("title") if isinstance(project_obj, dict) else None,
        "clip_count": len(clips),
        "total_duration_sec": total_duration,
        "target_duration_sec": target_duration,
        "clip_limit_sec": clip_limit,
        "workflow_mode": workflow_mode,
        "aspect_ratio": aspect_ratio,
        "prompt_char_budget": budget,
        "negative_char_budget": negative_budget,
        "boundary_count": max(len(clips) - 1, 0),
        "characters": len(characters_anchors),
        "environments": len(environments_anchors),
        "props": len(props_anchors),
    }

    errors = c.errors
    warnings = c.warnings
    if strict and warnings:
        errors = errors + warnings
        warnings = []
    return ValidationReport(errors, warnings, summary)


def format_validation_summary(summary: dict[str, Any]) -> str:
    total = summary.get("total_duration_sec")
    total_txt = f"{fmt_num(total)} 秒" if total is not None else "未知"
    budget = summary.get("prompt_char_budget")
    neg_budget = summary.get("negative_char_budget")
    lines = [
        f"校验通过：{summary.get('title')}（{summary.get('project_id')}）",
        (
            f"片段数：{summary.get('clip_count')}；总时长：{total_txt} / 目标 "
            f"{fmt_num(summary.get('target_duration_sec'))} 秒；单段上限：{fmt_num(summary.get('clip_limit_sec'))} 秒"
        ),
        (
            f"边界数：{summary.get('boundary_count')}；工作流模式：{summary.get('workflow_mode')}；"
            f"比例：{summary.get('aspect_ratio')}；提示词预算：{fmt_num(budget)} 字符；负面约束预算：{fmt_num(neg_budget)} 字符"
        ),
        (
            f"连续性圣经：人物 {summary.get('characters')} / 环境 {summary.get('environments')} / "
            f"道具 {summary.get('props')}"
        ),
    ]
    return "\n".join(lines)
