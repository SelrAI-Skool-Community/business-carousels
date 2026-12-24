"""Runs the Mac and Linux block in SETUP-PROMPT.md in a temporary home folder.
Run: python3 -m unittest discover -s tests"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
SKILL = Path("skills") / "business-carousels"


@unittest.skipIf(os.name == "nt", "the bash block is for Mac and Linux")
@unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "read-only files do not stop the root user")
class Setup(unittest.TestCase):
    def test_a_read_only_earlier_copy_with_private_files_is_saved_and_refreshed(self):
        root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        self.addCleanup(subprocess.run, ["chmod", "-R", "u+w", str(root)])
        kit, home = root / "kit", root / "home"
        shutil.copytree(KIT / SKILL, kit / SKILL)
        dest = home / ".claude" / SKILL
        shutil.copytree(KIT / SKILL, dest)
        (dest / "SKILL.md").write_bytes((dest / "SKILL.md").read_bytes() + b"my own line\n")
        (dest / ".env").write_text("mine")
        (dest / "memory").mkdir()
        (dest / "memory" / "notes.md").write_text("mine too")
        subprocess.run(["chmod", "-R", "a-w", str(dest)], check=True)
        text = (KIT / "SETUP-PROMPT.md").read_text(encoding="utf-8")
        block = re.search(r"```bash\n(KIT=.*?)```", text, re.S).group(1).replace("<kit folder>", str(kit))
        done = subprocess.run(["bash", "-c", block], env={**os.environ, "HOME": str(home)}, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        saved = list((home / ".loup" / "installed").iterdir())
        self.assertEqual(len(saved), 1)
        self.assertTrue((saved[0] / "SKILL.md").read_bytes().endswith(b"my own line\n"))
        self.assertFalse((saved[0] / ".env").exists())
        self.assertFalse((saved[0] / "memory").exists())
        self.assertEqual((dest / "SKILL.md").read_bytes(), (KIT / SKILL / "SKILL.md").read_bytes())
        self.assertEqual((dest / ".env").read_text(), "mine")
        self.assertEqual((dest / "memory" / "notes.md").read_text(), "mine too")


if __name__ == "__main__":
    unittest.main()
