from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from foxess_local_cloud.config import load_config
from foxess_local_cloud.server import Session

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "docker" / "config.example.json"


def load_entrypoint():
    spec = importlib.util.spec_from_file_location("docker_entrypoint", ROOT / "docker" / "entrypoint.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DockerConfigTest(unittest.TestCase):
    def test_example_writes_only_below_data(self) -> None:
        cfg = load_config(EXAMPLE)
        for path in (cfg.cert, cfg.key, cfg.firmware_capture.directory):
            self.assertTrue(path.is_relative_to("/data"), path)
        self.assertIsNone(cfg.jsonl)
        self.assertIsNone(cfg.firmware_control_socket)

    def test_example_relay_works_without_original_destination(self) -> None:
        session = SimpleNamespace(app=SimpleNamespace(config=load_config(EXAMPLE)))
        # With DNAT on the router the container sees nothing, or its own address.
        for original_ip in (None, "172.18.0.2"):
            self.assertEqual(Session.choose_upstream(session, original_ip), ("8.209.116.72", 14431))

    def test_example_matches_generated_defaults(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            generated = load_entrypoint().build_config()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps(generated), encoding="utf-8")
            expected = load_config(path)
        example = load_config(EXAMPLE)
        for name in ("port", "cert", "key", "relay", "inverter_control"):
            self.assertEqual(getattr(example, name), getattr(expected, name), name)


if __name__ == "__main__":
    unittest.main()
