"""CLI for mock and explicitly configured Copilot conversations."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from multi_agent_personalities.application import run_conversation, run_mock_conversation
from multi_agent_personalities.artifacts import save_conversation_run


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise ValueError(message)


def _positive_integer(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def _parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(
        description="Run a mock or Copilot conversation with explicit model selection."
    )
    parser.add_argument("--characters", nargs="+", required=True)
    parser.add_argument("--topic", required=True)
    parser.add_argument("--turn-count", type=_positive_integer, default=6)
    parser.add_argument("--provider", default="mock")
    parser.add_argument("--copilot-model")
    parser.add_argument("--copilot-selection-mode", choices=("fixed", "fusion"))
    parser.add_argument("--copilot-fusion-tier", choices=("standard", "high", "max"))
    parser.add_argument("--prompt-variant", default="baseline_v1")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output-root", type=Path, default=Path("outputs"))
    parser.add_argument("--run-id")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run one conversation, returning a process-style exit code."""
    try:
        args = _parser().parse_args(argv)
        options = {}
        service = run_mock_conversation
        if (args.provider != "mock" or args.copilot_model is not None
                or args.copilot_selection_mode is not None or args.copilot_fusion_tier is not None):
            service = run_conversation
            options = {
                "provider": args.provider,
                "copilot_model": args.copilot_model,
                "copilot_selection_mode": args.copilot_selection_mode,
                "copilot_fusion_tier": args.copilot_fusion_tier,
            }
        result = service(
            character_slugs=args.characters,
            topic=args.topic,
            turn_count=args.turn_count,
            prompt_variant=args.prompt_variant,
            seed=args.seed,
            output_root=args.output_root,
            run_id=args.run_id,
            _save_run=save_conversation_run,
            **options,
        )
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    except OSError as error:
        print(
            f"Error: unable to save conversation artifacts: {error}",
            file=sys.stderr,
        )
        return 2

    print("Conversation completed.")
    print(f"Run ID: {result.run_id}")
    print(f"Turns: {len(result.run.messages)}")
    print(f"Artifacts: {result.artifact_directory}")
    print(f"Transcript: {result.transcript_path}")
    return 0
