# muse-long-video

An Agent Skill and local toolchain for **continuous long-form video generation**: the per-clip duration limit is declared by the project JSON (`project.clip_limit_sec` / `muse.max_clip_sec`); the tool has no fixed second limit. Actual per-generation duration and capabilities depend on your generator and account — verify them in your own UI; this repository has not verified MuseAI's duration capabilities.

[Download the latest ZIP](https://github.com/Tbiny/muse-long-video/releases/latest) · [中文说明](README.md) · [SKILL.md](SKILL.md) · [Changelog](CHANGELOG.md)

## What it solves

- Multi-clip videos feel disjointed.
- Faces, hairstyles, costumes, environments and props drift between clips.
- Actions, camera moves and eyelines do not connect across clip boundaries.
- Characters appear or disappear without an on-screen cause.

## What it provides

- `SKILL.md`: an operational workflow (requirements → continuity bible → segment/boundary design → prompt compilation → per-clip generation and QA → local repair → capability-based handoff → final stitched review).
- `references/`: concise Chinese guides for the continuity bible, shot planning, prompt formula and budget priorities, transitions and entrances/exits, capability tiers and downgrades, QA/repair, glossary and troubleshooting.
- `scripts/muse_long_video.py`: Python 3.10+ standard-library CLI with `init`, `validate`, `prompts` (Markdown + JSON prompt packs that include verbatim anchors, each prop's per-clip state in the video prompt and optional `state_start` / `state_end` endpoint states in static frame prompts, a protected core, explicit warnings and safe truncation), `qa-init` and `qa-check` (never reports `final_ready` while any clip or boundary is failed, pending or missing). `validate` checks structure and rules only; semantic consistency of free-text states and `lock_fields` must be reviewed manually.
- `assets/`: project JSON template, QA log template, and blank creator-filled templates for capability audits and trial-run records (the repository pre-fills no measured data).
- `tests/`: `unittest` suite covering success and failure paths.
- `examples/`: a complete 60-second / 6-clip Chinese example (with verbatim identity anchors, entrance/exit, cross-clip handoffs, generated prompt pack and checklist, and a validated QA log) plus a boundary-drift repair example. Tests and CI verify that committed prompt packs, checklists and the QA log template are reproducible from the generators.

## Quick start

Download `muse-long-video-1.1.2.zip` from [Releases](https://github.com/Tbiny/muse-long-video/releases/latest) and extract the whole archive. Open a terminal in the folder containing `SKILL.md`, `scripts/` and `assets/`. Use Python 3.10 or newer. No extra packages are required. Replace `python` with `python3` or `py -3` if needed.

```bash
python scripts/muse_long_video.py --version
python scripts/muse_long_video.py validate examples/60s-rain-tea-house/project.json
python scripts/muse_long_video.py prompts examples/60s-rain-tea-house/project.json --out examples/60s-rain-tea-house/prompts --check
python scripts/muse_long_video.py qa-check examples/60s-rain-tea-house/project.json examples/60s-rain-tea-house/qa-log.json
python -m unittest discover -s tests -v
```

Start your own project with `python scripts/muse_long_video.py init my-video`. A fresh QA log is pending, so `qa-check` returns exit code 4 until review is complete. Give each input and output a separate file. The CLI rejects paths pointing to the same file, including hard links and symlinks, before writing (exit code 2), even with `--force`.

## Scope and honesty

- This is a local planning, prompt-compilation and QA-record validation tool whose generation results (including capabilities and duration) have **not** been verified in MuseAI. It does **not** call any MuseAI API and does **not** guarantee model output.
- The per-clip duration limit is declared by the project JSON (`project.clip_limit_sec` / `muse.max_clip_sec`); the tool has no fixed second limit. This is not a verified statement about every MuseAI version or account; actual generator duration and capabilities must be measured in your own UI — this repository has not verified MuseAI's duration capabilities.
- `validate` performs structural and rule checks only (types, required fields, enums, references, verbatim-equality rules). It cannot judge semantic consistency of free-text character/prop states or `lock_fields` against anchors; review those manually with the checklist in `references/continuity-bible.md`.
- Static frame prompts use a prop's `state_start` / `state_end` endpoints when provided (otherwise they fall back to `state`); `scene_cut` / `time_jump` first-frame prompts never inherit the previous scene or previous-only props, and still require in-frame characters from the previous clip to be accounted for.
- Capability switches (`muse.capabilities` / `muse.workflow_mode`) are declared by the creator based on their own UI; no MuseAI buttons, APIs or parameter names are assumed or invented.
- `pass` / `keep` must come from checking real generated material (video or screenshots). When no material has been viewed, leave the corresponding item `pending` and never fill `pass` from prompts, text or sample logs. Check each clip at its first frame, key action point(s) and last frame against identity/costume/environment/prop state (including endpoint and off-frame states), entrances/exits and action beats; compare adjacent boundaries by placing the previous clip's last frame next to the next clip's first frame (continuous boundaries per `end_state == start_state`; cut boundaries per `next_start_state`), checking faces and costumes, environment, props, motion/eyeline and character appearances/disappearances. Record evidence in the existing `notes` fields (no schema change): material path (video/screenshot), viewed time points (first frame / key action / last frame), reviewer and review date; boundary notes record the two frames/screenshots compared side by side. If no material was viewed, keep it `pending` and write “未查看素材” in `notes`. See `references/qa-and-repair.md`.
- Capability and duration measurements are recorded by the creator with `assets/capability-audit.template.md` (untested = 未测, and `false` when written into `project.json`; only personally verified capabilities may be set to `true`), and 2–3 clip trial runs are recorded with `assets/trial-run-record.template.md`. The repository pre-fills no measured data.
- QA logs shipped in `examples/` are demo records, not evidence of real MuseAI renders and not a proven-effective generation recipe.
- All tooling uses Python 3.10+ standard library only and writes UTF-8.
- Licensed under MIT; see [LICENSE](LICENSE).
