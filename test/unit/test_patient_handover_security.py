# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Unit and regression tests for patient_handover security fixes."""

import asyncio
import importlib.util
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_TOOLS_PATH = (
    _REPO_ROOT / "agent_bar_v2/subagents/hcls/patient_handover/tools.py"
)


class _FakeConfig:
    def __init__(self, **kwargs):
        self.safety_settings = kwargs.get("safety_settings")
        self.__dict__.update(kwargs)


def _load_patient_tools():
    saved: dict[str, types.ModuleType | None] = {}

    def _missing(name: str) -> bool:
        try:
            return importlib.util.find_spec(name) is None
        except (ModuleNotFoundError, ValueError):
            return True

    def _mod(name: str) -> types.ModuleType:
        if name not in saved:
            saved[name] = sys.modules.get(name)
        if name not in sys.modules:
            sys.modules[name] = types.ModuleType(name)
        return sys.modules[name]

    if _missing("yaml"):
        y = _mod("yaml")
        y.add_representer = lambda **_kw: None
        y.safe_load = lambda _f: {
            k: []
            for k in (
                "identification",
                "situation",
                "background",
                "assessment",
                "recommendation",
                "patient_transfer",
            )
        }
        y.dump = lambda obj, **_kw: str(obj)
    if _missing("google.genai"):
        g = _mod("google")
        g.genai = _mod("google.genai")
        g.genai.types = _mod("google.genai.types")
        g.genai.Client = mock.MagicMock
        g.genai.types.GenerateContentConfig = _FakeConfig
        g.genai.types.GenerateContentResponse = object
        g.genai.types.Part = mock.MagicMock()
    if _missing("google.adk.tools"):
        g = _mod("google")
        g.adk = _mod("google.adk")
        g.adk.tools = _mod("google.adk.tools")
        g.adk.tools.ToolContext = object

    spec = importlib.util.spec_from_file_location(
        "_test_patient_handover_tools", _TOOLS_PATH
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, saved


class PatientHandoverSecurityTest(unittest.TestCase):
    """Verifies path traversal blocks, safety defaults, and happy path."""

    @classmethod
    def setUpClass(cls):
        cls.mod, cls._saved = _load_patient_tools()

    @classmethod
    def tearDownClass(cls):
        for name, orig in cls._saved.items():
            if orig is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = orig

    def _make_context(self, extra_state=None):
        state = {
            "shifts": [
                {
                    "start_time": "2024-06-07T07:30:00",
                    "end_time": "2024-06-07T19:30:00",
                }
            ],
            "section_model": "gemini-2.5-flash",
            "summary_model": "gemini-2.5-flash",
        }
        if extra_state:
            state.update(extra_state)
        saved = []

        async def _save(filename, artifact):
            saved.append((filename, artifact))

        return types.SimpleNamespace(
            state=state, save_artifact=_save, saved=saved
        )

    def test_generation_config_uses_default_safety_filters(self):
        self.assertIsNone(self.mod.GENERATION_CONFIG.safety_settings)

    def test_blocks_path_traversal_in_both_lookup_branches(self):
        payloads = (
            "../../../../../../../../tmp/secret",
            "/etc/hostname",
            "..\\..\\secret",
            "....//secret",
            "%2e%2e%2fsecret",
            "MHID123456789\n",
            "MHID123456789\x00",
            "..",
            "",
        )
        for bad in payloads:
            for extra in (None, {"patients": [{"name": f"dir/{bad}.txt"}]}):
                ctx = self._make_context(extra)
                res = asyncio.run(
                    self.mod.generate_shift_endorsement(
                        bad, "2024-06-07T07:30:00", "2024-06-07T19:30:00", ctx
                    )
                )
                self.assertEqual(res.get("error"), "Invalid patient ID.")
                self.assertEqual(ctx.saved, [])

    def test_blocks_escaping_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = pathlib.Path(tmp) / "data"
            data_dir.mkdir()
            outside = pathlib.Path(tmp) / "secret.txt"
            outside.write_text("SECRET", encoding="utf-8")
            (data_dir / "MHID999.txt").symlink_to(outside)
            with mock.patch.object(self.mod, "PATIENT_FILE_DIR", data_dir):
                with self.assertRaises(ValueError):
                    self.mod._resolve_patient_file("MHID999")

    def test_legitimate_patient_endorsement_still_succeeds(self):
        ctx = self._make_context()
        fake_response = types.SimpleNamespace(text="# ISBAR Handover Summary")
        with mock.patch.object(
            self.mod.Summarizer, "generate", return_value=fake_response
        ) as mock_gen:
            res = asyncio.run(
                self.mod.generate_shift_endorsement(
                    "MHID123456789",
                    "2024-06-07T07:30:00",
                    "2024-06-07T19:30:00",
                    ctx,
                )
            )
        self.assertIn("success", res)
        self.assertEqual(res["report_content"], "# ISBAR Handover Summary")
        self.assertEqual(len(ctx.saved), 2)
        self.assertTrue(ctx.saved[0][0].startswith("MHID123456789-"))
        self.assertTrue(ctx.saved[1][0].endswith("-endorsement.md"))
        mock_gen.assert_called_once()


if __name__ == "__main__":
    unittest.main()
