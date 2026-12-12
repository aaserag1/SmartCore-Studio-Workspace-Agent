import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from free_engine import plan
from free_state import FreeState
from local_inference import LocalInference


class LocalModelTests(unittest.TestCase):
    def test_verified_import_and_corrupt_import(self):
        payload = b"GGUFmodel-fixture"
        sha = hashlib.sha256(payload).hexdigest()
        for current in (payload, b"GGUFwrong-fixture"):
            with self.subTest(valid=current == payload), tempfile.TemporaryDirectory() as temp, patch.multiple(
                "local_inference", OLLAMA_SIZE=len(payload), OLLAMA_SHA=sha,
            ):
                root = Path(temp)
                runtime = LocalInference(root, root)
                runtime.binary.touch()
                runtime.import_source = root / "source.gguf"
                runtime.import_source.write_bytes(current)
                self.assertTrue(runtime.status()["can_import"])
                runtime.install()
                runtime._worker.join(timeout=5)
                self.assertFalse(runtime.status()["working"])
                if current == payload:
                    self.assertEqual(runtime.weights.read_bytes(), payload)
                    self.assertTrue(runtime.ready())
                else:
                    self.assertFalse(runtime.weights.exists())
                    self.assertFalse(runtime.status()["can_import"])
                    self.assertEqual(runtime.status()["error"], "integrity")
                runtime.close()

    def test_local_only_inventory_never_discovers_remote_or_external_models(self):
        with tempfile.TemporaryDirectory() as temp, patch(
            "free_engine.inventory", side_effect=AssertionError("external catalog called")
        ):
            root = Path(temp)
            state = FreeState(root / "stats.db")
            runtime = LocalInference(root, root)
            with patch.object(runtime, "ready", return_value=True):
                models, _ = plan("", state, "chat", runtime, local_only=True)
                self.assertEqual([m.id for m in models], ["local/qwen3-1.7b"])
                vision, _ = plan("", state, "vision", runtime, local_only=True)
                self.assertFalse(vision)
