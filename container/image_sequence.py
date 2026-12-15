"""Count the image-producing commits in the first-parent history of main."""

import subprocess
import sys
from pathlib import Path

SEQUENCE_FILE = "container/image_sequence.py"
BUILD_PATHS = (
    "app/",
    "container/",
    "requirements.txt",
    ".dockerignore",
    ":(exclude,glob)app/**/*.md",
    ":(exclude,glob)container/**/*.md",
)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ("git", *args), cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()


def image_sequence(repo: Path) -> str:
    if git(repo, "rev-parse", "--is-shallow-repository") != "false":
        raise ValueError("o cálculo requer histórico Git completo (fetch-depth: 0)")
    anchor = git(
        repo, "log", "--first-parent", "--diff-filter=A", "-1",
        "--format=%H", "HEAD", "--", SEQUENCE_FILE,
    )
    if not anchor:
        raise ValueError("o início do contador ainda não foi registrado no Git")
    previous_changes = git(
        repo, "rev-list", "--count", "--first-parent", f"{anchor}..HEAD", "--", *BUILD_PATHS
    )
    return f"{1 + int(previous_changes):02d}"


def main() -> int:
    try:
        print(image_sequence(Path(__file__).resolve().parents[1]))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        detail = (
            exc.stderr.strip() if isinstance(exc, subprocess.CalledProcessError) and exc.stderr else exc
        )
        print(f"Erro no número da imagem: {detail}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
