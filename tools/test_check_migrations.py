"""tools/check_migrations.py against throwaway git repositories.

Run: python3 -m unittest discover -s tools -p 'test_*.py'
"""

from __future__ import annotations

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_migrations as cm  # noqa: E402


class Repo:
    """A git repository with a supabase/migrations folder."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "test@example.org")
        self.git("config", "user.name", "test")
        (root / cm.FOLDER).mkdir(parents=True)

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True,
                              text=True).stdout

    def write(self, name: str, text: str = "select 1;\n") -> None:
        (self.root / cm.FOLDER / name).write_text(text)

    def commit(self, message: str = "change") -> None:
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def problems(self, base: str | None) -> list[str]:
        return cm.problems(base, self.root)


class CheckMigrationsTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Repo(Path(tmp.name))
        self.repo.write("20261012000000_foundation.sql")
        self.repo.commit("main's first migration")
        self.repo.git("checkout", "-q", "-b", "feature")

    def test_a_new_later_migration_passes(self):
        self.repo.write("20261101000000_add_notes.sql")
        self.repo.commit()
        self.assertEqual(self.repo.problems("main"), [])

    def test_editing_a_merged_migration_is_refused(self):
        self.repo.write("20261012000000_foundation.sql", "select 2;\n")
        self.repo.commit()
        [problem] = self.repo.problems("main")
        self.assertIn("20261012000000_foundation.sql: edited", problem)
        self.assertIn("put the change in a new migration", problem)

    def test_an_uncommitted_edit_is_refused_too(self):
        self.repo.write("20261012000000_foundation.sql", "select 2;\n")
        [problem] = self.repo.problems("main")
        self.assertIn("edited", problem)

    def test_deleting_a_merged_migration_is_refused(self):
        (self.repo.root / cm.FOLDER / "20261012000000_foundation.sql").unlink()
        self.repo.commit()
        [problem] = self.repo.problems("main")
        self.assertIn("20261012000000_foundation.sql: deleted or renamed", problem)

    def test_renaming_a_merged_migration_is_refused(self):
        self.repo.git("mv", f"{cm.FOLDER}/20261012000000_foundation.sql",
                      f"{cm.FOLDER}/20261201000000_foundation.sql")
        self.repo.commit()
        [problem] = self.repo.problems("main")
        self.assertIn("20261012000000_foundation.sql: deleted or renamed", problem)

    def test_a_branch_main_moved_past_is_refused(self):
        # Review Focus 4: main gains a newer migration after this branch was cut.
        self.repo.git("checkout", "-q", "main")
        self.repo.write("20261105000000_from_main.sql")
        self.repo.commit()
        self.repo.git("checkout", "-q", "feature")
        self.repo.write("20261101000000_mine.sql")
        self.repo.commit()
        [problem] = self.repo.problems("main")
        self.assertIn("20261101000000_mine.sql", problem)
        self.assertIn("not later than 20261105000000", problem)
        self.assertIn("supabase migration new <name>", problem)

    def test_merging_main_in_clears_it(self):
        self.repo.git("checkout", "-q", "main")
        self.repo.write("20261105000000_from_main.sql")
        self.repo.commit()
        self.repo.git("checkout", "-q", "feature")
        self.repo.git("merge", "-q", "--no-edit", "main")
        self.repo.write("20261110000000_mine.sql")
        self.repo.commit()
        self.assertEqual(self.repo.problems("main"), [])

    def test_a_badly_named_migration_is_refused(self):
        self.repo.write("add_notes.sql")
        self.repo.commit()
        [problem] = self.repo.problems("main")
        self.assertIn("add_notes.sql: name it <YYYYMMDDHHMMSS>_<name>.sql", problem)

    def test_without_a_base_only_names_are_checked(self):
        self.repo.write("20261012000000_foundation.sql", "select 2;\n")
        self.repo.write("Bad Name.sql")
        self.repo.commit()
        [problem] = self.repo.problems(None)
        self.assertIn("Bad Name.sql", problem)

    def test_an_all_zero_base_checks_names_only(self):
        # GitHub's `before` on the first push of a branch is forty zeros.
        with contextlib.redirect_stdout(io.StringIO()):
            code = cm.main(["--base", "0" * 40, "--root", str(self.repo.root)])
        self.assertEqual(code, 0)

    def test_an_unknown_base_fails_loudly(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = cm.main(["--base", "origin/nope", "--root", str(self.repo.root)])
        self.assertEqual(code, 2)
        self.assertIn("fetch-depth: 0", err.getvalue())

    def test_problems_exit_with_one(self):
        self.repo.write("20261012000000_foundation.sql", "select 2;\n")
        with contextlib.redirect_stderr(io.StringIO()):
            code = cm.main(["--base", "main", "--root", str(self.repo.root)])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
