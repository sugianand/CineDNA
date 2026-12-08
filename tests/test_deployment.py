"""Regression tests for production deployment configuration."""

import json
import unittest
from pathlib import Path


class DeploymentConfigurationTests(unittest.TestCase):
    def test_docker_command_forwards_shutdown_signals_to_uvicorn(self):
        root = Path(__file__).resolve().parents[1]
        cmd_line = next(
            line for line in (root / "Dockerfile").read_text().splitlines()
            if line.startswith("CMD ")
        )

        command = json.loads(cmd_line.removeprefix("CMD "))

        self.assertEqual(command[:2], ["sh", "-c"])
        self.assertTrue(command[2].startswith("exec uvicorn "))
        self.assertIn("--host 0.0.0.0", command[2])
        self.assertIn("--port ${PORT:-10000}", command[2])


if __name__ == "__main__":
    unittest.main()
