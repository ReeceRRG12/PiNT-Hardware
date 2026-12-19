"""Run the SSH bootstrap with standard input intact with a local stand-in for GitHub."""

import io
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

BOOTSTRAP = Path(__file__).resolve().parents[1] / "bootstrap.sh"


class BootstrapTests(unittest.TestCase):
    def invoke(self, fail=False):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            body = b'read -r reply; printf "ran %s %s" "$1" "$reply" > "$HOME/result"\n'
            with tarfile.open(root / "github.tgz", "w:gz") as tar:
                entry = tarfile.TarInfo("PiNT-Hardware-release/install.sh")
                entry.size = len(body)
                tar.addfile(entry, io.BytesIO(body))
            curl = root / "curl"
            curl.write_text("""#!/bin/bash
set -eu
[[ ${FAIL} == no ]] || exit 22
while [[ "$1" != "-o" ]]; do shift; done
[[ "$3" == https://codeload.github.com/ReeceRRG12/PiNT-Hardware/tar.gz/refs/tags/v* ]]
cp "$HOME/github.tgz" "$2"
""")
            curl.chmod(0o755)
            env = {"HOME": folder, "TMPDIR": folder, "FAIL": "yes" if fail else "no",
                   "PATH": folder + ":/usr/bin:/bin"}
            result = subprocess.run(
                ["bash", "-c", 'pint=$(cat "$1") && bash -c "$pint" bash --kiosk',
                 "bash", str(BOOTSTRAP)], env=env, text=True, input="from-tty\n",
                capture_output=True, timeout=10,
            )
            self.assertFalse(any(item.is_dir() for item in root.iterdir()))
            if fail:
                self.assertFalse((root / "result").exists())
                self.assertNotEqual(result.returncode, 0)
            else:
                self.assertEqual(result.returncode, 0)
                self.assertEqual((root / "result").read_text(), "ran --kiosk from-tty")

    def test_terminal_prompts_and_cleanup(self):
        self.invoke()

    def test_download_failure_never_starts_installer(self):
        self.invoke(fail=True)
