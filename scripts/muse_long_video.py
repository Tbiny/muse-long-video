#!/usr/bin/env python3
"""muse-long-video 命令行入口。

仅使用 Python 3.10+ 标准库：
  init / validate / prompts / qa-init / qa-check

退出码：
  0 成功
  2 输入、结构或校验错误（含 --check 不一致）
  3 提示词受保护核心超出字符预算（文件仍会写出，供检查）
  4 QA 日志结构合法，但尚未达到 final_ready
"""

from __future__ import annotations

import argparse
import os
import shlex
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from muse_skill import __version__
from muse_skill.common import (  # noqa: E402
    ASSETS_DIR,
    EXIT_BUDGET_CORE,
    EXIT_INVALID,
    EXIT_NOT_READY,
    EXIT_OK,
    PROJECT_TEMPLATE,
    WORKFLOW_MODES,
    DataError,
    dump_json,
    ensure_separate_files,
    ensure_write_target,
    fmt_num,
    is_int,
    load_json,
    load_template,
    write_text,
)
from muse_skill.prompts import compile_prompts, render_prompts_markdown  # noqa: E402
from muse_skill.qa import build_checklist, build_qa_log, check_qa_log, format_qa_report  # noqa: E402
from muse_skill.validate import (  # noqa: E402
    ValidationReport,
    format_validation_summary,
    validate_project,
)


def _command_path(path: Path) -> str:
    """让含空格的项目路径在下一步命令中仍是一个参数。"""
    return f'"{path}"' if os.name == "nt" else shlex.quote(str(path))


def _print_errors(errors: list[Any], header: str) -> None:
    print(header, file=sys.stderr)
    for issue in errors:
        print(f"- {issue.format()}", file=sys.stderr)


def _load_and_validate(project_path: Path, strict: bool = False) -> tuple[dict[str, Any] | None, ValidationReport]:
    project = load_json(project_path)
    report = validate_project(project, strict=strict)
    if not report.ok:
        return None, report
    return project, report


def cmd_init(args: argparse.Namespace) -> int:
    template_path = Path(args.template) if args.template else PROJECT_TEMPLATE
    template = load_template(template_path, "项目模板")
    if not isinstance(template, dict):
        raise DataError(f"项目模板顶层必须是 JSON 对象：{template_path}")
    if not isinstance(template.get("project"), dict):
        raise DataError(f"项目模板的 project 必须是 JSON 对象：{template_path}")
    if args.id:
        template["project"]["id"] = args.id
    if args.title:
        template["project"]["title"] = args.title
    if args.workflow_mode:
        if not isinstance(template.get("muse"), dict):
            raise DataError(f"项目模板的 muse 必须是 JSON 对象：{template_path}")
        template["muse"]["workflow_mode"] = args.workflow_mode

    report = validate_project(template)
    if not report.ok:
        _print_errors(report.errors, "模板参数校验失败，未写入任何文件：")
        return EXIT_INVALID

    dest = Path(args.dest)
    if dest.exists() and not dest.is_dir():
        print(f"错误：目标路径已存在且不是目录：{dest}", file=sys.stderr)
        return EXIT_INVALID
    project_file = dest / "project.json"
    ensure_separate_files((template_path,), (project_file,))
    if project_file.exists():
        if not args.force:
            print(
                f"错误：{project_file} 已存在。为避免覆盖已有内容，请加 --force（只会覆盖 project.json，不删除其他文件）。",
                file=sys.stderr,
            )
            return EXIT_INVALID
    elif dest.exists() and any(dest.iterdir()) and not args.force:
        print(
            f"错误：目标目录 {dest} 已存在且非空。请加 --force 只写入 project.json，或换一个目录。",
            file=sys.stderr,
        )
        return EXIT_INVALID

    write_text(project_file, dump_json(template))
    print(f"已从模板创建项目：{project_file}")
    print(
        f"模板内容：{report.summary['clip_count']} 段 / {fmt_num(report.summary['total_duration_sec'])} 秒；"
        f"模式 {report.summary['workflow_mode']}"
    )
    print("后续步骤：")
    project_arg = _command_path(project_file)
    print(f"  1. python scripts/muse_long_video.py validate {project_arg}")
    print(f"  2. python scripts/muse_long_video.py prompts {project_arg} --out {_command_path(dest / 'prompts')}")
    print(f"  3. python scripts/muse_long_video.py qa-init {project_arg}")
    return EXIT_OK


def cmd_validate(args: argparse.Namespace) -> int:
    project_path = Path(args.project)
    project = load_json(project_path)
    report = validate_project(project, strict=args.strict)
    if args.json:
        print(
            dump_json(
                {
                    "ok": report.ok,
                    "strict": bool(args.strict),
                    "errors": [e.as_dict() for e in report.errors],
                    "warnings": [w.as_dict() for w in report.warnings],
                    "summary": report.summary,
                }
            ),
            end="",
        )
    else:
        if report.warnings:
            print("警告：", file=sys.stderr)
            for issue in report.warnings:
                print(f"- {issue.format()}", file=sys.stderr)
        if report.ok:
            print(format_validation_summary(report.summary))
            if args.strict:
                print("strict 模式：无警告。")
        else:
            header = "校验失败：" if not args.strict else "校验失败（strict 模式把警告视为错误）："
            _print_errors(report.errors, header)
    return EXIT_OK if report.ok else EXIT_INVALID


def cmd_prompts(args: argparse.Namespace) -> int:
    if args.budget is not None and args.budget < 100:
        print("错误：--budget 必须是不小于 100 的整数（需容纳身份与首尾状态锁定）。", file=sys.stderr)
        return EXIT_INVALID
    project_path = Path(args.project)
    project, report = _load_and_validate(project_path)
    if project is None:
        _print_errors(report.errors, "项目校验失败，无法编译提示词：")
        return EXIT_INVALID

    pack = compile_prompts(project, budget_override=args.budget)
    markdown = render_prompts_markdown(pack)
    out_dir = Path(args.out)
    md_path = out_dir / "prompts.md"
    json_path = out_dir / "prompts.json"

    if args.check:
        mismatches = []
        for path, expected in ((md_path, markdown), (json_path, dump_json(pack))):
            if not path.exists():
                mismatches.append(f"缺少文件：{path}")
                continue
            try:
                actual = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                raise DataError(f"无法读取提示词文件 {path}，请检查路径和 UTF-8 编码（{exc}）") from exc
            if actual != expected:
                mismatches.append(f"内容与当前 project.json 的编译结果不一致：{path}")
        if pack["over_budget_core"]:
            for rec in pack["clips"]:
                for warning in rec["warnings"]:
                    print(f"警告：{warning}", file=sys.stderr)
            print("错误：受保护核心超出字符预算。请提高 muse.prompt_char_budget 或精简 identity_block。", file=sys.stderr)
            return EXIT_BUDGET_CORE
        if mismatches:
            for item in mismatches:
                print(f"错误：{item}", file=sys.stderr)
            print("提示：运行 prompts 且不带 --check 重新生成提示词包。", file=sys.stderr)
            return EXIT_INVALID
        print(f"提示词包与项目一致：{md_path}，{json_path}")
        return EXIT_OK

    ensure_separate_files((project_path,), (md_path, json_path))
    ensure_write_target(md_path)
    ensure_write_target(json_path)
    write_text(md_path, markdown)
    write_text(json_path, dump_json(pack))
    print(f"提示词包已生成：{md_path}")
    print(f"提示词包已生成：{json_path}")
    print(
        f"模式：{pack['workflow_mode_label']}（{pack['workflow_mode']}）；预算：{pack['prompt_budget']} 字符；"
        f"片段：{pack['clip_count']}"
    )
    for rec in pack["clips"]:
        status = "核心超预算" if rec["over_budget_core"] else ("已安全截断" if rec["truncated_sections"] else "完整")
        print(
            f"- {rec['clip_id']}：{rec['prompt_chars']}/{rec['prompt_budget']} 字符"
            f"（完整版 {rec['full_chars']}，{status}）；负面约束 {rec['negative_chars']}/{pack['negative_char_budget']}"
        )
        for warning in rec["warnings"]:
            print(f"  警告：{warning}", file=sys.stderr)
    if pack["over_budget_core"]:
        print(
            "错误：至少一段的受保护核心超出字符预算。文件已写出供检查，但请提高 muse.prompt_char_budget 或精简 identity_block 后重试。",
            file=sys.stderr,
        )
        return EXIT_BUDGET_CORE
    return EXIT_OK


def cmd_qa_init(args: argparse.Namespace) -> int:
    project_path = Path(args.project)
    project, report = _load_and_validate(project_path)
    if project is None:
        _print_errors(report.errors, "项目校验失败，无法生成 QA 日志：")
        return EXIT_INVALID
    out_path = Path(args.out) if args.out else project_path.parent / "qa-log.json"
    checklist_path = Path(args.checklist) if args.checklist else out_path.parent / "qa-checklist.md"
    ensure_separate_files((project_path,), (out_path, checklist_path))
    existing = [p for p in (out_path, checklist_path) if p.exists()]
    if existing and not args.force:
        joined = "，".join(str(p) for p in existing)
        print(f"错误：{joined} 已存在。为保护已填写的 QA 记录，请加 --force 才会覆盖。", file=sys.stderr)
        return EXIT_INVALID

    log = build_qa_log(project)
    checklist = build_checklist(project)
    ensure_write_target(out_path)
    ensure_write_target(checklist_path)
    write_text(out_path, dump_json(log))
    write_text(checklist_path, checklist)
    print(f"已生成 QA 日志（全部 pending）：{out_path}")
    print(f"已生成 QA 检查清单：{checklist_path}")
    print(f"片段 {len(log['clips'])} 个；边界 {len(log['boundaries'])} 个；填写完成后运行：")
    print(f"  python scripts/muse_long_video.py qa-check {_command_path(project_path)} {_command_path(out_path)}")
    return EXIT_OK


def cmd_qa_check(args: argparse.Namespace) -> int:
    project_path = Path(args.project)
    qa_path = Path(args.qa_log)
    report_path = Path(args.report) if args.report else None
    if report_path is not None:
        ensure_separate_files((project_path, qa_path), (report_path,))
    project, report = _load_and_validate(project_path)
    if project is None:
        _print_errors(report.errors, "项目校验失败，无法校验 QA 日志：")
        return EXIT_INVALID
    log = load_json(qa_path)
    result = check_qa_log(project, log)
    if report_path is not None:
        write_text(report_path, dump_json(result))
    if args.json:
        print(dump_json(result), end="")
    else:
        print(format_qa_report(result))
    if result["structural_errors"]:
        return EXIT_INVALID
    return EXIT_OK if result["final_ready"] else EXIT_NOT_READY


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="muse_long_video.py",
        description="muse-long-video：连续性长视频规划、提示词编译与 QA 校验工具（本地工具，不调用 MuseAI API；单段上限由 project.clip_limit_sec / muse.max_clip_sec 声明，实际生成器时长以你的界面为准）。",
    )
    parser.add_argument("--version", action="version", version=f"muse-long-video {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="命令")

    p_init = sub.add_parser("init", help="从项目模板创建新项目（写入 project.json）")
    p_init.add_argument("dest", help="目标项目目录")
    p_init.add_argument("--id", help="覆盖 project.id")
    p_init.add_argument("--title", help="覆盖 project.title")
    p_init.add_argument("--workflow-mode", choices=WORKFLOW_MODES, help="覆盖 muse.workflow_mode（能力开关需自行匹配）")
    p_init.add_argument("--template", help="自定义项目模板路径（默认 assets/project.template.json）")
    p_init.add_argument("--force", action="store_true", help="覆盖已有 project.json；不会删除目录内其他文件")
    p_init.set_defaults(func=cmd_init)

    p_validate = sub.add_parser("validate", help="校验时长、引用、锁定字段、人物进出画、handoff 与能力配置")
    p_validate.add_argument("project", help="project.json 路径")
    p_validate.add_argument("--strict", action="store_true", help="把警告视为错误")
    p_validate.add_argument("--json", action="store_true", help="输出 JSON 校验报告")
    p_validate.set_defaults(func=cmd_validate)

    p_prompts = sub.add_parser("prompts", help="生成逐段可粘贴的 MuseAI 提示词包（Markdown + JSON）")
    p_prompts.add_argument("project", help="project.json 路径")
    p_prompts.add_argument("--out", required=True, help="输出目录（写入 prompts.md 与 prompts.json）")
    p_prompts.add_argument("--budget", type=int, help="临时覆盖 muse.prompt_char_budget（不小于 100）")
    p_prompts.add_argument("--check", action="store_true", help="不写入，只检查输出目录中的提示词包是否与当前 project.json 一致")
    p_prompts.set_defaults(func=cmd_prompts)

    p_qa_init = sub.add_parser("qa-init", help="生成 QA 日志模板（全 pending）与检查清单")
    p_qa_init.add_argument("project", help="project.json 路径")
    p_qa_init.add_argument("--out", help="QA 日志输出路径（默认项目目录下 qa-log.json）")
    p_qa_init.add_argument("--checklist", help="检查清单输出路径（默认与 QA 日志同目录的 qa-checklist.md）")
    p_qa_init.add_argument("--force", action="store_true", help="覆盖已有 QA 日志与检查清单（保护已填写记录默认拒绝覆盖）")
    p_qa_init.set_defaults(func=cmd_qa_init)

    p_qa_check = sub.add_parser("qa-check", help="校验 QA 日志；全部片段、边界与成片检查通过才判定 final_ready")
    p_qa_check.add_argument("project", help="project.json 路径")
    p_qa_check.add_argument("qa_log", help="qa-log.json 路径")
    p_qa_check.add_argument("--report", help="把 JSON 校验报告写入指定路径")
    p_qa_check.add_argument("--json", action="store_true", help="输出 JSON 校验报告")
    p_qa_check.set_defaults(func=cmd_qa_check)

    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except DataError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return EXIT_INVALID
    except BrokenPipeError:
        return EXIT_OK
    except OSError as exc:
        print(f"文件访问失败：{exc}", file=sys.stderr)
        return EXIT_INVALID


if __name__ == "__main__":
    raise SystemExit(main())
