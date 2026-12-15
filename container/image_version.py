"""Compute the image version from the checked out commit and its Git history."""

import re
import subprocess
import sys
from pathlib import Path

MAJOR_FILE = "container/version-major.txt"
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
    ).stdout


def read_major(repo: Path, commit: str) -> int:
    value = git(repo, "show", f"{commit}:{MAJOR_FILE}")
    if not re.fullmatch(r"(0|[1-9][0-9]{0,8})\n?", value):
        raise ValueError(f"{MAJOR_FILE} deve conter um inteiro não negativo e sem zeros à esquerda")
    return int(value)


def image_version(repo: Path) -> str:
    if git(repo, "rev-parse", "--is-shallow-repository").strip() != "false":
        raise ValueError("o cálculo requer histórico Git completo (checkout com fetch-depth: 0)")
    anchors = git(repo, "log", "--first-parent", "-2", "--format=%H", "HEAD", "--", MAJOR_FILE)
    history = anchors.splitlines()
    if not history:
        raise ValueError(f"{MAJOR_FILE} ainda não foi registrado no histórico do Git")

    major = read_major(repo, "HEAD")
    if len(history) > 1 and major <= read_major(repo, history[1]):
        raise ValueError(f"a série em {MAJOR_FILE} deve aumentar sem reutilizar versões")
    previous_changes = git(
        repo, "rev-list", "--count", "--first-parent", f"{history[0]}..HEAD", "--", *BUILD_PATHS
    )
    return f"{major}.{1 + int(previous_changes)}"


def main() -> int:
    try:
        print(image_version(Path(__file__).resolve().parents[1]))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        detail = (
            exc.stderr.strip() if isinstance(exc, subprocess.CalledProcessError) and exc.stderr else exc
        )
        print(f"Erro de versionamento da imagem: {detail}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
