"""Thin adapter to the public kit. Only static validation runs by default."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(kit: Path, action: str, allow_model_calls: bool):
    kit = kit.resolve()
    if not (kit / "kit" / "__main__.py").is_file():
        raise ValueError("Specify Google's PLE checkout with --kit")
    if action in ("dev", "check") and not allow_model_calls:
        raise ValueError("Model and judge use requires explicit --allow-model-calls")
    if action == "dev":
        cmd = ["eval/run.py", str(ROOT), "--trials", "1", "--no-export"]
    elif action in ("validate", "artifacts", "check", "build"):
        cmd = ["-m", "kit", action, str(ROOT)]
        if action == "check":
            cmd += ["--cancel-test"]
    else:
        raise ValueError("unsupported kit operation")
    subprocess.run(["uv", "run", "python", *cmd], cwd=kit, check=True)
