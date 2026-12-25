"""CLI for the AI Short Drama Generation project."""

from __future__ import annotations

import argparse
from pathlib import Path

from .project_manager import analyze_project, concat_shots, generate_shots, init_project, print_status


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AI Short Drama Generation CLI (MiniMax H3)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize a new short drama project")
    p_init.add_argument("name", help="Project name")
    p_init.add_argument("--script", type=Path, default=None, help="Optional existing script markdown/text file")

    p_analyze = sub.add_parser("analyze", help="Analyze script.md to auto-generate character/scene refs and shots")
    p_analyze.add_argument("name", help="Project name")
    p_analyze.add_argument("--llm", action="store_true", help="Use OpenAI-compatible LLM (requires LLM_API_KEY)")

    p_status = sub.add_parser("status", help="Show reference upload status and shot generation progress")
    p_status.add_argument("name", help="Project name")

    p_gen = sub.add_parser("generate", help="Generate shot video(s) using MiniMax H3 ComfyUI API")
    p_gen.add_argument("name", help="Project name")
    p_gen.add_argument("--shot", default=None, help="Specific shot ID (e.g. SH001)")
    p_gen.add_argument("--all", action="store_true", help="Generate all shots with uploaded reference images")
    p_gen.add_argument("--dry-run", action="store_true", help="Preview generation plan without calling ComfyUI")

    p_concat = sub.add_parser("concat", help="Concatenate generated shot videos with ffmpeg")
    p_concat.add_argument("name", help="Project name")
    p_concat.add_argument("--out", default="final_drama.mp4", help="Output filename under outputs/final/")

    p_ui = sub.add_parser("ui", help="Launch the local Web UI")
    p_ui.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    p_ui.add_argument("--port", type=int, default=8787, help="Bind port (default: 8787)")

    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.command == "init":
        pdir = init_project(args.name, script_path=args.script)
        print(f"[INFO] Initialized project: {pdir}")
    elif args.command == "analyze":
        todo = analyze_project(args.name, use_llm=args.llm)
        print(f"[INFO] Analysis complete. Reference checklist written to: {todo}")
    elif args.command == "status":
        print_status(args.name)
    elif args.command == "generate":
        generate_shots(args.name, shot_id=args.shot, generate_all=args.all, dry_run=args.dry_run)
    elif args.command == "concat":
        concat_shots(args.name, output_name=args.out)
    elif args.command == "ui":
        from .web_ui import run_ui

        run_ui(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
