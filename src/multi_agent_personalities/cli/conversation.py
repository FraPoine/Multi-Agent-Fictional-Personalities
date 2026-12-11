"""CLI for mock and explicitly configured Copilot conversations."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from multi_agent_personalities.application import run_conversation, run_mock_conversation, translate_conversation
from multi_agent_personalities.artifacts import save_conversation_run
from multi_agent_personalities.models import validate_run_id
from multi_agent_personalities.scenario_information import load_scenarios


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
    parser.add_argument("--characters", nargs="+")
    parser.add_argument("--topic", help="English scenario/topic input; input translation is not supported")
    parser.add_argument("--scenario", help="Runtime scenario identifier (see --list-scenarios)")
    parser.add_argument("--list-scenarios", action="store_true")
    parser.add_argument("--information-mode", choices=("shared", "distributed"))
    parser.add_argument("--evidence-rotation", type=int, default=0)
    parser.add_argument("--turn-count", type=_positive_integer, default=6)
    parser.add_argument("--provider", default="mock")
    parser.add_argument("--copilot-model")
    parser.add_argument("--copilot-selection-mode", choices=("fixed", "fusion"))
    parser.add_argument("--copilot-fusion-tier", choices=("standard", "high", "max"))
    parser.add_argument("--prompt-variant", default="baseline_v1")
    parser.add_argument("--trait-amplification", choices=("off", "behavioral_v1"), default="off")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output-root", type=Path, default=Path("outputs"))
    parser.add_argument("--run-id")
    parser.add_argument("--output-language", choices=("en", "it"), default="en")
    parser.add_argument("--translate-run", help="Translate an existing English run; requires --output-language it")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run one conversation, returning a process-style exit code."""
    try:
        args = _parser().parse_args(argv)
        if args.list_scenarios:
            for scenario in load_scenarios():
                print(f"{scenario.scenario_id}: {scenario.title} (v{scenario.version})")
            return 0
        if args.translate_run is not None:
            run_id = validate_run_id(args.translate_run)
            if args.output_language != "it":
                raise ValueError("--translate-run requires --output-language it")
            if (args.characters is not None or args.topic is not None or args.run_id is not None
                    or args.provider != "mock" or args.copilot_model is not None
                    or args.copilot_selection_mode is not None or args.copilot_fusion_tier is not None
                    or args.scenario is not None or args.information_mode is not None or args.evidence_rotation != 0
                    or args.trait_amplification != "off"
                    or args.turn_count != 6 or args.prompt_variant != "baseline_v1" or args.seed != 42):
                raise ValueError("--translate-run uses the persisted provider policy; omit generation options")
            try:
                translation = translate_conversation(output_root=args.output_root, run_id=run_id)
            except (ValueError, OSError) as error:
                print(f"Translation failed: {error}", file=sys.stderr)
                print(f"Run ID: {run_id}")
                print(f"English transcript: {args.output_root / 'conversations' / 'runs' / run_id / 'transcript.md'}")
                return 1
            print(f"Run ID: {run_id}")
            print(f"English transcript: {args.output_root / 'conversations' / 'runs' / run_id / 'transcript.md'}")
            print(f"Italian transcript: {translation.transcript_path}")
            print("Reused existing translation." if translation.reused else "Translation completed.")
            return 0
        if args.characters is None or (args.topic is None and args.scenario is None):
            raise ValueError("required: --characters and --topic or --scenario (or --translate-run)")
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
            **({"scenario_id": args.scenario, "information_mode": args.information_mode,
                "evidence_rotation": args.evidence_rotation}
               if args.scenario is not None or args.information_mode is not None or args.evidence_rotation != 0 else {}),
            turn_count=args.turn_count,
            prompt_variant=args.prompt_variant,
            **({"trait_amplification": args.trait_amplification} if args.trait_amplification != "off" else {}),
            seed=args.seed,
            output_root=args.output_root,
            run_id=args.run_id,
            _save_run=save_conversation_run,
            output_language=args.output_language,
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
    if result.translation_error is not None:
        print(result.translation_error, file=sys.stderr)
        return 1
    if result.translation is not None:
        print(f"Italian transcript: {result.translation.transcript_path}")
    return 0
