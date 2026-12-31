"""Exercise the actual workflow credential preflight without real credentials."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github/workflows/paper-market-snapshot.yml"


class SnapshotCredentialsTests(unittest.TestCase):
    def run_preflight(self, canonical: tuple[str, str], legacy: tuple[str, str]) -> None:
        workflow = WORKFLOW.read_text(encoding="utf-8")
        block = workflow.split("      - name: Check Alpaca credentials\n", 1)[1]
        block = block.split("        run: |\n", 1)[1].split("\n      - name:", 1)[0]
        script = "\n".join(line[10:] for line in block.splitlines())
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "output"
            environment = Path(directory) / "environment"
            output.touch()
            environment.touch()
            result = subprocess.run(
                ["bash", "-c", script],
                env={
                    **os.environ,
                    "APCA_API_KEY_ID": canonical[0],
                    "APCA_API_SECRET_KEY": canonical[1],
                    "LEGACY_ALPACA_API_KEY": legacy[0],
                    "LEGACY_ALPACA_SECRET_KEY": legacy[1],
                    "GITHUB_OUTPUT": str(output),
                    "GITHUB_ENV": str(environment),
                },
                capture_output=True,
                text=True,
                check=True,
            )
            available = all(canonical) or all(legacy)
            self.assertEqual(output.read_text(), f"available={str(available).lower()}\n")
            expected = ""
            if not all(canonical) and all(legacy):
                expected = f"APCA_API_KEY_ID={legacy[0]}\nAPCA_API_SECRET_KEY={legacy[1]}\n"
            self.assertEqual(environment.read_text(), expected)
            for value in (*canonical, *legacy):
                if value:
                    self.assertNotIn(value, result.stdout + result.stderr)

    def test_canonical_pair_has_priority(self) -> None:
        self.run_preflight(
            ("canonical-key-value", "canonical-secret-value"),
            ("legacy-key-value", "legacy-secret-value"),
        )

    def test_canonical_only(self) -> None:
        self.run_preflight(("canonical-key-value", "canonical-secret-value"), ("", ""))

    def test_legacy_only(self) -> None:
        self.run_preflight(("", ""), ("legacy-key-value", "legacy-secret-value"))

    def test_partial_canonical_uses_complete_legacy_pair(self) -> None:
        self.run_preflight(("canonical-key-value", ""), ("legacy-key-value", "legacy-secret-value"))

    def test_crossed_partial_pairs_are_unavailable(self) -> None:
        self.run_preflight(("canonical-key-value", ""), ("", "legacy-secret-value"))
        self.run_preflight(("", "canonical-secret-value"), ("legacy-key-value", ""))

    def test_missing_pairs_are_unavailable(self) -> None:
        self.run_preflight(("", ""), ("", ""))

    def test_workflow_maps_both_secret_naming_schemes(self) -> None:
        workflow = WORKFLOW.read_text(encoding="utf-8")
        for name in (
            "APCA_API_KEY_ID",
            "APCA_API_SECRET_KEY",
            "ALPACA_API_KEY",
            "ALPACA_SECRET_KEY",
        ):
            self.assertIn("${{ secrets." + name + " }}", workflow)


if __name__ == "__main__":
    unittest.main()
