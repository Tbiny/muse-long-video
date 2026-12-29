"""muse-long-video 的 unittest 测试（仅标准库）。

运行：
    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
CLI = SCRIPTS / "muse_long_video.py"
EXAMPLE_PROJECT = ROOT / "examples" / "60s-rain-tea-house" / "project.json"
EXAMPLE_PROMPTS = ROOT / "examples" / "60s-rain-tea-house" / "prompts"
EXAMPLE_QA = ROOT / "examples" / "60s-rain-tea-house" / "qa-log.json"
EXAMPLE_CHECKLIST = ROOT / "examples" / "60s-rain-tea-house" / "qa-checklist.md"
REPAIR_DIR = ROOT / "examples" / "repair-boundary-drift"
TEMPLATE_PROJECT = ROOT / "assets" / "project.template.json"
QA_TEMPLATE = ROOT / "assets" / "qa-log.template.json"

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from muse_skill import prompts as prompts_mod  # noqa: E402
from muse_skill.common import (  # noqa: E402
    BOUNDARY_CHECK_KEYS,
    CLIP_CHECK_KEYS,
    FINAL_BOOL_KEYS,
    dump_json,
    load_json,
)
from muse_skill.qa import build_checklist, build_qa_log, check_qa_log  # noqa: E402
from muse_skill.validate import validate_project  # noqa: E402


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def cli_env() -> dict:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def run_cli(*args: object) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CLI), *[str(a) for a in args]],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=cli_env(),
    )


def error_paths(report) -> set[str]:
    return {issue.path for issue in report.errors}


def error_text(report) -> str:
    return "\n".join(f"{issue.path} :: {issue.message}" for issue in report.errors)


def fill_all_pass(log: dict) -> dict:
    for clip in log["clips"]:
        clip["status"] = "pass"
        clip["checks"] = {key: "pass" for key in clip["checks"]}
        clip["decision"] = "keep"
    for boundary in log["boundaries"]:
        boundary["status"] = "pass"
        boundary["checks"] = {key: "pass" for key in boundary["checks"]}
        boundary["decision"] = "keep"
    log["final"]["status"] = "pass"
    for key in FINAL_BOOL_KEYS:
        log["final"][key] = True
    return log


# 扫描仓库文本时跳过的缓存/临时/验收产物目录（.studio-acceptance 是外部验收证据归档，不属于产品文本）
REPO_SCAN_SKIP_DIRS = {".git", ".ekko-tmp", "__pycache__", ".venv", ".pytest_cache", ".studio-acceptance", "my-video", "out"}
REPO_SCAN_BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".pdf"}

_SEC_CN = r"10\s*(?:秒|s(?![A-Za-z0-9]))"
_SEC_EN = r"10(?:\.0+)?\s*(?:seconds?|secs?|s)\b"

TEN_SECOND_FORBIDDEN_PATTERNS = (
    # 中文：单次/每次/一次 ... 10 秒或 10s
    re.compile(r"(?:单次|每次|一次)[^。\n；;]{0,12}?(?:只能|仅能|只|最多|大约|约|为|是|有)?[^。\n；;]{0,6}?" + _SEC_CN),
    re.compile(r"(?:只能|仅能|只可|最多只能)[^。\n；;]{0,8}?(?:生成|产出|输出)[^。\n；;]{0,8}?(?:约|大约)?\s*" + _SEC_CN),
    re.compile(r"10\s*(?:秒|s(?![A-Za-z0-9]))[^。\n；;]{0,8}?(?:单次|每次|一次)[^。\n；;]{0,8}?(?:生成|时长|上限|限制)"),
    re.compile(r"MuseAI[^。\n；;]{0,20}?(?:单次|每次|一次)[^。\n；;]{0,12}?" + _SEC_CN),
    # 中文：最长/最大/最高/最长可达/最大时长/最长时间等能力上限表达
    re.compile(r"(?:最长|最大|最高)[^。\n；;]{0,12}?约?\s*" + _SEC_CN),
    # 中文：最多/至多 ... 10 秒（含“最多可以生成”“最多为”“至多 10s”）
    re.compile(r"(?:最多|至多)[^。\n；;，,]{0,10}?约?\s*" + _SEC_CN),
    # 中文：生成/产出/输出 ... 最多/最长 ... 10 秒（“MuseAI 可以生成最多 10 秒的视频”）
    re.compile(
        r"(?:生成|产出|输出|制作)[^。\n；;，,]{0,10}?(?:最多|至多|最长|最大)[^。\n；;，,]{0,8}?(?:为|是|约)?\s*约?\s*"
        + _SEC_CN
    ),
    # 中文：能力/生成/视频/时长上限为 10 秒
    re.compile(
        r"(?:能力上限|生成上限|视频上限|时长上限|时长限制|时长最大|最大时长|最长时间|最长时长|最大长度)"
        r"[^。\n；;]{0,10}?约?\s*" + _SEC_CN
    ),
    # English: maximum/max./longest duration|length ... 10 seconds
    re.compile(
        r"\b(?:maximum|max|longest)\b\.?[^.\n;]{0,25}?\b(?:duration|length)\b[^.\n;]{0,20}?"
        r"~?(?:about|around|approximately|approx\.?)?\s*" + _SEC_EN,
        re.I,
    ),
    # English: maximum/max./longest + video/clip/generation + 10 seconds
    re.compile(
        r"\b(?:maximum|max|longest)\b\.?[^.\n;]{0,25}?\b(?:video|videos|clip|clips|generation|generations|request|requests)\b"
        r"[^.\n;]{0,12}?~?(?:about|around|approximately|approx\.?)?\s*" + _SEC_EN,
        re.I,
    ),
    # English: maximum of 10 seconds / max 10s / maximum 10-second
    re.compile(
        r"\b(?:maximum|max|longest)\b\.?\s*(?:of\s+)?~?" + _SEC_EN,
        re.I,
    ),
    # English: generate/support ... up to / at most / maximum of 10 seconds
    re.compile(
        r"\b(?:generates?|generate|produces?|produce|outputs?|output|supports?|support|allows?|allow|creates?|create)\b"
        r"[^.\n;]{0,30}?\b(?:up to(?:\s+a)?(?:\s+maximum\s+of)?|at most|a maximum of|maximum of|max\.?)\s*"
        r"~?(?:about|around|approximately|approx\.?)?\s*" + _SEC_EN,
        re.I,
    ),
    # English: up to 10 seconds ... video/generation context
    re.compile(
        r"\b(?:up to|at most)\s*~?" + _SEC_EN + r"[^.\n;]{0,30}?"
        r"\b(?:video|videos|generation|generations|clip|clips|per request|per generation)\b",
        re.I,
    ),
    # English: 10-second maximum / 10 seconds max
    re.compile(r"\b10[- ]?(?:second|seconds?|s)\s+(?:max(?:imum)?|longest)\b", re.I),
    # English: Max: 10s / max. duration: 10 seconds
    re.compile(
        r"\b(?:max(?:imum)?|longest)\b\.?(?:\s+(?:duration|length))?\s*[:=]\s*~?" + _SEC_EN,
        re.I,
    ),
    # English: duration/length ... up to 10 seconds
    re.compile(
        r"\b(?:duration|length)\b[^.\n;]{0,10}?\b(?:up to|at most|maximum of|max\.?)\s*~?" + _SEC_EN,
        re.I,
    ),
    # English: single/each/per generation ... 10 seconds
    re.compile(
        r"(?:single|each|per)[- ]?(?:generation|clip|run)[^.\n;]{0,30}?"
        r"(?:only|about|around|approximately|approx\.?|at most|up to|limited to)?\s*~?10\s*(?:seconds?|s)\b",
        re.I,
    ),
    re.compile(
        r"(?:only|about|around|approximately|at most|up to)\s+10\s*(?:seconds?|s)\s+(?:per|each|a)\s+(?:generation|clip|run)",
        re.I,
    ),
    re.compile(
        r"MuseAI[^.\n;]{0,30}?(?:only|about|around|at most|approximately|approx\.?)?\s*~?10\s*(?:seconds?|s)\b[^.\n;]{0,20}?(?:generation|clip|each time)",
        re.I,
    ),
    re.compile(r"10[- ]second\s+(?:single[- ]generation|per[- ]generation|generation)\s+limit", re.I),
    re.compile(
        r"\b(?:only|at most|up to|about|around|approximately)\s+(?:generates?|produces?|outputs?|supports?|allows?|makes?)\s+"
        r"(?:~|about|up to)?\s*10[- ]?(?:second|seconds?|s)\b",
        re.I,
    ),
)

# 按句号/分号/逗号等切分小句后再判断语境：不能因为整行含“本工具”就跳过同一句里独立的产品能力主张。
# 英文句点仅在句末或后接“空格+大写字母”时切分，避免把 “max. duration” 的缩写点误当句界。
TEN_SECOND_CLAUSE_SPLIT_RE = re.compile(r"[。；;！？!?，,]+|(?<!max)(?<!Max)\.(?=\s+[A-Z]|\s*$)")
TEN_SECOND_PRODUCT_SUBJECT_RE = re.compile(
    r"(?:MuseAI|OpenAI|Runway|Pika|Kling|Sora|可灵|即梦|官方)", re.I
)
TEN_SECOND_TOOL_DESIGN_RE = re.compile(
    r"(?:设计上限|设计规则|硬校验|硬上限|规定单段|单段设计|单段上限|单段时长上限|按单段|按每段|"
    r"本工具按单段|本工具的单段|HARD_CLIP_LIMIT_SEC|design limit|design rule|hard validation rule|"
    r"hard limit|per-clip design|single-clip design)",
    re.I,
)


def find_forbidden_ten_second_claims(text: str) -> list[str]:
    """返回文本中把“单次/每次/最大/最长/最多约 10 秒”写成生成能力产品事实的片段。

    按小句判断语境：明确限定为“本工具/本 Skill 的设计上限、硬校验规则”的合规句
    （包括同一行里用逗号/分号/句号分隔的工具规则小句）不命中；同一句里独立出现的
    产品能力主张仍会被拦截。合规的“≤10 秒”“工具设计上限/单段设计上限”
    “以界面实测为准”“本仓库未核实 MuseAI 时长能力”不会命中。
    """
    hits: list[str] = []
    for line in text.splitlines():
        for clause in TEN_SECOND_CLAUSE_SPLIT_RE.split(line):
            clause = clause.strip()
            if not clause:
                continue
            if TEN_SECOND_TOOL_DESIGN_RE.search(clause) and not TEN_SECOND_PRODUCT_SUBJECT_RE.search(clause):
                continue
            for pattern in TEN_SECOND_FORBIDDEN_PATTERNS:
                match = pattern.search(clause)
                if match:
                    hits.append(match.group(0))
                    break
    return hits


def iter_repo_text_paths() -> list[Path]:
    paths: list[Path] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in REPO_SCAN_SKIP_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if path.suffix.lower() in REPO_SCAN_BINARY_SUFFIXES:
            continue
        paths.append(path)
    return sorted(paths)


class InitTests(unittest.TestCase):
    def test_init_creates_valid_project_and_prompts(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "my-film"
            result = run_cli("init", dest, "--id", "my-film-01", "--title", "我的双段测试")
            self.assertEqual(result.returncode, 0, result.stderr)
            project_file = dest / "project.json"
            self.assertTrue(project_file.exists())
            project = load(project_file)
            self.assertEqual(project["project"]["id"], "my-film-01")
            self.assertEqual(project["project"]["title"], "我的双段测试")
            self.assertTrue(validate_project(project).ok)

            validate_result = run_cli("validate", project_file)
            self.assertEqual(validate_result.returncode, 0, validate_result.stderr)
            prompt_result = run_cli("prompts", project_file, "--out", dest / "prompts")
            self.assertEqual(prompt_result.returncode, 0, prompt_result.stderr)
            self.assertTrue((dest / "prompts" / "prompts.md").exists())
            self.assertTrue((dest / "prompts" / "prompts.json").exists())

    def test_init_refuses_overwrite_without_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "film"
            self.assertEqual(run_cli("init", dest).returncode, 0)
            project_file = dest / "project.json"
            original = project_file.read_text(encoding="utf-8")
            project_file.write_text(original + "\n", encoding="utf-8")
            modified = project_file.read_text(encoding="utf-8")

            blocked = run_cli("init", dest, "--title", "覆盖尝试")
            self.assertEqual(blocked.returncode, 2)
            self.assertIn("--force", blocked.stderr)
            self.assertEqual(project_file.read_text(encoding="utf-8"), modified)

            forced = run_cli("init", dest, "--title", "覆盖成功", "--force")
            self.assertEqual(forced.returncode, 0, forced.stderr)
            self.assertEqual(load(project_file)["project"]["title"], "覆盖成功")

    def test_init_rejects_invalid_id_and_incompatible_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad-id"
            result = run_cli("init", bad, "--id", "非法 ID!")
            self.assertEqual(result.returncode, 2)
            self.assertFalse((bad / "project.json").exists())

            bad_mode = Path(tmp) / "bad-mode"
            result = run_cli("init", bad_mode, "--workflow-mode", "first_frame")
            self.assertEqual(result.returncode, 2)
            self.assertIn("muse.capabilities.first_frame", result.stderr)
            self.assertFalse((bad_mode / "project.json").exists())

    def test_init_rejects_non_empty_dir_without_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "occupied"
            dest.mkdir()
            (dest / "keep.txt").write_text("keep", encoding="utf-8")
            result = run_cli("init", dest)
            self.assertEqual(result.returncode, 2)
            self.assertFalse((dest / "project.json").exists())
            result = run_cli("init", dest, "--force")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((dest / "keep.txt").exists())


class TemplateAndQATemplateTests(unittest.TestCase):
    def test_template_project_valid_and_prompts_fit_budget(self):
        project = load(TEMPLATE_PROJECT)
        report = validate_project(project)
        self.assertTrue(report.ok, error_text(report))
        self.assertEqual(report.summary["clip_count"], 2)
        self.assertEqual(report.summary["total_duration_sec"], 20)
        pack = prompts_mod.compile_prompts(project)
        self.assertFalse(pack["over_budget_core"])
        for rec in pack["clips"]:
            self.assertEqual(rec["truncated_sections"], [])
            self.assertLessEqual(rec["prompt_chars"], pack["prompt_budget"])

    def test_qa_template_matches_constants_and_is_pending(self):
        template = load(QA_TEMPLATE)
        self.assertEqual(list(template["clips"][0]["checks"].keys()), list(CLIP_CHECK_KEYS))
        self.assertEqual(list(template["boundaries"][0]["checks"].keys()), list(BOUNDARY_CHECK_KEYS))
        for key in FINAL_BOOL_KEYS:
            self.assertIn(key, template["final"])
        project = load(TEMPLATE_PROJECT)
        result = check_qa_log(project, template)
        self.assertEqual(result["structural_errors"], [])
        self.assertFalse(result["final_ready"])
        self.assertEqual(result["summary"]["clip_ready"], 0)
        self.assertEqual(result["summary"]["boundary_ready"], 0)
        self.assertEqual(build_qa_log(project), template)

    def test_qa_template_matches_built_log(self):
        template = load(QA_TEMPLATE)
        project = load(TEMPLATE_PROJECT)
        self.assertEqual(build_qa_log(project), template)
        self.assertEqual(dump_json(build_qa_log(project)), QA_TEMPLATE.read_text(encoding="utf-8"))

    def test_build_qa_log_and_checklist_from_project(self):
        project = load(TEMPLATE_PROJECT)
        log = build_qa_log(project)
        self.assertEqual([c["clip_id"] for c in log["clips"]], ["c01", "c02"])
        self.assertEqual([b["id"] for b in log["boundaries"]], ["c01->c02"])
        self.assertTrue(all(c["status"] == "pending" for c in log["clips"]))
        checklist = build_checklist(project)
        self.assertIn("逐段检查", checklist)
        self.assertIn("边界检查", checklist)
        for key in CLIP_CHECK_KEYS:
            self.assertIn(key, checklist)
        for key in BOUNDARY_CHECK_KEYS:
            self.assertIn(key, checklist)
        self.assertIn("阿禾", checklist)
        self.assertIn("首帧状态：", checklist)
        self.assertIn("尾帧状态：", checklist)

    def test_capability_audit_and_trial_run_templates_are_blank(self):
        audit = ROOT / "assets" / "capability-audit.template.md"
        trial = ROOT / "assets" / "trial-run-record.template.md"
        prefill_true = re.compile(r'(?i)(?:[:=]\s*true\b|\|\s*true\s*\||"true")')
        for path in (audit, trial):
            self.assertTrue(path.is_file(), f"缺少模板：{path}")
            data = path.read_bytes()
            self.assertFalse(data.startswith(b"\xef\xbb\xbf"), f"{path} 带 UTF-8 BOM")
            content = data.decode("utf-8")
            self.assertIn("未测", content)
            self.assertIn("false", content)
            self.assertIsNone(prefill_true.search(content), f"{path} 似乎预填了 true")
            self.assertNotIn(str(ROOT), content)

        audit_text = audit.read_text(encoding="utf-8")
        for token in (
            "账号",
            "套餐",
            "界面入口",
            "测试日期",
            "文生视频",
            "首帧",
            "首尾帧",
            "参考图",
            "延长",
            "单次最大时长",
            "可用画幅",
            "提示词输入字符限制",
            "测试方法",
            "实际结果",
            "muse.capabilities.text_to_video",
            "muse.capabilities.first_frame",
            "muse.capabilities.first_last_frame",
            "muse.capabilities.reference_image",
            "muse.capabilities.extend",
            "muse.max_clip_sec",
            "muse.aspect_ratios",
            "muse.prompt_char_budget",
            "未测试的项写“未测”",
        ):
            self.assertIn(token, audit_text)

        trial_text = trial.read_text(encoding="utf-8")
        for token in (
            "项目名",
            "试跑日期",
            "能力实测表引用",
            "workflow_mode",
            "身份",
            "服装",
            "道具",
            "动作",
            "边界",
            "重生成次数",
            "遇到的限制",
            "素材证据路径",
            "并排对照",
            "总体结论",
            "未查看素材",
            "capability-audit.template.md",
        ):
            self.assertIn(token, trial_text)

        for rel in ("README.md", "references/capabilities.md", "references/qa-and-repair.md"):
            doc = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("assets/capability-audit.template.md", doc, rel)
            self.assertIn("assets/trial-run-record.template.md", doc, rel)
            self.assertIn("仓库不预填", doc, rel)


class ValidateTests(unittest.TestCase):
    def setUp(self):
        self.base = load(EXAMPLE_PROJECT)

    def project(self) -> dict:
        return copy.deepcopy(self.base)

    def test_example_project_valid(self):
        report = validate_project(self.base)
        self.assertTrue(report.ok, error_text(report))
        self.assertEqual(report.warnings, [])
        self.assertEqual(report.summary["clip_count"], 6)
        self.assertEqual(report.summary["total_duration_sec"], 60)
        self.assertEqual(report.summary["boundary_count"], 5)
        self.assertEqual(report.summary["workflow_mode"], "first_last_frame")

    def assert_invalid(self, project: dict, expected_path: str | None = None, expected_text: str | None = None):
        report = validate_project(project)
        self.assertFalse(report.ok, "期望校验失败但实际通过")
        if expected_path is not None:
            self.assertIn(expected_path, error_paths(report), error_text(report))
        if expected_text is not None:
            self.assertIn(expected_text, error_text(report))
        return report

    def test_duration_limits_and_total(self):
        p = self.project()
        p["clips"][0]["duration_sec"] = 10.5
        self.assert_invalid(p, "clips[0].duration_sec", "project.clip_limit_sec")

        p = self.project()
        p["project"]["target_duration_sec"] = 61
        self.assert_invalid(p, "project.target_duration_sec", "不一致")

        p = self.project()
        p["project"]["clip_limit_sec"] = 11
        self.assert_invalid(p, "project.clip_limit_sec", "muse.max_clip_sec")

        # 30 秒片段：项目把上限声明到 30 后应合法（工具不再有固定 10 秒硬上限）
        p = self.project()
        p["muse"]["max_clip_sec"] = 30
        p["project"]["clip_limit_sec"] = 30
        p["project"]["target_duration_sec"] = 80
        p["clips"][0]["duration_sec"] = 30
        report = validate_project(p)
        self.assertTrue(report.ok, error_text(report))

        # 超过项目声明的上限仍然非法
        p["clips"][0]["duration_sec"] = 30.5
        p["project"]["target_duration_sec"] = 80.5
        self.assert_invalid(p, "clips[0].duration_sec", "project.clip_limit_sec=30 秒")

    def test_reference_checks(self):
        p = self.project()
        p["clips"][0]["environment"] = "moon_base"
        self.assert_invalid(p, "clips[0].environment", "不存在")

        p = self.project()
        p["clips"][0]["characters"][0]["ref"] = "ghost"
        self.assert_invalid(p, "clips[0].characters[0].ref", "不存在")

        p = self.project()
        p["clips"][0]["props"][0]["ref"] = "ghost_prop"
        self.assert_invalid(p, "clips[0].props[0].ref", "不存在")

        p = self.project()
        p["clips"][0]["props"].append(copy.deepcopy(p["clips"][0]["props"][0]))
        self.assert_invalid(p, "clips[0].props[2].ref", "重复")

    def test_required_lock_fields_and_identity_blocks(self):
        p = self.project()
        del p["series_bible"]["identity_anchors"]["characters"]["lin"]["lock_fields"]["hairstyle"]
        self.assert_invalid(
            p, "series_bible.identity_anchors.characters.lin.lock_fields.hairstyle"
        )

        p = self.project()
        p["series_bible"]["identity_anchors"]["environments"]["tea_house"]["identity_block"] = ""
        self.assert_invalid(p, "series_bible.identity_anchors.environments.tea_house.identity_block")

        p = self.project()
        del p["series_bible"]["identity_anchors"]["props"]["red_umbrella"]["lock_fields"]["material"]
        self.assert_invalid(p, "series_bible.identity_anchors.props.red_umbrella.lock_fields.material")

        p = self.project()
        del p["series_bible"]["identity_anchors"]["characters"]["lin"]["costume_block"]
        self.assert_invalid(p, "series_bible.identity_anchors.characters.lin.costume_block")

        p = self.project()
        p["series_bible"]["identity_anchors"]["style"]["identity_block"] = "太短"
        self.assert_invalid(p, "series_bible.identity_anchors.style.identity_block")

        p = self.project()
        p["series_bible"]["negative_constraints"] = []
        self.assert_invalid(p, "series_bible.negative_constraints")

    def test_character_entrance_exit_validation(self):
        p = self.project()
        p["clips"][1]["characters"][1]["entrance"]["note"] = ""
        self.assert_invalid(p, "clips[1].characters[1].entrance.note")

        p = self.project()
        p["clips"][1]["characters"][1]["entrance"]["type"] = "already_in_frame"
        self.assert_invalid(p, "clips[1].characters[1].entrance.type", "不能凭空出现")

        p = self.project()
        p["clips"][5]["characters"][1]["exit"]["type"] = "stays_in_frame"
        self.assert_invalid(p, "clips[5].characters[1].exit.type")

        p = self.project()
        p["clips"][0]["characters"][0]["exit"]["type"] = "walks_out"
        self.assert_invalid(p, "clips[0].characters[0].exit.type")

    def test_character_continuity_across_boundaries(self):
        # 上一段结束时仍在画内，下一段不能重新入画（会表现为突然消失再出现）
        p = self.project()
        p["clips"][1]["characters"][0]["presence"] = "entering"
        p["clips"][1]["characters"][0]["entrance"]["type"] = "walks_in"
        p["clips"][1]["characters"][0]["continuity_from"] = "new"
        self.assert_invalid(p, "clips[1].characters[0].presence", "仍在画内")

        # 上一段结束时仍在画内，本段直接删掉该人物（无 cut 模式）→ 突然消失
        p = self.project()
        p["clips"][1]["characters"] = [p["clips"][1]["characters"][1]]
        self.assert_invalid(p, "clips[1].characters", "不能突然消失")

        # continuing 但上一段并未包含该人物
        p = self.project()
        p["clips"][1]["characters"][1]["presence"] = "continuing"
        p["clips"][1]["characters"][1]["entrance"]["type"] = "already_in_frame"
        p["clips"][1]["characters"][1]["continuity_from"] = "c01"
        self.assert_invalid(p, "clips[1].characters[1].presence", "不在画内")

        # continuity_from 必须等于上一段 ID
        p = self.project()
        p["clips"][2]["characters"][0]["continuity_from"] = "c01"
        self.assert_invalid(p, "clips[2].characters[0].continuity_from")

        # 第一段的 continuing 必须使用 opening
        p = self.project()
        p["clips"][0]["characters"][0]["continuity_from"] = "c99"
        self.assert_invalid(p, "clips[0].characters[0].continuity_from")

    def test_empty_cast_requires_cast_note(self):
        p = self.project()
        p["clips"][0]["characters"] = []
        self.assert_invalid(p, "clips[0].cast_note", "cast_note")
        p = self.project()
        p["clips"][0]["characters"] = []
        p["clips"][0]["cast_note"] = "纯环境空镜，无人物出场。"
        # 其他连续性规则仍可能因后续引用 continuing 而报错，因此这里只断言 cast_note 本身不报错
        report = validate_project(p)
        self.assertNotIn("clips[0].cast_note", error_paths(report))

    def test_state_equality_and_handoff_completeness(self):
        p = self.project()
        p["clips"][0]["handoff"]["next_start_state"] = "另一段完全不同的状态描述。"
        self.assert_invalid(p, "clips[0].handoff.next_start_state")

        p = self.project()
        p["clips"][1]["start_state"] = "另一段完全不同的状态描述。"
        self.assert_invalid(p, "clips[1].start_state", "逐字复用")

        p = self.project()
        p["clips"][0]["handoff"]["to"] = "c03"
        self.assert_invalid(p, "clips[0].handoff.to")

        p = self.project()
        p["clips"][0]["handoff"]["mode"] = "finale"
        self.assert_invalid(p, "clips[0].handoff.mode")

        p = self.project()
        p["clips"][0]["handoff"]["mode"] = "not_a_mode"
        self.assert_invalid(p, "clips[0].handoff.mode")

        p = self.project()
        p["clips"][0]["handoff"]["carry_over"] = ""
        self.assert_invalid(p, "clips[0].handoff.carry_over")

        p = self.project()
        del p["clips"][0]["handoff"]["motion_vector"]
        self.assert_invalid(p, "clips[0].handoff.motion_vector")

        p = self.project()
        different = "另一段完全不同的状态描述。"
        p["clips"][0]["handoff"]["next_start_state"] = different
        p["clips"][1]["start_state"] = different
        self.assert_invalid(p, "clips[0].handoff.next_start_state", "同时逐字等于")

        # 最后一段
        p = self.project()
        p["clips"][5]["handoff"]["to"] = "c01"
        p["clips"][5]["handoff"]["mode"] = "action_match"
        self.assert_invalid(p, "clips[5].handoff.to")
        self.assert_invalid(p, "clips[5].handoff.mode")

        p = self.project()
        p["clips"][5]["handoff"]["next_start_state"] = "不该有"
        self.assert_invalid(p, "clips[5].handoff.next_start_state")

    def test_cut_modes_allow_new_start_state(self):
        p = self.project()
        new_start = "数分钟后，雨势更小，林夏仍坐在原木长桌右侧双手捧着白瓷茶盏。"
        p["clips"][5]["start_state"] = new_start
        p["clips"][4]["handoff"]["next_start_state"] = new_start
        # c05->c06 已经是 time_jump（切镜模式），允许 start_state 与上一段 end_state 不同
        report = validate_project(p)
        self.assertTrue(report.ok, error_text(report))

        # 换成连续模式后同样的状态差异必须报错
        p["clips"][4]["handoff"]["mode"] = "eyeline_match"
        report = validate_project(p)
        self.assertIn("clips[5].start_state", error_paths(report))

    def test_cut_modes_require_previous_visible_character_accounted_for(self):
        # c05->c06 是切镜边界（time_jump / scene_cut）；c05 结束时林夏与周屿都在画内
        for mode in ("time_jump", "scene_cut"):
            # 1) 下一段缺席上一段末仍在画内的人物 → 失败
            p = self.project()
            p["clips"][4]["handoff"]["mode"] = mode
            p["clips"][5]["characters"] = [p["clips"][5]["characters"][1]]  # 只留周屿
            report = self.assert_invalid(p, "clips[5].characters", "不能突然消失")
            self.assertTrue(any("time_jump/scene_cut" in issue.message for issue in report.errors))

            # 2) 上一段人物仍在画内，本段却改成 entering → 失败
            p = self.project()
            p["clips"][4]["handoff"]["mode"] = mode
            p["clips"][5]["characters"][0]["presence"] = "entering"
            p["clips"][5]["characters"][0]["entrance"]["type"] = "walks_in"
            p["clips"][5]["characters"][0]["continuity_from"] = "new"
            self.assert_invalid(p, "clips[5].characters[0].presence", "仍在画内")

            # 3) 本段仍列该人物且 continuing → 通过
            p = self.project()
            p["clips"][4]["handoff"]["mode"] = mode
            report = validate_project(p)
            self.assertTrue(report.ok, error_text(report))

            # 4) 新场景不含林夏：先在上一段安排可见退场，再在下一段删除该人物 → 通过
            p = self.project()
            p["clips"][4]["handoff"]["mode"] = mode
            p["clips"][4]["characters"][0]["presence"] = "exiting"
            p["clips"][4]["characters"][0]["exit"]["type"] = "walks_out"
            p["clips"][4]["characters"][0]["exit"]["note"] = "片段结束前林夏起身从画面右侧木门走出并离开画面。"
            p["clips"][5]["characters"] = [p["clips"][5]["characters"][1]]  # 新场景只保留周屿
            report = validate_project(p)
            self.assertTrue(report.ok, error_text(report))

    def test_props_endpoint_state_fields_are_optional_and_validated(self):
        legacy = self.project()
        for clip in legacy["clips"]:
            for prop in clip["props"]:
                prop.pop("state_start", None)
                prop.pop("state_end", None)
        report = validate_project(legacy)
        self.assertTrue(report.ok, error_text(report))

        for field in ("state_start", "state_end"):
            p = self.project()
            p["clips"][0]["props"][0][field] = ""
            self.assert_invalid(p, f"clips[0].props[0].{field}")
            p = self.project()
            p["clips"][0]["props"][0][field] = 123
            self.assert_invalid(p, f"clips[0].props[0].{field}", "必须是字符串")

        with tempfile.TemporaryDirectory() as tmp:
            bad_path = Path(tmp) / "empty-endpoint.json"
            p = self.project()
            p["clips"][0]["props"][0]["state_start"] = ""
            bad_path.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
            cli = run_cli("validate", bad_path)
            self.assertEqual(cli.returncode, 2)
            self.assertIn("clips[0].props[0].state_start", cli.stderr)
            self.assertNotIn("Traceback", cli.stderr)

    def test_invalid_handoff_mode_array_returns_exit_2(self):
        p = self.project()
        p["clips"][0]["handoff"]["mode"] = []
        with tempfile.TemporaryDirectory() as tmp:
            bad_path = Path(tmp) / "bad-mode-mode.json"
            bad_path.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
            result = run_cli("validate", bad_path)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Traceback", result.stderr)
            self.assertIn("clips[0].handoff.mode", result.stderr)
            self.assertIn("必须是字符串并且为", result.stderr)

            json_result = run_cli("validate", bad_path, "--json")
            self.assertEqual(json_result.returncode, 2)
            self.assertNotIn("Traceback", json_result.stderr)
            payload = json.loads(json_result.stdout)
            self.assertFalse(payload["ok"])
            paths = {item["path"] for item in payload["errors"]}
            self.assertIn("clips[0].handoff.mode", paths)

    def test_action_beats_and_index_limits(self):
        p = self.project()
        p["clips"][0]["action_beats"] = ["一", "二", "三", "四", "五"]
        self.assert_invalid(p, "clips[0].action_beats", "4 个动作节拍")

        # 30 秒片段：节拍上限按每 10 秒 4 个缩放 → 12 个合法、13 个非法
        p = self.project()
        p["muse"]["max_clip_sec"] = 30
        p["project"]["clip_limit_sec"] = 30
        p["project"]["target_duration_sec"] = 80
        p["clips"][0]["duration_sec"] = 30
        p["clips"][0]["action_beats"] = [f"节拍{i}" for i in range(1, 13)]
        report = validate_project(p)
        self.assertTrue(report.ok, error_text(report))
        p["clips"][0]["action_beats"].append("多余")
        self.assert_invalid(p, "clips[0].action_beats", "12 个动作节拍")

        p = self.project()
        p["clips"][0]["action_beats"] = []
        self.assert_invalid(p, "clips[0].action_beats")

        p = self.project()
        p["clips"][1]["index"] = 5
        self.assert_invalid(p, "clips[1].index")

        p = self.project()
        p["clips"][1]["id"] = p["clips"][0]["id"]
        self.assert_invalid(p, "clips[1].id", "重复")

    def test_capability_config_validation(self):
        p = self.project()
        del p["muse"]["capabilities"]["first_last_frame"]
        self.assert_invalid(p, "muse.capabilities.first_last_frame")

        p = self.project()
        p["muse"]["capabilities"]["typo_capability"] = True
        self.assert_invalid(p, "muse.capabilities.typo_capability")

        p = self.project()
        p["muse"]["capabilities"]["first_last_frame"] = False
        self.assert_invalid(p, "muse.capabilities.first_last_frame", "workflow_mode")

        p = self.project()
        p["muse"]["workflow_mode"] = "magic_mode"
        self.assert_invalid(p, "muse.workflow_mode")

        p = self.project()
        p["muse"]["max_clip_sec"] = 8
        self.assert_invalid(p, "project.clip_limit_sec", "不能大于 muse.max_clip_sec")

        p = self.project()
        p["muse"]["aspect_ratios"] = ["16:9"]
        self.assert_invalid(p, "muse.aspect_ratios", "9:16")

        p = self.project()
        p["muse"]["prompt_char_budget"] = 50
        self.assert_invalid(p, "muse.prompt_char_budget", "100")

        p = self.project()
        p["muse"]["prompt_char_budget"] = "2200"
        self.assert_invalid(p, "muse.prompt_char_budget", "整数")

    def test_malformed_project_does_not_crash(self):
        self.assertFalse(validate_project([]).ok)
        self.assertFalse(validate_project({}).ok)
        p = {"schema_version": "1.0", "project": {}, "muse": {}, "series_bible": {}, "clips": []}
        report = validate_project(p)
        self.assertFalse(report.ok)
        self.assertGreater(len(report.errors), 5)

    def test_strict_mode_turns_warning_into_error(self):
        p = self.project()
        p["clips"][0]["title"] = " 雨夜候客 "
        normal = validate_project(p)
        self.assertTrue(normal.ok, error_text(normal))
        self.assertTrue(normal.warnings)
        strict = validate_project(p, strict=True)
        self.assertFalse(strict.ok)
        self.assertIn("clips[0].title", error_paths(strict))

    def test_cli_validate_exit_codes_and_json(self):
        good = run_cli("validate", EXAMPLE_PROJECT)
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertIn("校验通过", good.stdout)

        good_json = run_cli("validate", EXAMPLE_PROJECT, "--json")
        self.assertEqual(good_json.returncode, 0)
        payload = json.loads(good_json.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["summary"]["clip_count"], 6)

        with tempfile.TemporaryDirectory() as tmp:
            bad_path = Path(tmp) / "bad.json"
            p = self.project()
            p["clips"][0]["duration_sec"] = 12
            bad_path.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
            bad = run_cli("validate", bad_path)
            self.assertEqual(bad.returncode, 2)
            self.assertIn("clips[0].duration_sec", bad.stderr)

            missing = run_cli("validate", Path(tmp) / "no-such-file.json")
            self.assertEqual(missing.returncode, 2)
            self.assertIn("找不到文件", missing.stderr)


class PromptsTests(unittest.TestCase):
    def setUp(self):
        self.project = load(EXAMPLE_PROJECT)

    def test_verbatim_anchors_states_and_negatives_in_every_prompt(self):
        pack = prompts_mod.compile_prompts(self.project)
        self.assertFalse(pack["over_budget_core"])
        self.assertEqual(len(pack["clips"]), 6)
        anchors = self.project["series_bible"]["identity_anchors"]
        clips = self.project["clips"]
        for idx, rec in enumerate(pack["clips"]):
            clip = clips[idx]
            prompt = rec["full_prompt"]
            self.assertEqual(rec["safe_prompt"], prompt)
            self.assertEqual(rec["prompt_chars"], rec["full_chars"])
            self.assertLessEqual(rec["prompt_chars"], rec["prompt_budget"])
            self.assertFalse(rec["truncated_sections"])
            self.assertIn(anchors["style"]["identity_block"], prompt)
            self.assertIn(anchors["camera"]["identity_block"], prompt)
            self.assertIn(anchors["sound"]["identity_block"], prompt)
            self.assertIn(anchors["environments"][clip["environment"]]["identity_block"], prompt)
            for ch in clip["characters"]:
                anchor = anchors["characters"][ch["ref"]]
                self.assertIn(anchor["identity_block"], prompt)
                self.assertIn(anchor["costume_block"], prompt)
            for prop in clip["props"]:
                self.assertIn(anchors["props"][prop["ref"]]["identity_block"], prompt)
            self.assertIn(clip["start_state"], prompt)
            self.assertIn(clip["end_state"], prompt)
            self.assertIn(rec["negative_prompt"], prompt)
            for item in self.project["series_bible"]["negative_constraints"]:
                self.assertIn(item, rec["negative_prompt"])
            for item in clip.get("negative", []):
                self.assertIn(item, rec["negative_prompt"])
            for key in CLIP_CHECK_KEYS:
                self.assertTrue(isinstance(key, str) and key)
            if idx > 0:
                self.assertEqual(rec["previous_end_state"], clips[idx - 1]["end_state"])
                self.assertIn(clips[idx - 1]["end_state"], prompt)
                self.assertEqual(rec["start_state"], clips[idx - 1]["end_state"])
                self.assertIn("承接上一段", prompt)
                carry_over = rec["incoming_handoff"]["carry_over"].rstrip("。；;，, ")
                self.assertIn(carry_over, prompt)
            else:
                self.assertIsNone(rec["previous_end_state"])
                self.assertIsNone(rec["incoming_handoff"])

    def test_mode_specific_assets_for_first_last_frame_and_reference(self):
        pack = prompts_mod.compile_prompts(self.project)
        for rec in pack["clips"]:
            assets = rec["mode_assets"]
            self.assertIn("first_frame_prompt", assets)
            self.assertIn("last_frame_prompt", assets)
            self.assertIn("reference_images", assets)
            self.assertNotIn("extend_prompt", assets)
            kinds = {item["kind"] for item in assets["reference_images"]}
            self.assertEqual(kinds, {"environment", "character", "prop"})
            self.assertIn(rec["environment"]["identity_block"], assets["first_frame_prompt"]["prompt"])
            self.assertIn(rec["start_state"], assets["first_frame_prompt"]["prompt"])
            self.assertIn(rec["end_state"], assets["last_frame_prompt"]["prompt"])

        # c02 的周屿是 entering：首帧提示词不应把周屿身份锚点当成在场人物，并要明确提示首帧不要出现
        c02 = pack["clips"][1]
        zhou = self.project["series_bible"]["identity_anchors"]["characters"]["zhou"]
        ff = c02["mode_assets"]["first_frame_prompt"]["prompt"]
        self.assertNotIn(zhou["identity_block"], ff)
        self.assertIn("首帧不要出现", ff)
        self.assertIn("周屿", ff)
        umbrella_anchor = self.project["series_bible"]["identity_anchors"]["props"]["red_umbrella"]["identity_block"]
        umbrella = next(pr for pr in self.project["clips"][1]["props"] if pr["ref"] == "red_umbrella")
        self.assertNotIn(umbrella_anchor, ff)  # at_start=false，首帧不应挂载尚未被带入画面的伞锚点
        self.assertNotIn(umbrella["state_start"], ff)
        self.assertNotIn(umbrella["state"], ff)

        # c06 的周屿是 exiting：尾帧不含周屿身份，且明确写已退场
        c06 = pack["clips"][5]
        lf = c06["mode_assets"]["last_frame_prompt"]["prompt"]
        self.assertNotIn(zhou["identity_block"], lf)
        self.assertIn("已退场", lf)

    def test_text_only_and_other_modes(self):
        template = load(TEMPLATE_PROJECT)
        pack = prompts_mod.compile_prompts(template)
        for rec in pack["clips"]:
            self.assertEqual(rec["mode_assets"], {})
            self.assertTrue(rec["safe_prompt"].startswith("【任务】连续长片"))

        p = copy.deepcopy(template)
        p["muse"]["workflow_mode"] = "first_frame"
        p["muse"]["capabilities"]["first_frame"] = True
        pack = prompts_mod.compile_prompts(p)
        for rec in pack["clips"]:
            self.assertIn("first_frame_prompt", rec["mode_assets"])
            self.assertNotIn("last_frame_prompt", rec["mode_assets"])

        p = copy.deepcopy(template)
        p["muse"]["workflow_mode"] = "extend"
        p["muse"]["capabilities"]["extend"] = True
        pack = prompts_mod.compile_prompts(p)
        first_extend = pack["clips"][0]["mode_assets"]["extend_prompt"]["prompt"]
        second_extend = pack["clips"][1]["mode_assets"]["extend_prompt"]["prompt"]
        self.assertIn("基础段", first_extend)
        self.assertIn("延长段", second_extend)
        self.assertIn(p["clips"][0]["end_state"], second_extend)
        self.assertIn("上一段结束状态", second_extend)

    def test_negative_over_budget_warns_without_truncating(self):
        p = copy.deepcopy(load(TEMPLATE_PROJECT))
        p["muse"]["negative_char_budget"] = 20
        pack = prompts_mod.compile_prompts(p)
        for rec in pack["clips"]:
            self.assertTrue(rec["negative_over_budget"])
            self.assertTrue(any("negative_char_budget" in w for w in rec["warnings"]))
            self.assertIn(rec["negative_prompt"], rec["safe_prompt"])
        self.assertFalse(pack["over_budget_core"])

    def test_safe_truncation_keeps_protected_core(self):
        project = load(TEMPLATE_PROJECT)
        # 模板 c02 完整版约 1499 字符，受保护核心约 1266 字符：1300 触发安全截断且不丢核心
        pack = prompts_mod.compile_prompts(project, budget_override=1300)
        self.assertFalse(pack["over_budget_core"])
        rec = pack["clips"][1]
        self.assertTrue(rec["truncated_sections"])
        self.assertTrue(rec["within_budget"])
        self.assertLessEqual(rec["prompt_chars"], 1300)
        self.assertLess(len(rec["safe_prompt"]), len(rec["full_prompt"]))
        self.assertTrue(any("安全截断" in w for w in rec["warnings"]))
        # P0 全部保留
        anchors = project["series_bible"]["identity_anchors"]
        for ch in project["clips"][1]["characters"]:
            self.assertIn(anchors["characters"][ch["ref"]]["identity_block"], rec["safe_prompt"])
            self.assertIn(anchors["characters"][ch["ref"]]["costume_block"], rec["safe_prompt"])
        self.assertIn(anchors["environments"]["bakery"]["identity_block"], rec["safe_prompt"])
        self.assertIn(anchors["props"]["bread_basket"]["identity_block"], rec["safe_prompt"])
        self.assertIn(project["clips"][1]["props"][0]["state"], rec["safe_prompt"])
        self.assertIn(project["clips"][0]["end_state"], rec["safe_prompt"])
        self.assertIn(project["clips"][1]["start_state"], rec["safe_prompt"])
        self.assertIn(project["clips"][1]["end_state"], rec["safe_prompt"])
        self.assertIn(rec["negative_prompt"], rec["safe_prompt"])
        # 弹性段落被整段移除
        self.assertIn("本段声音", rec["truncated_sections"])
        self.assertNotIn("【本段声音】", rec["safe_prompt"])

    def test_core_overflow_warns_keeps_core_and_cli_exit_3(self):
        project = load(TEMPLATE_PROJECT)
        pack = prompts_mod.compile_prompts(project, budget_override=1000)
        self.assertTrue(pack["over_budget_core"])
        rec = pack["clips"][1]
        self.assertTrue(rec["over_budget_core"])
        self.assertGreater(rec["prompt_chars"], 1000)
        self.assertTrue(any("未截断" in w for w in rec["warnings"]))
        # 核心内容仍然完整（不能丢失身份与首尾状态锁定）
        anchors = project["series_bible"]["identity_anchors"]
        self.assertIn(anchors["characters"]["ahe"]["identity_block"], rec["safe_prompt"])
        self.assertIn(anchors["characters"]["shen"]["identity_block"], rec["safe_prompt"])
        self.assertIn(anchors["environments"]["bakery"]["identity_block"], rec["safe_prompt"])
        self.assertIn(anchors["props"]["bread_basket"]["identity_block"], rec["safe_prompt"])
        self.assertIn(project["clips"][1]["props"][0]["state"], rec["safe_prompt"])
        self.assertIn(project["clips"][0]["end_state"], rec["safe_prompt"])
        self.assertIn(project["clips"][1]["end_state"], rec["safe_prompt"])
        self.assertNotIn("【画面风格（逐字复用）】", rec["safe_prompt"])

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "prompts"
            result = run_cli("prompts", TEMPLATE_PROJECT, "--out", out, "--budget", "1000")
            self.assertEqual(result.returncode, 3)
            self.assertIn("受保护核心", result.stderr)
            self.assertTrue((out / "prompts.md").exists())
            self.assertTrue((out / "prompts.json").exists())

    def test_prompts_cli_write_check_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "prompts"
            missing = run_cli("prompts", TEMPLATE_PROJECT, "--out", out, "--check")
            self.assertEqual(missing.returncode, 2)

            written = run_cli("prompts", TEMPLATE_PROJECT, "--out", out)
            self.assertEqual(written.returncode, 0, written.stderr)
            checked = run_cli("prompts", TEMPLATE_PROJECT, "--out", out, "--check")
            self.assertEqual(checked.returncode, 0, checked.stderr)
            self.assertIn("一致", checked.stdout)

            md = out / "prompts.md"
            md.write_text(md.read_text(encoding="utf-8") + "\n篡改\n", encoding="utf-8")
            tampered = run_cli("prompts", TEMPLATE_PROJECT, "--out", out, "--check")
            self.assertEqual(tampered.returncode, 2)
            self.assertIn("不一致", tampered.stderr)

            small = run_cli("prompts", TEMPLATE_PROJECT, "--out", out, "--budget", "50")
            self.assertEqual(small.returncode, 2)

            truncated = run_cli("prompts", TEMPLATE_PROJECT, "--out", Path(tmp) / "trunc", "--budget", "1300")
            self.assertEqual(truncated.returncode, 0, truncated.stderr)
            self.assertIn("安全截断", truncated.stderr)
            data = json.loads((Path(tmp) / "trunc" / "prompts.json").read_text(encoding="utf-8"))
            self.assertTrue(data["clips"][1]["truncated_sections"])

    def test_markdown_pack_structure(self):
        pack = prompts_mod.compile_prompts(self.project)
        markdown = prompts_mod.render_prompts_markdown(pack)
        self.assertIn("# MuseAI 连续性提示词包", markdown)
        self.assertIn("### 视频提示词（可直接粘贴）", markdown)
        self.assertIn("### 首帧图提示词（静态图，用作本段首帧）", markdown)
        self.assertIn("### 尾帧图提示词（静态图，用作本段尾帧）", markdown)
        self.assertIn("### 参考图挂载清单", markdown)
        for rec in pack["clips"]:
            self.assertIn(f"## 片段 {rec['index']}：{rec['clip_id']}", markdown)
            self.assertIn(rec["safe_prompt"], markdown)
            self.assertIn(rec["mode_assets"]["first_frame_prompt"]["prompt"], markdown)
            self.assertIn(rec["mode_assets"]["last_frame_prompt"]["prompt"], markdown)

    def test_prop_dynamic_states_are_in_video_prompt(self):
        pack = prompts_mod.compile_prompts(self.project)
        for idx, clip in enumerate(self.project["clips"]):
            rec = pack["clips"][idx]
            for prop in clip["props"]:
                self.assertIn(prop["state"], rec["full_prompt"])
                self.assertIn(prop["state"], rec["safe_prompt"])
                rec_prop = next(p for p in rec["props"] if p["id"] == prop["ref"])
                self.assertEqual(rec_prop["state"], prop["state"])
                self.assertEqual(rec_prop["state_start"], prop["state_start"])
                self.assertEqual(rec_prop["state_end"], prop["state_end"])
                self.assertEqual(rec_prop["at_start"], prop.get("at_start", True))
                self.assertEqual(rec_prop["at_end"], prop.get("at_end", True))
            self.assertIn("本段状态：", rec["safe_prompt"])

    def test_prop_state_sentinel_reaches_video_and_safe_prompts(self):
        p = copy.deepcopy(load(TEMPLATE_PROJECT))
        sentinel = "AUDITFIX_SENTINEL_PROP_STATE_9F3"
        p["clips"][0]["props"][0]["state"] = f"阿禾把藤编面包篮放在原木柜台台面上，{sentinel}，篮内三只圆面包朝上。"
        report = validate_project(p)
        self.assertTrue(report.ok, error_text(report))
        pack = prompts_mod.compile_prompts(p)
        rec = pack["clips"][0]
        self.assertIn(sentinel, rec["full_prompt"])
        self.assertIn(sentinel, rec["safe_prompt"])

        truncated = prompts_mod.compile_prompts(p, budget_override=1000)
        trec = truncated["clips"][0]
        self.assertTrue(trec["truncated_sections"])
        self.assertFalse(trec["over_budget_core"])
        self.assertIn(sentinel, trec["safe_prompt"])

    def test_static_frame_prompts_use_prop_endpoint_states(self):
        pack = prompts_mod.compile_prompts(self.project)
        c04_clip = self.project["clips"][3]
        c04 = pack["clips"][3]
        envelope = next(p for p in c04_clip["props"] if p["ref"] == "old_envelope")
        first = c04["mode_assets"]["first_frame_prompt"]["prompt"]
        last = c04["mode_assets"]["last_frame_prompt"]["prompt"]

        self.assertIn("首帧状态：", first)
        self.assertIn(envelope["state_start"], first)
        self.assertIn(c04_clip["start_state"], first)
        self.assertNotIn(envelope["state"], first)
        self.assertNotIn(envelope["state_end"], first)
        self.assertIn("封口朝上", first)
        self.assertNotIn("封口已拆开", first)

        self.assertIn("尾帧状态：", last)
        self.assertIn(envelope["state_end"], last)
        self.assertNotIn(envelope["state_start"], last)
        self.assertNotIn(envelope["state"], last)

    def test_prop_endpoint_flags_filter_static_frames(self):
        pack = prompts_mod.compile_prompts(self.project)
        c02_clip = self.project["clips"][1]
        c02 = pack["clips"][1]
        umbrella = next(p for p in c02_clip["props"] if p["ref"] == "red_umbrella")
        anchor = self.project["series_bible"]["identity_anchors"]["props"]["red_umbrella"]["identity_block"]
        first = c02["mode_assets"]["first_frame_prompt"]["prompt"]
        last = c02["mode_assets"]["last_frame_prompt"]["prompt"]
        self.assertFalse(umbrella["at_start"])
        self.assertTrue(umbrella["at_end"])
        for text in (anchor, umbrella["state"], umbrella["state_start"], umbrella["state_end"]):
            self.assertNotIn(text, first)
        self.assertIn(anchor, last)
        self.assertIn(umbrella["state_end"], last)

        # at_end=false：尾帧不出现该物件及其状态
        p = copy.deepcopy(self.project)
        umbrella_p = next(pr for pr in p["clips"][1]["props"] if pr["ref"] == "red_umbrella")
        umbrella_p["at_end"] = False
        pack2 = prompts_mod.compile_prompts(p)
        last2 = pack2["clips"][1]["mode_assets"]["last_frame_prompt"]["prompt"]
        for text in (anchor, umbrella_p["state"], umbrella_p["state_start"], umbrella_p["state_end"]):
            self.assertNotIn(text, last2)

        # 正向：at_start=true 用 state_start，at_end=true 用 state_end（c01 白瓷茶盏两端状态不同）
        c01_clip = self.project["clips"][0]
        c01 = pack["clips"][0]
        cup = next(pr for pr in c01_clip["props"] if pr["ref"] == "white_cup")
        cup_anchor = self.project["series_bible"]["identity_anchors"]["props"]["white_cup"]["identity_block"]
        first1 = c01["mode_assets"]["first_frame_prompt"]["prompt"]
        last1 = c01["mode_assets"]["last_frame_prompt"]["prompt"]
        self.assertIn(cup_anchor, first1)
        self.assertIn(cup["state_start"], first1)
        self.assertNotIn(cup["state_end"], first1)
        self.assertIn(cup_anchor, last1)
        self.assertIn(cup["state_end"], last1)
        self.assertNotIn(cup["state_start"], last1)

    def test_props_endpoint_fallback_for_legacy_projects(self):
        legacy = copy.deepcopy(self.project)
        for clip in legacy["clips"]:
            for prop in clip["props"]:
                prop.pop("state_start", None)
                prop.pop("state_end", None)
        report = validate_project(legacy)
        self.assertTrue(report.ok, error_text(report))
        pack = prompts_mod.compile_prompts(legacy)
        c04_clip = legacy["clips"][3]
        c04 = pack["clips"][3]
        envelope = next(p for p in c04_clip["props"] if p["ref"] == "old_envelope")
        first = c04["mode_assets"]["first_frame_prompt"]["prompt"]
        last = c04["mode_assets"]["last_frame_prompt"]["prompt"]
        self.assertIn(envelope["state"], first)
        self.assertIn(envelope["state"], last)
        rec_prop = next(p for p in c04["props"] if p["id"] == "old_envelope")
        self.assertIsNone(rec_prop["state_start"])
        self.assertIsNone(rec_prop["state_end"])

    def test_scene_cut_first_frame_uses_new_scene_only(self):
        p = copy.deepcopy(load(TEMPLATE_PROJECT))
        p["muse"]["workflow_mode"] = "first_last_frame"
        p["muse"]["capabilities"]["first_last_frame"] = True
        p["series_bible"]["identity_anchors"]["environments"]["rooftop"] = {
            "display_name": "清晨天台",
            "identity_block": "清晨天台：水泥地面与锈红护栏，远处城市天际线，晨雾未散，冷灰蓝天空。",
            "lock_fields": {
                "location": "建筑顶层天台，边缘是锈红护栏",
                "lighting": "清晨冷灰蓝天光，晨雾散射",
                "palette": "冷灰蓝、水泥灰、锈红",
                "ambience": "高处风声与远处城市低鸣",
            },
        }
        new_start = "清晨天台护栏旁，阿禾双手搭在锈红栏杆上，远处城市天际线在晨雾里，冷灰蓝天光。"
        p["clips"][0]["handoff"]["mode"] = "scene_cut"
        p["clips"][1]["environment"] = "rooftop"
        p["clips"][1]["start_state"] = new_start
        p["clips"][0]["handoff"]["next_start_state"] = new_start
        p["clips"][1]["props"] = []
        report = validate_project(p)
        self.assertTrue(report.ok, error_text(report))

        pack = prompts_mod.compile_prompts(p)
        c02 = pack["clips"][1]
        ff = c02["mode_assets"]["first_frame_prompt"]["prompt"]
        old_end = p["clips"][0]["end_state"]
        bakery_anchor = p["series_bible"]["identity_anchors"]["environments"]["bakery"]["identity_block"]
        old_prop_anchor = p["series_bible"]["identity_anchors"]["props"]["bread_basket"]["identity_block"]
        rooftop_anchor = p["series_bible"]["identity_anchors"]["environments"]["rooftop"]["identity_block"]

        self.assertIn(new_start, ff)
        self.assertIn(rooftop_anchor, ff)
        self.assertIn("不要画入切镜前场景", ff)
        self.assertNotIn(old_end, ff)
        self.assertNotIn(bakery_anchor, ff)
        self.assertNotIn(old_prop_anchor, ff)
        # 仍在场人物按 M2 保留；新入画人物首帧不出现
        self.assertIn(p["series_bible"]["identity_anchors"]["characters"]["ahe"]["identity_block"], ff)
        self.assertNotIn(p["series_bible"]["identity_anchors"]["characters"]["shen"]["identity_block"], ff)
        self.assertIn("首帧不要出现", ff)
        # 视频提示词仍保留切镜前的上一段结束状态作为交接语境
        self.assertIn(old_end, c02["safe_prompt"])
        self.assertIn("上一段结束状态（切镜前，逐字复用）", c02["safe_prompt"])

    def test_time_jump_first_frame_uses_new_time_state_only(self):
        p = copy.deepcopy(self.project)
        old_end = p["clips"][4]["end_state"]
        new_start = (
            "数分钟后雨势已停，窗外青灰夜色转亮，林夏坐在原木长桌右侧，双手捧着冒热气的白瓷茶盏，"
            "嘴角带笑；周屿坐在长桌左侧微笑，双手刚把紫砂茶壶放回桌面中央偏后；"
            "泛黄旧照片与旧信封平放在长桌桌面，红油纸伞靠在门边木桶旁。"
        )
        p["clips"][5]["start_state"] = new_start
        p["clips"][4]["handoff"]["next_start_state"] = new_start
        report = validate_project(p)
        self.assertTrue(report.ok, error_text(report))

        pack = prompts_mod.compile_prompts(p)
        c06 = pack["clips"][5]
        ff = c06["mode_assets"]["first_frame_prompt"]["prompt"]
        anchors = p["series_bible"]["identity_anchors"]
        self.assertIn(new_start, ff)
        self.assertIn("雨势已停", ff)
        self.assertNotIn(old_end, ff)
        self.assertNotIn("窗外细雨。", ff)
        # 仍在场/退场人物与当前 at_start 道具按当前项目保留
        self.assertIn(anchors["characters"]["lin"]["identity_block"], ff)
        self.assertIn(anchors["characters"]["zhou"]["identity_block"], ff)
        cup = next(pr for pr in p["clips"][5]["props"] if pr["ref"] == "white_cup")
        self.assertIn(anchors["props"]["white_cup"]["identity_block"], ff)
        self.assertIn(cup["state_start"], ff)

    def test_continuous_boundary_first_frame_keeps_previous_end_state(self):
        pack = prompts_mod.compile_prompts(self.project)
        c04 = pack["clips"][3]
        ff = c04["mode_assets"]["first_frame_prompt"]["prompt"]
        self.assertIn("上一段结束状态（逐字复用）", ff)
        self.assertIn(self.project["clips"][2]["end_state"], ff)
        self.assertNotIn("切镜首帧提示", ff)

    def test_cli_unwritable_output_returns_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "blocked"
            (out / "prompts.md").mkdir(parents=True)
            result = run_cli("prompts", TEMPLATE_PROJECT, "--out", out)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Traceback", result.stderr)
            self.assertIn("prompts.md", result.stderr)
            self.assertIn("无法写入文件", result.stderr)
            self.assertTrue((out / "prompts.md").is_dir())
            self.assertFalse((out / "prompts.json").exists())

            out2 = Path(tmp) / "blocked-json"
            (out2 / "prompts.json").mkdir(parents=True)
            result2 = run_cli("prompts", TEMPLATE_PROJECT, "--out", out2)
            self.assertEqual(result2.returncode, 2)
            self.assertNotIn("Traceback", result2.stderr)
            self.assertIn("prompts.json", result2.stderr)
            self.assertFalse((out2 / "prompts.md").exists())

            proj_dir = Path(tmp) / "qa-proj"
            proj_dir.mkdir()
            project_path = proj_dir / "project.json"
            project_path.write_text(json.dumps(load(TEMPLATE_PROJECT), ensure_ascii=False), encoding="utf-8")
            blocked_checklist = proj_dir / "qa-checklist.md"
            blocked_checklist.mkdir()
            qa_log = proj_dir / "qa-log.json"
            qa_result = run_cli(
                "qa-init", project_path, "--out", qa_log, "--checklist", blocked_checklist, "--force"
            )
            self.assertEqual(qa_result.returncode, 2)
            self.assertNotIn("Traceback", qa_result.stderr)
            self.assertIn("qa-checklist.md", qa_result.stderr)
            self.assertFalse(qa_log.exists())

    def test_cli_preflight_blocks_partial_write_when_parent_forbids_new_files(self):
        """已有目录禁止新建文件时，prompts 预检必须在写任何目标前失败：旧 prompts.md 字节不变、prompts.json 不创建。"""
        from muse_long_video import main as cli_main
        from muse_skill import common as common_mod

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "fixed-parent"
            out.mkdir()
            md_path = out / "prompts.md"
            json_path = out / "prompts.json"
            original = "test control: previously saved prompts\n"
            md_path.write_text(original, encoding="utf-8")
            stderr = io.StringIO()
            with mock.patch.object(
                common_mod.tempfile, "mkstemp", side_effect=PermissionError(13, "Permission denied")
            ):
                with contextlib.redirect_stderr(stderr):
                    code = cli_main(["prompts", str(TEMPLATE_PROJECT), "--out", str(out)])
            self.assertEqual(code, 2)
            self.assertIn("无法写入文件", stderr.getvalue())
            self.assertIn("prompts.json", stderr.getvalue())
            self.assertEqual(md_path.read_text(encoding="utf-8"), original)
            self.assertFalse(json_path.exists())
            self.assertEqual(sorted(p.name for p in out.iterdir()), ["prompts.md"])

    def test_invalid_project_fails_prompts_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = {"schema_version": "1.0"}
            bad_path = Path(tmp) / "bad.json"
            bad_path.write_text(json.dumps(bad), encoding="utf-8")
            result = run_cli("prompts", bad_path, "--out", Path(tmp) / "p")
            self.assertEqual(result.returncode, 2)
            self.assertFalse((Path(tmp) / "p" / "prompts.md").exists())


class FileSafetyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "带空格 项目"
        self.folder.mkdir()
        self.project = self.folder / "project.json"
        self.project.write_bytes(TEMPLATE_PROJECT.read_bytes())

    def assert_rejected(self, *args):
        result = run_cli(*args)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.project.read_bytes(), TEMPLATE_PROJECT.read_bytes())
        return result.stderr

    def test_init_cannot_replace_its_own_template(self):
        error = self.assert_rejected("init", self.folder, "--template", self.project, "--force", "--id", "new")
        self.assertIn("不能覆盖输入文件", error)

    def test_init_bad_template_sections_return_field_errors(self):
        template = self.folder / "broken.json"
        for key, value, flag, override in (("project", None, "--title", "新片"), ("muse", [], "--workflow-mode", "text_only")):
            with self.subTest(key=key):
                data = load(self.project)
                data[key] = value
                template.write_text(dump_json(data), encoding="utf-8")
                dest = self.folder / "new"
                error = self.assert_rejected("init", dest, "--template", template, flag, override)
                self.assertIn(key, error)
                self.assertFalse(dest.exists())

    def test_prompts_cannot_replace_input_or_touch_other_output(self):
        project = self.folder / "prompts.json"
        project.write_bytes(self.project.read_bytes())
        md = self.folder / "prompts.md"
        md.write_bytes(b"preserve")
        error = self.assert_rejected("prompts", project, "--out", self.folder)
        self.assertIn("不能覆盖输入文件", error)
        self.assertEqual(project.read_bytes(), self.project.read_bytes())
        self.assertEqual(md.read_bytes(), b"preserve")

    def test_check_handles_directories_and_invalid_utf8_without_writing(self):
        md = self.folder / "prompts.md"
        md.mkdir()
        for case in ("directory", "bad encoding"):
            with self.subTest(case=case):
                if case == "bad encoding":
                    md.rmdir()
                    md.write_bytes(b"\xff")
                error = self.assert_rejected("prompts", self.project, "--out", self.folder, "--check")
                self.assertIn("prompts.md", error)
                self.assertFalse((self.folder / "prompts.json").exists())
        self.assertEqual(md.read_bytes(), b"\xff")

    def test_hard_links_cannot_alias_inputs_or_output_pairs(self):
        alias = self.folder / "alias.json"
        try:
            alias.hardlink_to(self.project)
        except OSError as exc:
            self.skipTest(f"hard links unavailable: {exc}")
        self.assert_rejected("qa-check", self.project, QA_TEMPLATE, "--report", alias)
        # 写入时会创建缺少的父目录。在此之前原始路径的 exists() 可能为 False。
        missing = self.folder / "missing"
        self.assert_rejected("qa-check", self.project, QA_TEMPLATE, "--report", missing / ".." / alias.name)
        self.assertFalse(missing.exists())
        self.assert_rejected("qa-init", self.project, "--out", alias, "--force")
        self.assertFalse((self.folder / "qa-checklist.md").exists())
        md = self.folder / "prompts.md"
        md.write_bytes(b"preserve")
        pack = self.folder / "prompts.json"
        pack.hardlink_to(md)
        self.assert_rejected("prompts", self.project, "--out", self.folder)
        self.assert_rejected("qa-init", self.project, "--out", pack, "--checklist", md, "--force")
        self.assertEqual(md.read_bytes(), b"preserve")

    def test_qa_outputs_cannot_be_each_others_parent(self):
        nested = self.folder / "new"
        for log, checklist in ((nested, nested / "x"), (nested / "x", nested)):
            self.assert_rejected("qa-init", self.project, "--out", log, "--checklist", checklist)
            self.assertFalse(nested.exists())

    def test_next_steps_quote_paths_with_spaces(self):
        dest = self.folder / "new project"
        init = run_cli("init", dest)
        self.assertEqual(init.returncode, 0, init.stderr)
        project = dest / "project.json"
        qa = run_cli("qa-init", project)
        self.assertEqual(qa.returncode, 0, qa.stderr)
        for output, command, arguments in (
            (init.stdout, "validate", [project]),
            (init.stdout, "prompts", [project, "--out", dest / "prompts"]),
            (init.stdout, "qa-init", [project]),
            (qa.stdout, "qa-check", [project, dest / "qa-log.json"]),
        ):
            line = next(line for line in output.splitlines() if f".py {command} " in line)
            self.assertEqual(shlex.split(line.split(f".py {command} ")[1]), list(map(str, arguments)))

    def test_prompts_refuses_symlink_to_input_before_any_write(self):
        try:
            (self.folder / "prompts.json").symlink_to(self.project)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")
        self.assert_rejected("prompts", self.project, "--out", self.folder)
        self.assertFalse((self.folder / "prompts.md").exists())


class QaTests(unittest.TestCase):
    def setUp(self):
        self.project = load(TEMPLATE_PROJECT)

    def run_check(self, log: dict):
        return check_qa_log(self.project, log)

    def test_qa_gate_order_instructions_are_executable(self):
        project = load(TEMPLATE_PROJECT)
        checklist = build_checklist(project)
        pack_md = prompts_mod.render_prompts_markdown(prompts_mod.compile_prompts(project))
        for text in (checklist, pack_md):
            self.assertIn("生成第 1 段", text)
            self.assertIn("先检查第", text)
            self.assertIn("8 项全", text)
            self.assertIn("decision=keep", text)
            self.assertIn("全部片段与边界通过后再做成片拼接检查", text)
            self.assertIn("中间阶段", text)
            self.assertNotIn("上一段未通过不要生成下一段", text)
            self.assertNotIn("上一段通过 QA 后再生成下一段", text)
            self.assertNotIn("上一段与它的边界都要在生成下一段前 pass", text)

        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("生成第 1 段", skill)
        self.assertIn("先检查第 N 段本身", skill)
        self.assertIn("中间阶段退出码 4 是预期", skill)
        self.assertNotIn("上一段未通过不生成下一段", skill)
        self.assertNotIn("上一段通过 QA 后再生成下一段", skill)

        qa_ref = (ROOT / "references" / "qa-and-repair.md").read_text(encoding="utf-8")
        self.assertIn("先检查第 N 段本身", qa_ref)
        self.assertIn("中间阶段", qa_ref)
        self.assertNotIn("上一段未通过不要生成下一段", qa_ref)

        shot = (ROOT / "references" / "shot-planning.md").read_text(encoding="utf-8")
        self.assertIn("先检查第 2 段本身", shot)
        self.assertIn("中间阶段 `qa-check` 退出 4 是预期", shot)

    def test_qa_init_and_pending_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            project_path = dest / "project.json"
            project_path.write_text(json.dumps(self.project, ensure_ascii=False), encoding="utf-8")
            init = run_cli("qa-init", project_path)
            self.assertEqual(init.returncode, 0, init.stderr)
            log_path = dest / "qa-log.json"
            checklist_path = dest / "qa-checklist.md"
            self.assertTrue(log_path.exists())
            self.assertTrue(checklist_path.exists())
            log = load(log_path)
            self.assertTrue(all(c["status"] == "pending" for c in log["clips"]))
            self.assertTrue(all(b["status"] == "pending" for b in log["boundaries"]))
            self.assertEqual(log["final"]["status"], "pending")

            check = run_cli("qa-check", project_path, log_path)
            self.assertEqual(check.returncode, 4)
            self.assertIn("final_ready: false", check.stdout)

            blocked = run_cli("qa-init", project_path)
            self.assertEqual(blocked.returncode, 2)
            forced = run_cli("qa-init", project_path, "--force")
            self.assertEqual(forced.returncode, 0, forced.stderr)

            overwrite_project = run_cli("qa-init", project_path, "--out", project_path, "--force")
            self.assertEqual(overwrite_project.returncode, 2)

    def test_qa_check_all_pass_is_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            project_path = Path(tmp) / "project.json"
            log_path = Path(tmp) / "qa-log.json"
            report_path = Path(tmp) / "report.json"
            project_path.write_text(json.dumps(self.project, ensure_ascii=False), encoding="utf-8")
            log_path.write_text(dump_json(fill_all_pass(build_qa_log(self.project))), encoding="utf-8")
            result = run_cli("qa-check", project_path, log_path, "--report", report_path)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("final_ready: true", result.stdout)
            report = load(report_path)
            self.assertTrue(report["final_ready"])
            self.assertEqual(report["structural_errors"], [])

            json_result = run_cli("qa-check", project_path, log_path, "--json")
            self.assertEqual(json_result.returncode, 0)
            self.assertTrue(json.loads(json_result.stdout)["final_ready"])

    def test_qa_check_report_refuses_input_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            project_path = Path(tmp) / "project.json"
            log_path = Path(tmp) / "qa-log.json"
            project_path.write_text(json.dumps(self.project, ensure_ascii=False), encoding="utf-8")
            log_path.write_text(dump_json(fill_all_pass(build_qa_log(self.project))), encoding="utf-8")
            project_before = project_path.read_bytes()
            log_before = log_path.read_bytes()

            for target, expected_unchanged in ((project_path, project_before), (log_path, log_before)):
                result = run_cli("qa-check", project_path, log_path, "--report", str(target))
                self.assertEqual(result.returncode, 2)
                self.assertIn("不能覆盖输入文件", result.stderr)
                self.assertEqual(target.read_bytes(), expected_unchanged)

            # 通过包含 .. 的路径绕到输入文件同样要被拒绝（校验 resolve 后的路径）
            sneaky_project = Path(tmp) / "sub" / ".." / "project.json"
            result = run_cli("qa-check", project_path, log_path, "--report", str(sneaky_project))
            self.assertEqual(result.returncode, 2)
            self.assertIn("不能覆盖输入文件", result.stderr)
            self.assertEqual(project_path.read_bytes(), project_before)

    def test_pending_or_mismatched_clip_not_ready(self):
        log = fill_all_pass(build_qa_log(self.project))
        log["clips"][1]["checks"]["start_state"] = "pending"
        # status=pass 与 pending 检查项矛盾：结构错误，不能静默通过
        result = self.run_check(log)
        self.assertTrue(result["structural_errors"])
        self.assertFalse(result["final_ready"])
        self.assertIn("clips[1].status", {e["path"] for e in result["structural_errors"]})

        log = fill_all_pass(build_qa_log(self.project))
        log["clips"][1]["checks"]["start_state"] = "pending"
        log["clips"][1]["status"] = "pending"
        log["clips"][1]["decision"] = "pending"
        result = self.run_check(log)
        self.assertEqual(result["structural_errors"], [])
        self.assertFalse(result["final_ready"])
        self.assertEqual(result["summary"]["clip_ready"], 1)
        self.assertTrue(any("c02" in reason for reason in result["unready_reasons"]))

    def test_failed_clip_and_decision_not_keep(self):
        log = fill_all_pass(build_qa_log(self.project))
        log["clips"][0]["checks"]["end_state"] = "fail"
        log["clips"][0]["status"] = "fail"
        log["clips"][0]["decision"] = "regenerate"
        result = self.run_check(log)
        self.assertEqual(result["structural_errors"], [])
        self.assertFalse(result["final_ready"])
        self.assertEqual(result["clips"][0]["failed_checks"], ["end_state"])

        log = fill_all_pass(build_qa_log(self.project))
        log["clips"][0]["decision"] = "regenerate"  # 所有检查 pass 但决定重生成
        result = self.run_check(log)
        self.assertEqual(result["structural_errors"], [])
        self.assertFalse(result["final_ready"])

    def test_missing_and_extra_entries_are_structural_errors(self):
        log = fill_all_pass(build_qa_log(self.project))
        del log["clips"][1]
        result = self.run_check(log)
        self.assertTrue(result["structural_errors"])
        self.assertFalse(result["final_ready"])
        self.assertTrue(any("c02" in e["message"] for e in result["structural_errors"]))

        log = fill_all_pass(build_qa_log(self.project))
        del log["boundaries"][0]
        result = self.run_check(log)
        self.assertTrue(result["structural_errors"])
        self.assertFalse(result["final_ready"])

        log = fill_all_pass(build_qa_log(self.project))
        extra = copy.deepcopy(log["clips"][0])
        extra["clip_id"] = "c99"
        log["clips"].append(extra)
        result = self.run_check(log)
        self.assertTrue(result["structural_errors"])

        log = fill_all_pass(build_qa_log(self.project))
        log["boundaries"][0]["mode"] = "scene_cut"
        result = self.run_check(log)
        self.assertTrue(result["structural_errors"])
        self.assertTrue(any("handoff.mode" in e["message"] for e in result["structural_errors"]))

    def test_missing_check_key_and_bad_values(self):
        log = fill_all_pass(build_qa_log(self.project))
        del log["clips"][0]["checks"]["costume"]
        result = self.run_check(log)
        self.assertTrue(any("clips[0].checks.costume" == e["path"] for e in result["structural_errors"]))
        self.assertFalse(result["final_ready"])

        log = fill_all_pass(build_qa_log(self.project))
        log["boundaries"][0]["checks"]["props"] = "ok"
        result = self.run_check(log)
        self.assertFalse(result["final_ready"])
        self.assertTrue(result["structural_errors"])

        log = fill_all_pass(build_qa_log(self.project))
        log["project_id"] = "another-project"
        result = self.run_check(log)
        self.assertTrue(result["structural_errors"])
        self.assertFalse(result["final_ready"])

    def test_final_checks_must_all_be_true(self):
        log = fill_all_pass(build_qa_log(self.project))
        log["final"]["audio_continuity_checked"] = False
        # status=pass 但存在 false：结构错误
        result = self.run_check(log)
        self.assertTrue(result["structural_errors"])
        self.assertFalse(result["final_ready"])

        log = fill_all_pass(build_qa_log(self.project))
        log["final"]["audio_continuity_checked"] = False
        log["final"]["status"] = "pending"
        result = self.run_check(log)
        self.assertEqual(result["structural_errors"], [])
        self.assertFalse(result["final_ready"])

        log = fill_all_pass(build_qa_log(self.project))
        del log["final"]["stitched_playback_checked"]
        result = self.run_check(log)
        self.assertTrue(result["structural_errors"])
        self.assertFalse(result["final_ready"])

    def test_repair_history_validation(self):
        log = fill_all_pass(build_qa_log(self.project))
        log["repair_history"] = [{"clip_id": "c01"}]
        result = self.run_check(log)
        self.assertTrue(any("repair_history[0].action" == e["path"] for e in result["structural_errors"]))
        self.assertFalse(result["final_ready"])
        log["repair_history"][0]["action"] = "重新生成 c01 并复检边界。"
        result = self.run_check(log)
        self.assertEqual(result["structural_errors"], [])
        self.assertTrue(result["final_ready"])

    def test_checklist_marks_off_frame_props_and_endpoint_states(self):
        project = load(EXAMPLE_PROJECT)
        checklist = build_checklist(project)
        pack = prompts_mod.compile_prompts(project)
        anchors = project["series_bible"]["identity_anchors"]["props"]

        def clip_block(markdown: str, clip_id: str) -> str:
            lines = markdown.splitlines()
            start = next(
                i for i, line in enumerate(lines) if line.startswith("### 片段 ") and f"：{clip_id} ·" in line
            )
            end = next(
                (
                    i
                    for i in range(start + 1, len(lines))
                    if lines[i].startswith("### 片段 ") or lines[i].startswith("## 边界检查")
                ),
                len(lines),
            )
            return "\n".join(lines[start:end])

        def prop_line(markdown: str, clip_id: str, ref: str) -> str:
            block = clip_block(markdown, clip_id)
            return next(line for line in block.splitlines() if f"道具（`{ref}`）" in line)

        # 主示例三个 at_start=false 的道具：首帧标“不在画面中”，不把 state_start 当首帧状态，尾帧状态照常显示
        for clip_idx, clip_id, ref in ((1, "c02", "red_umbrella"), (2, "c03", "old_envelope"), (3, "c04", "old_photo")):
            clip = project["clips"][clip_idx]
            prop = next(p for p in clip["props"] if p["ref"] == ref)
            self.assertIs(prop["at_start"], False)
            self.assertIs(prop["at_end"], True)
            line = prop_line(checklist, clip_id, ref)
            self.assertIn(f"本段状态：{prop['state']}", line)
            self.assertIn("首帧：不在画面中（at_start=false，首帧提示词不包含本道具）", line)
            self.assertNotIn("首帧状态：", line)
            self.assertNotIn(prop["state_start"], line)
            self.assertIn(f"尾帧状态：{prop['state_end']}", line)
            # 与首/尾帧提示词同口径：at_start=false 的锚点与状态不进入静态首帧，at_end=true 进入尾帧
            first = pack["clips"][clip_idx]["mode_assets"]["first_frame_prompt"]["prompt"]
            last = pack["clips"][clip_idx]["mode_assets"]["last_frame_prompt"]["prompt"]
            self.assertNotIn(anchors[ref]["identity_block"], first)
            self.assertNotIn(prop["state_start"], first)
            self.assertIn(anchors[ref]["identity_block"], last)
            self.assertIn(prop["state_end"], last)

        # at_start=true 且有 state_start：端点正常显示
        cup = next(p for p in project["clips"][0]["props"] if p["ref"] == "white_cup")
        line = prop_line(checklist, "c01", "white_cup")
        self.assertIn(f"本段状态：{cup['state']}", line)
        self.assertIn(f"首帧状态：{cup['state_start']}", line)
        self.assertIn(f"尾帧状态：{cup['state_end']}", line)
        self.assertNotIn("沿用本段状态", line)

        # 构造 at_end=false：尾帧标“不在画面中”，不把 state_end 当尾帧状态（c03 白瓷茶盏 at_start=true）
        p = copy.deepcopy(project)
        cup_end = next(pr for pr in p["clips"][2]["props"] if pr["ref"] == "white_cup")
        cup_end["at_end"] = False
        sentinel_end = "TAIL_ENDPOINT_SENTINEL_SHOULD_NOT_BE_SHOWN_7C1"
        cup_end["state_end"] = sentinel_end
        checklist_end = build_checklist(p)
        line = prop_line(checklist_end, "c03", "white_cup")
        self.assertIn("尾帧：不在画面中（at_end=false，尾帧提示词不包含本道具）", line)
        self.assertNotIn("尾帧状态：", line)
        self.assertNotIn(sentinel_end, line)
        self.assertIn(f"首帧状态：{cup_end['state_start']}", line)
        pack_end = prompts_mod.compile_prompts(p)
        last = pack_end["clips"][2]["mode_assets"]["last_frame_prompt"]["prompt"]
        self.assertNotIn(anchors["white_cup"]["identity_block"], last)
        self.assertNotIn(sentinel_end, last)

        # 缺省 at_start/at_end 视为在场，并回退到 state 且明确标注
        p = copy.deepcopy(project)
        umbrella = next(pr for pr in p["clips"][1]["props"] if pr["ref"] == "red_umbrella")
        for key in ("at_start", "at_end", "state_start", "state_end"):
            umbrella.pop(key, None)
        checklist_default = build_checklist(p)
        line = prop_line(checklist_default, "c02", "red_umbrella")
        self.assertNotIn("不在画面中", line)
        self.assertIn(f"首帧状态：{umbrella['state']}（未填写 state_start，沿用本段状态）", line)
        self.assertIn(f"尾帧状态：{umbrella['state']}（未填写 state_end，沿用本段状态）", line)
        pack_default = prompts_mod.compile_prompts(p)
        first = pack_default["clips"][1]["mode_assets"]["first_frame_prompt"]["prompt"]
        last = pack_default["clips"][1]["mode_assets"]["last_frame_prompt"]["prompt"]
        self.assertIn(anchors["red_umbrella"]["identity_block"], first)
        self.assertIn(umbrella["state"], first)
        self.assertIn(anchors["red_umbrella"]["identity_block"], last)
        self.assertIn(umbrella["state"], last)

    def test_qa_evidence_requirements_in_checklist_and_docs(self):
        project = load(TEMPLATE_PROJECT)
        checklist = build_checklist(project)
        self.assertEqual(checklist, build_checklist(project))
        for token in (
            "真实画面证据",
            "真实生成素材（视频/截图）",
            "禁止凭提示词、文本或示例日志填 `pass`",
            "首帧、关键动作处、末帧",
            "含端点与画外状态",
            "并排对照",
            "按 `end_state == start_state`",
            "按 `next_start_state`",
            "素材路径（视频/截图）",
            "查看时间点（首帧/关键动作/末帧）",
            "复核者",
            "查看日期",
            "两张帧/截图",
            "未查看素材",
            "`pending`",
        ):
            self.assertIn(token, checklist)
        self.assertNotIn(str(ROOT), checklist)
        self.assertNotRegex(checklist, r"\d{4}-\d{2}-\d{2}")

        example_checklist = (ROOT / "examples" / "60s-rain-tea-house" / "qa-checklist.md").read_text(encoding="utf-8")
        self.assertEqual(example_checklist, build_checklist(load(EXAMPLE_PROJECT)))
        self.assertIn("真实生成素材（视频/截图）", example_checklist)
        self.assertIn("未查看素材", example_checklist)

        docs = {
            "SKILL.md": (ROOT / "SKILL.md").read_text(encoding="utf-8"),
            "references/qa-and-repair.md": (ROOT / "references" / "qa-and-repair.md").read_text(encoding="utf-8"),
            "README.md": (ROOT / "README.md").read_text(encoding="utf-8"),
            "examples/60s-rain-tea-house/README.md": (
                ROOT / "examples" / "60s-rain-tea-house" / "README.md"
            ).read_text(encoding="utf-8"),
        }
        for name, text in docs.items():
            self.assertIn("真实生成素材", text, name)
            self.assertIn("未查看素材", text, name)
            self.assertIn("并排对照", text, name)
            self.assertIn("复核者", text, name)
            self.assertIn("查看日期", text, name)
            self.assertIn("禁止凭提示词、文本或示例日志填 `pass`", text, name)
        readme_en = (ROOT / "README.en.md").read_text(encoding="utf-8")
        for token in ("real generated material", "`pending`", "side by side", "reviewer", "review date", "未查看素材"):
            self.assertIn(token, readme_en)
        qa_ref = docs["references/qa-and-repair.md"]
        self.assertIn("素材：out/c01.mp4", qa_ref)
        self.assertIn("并排对照：out/c01-last.png ↔ out/c02-first.png", qa_ref)
        self.assertIn("并排对照", qa_ref)
        self.assertIn("未查看素材", qa_ref)


class ExampleTests(unittest.TestCase):
    def test_example_validate_and_prompts_are_reproducible(self):
        project = load(EXAMPLE_PROJECT)
        report = validate_project(project)
        self.assertTrue(report.ok, error_text(report))
        self.assertEqual(report.summary["total_duration_sec"], 60)
        self.assertEqual(report.summary["clip_count"], 6)

        validate_cli = run_cli("validate", EXAMPLE_PROJECT)
        self.assertEqual(validate_cli.returncode, 0, validate_cli.stderr)

        pack = prompts_mod.compile_prompts(project)
        self.assertFalse(pack["over_budget_core"])
        self.assertEqual(len(pack["clips"]), 6)
        for rec in pack["clips"]:
            self.assertFalse(rec["over_budget_core"])
            self.assertFalse(rec["truncated_sections"])
            self.assertTrue(rec["within_budget"])
        self.assertEqual(dump_json(pack), (EXAMPLE_PROMPTS / "prompts.json").read_text(encoding="utf-8"))
        self.assertEqual(
            prompts_mod.render_prompts_markdown(pack),
            (EXAMPLE_PROMPTS / "prompts.md").read_text(encoding="utf-8"),
        )
        check = run_cli("prompts", EXAMPLE_PROJECT, "--out", EXAMPLE_PROMPTS, "--check")
        self.assertEqual(check.returncode, 0, check.stderr)

    def test_example_qa_checklist_matches_generated(self):
        project = load(EXAMPLE_PROJECT)
        generated = build_checklist(project)
        self.assertEqual(generated, EXAMPLE_CHECKLIST.read_text(encoding="utf-8"))
        self.assertEqual(generated.encode("utf-8"), EXAMPLE_CHECKLIST.read_bytes())
        self.assertIn("首帧状态：", generated)
        self.assertIn("尾帧状态：", generated)
        self.assertIn("中间阶段", generated)

    def test_example_qa_log_passes(self):
        project = load(EXAMPLE_PROJECT)
        log = load(EXAMPLE_QA)
        result = check_qa_log(project, log)
        self.assertEqual(result["structural_errors"], [], result["structural_errors"])
        self.assertTrue(result["final_ready"], result["unready_reasons"])
        self.assertEqual(result["summary"]["clip_ready"], 6)
        self.assertEqual(result["summary"]["boundary_ready"], 5)
        cli = run_cli("qa-check", EXAMPLE_PROJECT, EXAMPLE_QA)
        self.assertEqual(cli.returncode, 0, cli.stdout + cli.stderr)
        self.assertIn("final_ready: true", cli.stdout)

    def test_repair_example_before_fails_after_passes(self):
        project = load(EXAMPLE_PROJECT)
        before_log = load(REPAIR_DIR / "qa-log-before.json")
        after_log = load(REPAIR_DIR / "qa-log-after.json")

        before = check_qa_log(project, before_log)
        self.assertEqual(before["structural_errors"], [])
        self.assertFalse(before["final_ready"])
        self.assertEqual(before["summary"]["clip_ready"], 3)
        self.assertFalse(before["clips"][3]["ready"])
        self.assertIn("props", before["clips"][3]["failed_checks"])
        self.assertIn("start_state", before["clips"][3]["failed_checks"])
        self.assertFalse(before["boundaries"][2]["ready"])
        self.assertEqual(before["boundaries"][2]["status"], "fail")
        before_cli = run_cli("qa-check", EXAMPLE_PROJECT, REPAIR_DIR / "qa-log-before.json")
        self.assertEqual(before_cli.returncode, 4)
        self.assertIn("final_ready: false", before_cli.stdout)

        after = check_qa_log(project, after_log)
        self.assertEqual(after["structural_errors"], [])
        self.assertTrue(after["final_ready"])
        self.assertEqual(len(after_log["repair_history"]), 1)
        self.assertEqual(after_log["repair_history"][0]["clip_id"], "c04")
        after_cli = run_cli("qa-check", EXAMPLE_PROJECT, REPAIR_DIR / "qa-log-after.json")
        self.assertEqual(after_cli.returncode, 0)
        self.assertIn("final_ready: true", after_cli.stdout)

        pack = prompts_mod.compile_prompts(project)
        c04 = pack["clips"][3]
        repair_text = (REPAIR_DIR / "c04-repair-prompt.md").read_text(encoding="utf-8")
        self.assertIn(c04["safe_prompt"], repair_text)
        self.assertIn(c04["mode_assets"]["first_frame_prompt"]["prompt"], repair_text)
        self.assertIn(project["clips"][2]["end_state"], repair_text)
        self.assertTrue((REPAIR_DIR / "REPAIR.md").exists())
        self.assertTrue((REPAIR_DIR / "qa-check-before.txt").exists())
        self.assertTrue((REPAIR_DIR / "qa-check-after.txt").exists())


class RepositoryHygieneTests(unittest.TestCase):
    ALLOWED_BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".pdf"}
    SKIP_DIRS = {".git", ".ekko-tmp", "__pycache__", ".venv", ".pytest_cache", "my-video", "out"}

    def iter_text_files(self):
        for path in ROOT.rglob("*"):
            if not path.is_file():
                continue
            if any(part in self.SKIP_DIRS for part in path.relative_to(ROOT).parts):
                continue
            if path.suffix.lower() in self.ALLOWED_BINARY_SUFFIXES:
                continue
            yield path

    def test_all_text_files_are_utf8_without_bom(self):
        checked = 0
        for path in self.iter_text_files():
            data = path.read_bytes()
            self.assertFalse(data.startswith(b"\xef\xbb\xbf"), f"{path} 带 UTF-8 BOM")
            try:
                data.decode("utf-8")
            except UnicodeDecodeError as exc:  # pragma: no cover - 失败时才触发
                self.fail(f"{path} 不是合法 UTF-8：{exc}")
            checked += 1
        self.assertGreater(checked, 10)

    def test_no_unfinished_markers(self):
        markers = ("TODO", "FIXME", "TBD", "PLACEHOLDER")
        for path in self.iter_text_files():
            if path.name == "test_muse_long_video.py":
                continue
            text = path.read_text(encoding="utf-8")
            for marker in markers:
                self.assertNotIn(marker, text, f"{path} 含有未完成标记 {marker}")

    def test_required_repo_files_exist(self):
        required = [
            "SKILL.md",
            "README.md",
            "LICENSE",
            ".gitignore",
            "CONTRIBUTING.md",
            ".github/workflows/ci.yml",
            "scripts/muse_long_video.py",
            "assets/project.template.json",
            "assets/qa-log.template.json",
            "assets/capability-audit.template.md",
            "assets/trial-run-record.template.md",
            "references/continuity-bible.md",
            "references/shot-planning.md",
            "references/muse-prompt-formula.md",
            "references/transitions.md",
            "references/capabilities.md",
            "references/qa-and-repair.md",
            "references/glossary-troubleshooting.md",
        ]
        for relative in required:
            self.assertTrue((ROOT / relative).is_file(), f"缺少必需文件：{relative}")

    def test_docs_state_manual_semantic_review_limits(self):
        bible = (ROOT / "references" / "continuity-bible.md").read_text(encoding="utf-8")
        self.assertIn("不验证自由文本的语义一致性", bible)
        self.assertIn("人工复核", bible)
        for token in (
            "characters[].state_start",
            "characters[].state_end",
            "props[].state_start",
            "props[].state_end",
            "lock_fields",
            "presence",
        ):
            self.assertIn(token, bible)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("语义一致性", readme)
        self.assertIn("人工核对", readme)
        glossary = (ROOT / "references" / "glossary-troubleshooting.md").read_text(encoding="utf-8")
        self.assertIn("不判断自由文本的语义一致性", glossary)
        self.assertIn("人工核对", glossary)

    def test_docs_describe_clip_limit_as_project_declared(self):
        readme_zh = (ROOT / "README.md").read_text(encoding="utf-8")
        readme_en = (ROOT / "README.en.md").read_text(encoding="utf-8")
        shot = (ROOT / "references" / "shot-planning.md").read_text(encoding="utf-8")
        bible = (ROOT / "references" / "continuity-bible.md").read_text(encoding="utf-8")
        glossary = (ROOT / "references" / "glossary-troubleshooting.md").read_text(encoding="utf-8")
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        contribution = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        capabilities = (ROOT / "references" / "capabilities.md").read_text(encoding="utf-8")

        self.assertIn("单段上限由项目 JSON 的 `project.clip_limit_sec` 与 `muse.max_clip_sec` 声明", readme_zh)
        self.assertIn("以用户界面实测为准", readme_zh)
        self.assertIn("本仓库未核实 MuseAI 时长能力", readme_zh)
        self.assertNotIn("HARD_CLIP_LIMIT_SEC", readme_zh)
        self.assertNotIn("MuseAI 单次约只能生成 10 秒视频", readme_zh)
        self.assertNotIn("如果未来 MuseAI 支持更长单次生成长度", readme_zh)
        self.assertIn("per-clip duration limit is declared by the project JSON", readme_en)
        self.assertIn("verify them in your own UI", readme_en)
        self.assertIn("has not verified MuseAI's duration capabilities", readme_en)
        self.assertNotIn("single generation is only about 10 seconds", readme_en)
        self.assertIn("项目 JSON 的 `project.clip_limit_sec`", shot)
        self.assertIn("实际生成器的单次时长上限", shot)
        self.assertIn("本仓库不验证外部产品的时长能力", bible)
        self.assertIn("项目 JSON 声明的单段上限", glossary)
        self.assertIn("单段上限由项目 JSON", skill)
        self.assertIn("本仓库未核实 MuseAI 时长能力", skill)
        self.assertIn("单段上限由项目 JSON", contribution)
        self.assertIn("实际生成器单次时长与能力请以你自己的界面实测为准", contribution)
        self.assertIn("本仓库未核实 MuseAI 时长能力", contribution)
        self.assertIn("项目声明的单段上限", capabilities)
        self.assertIn("实际生成器单次时长与能力以用户界面实测为准", capabilities)
        self.assertIn("本仓库未核实 MuseAI 时长能力", capabilities)
        self.assertNotIn("MuseAI 单次约 10 秒", readme_zh)
        self.assertNotIn("MuseAI 约 10 秒单次生成上限", readme_zh)
        for text in (readme_zh, shot, bible, glossary, skill, contribution, capabilities):
            self.assertNotIn("MuseAI 单次约 10 秒", text)
            self.assertNotIn("MuseAI 单次只生成约 10 秒", text)
            self.assertNotIn("单次约 10 秒的生成器", text)

        # 自动扫描仓库文本，拦截把“单次/每次/最大/最长约 10 秒”写成生成能力产品事实的表述。
        # 扫描对象：产品文档、示例/模板文本、生成物、脚本注释与 CLI help（scripts/** 均在 iter_repo_text_paths() 内）。
        # 显式排除项（须存在以便审计）：
        #   - tests/test_muse_long_video.py：本文件含下方违规夹具样例，不能拿夹具自证。
        excluded_with_reasons = {
            (ROOT / "tests" / "test_muse_long_video.py").resolve(): "测试内违规夹具",
        }
        for excluded_path, reason in excluded_with_reasons.items():
            self.assertTrue(excluded_path.is_file(), f"排除项应存在以便审计：{excluded_path}（{reason}）")
        excluded = set(excluded_with_reasons)

        offenders: list[str] = []
        scanned_paths: set[Path] = set()
        for path in iter_repo_text_paths():
            if path.resolve() in excluded:
                continue
            scanned_paths.add(path.resolve())
            for hit in find_forbidden_ten_second_claims(path.read_text(encoding="utf-8")):
                offenders.append(f"{path.relative_to(ROOT)}: {hit}")
        self.assertEqual(offenders, [], "发现把 10 秒写成生成能力产品事实的表述：" + "；".join(offenders))
        self.assertGreater(len(scanned_paths), 20)
        # 产品文档、脚本注释/CLI help 与示例文本必须实际处于扫描范围内
        for required_scanned in (
            "README.md",
            "README.en.md",
            "SKILL.md",
            "CONTRIBUTING.md",
            "references/qa-and-repair.md",
            "scripts/muse_long_video.py",  # CLI help/描述
            "scripts/muse_skill/qa.py",
            "scripts/muse_skill/prompts.py",
            "scripts/muse_skill/common.py",
            "scripts/muse_skill/validate.py",
            "examples/60s-rain-tea-house/README.md",
        ):
            self.assertIn(
                (ROOT / required_scanned).resolve(), scanned_paths, f"{required_scanned} 应在扫描范围内"
            )
        for excluded_path in excluded:
            self.assertNotIn(excluded_path, scanned_paths, f"已排除文件不应出现在扫描集合：{excluded_path}")

        # 合规句不得误报（≤10 秒、工具设计上限、单段设计上限、界面实测与未核实声明）
        for sentence in (
            "每段 ≤10 秒。",
            "本工具按单段最多 10 秒的设计上限规划。",
            "本工具按单段最多 10 秒的设计上限规划多片段连续视频",
            "本工具按单段最长 10 秒的设计上限规划。",
            "本工具按单段最长 10 秒的设计上限规划，实际生成器时长以界面实测为准，本仓库未核实 MuseAI 时长能力。",
            "本工具的单段时长上限为 10 秒（HARD_CLIP_LIMIT_SEC=10），实际生成器时长以界面实测为准。",
            "本工具规定单段最大时长 ≤10 秒。",
            "10 秒是本工具的单段设计上限与硬校验规则（HARD_CLIP_LIMIT_SEC=10）。",
            "10 秒是本工具的单段设计上限与硬校验规则（`HARD_CLIP_LIMIT_SEC = 10`）",
            "实际生成时长以界面实测为准。",
            "实际生成器单次时长与能力以用户界面实测为准，本仓库未核实 MuseAI 时长能力",
            "本仓库未核实 MuseAI 时长能力。",
            "未在 MuseAI 实测验证生成效果。",
            "this tool plans clips with a 10-second per-clip design limit",
            "This tool's per-clip design limit is 10 seconds (`HARD_CLIP_LIMIT_SEC = 10`).",
            "This tool sets a maximum duration of 10 seconds per clip as a design limit.",
            "10 seconds is this tool's per-clip design limit and hard validation rule (`HARD_CLIP_LIMIT_SEC = 10`)",
            "Actual duration must be checked in the UI; this repository has not verified MuseAI duration capabilities.",
        ):
            self.assertEqual(find_forbidden_ten_second_claims(sentence), [], sentence)

        # 违规样例必须命中且命中片段非空（含独立复验 F1 的 5 条漏报、原 3 条漏检与常见近义变体）
        violation_samples: dict[str, tuple[str, ...]] = {
            "中文—能力/最长/最大/最多时长": (
                "MuseAI 可以生成最长 10 秒的视频。",
                "MuseAI 可以生成最多 10 秒的视频。",
                "MuseAI 生成的视频最多为 10 秒。",
                "MuseAI 最多可以生成 10 秒的视频。",
                "MuseAI 的单次生成时长为 10s。",
                "该账号的视频能力可生成的最大时长为 10 秒。",
                "MuseAI 单次最长可达 10 秒。",
                "MuseAI 单次最大时长为 10 秒。",
                "MuseAI 最长时长为 10 秒。",
                "MuseAI 最长时间为 10 秒。",
                "MuseAI 最高可达 10 秒。",
                "MuseAI 视频时长上限为 10 秒。",
                "MuseAI 能力上限为 10 秒。",
                "MuseAI 最多可生成 10 秒视频。",
                "MuseAI 每次生成的视频最长为 10 秒。",
            ),
            "英文—maximum/max/longest duration 位于动词前或作宾语": (
                "MuseAI supports a maximum video duration of 10s per clip.",
                "MuseAI supports a max. duration of 10 seconds.",
                "MuseAI supports a max duration of 10 seconds.",
                "The platform lists a max duration of 10 seconds per request.",
                "MuseAI supports a maximum length of 10s per clip.",
                "MuseAI offers the longest duration of 10 seconds.",
            ),
            "英文—maximum duration is 句型": (
                "Maximum duration is 10 seconds per generation in MuseAI.",
                "MuseAI's max. duration is 10 seconds.",
                "The max duration is 10 seconds.",
                "Longest duration is 10s.",
                "Maximum video length is 10 seconds.",
                "max: 10s",
                "Duration: up to 10 seconds.",
            ),
            "英文—generate/support up to 变体": (
                "MuseAI generates videos up to 10 seconds.",
                "MuseAI supports up to 10 seconds per generation.",
                "MuseAI supports up to a maximum of 10 seconds.",
            ),
            "既有中文/英文违规样例": (
                "MuseAI 单次约只能生成 10 秒视频",
                "单次约 10 秒的生成器",
                "每个账号每次只能生成 10 秒",
                "single generation is only about 10 seconds",
                "MuseAI can only generate 10 seconds per generation",
            ),
            "合规工具规则后紧跟独立产品主张（不得整行略过）": (
                "本工具按单段最长 10 秒的设计上限规划，但 MuseAI 可以生成最多 10 秒的视频。",
                "本工具按单段最长 10 秒的设计上限规划。MuseAI 可以生成最长 10 秒的视频。",
                "This tool's per-clip design limit is 10 seconds (`HARD_CLIP_LIMIT_SEC = 10`). MuseAI supports a max. duration of 10 seconds.",
            ),
        }
        for category, samples in violation_samples.items():
            for sentence in samples:
                hits = find_forbidden_ten_second_claims(sentence)
                self.assertTrue(hits, f"{category} 违规样例未命中：{sentence}")
                self.assertTrue(
                    all(isinstance(hit, str) and hit.strip() for hit in hits),
                    f"{category} 命中片段为空：{sentence}",
                )

    def test_docs_state_untested_museai_generation_and_demo_qa(self):
        readme_zh = (ROOT / "README.md").read_text(encoding="utf-8")
        readme_en = (ROOT / "README.en.md").read_text(encoding="utf-8")
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        example_readme = (ROOT / "examples" / "60s-rain-tea-house" / "README.md").read_text(encoding="utf-8")

        self.assertIn("未在 MuseAI 实测验证生成效果（含能力与时长）", readme_zh)
        self.assertIn("演示记录", readme_zh)
        self.assertIn("不构成经实证有效的生成方案", readme_zh)
        self.assertIn("verified in MuseAI", readme_en)
        self.assertIn("demo records", readme_en)
        self.assertIn("not a proven-effective generation recipe", readme_en)
        self.assertIn("未在 MuseAI 实测验证生成效果（含能力与时长）", skill)
        self.assertIn("演示记录", skill)
        self.assertIn("不构成经实证有效的生成方案", skill)
        self.assertIn("演示用验收记录", example_readme)
        self.assertIn("不构成经实证有效的生成方案", example_readme)
        self.assertIn("不含真实视频路径、复核者或实测证据", example_readme)

    def test_write_failure_claims_are_scoped(self):
        glossary = (ROOT / "references" / "glossary-troubleshooting.md").read_text(encoding="utf-8")
        self.assertNotIn("不会留下只写出一半的输出", glossary)
        self.assertIn(
            "已知路径冲突（目标为目录、父路径不可创建/不可写等）会在写入前预检并报错（退出码 2），不写入任何目标",
            glossary,
        )
        self.assertIn(
            "输出文件仍按顺序写入，磁盘满、权限中途变化等中途 I/O 故障无法保证绝不留下部分输出，失败后应删除残留文件重跑",
            glossary,
        )
        forbidden = re.compile(
            r"(不会留下只写出一半|不留半成品|绝不留残留|绝不会留下|原子替换|原子写入|atomic write|atomically|no partial output|never leaves partial)",
            re.I,
        )
        excluded = {Path(__file__).resolve()}
        offenders: list[str] = []
        for path in iter_repo_text_paths():
            if path.resolve() in excluded:
                continue
            text = path.read_text(encoding="utf-8")
            for line in text.splitlines():
                if forbidden.search(line):
                    offenders.append(f"{path.relative_to(ROOT)}: {line.strip()[:120]}")
        self.assertEqual(offenders, [], "发现未收窄的写入失败绝对化承诺：" + "；".join(offenders))

    def test_skill_frontmatter(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"), "SKILL.md 必须以 YAML frontmatter 开头")
        end = text.find("\n---\n", 4)
        self.assertGreater(end, 0)
        front = text[4:end]
        self.assertIn("name: muse-long-video", front)
        self.assertIn("description:", front)

    def test_docs_use_project_declared_limits_and_scaled_beat_cap(self):
        stale_snippets = (
            "min(project.clip_limit_sec, muse.max_clip_sec, 10)",
            "max_clip_sec > 10",
            "1–4 个动作节拍",
            "硬限制为 ≤4",
            "必须包含 1 到 4 个动作节拍",
            "1–4 个有先后顺序",
        )
        excluded = {Path(__file__).resolve()}
        offenders: list[str] = []
        for path in iter_repo_text_paths():
            if path.resolve() in excluded:
                continue
            text = path.read_text(encoding="utf-8")
            for snippet in stale_snippets:
                if snippet in text:
                    offenders.append(f"{path.relative_to(ROOT)}: {snippet}")
        self.assertEqual(
            offenders,
            [],
            "发现 v1.1.0 残留的固定 10 秒上限 / 固定 1–4 节拍口径：" + "；".join(offenders),
        )
        # 新口径必须写在关键文档里，防止回退
        for name in (
            "README.md",
            "SKILL.md",
            "references/shot-planning.md",
            "references/glossary-troubleshooting.md",
            "references/muse-prompt-formula.md",
        ):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("max(4, ceil(duration_sec / 2.5))", text, name)


if __name__ == "__main__":
    unittest.main()
