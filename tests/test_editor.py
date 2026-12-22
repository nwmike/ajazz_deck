"""editor.html's script must parse: one stray quote leaves the whole editor blank."""
import re
import shutil
import subprocess

import pytest
from ajazz_deck import server


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_editor_script_parses(tmp_path):
    scripts = re.findall(r"<script>(.*?)</script>", server.editor_html(), re.S)
    assert scripts
    js = tmp_path / "editor.js"
    js.write_text("\n".join(scripts), encoding="utf-8")
    r = subprocess.run(["node", "--check", str(js)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
