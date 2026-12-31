import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from app.indexing.snapshot import Limits, SnapshotError, ingest


@unittest.skipUnless(shutil.which("git"), "Git is required")
class GitSnapshotTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(prefix="codesentinel-test-")
        self.addCleanup(directory.cleanup)
        self.repo = Path(directory.name)
        self.git("init", "--quiet")
        self.git("config", "core.autocrlf", "false")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "user.name", "CodeSentinel Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "core.hooksPath", ".git/no-fixture-hooks")

    def git(self, *args):
        return (
            subprocess.run(
                ["git", "-C", str(self.repo), *args], check=True, capture_output=True
            )
            .stdout.strip()
            .decode("utf-8")
        )

    def put(self, name, content):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(
            content.encode("utf-8") if isinstance(content, str) else content
        )

    def commit(self):
        self.git("add", "--all")
        self.git("commit", "--quiet", "-m", "Add fixture snapshot")
        return self.git("rev-parse", "HEAD")

    def test_reads_pinned_commit_with_exact_nested_citations(self):
        source = (
            "import pathlib\r\n"
            'pathlib.Path("executed").touch()\r\n'
            "\r\n"
            "class Café:\r\n"
            "    @staticmethod\r\n"
            "    async def run(\r\n"
            "        value,\r\n"
            "    ):\r\n"
            "        def inner():\r\n"
            '            return "a\u2028b"\r\n'
            "        return inner()\r\n"
        )
        self.put("src/example.py", source)
        self.put("removed.md", "Old content")
        first = self.commit()
        self.git("mv", "src/example.py", "src/renamed.py")
        self.git("rm", "removed.md")
        second = self.commit()
        self.put("src/renamed.py", "dirty = True\n")

        snapshot = ingest(self.repo, first.upper())
        self.assertEqual(snapshot.commit, first)
        self.assertEqual(
            [item.path for item in snapshot.files], ["removed.md", "src/example.py"]
        )
        self.assertEqual(
            snapshot.files[1].sha256, hashlib.sha256(source.encode("utf-8")).hexdigest()
        )
        chunks = [chunk for chunk in snapshot.chunks if chunk.path == "src/example.py"]
        self.assertEqual(
            [(chunk.symbol, chunk.start_line, chunk.end_line) for chunk in chunks],
            [
                (None, 1, 3),
                ("Café", 4, 4),
                ("Café.run", 5, 8),
                ("Café.run.inner", 9, 10),
                ("Café.run", 11, 11),
            ],
        )
        lines = list(StringIO(source, newline=""))
        for chunk in chunks:
            self.assertEqual(chunk.commit, first)
            self.assertEqual(chunk.parser, "python-ast")
            self.assertEqual(
                chunk.text, "".join(lines[chunk.start_line - 1 : chunk.end_line])
            )
            self.assertEqual(
                chunk.sha256, hashlib.sha256(chunk.text.encode("utf-8")).hexdigest()
            )
        self.assertFalse((self.repo / "executed").exists())
        renamed = ingest(self.repo, second)
        self.assertEqual([item.path for item in renamed.files], ["src/renamed.py"])
        self.assertEqual(renamed.files[0].sha256, snapshot.files[1].sha256)
        self.assertNotIn("dirty", "".join(chunk.text for chunk in renamed.chunks))

    def test_skips_non_source_secret_and_non_regular_entries(self):
        self.put("safe.py", "pass\n")
        self.put(".env.example", "EXAMPLE=unused")
        self.put("binary.py", b"text\0other")
        self.put("bad-encoding.py", b"\xff")
        self.put("private.py", "token = 'ghp_" + "A" * 36 + "'")
        self.put("notes.md", "-----BEGIN OPENSSH PRIVATE KEY-----\nsynthetic\n")
        self.put("vendor/third_party.py", "pass")
        self.put("large.py", "#" * 1_025)
        self.put(
            "pointer.py",
            "version https://git-lfs.github.com/spec/v1\noid sha256:sample\nsize 99\n",
        )
        self.put("photo.jpg", "not eligible")
        self.put("line.py", "#" * 96)
        first = self.commit()
        blob = self.git("rev-parse", "HEAD:safe.py")
        self.git("update-index", "--add", "--cacheinfo", f"120000,{blob},linked.py")
        self.git("update-index", "--add", "--cacheinfo", f"160000,{first},submodule")
        self.git("commit", "--quiet", "-m", "Add non-regular tree entries")
        head = self.git("rev-parse", "HEAD")

        snapshot = ingest(
            self.repo, head, limits=Limits(max_file_bytes=1_024, max_chunk_bytes=95)
        )
        self.assertEqual([item.path for item in snapshot.files], ["safe.py"])
        self.assertEqual(
            {item.path: item.reason for item in snapshot.skipped},
            {
                ".env.example": "credential_file",
                "bad-encoding.py": "unsupported_encoding",
                "binary.py": "binary_file",
                "large.py": "file_byte_limit",
                "line.py": "line_byte_limit",
                "linked.py": "not_regular_file",
                "notes.md": "suspected_secret",
                "photo.jpg": "unsupported_file_type",
                "pointer.py": "lfs_pointer",
                "private.py": "suspected_secret",
                "submodule": "not_regular_file",
                "vendor/third_party.py": "ignored_directory",
            },
        )

    def test_fallback_empty_files_and_symbol_size_bounds(self):
        self.put("broken.py", "def missing(\n    nope\n")
        self.put("empty.py", "")
        self.put("notes.md", "plain text")
        self.put("sample.py", "def hello():\n" + "    pass\n" * 5)
        current = self.commit()

        snapshot = ingest(
            self.repo, current, limits=Limits(max_chunk_lines=3, max_chunk_bytes=23)
        )
        self.assertEqual(len(snapshot.files), 4)
        by_path = {
            path: [chunk for chunk in snapshot.chunks if chunk.path == path]
            for path in ("broken.py", "empty.py", "notes.md", "sample.py")
        }
        self.assertEqual([chunk.parser for chunk in by_path["broken.py"]], ["lines"])
        self.assertEqual([chunk.parser for chunk in by_path["notes.md"]], ["lines"])
        self.assertEqual(by_path["empty.py"], [])
        self.assertEqual(
            [
                (chunk.symbol, chunk.start_line, chunk.end_line)
                for chunk in by_path["sample.py"]
            ],
            [("hello", 1, 2), ("hello", 3, 4), ("hello", 5, 6)],
        )
        self.assertTrue(
            all(len(chunk.text.encode("utf-8")) <= 23 for chunk in snapshot.chunks)
        )

    def test_rejects_unpinned_requests_and_aggregate_overflow(self):
        self.put("one.py", "pass\n")
        self.put("two.py", "pass\n")
        current = self.commit()
        for invalid in ("HEAD", current[:12], "--help", "a" * 64):
            with self.subTest(commit=invalid), self.assertRaises(SnapshotError):
                ingest(self.repo, invalid)
        with self.assertRaisesRegex(SnapshotError, "must be a commit"):
            ingest(self.repo, self.git("rev-parse", "HEAD:one.py"))

        for limits, message in (
            (Limits(max_paths=1), "path limit"),
            (Limits(max_files=1), "source limit"),
            (Limits(max_source_bytes=5), "source limit"),
            (Limits(max_chunks=1), "chunk limit"),
            (Limits(max_tree_bytes=10), "output limit"),
        ):
            with (
                self.subTest(limits=limits),
                self.assertRaisesRegex(SnapshotError, message),
            ):
                ingest(self.repo, current, limits=limits)

    def test_cli_and_worktree_checkout(self):
        self.put("main.py", "def run():\n    return True\n")
        current = self.commit()
        with TemporaryDirectory(prefix="codesentinel-worktree-") as worktree:
            self.git("worktree", "add", "--quiet", "--detach", worktree, current)
            result = subprocess.run(
                [sys.executable, "-m", "app.indexing", worktree, current],
                check=True,
                capture_output=True,
                env={**os.environ, "GIT_DIR": str(self.repo / "invalid-git-dir")},
            )
        snapshot = json.loads(result.stdout)
        self.assertEqual(snapshot["commit"], current)
        self.assertEqual(snapshot["chunks"][0]["symbol"], "run")
