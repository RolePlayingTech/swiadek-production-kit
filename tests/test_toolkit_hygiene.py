"""Zero-dependency CI verification for swiadek-production-kit."""
from __future__ import annotations

import ast
import json
import py_compile
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ToolkitHygieneTests(unittest.TestCase):
    def test_all_python_tools_parse_and_compile(self) -> None:
        py_files = sorted((ROOT / "tools").glob("*.py"))
        self.assertGreaterEqual(len(py_files), 7)
        with tempfile.TemporaryDirectory() as tmp:
            for py_file in py_files:
                source = py_file.read_text(encoding="utf-8")
                ast.parse(source, filename=str(py_file))
                cfile = Path(tmp) / f"{py_file.stem}.pyc"
                py_compile.compile(str(py_file), cfile=str(cfile), doraise=True)

    def test_env_example_contains_only_placeholders_or_safe_defaults(self) -> None:
        env_example = (ROOT / ".env.example").read_text(encoding="utf-8")
        for line in env_example.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, val = stripped.split("=", 1)
            if "KEY" in key or "SECRET" in key or "TOKEN" in key:
                self.assertEqual(val.strip(), "", f"{key} in .env.example must be empty")

    def test_script_template_json_schema_invariants(self) -> None:
        data = json.loads((ROOT / "templates" / "script.example.json").read_text(encoding="utf-8"))
        self.assertIn("title", data)
        self.assertIn("scenes", data)
        self.assertGreaterEqual(len(data["scenes"]), 1)
        for scene in data["scenes"]:
            self.assertIn("id", scene)
            self.assertIn(scene.get("kind"), {"aroll", "broll"})

    def test_secret_scanner_passes_repo_and_catches_synthetic_leaks(self) -> None:
        scanner = ROOT / "scripts" / "check-secrets.mjs"
        res_ok = subprocess.run(["node", str(scanner)], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(res_ok.returncode, 0, res_ok.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
            (tmp_path / "scripts").mkdir()
            tmp_scanner = tmp_path / "scripts" / "check-secrets.mjs"
            tmp_scanner.write_text(scanner.read_text(encoding="utf-8"), encoding="utf-8")
            fake_key = "AQ." + ("X" * 32)
            (tmp_path / "leak.py").write_text(f"GOOGLE_CLOUD_API_KEY = \"{fake_key}\"\n", encoding="utf-8")
            (tmp_path / ".env").write_text("ELEVENLABS_API_KEY=placeholder\n", encoding="utf-8")
            subprocess.run(["git", "add", "leak.py", ".env"], cwd=tmp_path, check=True)

            res_fail = subprocess.run(["node", str(tmp_scanner)], cwd=tmp_path, capture_output=True, text=True)
            self.assertNotEqual(res_fail.returncode, 0)
            self.assertIn("tracked-dotenv-file", res_fail.stderr)
            self.assertIn("gcp-vertex-express-key", res_fail.stderr)
            self.assertNotIn(fake_key, res_fail.stderr)
            self.assertNotIn(fake_key, res_fail.stdout)


if __name__ == "__main__":
    unittest.main()
