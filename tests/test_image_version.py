"""Check version stability, promotion and build paths with real Git commits."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from container.image_version import MAJOR_FILE, image_version


class ImageVersionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "version-test@example.invalid")
        self.git("config", "user.name", "Version test")
        self.git("config", "commit.gpgsign", "false")
        self.commit("app/main.py", "status = 'ok'\n", "app exists before image numbering")

    def git(self, *args):
        return subprocess.run(
            ("git", *args), cwd=self.repo, check=True, capture_output=True, text=True
        ).stdout.strip()

    def commit(self, filepath, body, subject="test change"):
        path = self.repo / filepath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        self.git("add", "--", filepath)
        self.git("commit", "-qm", subject)

    def test_numbering_follows_build_changes_and_not_docs(self):
        self.commit(MAJOR_FILE, "0\n")
        self.assertEqual(image_version(self.repo), "0.1")
        self.commit("README.md", "General docs\n")
        self.commit("app/README.md", "App docs\n")
        self.commit("container/README.md", "Build docs\n")
        self.commit("container/notes/extra.md", "Nested docs\n")
        self.assertEqual(image_version(self.repo), "0.1")
        self.commit("app/main.py", "status = 'up'\n")
        second = self.git("rev-parse", "HEAD")
        self.assertEqual(image_version(self.repo), "0.2")
        self.assertEqual(image_version(self.repo), "0.2")
        self.commit("container/Dockerfile", "FROM scratch\n")
        self.assertEqual(image_version(self.repo), "0.3")
        self.commit("requirements.txt", "# Runtime pins\n")
        self.assertEqual(image_version(self.repo), "0.4")
        self.commit(".dockerignore", "tests/\n")
        self.assertEqual(image_version(self.repo), "0.5")
        self.git("checkout", "--quiet", "--detach", second)
        self.assertEqual(image_version(self.repo), "0.2")

    def test_major_promotion_restarts_at_one(self):
        self.commit(MAJOR_FILE, "0\n")
        self.commit("app/main.py", "status = 'up'\n")
        self.commit(MAJOR_FILE, "1\n")
        self.assertEqual(image_version(self.repo), "1.1")
        self.commit("app/main.py", "status = 'healthy'\n")
        self.assertEqual(image_version(self.repo), "1.2")
        self.commit(MAJOR_FILE, "10\n")
        self.assertEqual(image_version(self.repo), "10.1")

    def test_counts_merge_once_and_ignores_docs_only_merge(self):
        self.commit(MAJOR_FILE, "0\n")
        self.git("switch", "-qc", "feature")
        self.commit("app/main.py", "status = 'up'\n")
        self.commit("app/worker.py", "worker = True\n")
        self.git("switch", "-q", "main")
        self.git("merge", "--no-ff", "--no-edit", "feature")
        self.assertEqual(image_version(self.repo), "0.2")
        self.git("switch", "-qc", "docs")
        self.commit("container/notes/build.md", "Build notes\n")
        self.git("switch", "-q", "main")
        self.git("merge", "--no-ff", "--no-edit", "docs")
        self.assertEqual(image_version(self.repo), "0.2")

    def test_requires_committed_major_and_full_history(self):
        with self.assertRaisesRegex(ValueError, "ainda não foi registrado"):
            image_version(self.repo)
        self.commit(MAJOR_FILE, "0\n")
        shallow = Path(self.tmp.name) / "shallow"
        self.git("clone", "-q", "--depth=1", self.repo.as_uri(), str(shallow))
        with self.assertRaisesRegex(ValueError, "histórico Git completo"):
            image_version(shallow)

    def test_rejects_invalid_or_reused_major(self):
        self.commit(MAJOR_FILE, "0\n")
        self.commit(MAJOR_FILE, "2\n")
        self.commit(MAJOR_FILE, "1\n")
        with self.assertRaisesRegex(ValueError, "não|sem reutilizar"):
            image_version(self.repo)
        self.commit(MAJOR_FILE, "01\n")
        with self.assertRaisesRegex(ValueError, "sem zeros"):
            image_version(self.repo)
