"""共享常量、数据模型与读写工具。仅使用 Python 3.10+ 标准库。"""

from __future__ import annotations

import json
import math
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import __version__ as VERSION

SCHEMA_VERSION = "1.0"

# CLI 退出码（写入文档与测试）
EXIT_OK = 0
EXIT_INVALID = 2
EXIT_BUDGET_CORE = 3
EXIT_NOT_READY = 4

REPO_ROOT = Path(__file__).resolve().parents[2]
ASSETS_DIR = REPO_ROOT / "assets"
PROJECT_TEMPLATE = ASSETS_DIR / "project.template.json"
QA_TEMPLATE = ASSETS_DIR / "qa-log.template.json"

ID_RE_TEXT = "只能包含字母、数字、下划线和连字符，长度 1-32，且以字母或数字开头"
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")

# 单段时长上限由项目 JSON 声明（project.clip_limit_sec / muse.max_clip_sec），工具不设固定秒数上限

WORKFLOW_MODES = ("text_only", "first_frame", "first_last_frame", "extend")
WORKFLOW_MODE_LABELS = {
    "text_only": "纯文生视频",
    "first_frame": "首帧图交接",
    "first_last_frame": "首尾帧交接",
    "extend": "延长模式",
}
CAPABILITY_KEYS = (
    "text_to_video",
    "first_frame",
    "reference_image",
    "first_last_frame",
    "extend",
)
MODE_REQUIRED_CAPABILITY = {
    "text_only": "text_to_video",
    "first_frame": "first_frame",
    "first_last_frame": "first_last_frame",
    "extend": "extend",
}

PRESENCE_VALUES = ("continuing", "entering", "exiting", "entering_exiting")
ENTRANCE_ALREADY = "already_in_frame"
ENTRANCE_VISIBLE = (
    "walks_in",
    "camera_reveal",
    "rises_into_frame",
    "door_opens",
    "object_moves_reveal",
)
EXIT_STAY = "stays_in_frame"
EXIT_VISIBLE = ("walks_out", "turns_and_leaves", "occluded", "camera_leaves")

# handoff.mode：连续边界与切镜边界
CUT_MODES = ("time_jump", "scene_cut")
TRANSITION_MODES = {
    "action_match": {
        "label": "动作匹配",
        "instruction": "下一段开头从上一段结尾的同一姿势、同一速度继续动作，不要重新起势。",
    },
    "camera_bridge": {
        "label": "镜头运动桥接",
        "instruction": "下一段开头延续上一段结尾的镜头运动方向与速度，顺接而不是重置机位。",
    },
    "eyeline_match": {
        "label": "视线匹配",
        "instruction": "下一段开头的视线方向与落点必须与上一段结尾一致，剪辑点前后看得是同一目标。",
    },
    "direction_match": {
        "label": "方向匹配",
        "instruction": "人物与物体的运动方向、画面位置必须与上一段一致，遵守轴线不越轴。",
    },
    "prop_handoff": {
        "label": "道具交接",
        "instruction": "上一段结尾的焦点道具在下一段开头保持同一只手、同一位置与同一状态。",
    },
    "insert_cut": {
        "label": "插入镜头",
        "instruction": "用局部特写或空镜承接节奏，回到主镜头时人物位置、服装与道具状态保持不变。",
    },
    "time_jump": {
        "label": "时间跳转",
        "instruction": "明确时间流逝（光线、雨势、茶气等变化），用相同环境锚点、人物服装与道具位置保持连续；切镜后的起始状态由 next_start_state 锁定。",
    },
    "scene_cut": {
        "label": "场景切换",
        "instruction": "切换到新场景时保留人物身份与服装一致，交代合理的空间或时间过渡；切镜后的起始状态由 next_start_state 锁定。",
    },
    "finale": {
        "label": "收束",
        "instruction": "本段为全片结尾，动作与情绪收束，不再开启新的动作线。",
    },
}

# 连续性圣经各锚点必须填写的锁定字段
CHARACTER_LOCK_FIELDS = ("face_shape", "hairstyle", "clothing", "voice")
ENVIRONMENT_LOCK_FIELDS = ("location", "lighting", "palette", "ambience")
PROP_LOCK_FIELDS = ("appearance", "material", "scale")
STYLE_LOCK_FIELDS = ("look", "palette", "film_texture")
CAMERA_LOCK_FIELDS = ("grammar", "lens", "movement")
SOUND_LOCK_FIELDS = ("ambience", "music", "sfx")

# QA 固定检查项（assets/qa-log.template.json 必须与这里一致，测试会校验）
CLIP_CHECK_KEYS = (
    "identity_face_hair",
    "costume",
    "environment",
    "props",
    "action_beats",
    "start_state",
    "end_state",
    "no_sudden_appear_or_disappear",
)
BOUNDARY_CHECK_KEYS = (
    "end_matches_next_start",
    "character_presence",
    "costume_identity",
    "environment",
    "props",
    "motion_eyeline_direction",
    "no_sudden_appear_or_disappear",
)
FINAL_BOOL_KEYS = (
    "stitched_playback_checked",
    "total_duration_checked",
    "audio_continuity_checked",
    "no_missing_or_duplicate_clip",
)
QA_STATUS_VALUES = ("pass", "fail", "pending")
QA_DECISION_VALUES = ("keep", "regenerate", "repair_boundary", "pending")


@dataclass
class Issue:
    """一条可读的校验问题。"""

    path: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"path": self.path, "message": self.message}

    def format(self) -> str:
        return f"[{self.path}] {self.message}"


class DataError(Exception):
    """数据读取/解析失败时抛出，由 CLI 转成可读错误与退出码 2。"""


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and value.strip() != ""


def fmt_num(value: Any) -> str:
    """稳定显示数字：10 -> '10'，7.5 -> '7.5'。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def load_json(path: Path) -> Any:
    """读取 UTF-8 JSON（容忍 BOM），失败时抛出带定位信息的 DataError。"""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError as exc:
        raise DataError(f"找不到文件：{path}") from exc
    except IsADirectoryError as exc:
        raise DataError(f"需要文件路径，但得到的是目录：{path}") from exc
    except UnicodeDecodeError as exc:
        raise DataError(f"文件不是合法 UTF-8：{path}（{exc}）") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise DataError(
            f"JSON 解析失败：{path} 第 {exc.lineno} 行第 {exc.colno} 列：{exc.msg}"
        ) from exc


def dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def ensure_separate_files(inputs: tuple[Path, ...], outputs: tuple[Path, ...]) -> None:
    """在创建目录或打开输出前检查路径。resolve 处理符号链接，samefile 识别硬链接。"""
    def resolved(path: Path) -> Path:
        try:
            return path.resolve()
        except (OSError, RuntimeError) as exc:
            raise DataError(f"无法检查文件路径 {path}（{exc}）") from exc

    def same_file(a: Path, b: Path) -> bool:
        # 先解析再检查硬链接，否则 missing/../alias 在创建 missing 前看起来不存在。
        return a == b or (a.exists() and b.exists() and a.samefile(b))

    sources = [resolved(path) for path in inputs]
    targets = [resolved(path) for path in outputs]
    for index, target in enumerate(outputs):
        path = targets[index]
        for source in sources:
            if same_file(path, source):
                raise DataError(f"输出不能覆盖输入文件 {source}，请更换输出路径：{target}")
        for other in targets[:index]:
            if same_file(path, other):
                raise DataError(f"两个输出不能是同一个文件：{other} 和 {target}")
            if path in other.parents or other in path.parents:
                raise DataError(f"输出文件不能作为另一输出的父目录：{other} 和 {target}")


def ensure_write_target(path: Path) -> None:
    """写入前预检已知路径冲突：目标为目录、父路径不可创建/不可写、已有目标不可写。

    预检不会写入任何目标文件内容：已有目标只探测能否以写模式打开；新目标在父目录
    创建并删除临时探针文件，以便在覆盖其他输出前发现“父目录禁止新建文件”等冲突。
    发现冲突时抛出 DataError（CLI 转 exit 2）。磁盘满、写入过程中权限变化等中途
    I/O 故障仍由 write_text() 捕获并报错。
    """
    if path.exists() and path.is_dir():
        raise DataError(f"无法写入文件：{path}（目标路径是目录）")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        detail = exc.strerror or str(exc)
        raise DataError(f"无法写入文件：{path}（无法创建父目录：{detail}）") from exc
    if path.exists():
        try:
            with open(path, "a+b"):
                pass
        except OSError as exc:
            detail = exc.strerror or str(exc)
            raise DataError(f"无法写入文件：{path}（目标不可写：{detail}）") from exc
        return
    probe_name: str | None = None
    try:
        fd, probe_name = tempfile.mkstemp(prefix=".muse-write-probe-", dir=str(path.parent))
        os.close(fd)
    except OSError as exc:
        detail = exc.strerror or str(exc)
        raise DataError(f"无法写入文件：{path}（父目录不可写，无法新建文件：{detail}）") from exc
    finally:
        if probe_name is not None:
            try:
                os.unlink(probe_name)
            except OSError:
                pass


def write_text(path: Path, text: str) -> None:
    ensure_write_target(path)
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    except OSError as exc:
        detail = exc.strerror or str(exc)
        raise DataError(f"无法写入文件：{path}（{detail}）") from exc


def load_template(path: Path, label: str) -> Any:
    if not path.exists():
        raise DataError(f"找不到{label}：{path}")
    return load_json(path)
