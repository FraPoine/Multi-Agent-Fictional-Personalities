"""Operator-only workflow; translation and approval are separate explicit actions."""

import argparse
import json
from pathlib import Path

from multi_agent_personalities.evaluation.bilingual_benchmark import (
    CONFIG_PATH, approve_bilingual_review, load_prepared, prepare_bilingual_benchmark, translate_bilingual_benchmark,
)
from multi_agent_personalities.evaluation.bilingual_human import analyze_bilingual_benchmark


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="derive approved English trials offline")
    prepare.add_argument("--source-directory", type=Path, required=True)
    prepare.add_argument("--source-output-root", type=Path)
    prepare.add_argument("--output-root", type=Path, default=Path("outputs"))
    prepare.add_argument("--config", type=Path, default=CONFIG_PATH)
    for name in ("translate", "inspect", "approve", "serve", "analyze"):
        command = commands.add_parser(name)
        command.add_argument("benchmark_directory", type=Path)
        if name == "translate":
            command.add_argument("--confirm-live-translation", action="store_true", required=True,
                                 help="one Copilot Fusion Standard translation request, no conversation generation")
        elif name == "approve":
            command.add_argument("--reviewer", required=True)
            command.add_argument("--confirm-reviewed-all", action="store_true", required=True,
                                 help="confirm manual review of all 18 English/Italian pairs, placeholders and identity clues")
        elif name == "serve":
            command.add_argument("--host", default="127.0.0.1")
            command.add_argument("--port", type=int, default=8002)
    args = parser.parse_args(argv)
    if args.command == "prepare":
        print(prepare_bilingual_benchmark(source_directory=args.source_directory, output_root=args.output_root,
                                         source_output_root=args.source_output_root, config_path=args.config))
    elif args.command == "translate":
        print(translate_bilingual_benchmark(args.benchmark_directory))
    elif args.command == "inspect":
        print((args.benchmark_directory / "translation/review.md").read_text())
    elif args.command == "approve":
        _, _, english, _ = load_prepared(args.benchmark_directory)
        print(json.dumps(approve_bilingual_review(args.benchmark_directory, args.reviewer, [trial.trial_id for trial in english]), indent=2))
    elif args.command == "serve":
        import uvicorn
        from multi_agent_personalities.web.bilingual_rater import create_bilingual_rater_app
        uvicorn.run(create_bilingual_rater_app(benchmark_directory=args.benchmark_directory), host=args.host, port=args.port)
    elif args.command == "analyze":
        analyze_bilingual_benchmark(args.benchmark_directory)
        print(args.benchmark_directory / "report.md")
    return 0
