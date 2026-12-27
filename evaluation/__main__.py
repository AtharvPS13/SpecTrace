"""Run experiments with explicit provenance and isolated output directories."""

import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode",
        choices=[
            "offline",
            "retrieval",
            "verification",
            "workflow",
            "schedules",
            "live",
            "official",
        ],
    )
    parser.add_argument("--split", choices=["dev", "heldout"], default="dev")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--weights", type=Path)
    parser.add_argument("--limit", type=int)
    parser.add_argument(
        "--structure",
        action="store_true",
        help="Compare greedy graph answers with syntax-constrained decoding",
    )
    parser.add_argument("--kit", type=Path, default=Path("../google-ple"))
    parser.add_argument(
        "--action",
        choices=["validate", "artifacts", "check", "dev", "build"],
        default="validate",
    )
    parser.add_argument("--allow-model-calls", action="store_true")
    parser.add_argument(
        "--skip-original",
        action="store_true",
        help="For source ZIPs without git history",
    )
    args = parser.parse_args()
    out = args.out or Path("runs") / (args.mode + "-" + args.split)
    if args.mode == "official":
        from . import official

        official.run(args.kit, args.action, args.allow_model_calls)
    elif args.mode == "live":
        from . import live

        if (
            not args.weights
            or not args.weights.is_file()
            or (args.limit is not None and args.limit < 1)
        ):
            parser.error(
                "Supply a local Qwen GGUF with --weights and a positive limit if given"
            )
        live.run(args.weights, args.split, out, args.limit, args.structure)
    elif args.mode in ("verification", "schedules"):
        from .experiments import verification

        verification.run(out, not args.skip_original, args.mode == "schedules")
    elif args.mode == "workflow":
        from .experiments import workflow

        workflow.run(out, not args.skip_original)
    elif args.mode == "retrieval":
        from . import retrieval

        retrieval.run(args.split, out)
    else:
        from . import offline

        offline.run(args.split, out)


if __name__ == "__main__":
    main()
