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

"""Security regression tests for patient_handover tools (b/586645075)."""

import asyncio
import importlib.util
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_PATIENT_TOOLS_PATH = (
    _REPO_ROOT / "agent_bar_v2/subagents/hcls/patient_handover/tools.py"
)


class _DummyGenerateContentConfig:
    """Minimal GenerateContentConfig stub preserving keyword arguments."""

    def __init__(self, **kwargs):
        self.safety_settings = kwargs.get("safety_settings")
        for key, value in kwargs.items():
            setattr(self, key, value)


def _has_module(name: str) -> bool:
    """Returns True if module name can be imported without error."""
    try:
        return importlib.util.find_spec(name) is not None
    except (ModuleNotFoundError, ValueError):
        return False


def _install_stubs_if_missing() -> dict[str, types.ModuleType | None]:
    """Installs lightweight third-party SDK stubs when missing locally."""
    saved: dict[str, types.ModuleType | None] = {}

    def _ensure(name: str) -> types.ModuleType:
        if name not in saved:
            saved[name] = sys.modules.get(name)
        if name not in sys.modules:
            sys.modules[name] = types.ModuleType(name)
        return sys.modules[name]

    if not _has_module("yaml"):
        yaml_mod = _ensure("yaml")
        yaml_mod.add_representer = lambda **_kw: None
        yaml_mod.safe_load = lambda _f: {
            "identification": [],
            "situation": [],
            "background": [],
            "assessment": [],
            "recommendation": [],
            "patient_transfer": [],
        }
        yaml_mod.dump = lambda obj, **_kw: str(obj)
    if not _has_module("google.genai"):
        google_mod = _ensure("google")
        genai_mod = _ensure("google.genai")
        genai_types = _ensure("google.genai.types")
        google_mod.genai = genai_mod
        genai_mod.types = genai_types
        genai_mod.Client = mock.MagicMock
        genai_types.GenerateContentConfig = _DummyGenerateContentConfig
        genai_types.GenerateContentResponse = object
        genai_types.Part = mock.MagicMock()
        genai_types.HarmCategory = types.SimpleNamespace(
            HARM_CATEGORY_HATE_SPEECH="HATE",
            HARM_CATEGORY_DANGEROUS_CONTENT="DANGEROUS",
            HARM_CATEGORY_SEXUALLY_EXPLICIT="SEXUAL",
            HARM_CATEGORY_HARASSMENT="HARASSMENT",
        )
        genai_types.HarmBlockThreshold = types.SimpleNamespace(
            BLOCK_NONE="BLOCK_NONE"
        )
        genai_types.SafetySetting = mock.MagicMock
    if not _has_module("google.adk.tools"):
        google_mod = _ensure("google")
        adk_mod = _ensure("google.adk")
        adk_tools = _ensure("google.adk.tools")
        google_mod.adk = adk_mod
        adk_mod.tools = adk_tools
        adk_tools.ToolContext = object
    return saved


def _load_patient_handover():
    saved = _install_stubs_if_missing()
    spec = importlib.util.spec_from_file_location(
        "_test_patient_handover_tools", _PATIENT_TOOLS_PATH
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, saved


class _FakeToolContext:
    """Minimal ToolContext recording artifact writes."""

    def __init__(self, state=None):
        self.state = dict(state or {})
        self.saved_artifacts = []

    async def save_artifact(self, filename, artifact):
        self.saved_artifacts.append((filename, artifact))


class PatientHandoverSecurityTest(unittest.TestCase):
    """Tests path traversal and safety settings controls for b/586645075."""

    @classmethod
    def setUpClass(cls):
        cls.mod, cls._saved = _load_patient_handover()

    @classmethod
    def tearDownClass(cls):
        for name, orig in cls._saved.items():
            if orig is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = orig

    def test_generation_config_does_not_disable_safety_filters(self):
        self.assertIsNone(self.mod.GENERATION_CONFIG.safety_settings)

    def test_generate_shift_endorsement_blocks_path_traversal(self):
        with tempfile.TemporaryDirectory() as secret_dir:
            secret_file = pathlib.Path(secret_dir) / "secret.txt"
            secret_file.write_text("TOP_SECRET_CREDENTIAL", encoding="utf-8")

            traversal_payloads = [
                "../../../../../../../../../../../../tmp/secret",
                str(secret_file.with_suffix("")),
                "../MHID123456789",
                "..\\..\\secret",
                "....//secret",
                "%2e%2e%2fsecret",
                "sub/patient",
                "MHID123456789\n",
                "MHID123456789\x00",
                "",
                "..",
            ]
            base_state = {
                "shifts": [
                    {
                        "start_time": "2024-06-07T07:30:00",
                        "end_time": "2024-06-07T19:30:00",
                    }
                ],
                "section_model": "gemini-2.5-flash",
                "summary_model": "gemini-2.5-flash",
            }
            for payload in traversal_payloads:
                # Branch 1: empty patients state
                ctx_empty = _FakeToolContext(state=base_state)
                res_empty = asyncio.run(
                    self.mod.generate_shift_endorsement(
                        patient=payload,
                        start_time="2024-06-07T07:30:00",
                        end_time="2024-06-07T19:30:00",
                        tool_context=ctx_empty,
                    )
                )
                self.assertIn("error", res_empty)
                self.assertEqual(ctx_empty.saved_artifacts, [])

                # Branch 2: poisoned patients list in state
                state_with_list = dict(base_state)
                state_with_list["patients"] = [{"name": f"dir/{payload}.txt"}]
                ctx_list = _FakeToolContext(state=state_with_list)
                res_list = asyncio.run(
                    self.mod.generate_shift_endorsement(
                        patient=payload,
                        start_time="2024-06-07T07:30:00",
                        end_time="2024-06-07T19:30:00",
                        tool_context=ctx_list,
                    )
                )
                self.assertIn("error", res_list)
                self.assertEqual(ctx_list.saved_artifacts, [])

    def test_resolve_patient_file_rejects_escaping_symlink(self):
        with tempfile.TemporaryDirectory() as tmp_root:
            data_dir = pathlib.Path(tmp_root) / "data"
            data_dir.mkdir()
            outside = pathlib.Path(tmp_root) / "outside.txt"
            outside.write_text("SECRET", encoding="utf-8")
            link = data_dir / "MHID999.txt"
            link.symlink_to(outside)

            with mock.patch.object(self.mod, "PATIENT_FILE_DIR", data_dir):
                with self.assertRaises(ValueError):
                    self.mod._resolve_patient_file("MHID999")

    def test_legitimate_patient_id_resolves_inside_data_dir(self):
        resolved = self.mod._resolve_patient_file("MHID123456789")
        self.assertTrue(resolved.is_file())
        self.assertEqual(resolved.parent, self.mod.PATIENT_FILE_DIR.resolve())


if __name__ == "__main__":
    unittest.main()
