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

"""Lightweight SDK stubs for running subagent unit tests without GCP/ADK."""

import importlib.util
import pathlib
import sys
import types
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_SECURITY_PATH = REPO_ROOT / "agent_bar_v2/subagents/utils/security.py"


class _FakeBaseModel:
    def __class_getitem__(cls, _item):
        return cls


class _FakeFPDF:
    def add_page(self):
        return None

    def set_font(self, *_a, **_kw):
        return None

    def multi_cell(self, *_a, **_kw):
        return None

    def output(self, dest):
        pathlib.Path(dest).write_bytes(b"%PDF-1.3")


def _missing(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is None
    except (ModuleNotFoundError, ValueError):
        return True


def install_sdk_stubs() -> dict[str, types.ModuleType | None]:
    """Installs stubs for missing optional SDKs and exposes security.py."""
    saved: dict[str, types.ModuleType | None] = {}

    def _mod(name: str) -> types.ModuleType:
        if name not in saved:
            saved[name] = sys.modules.get(name)
        if name not in sys.modules:
            sys.modules[name] = types.ModuleType(name)
        return sys.modules[name]

    if _missing("yaml"):
        _mod("yaml").dump = lambda obj, **_kw: str(obj)
    if _missing("dotenv"):
        _mod("dotenv").load_dotenv = lambda: None
    if _missing("fpdf"):
        _mod("fpdf").FPDF = _FakeFPDF
    if _missing("pydantic"):
        p = _mod("pydantic")
        p.BaseModel = _FakeBaseModel
        p.RootModel = _FakeBaseModel
        p.Field = lambda *_a, **_kw: None
    if _missing("google.adk"):
        g = _mod("google")
        g.adk = _mod("google.adk")
        g.adk.tools = _mod("google.adk.tools")
        g.adk.agents = _mod("google.adk.agents")
        g.adk.agents.callback_context = _mod(
            "google.adk.agents.callback_context"
        )
        g.adk.tools.ToolContext = object
        g.adk.tools.FunctionTool = lambda fn: fn
        g.adk.tools.LongRunningFunctionTool = lambda fn: fn
        g.adk.tools.load_artifacts = mock.MagicMock()
        g.adk.agents.LlmAgent = mock.MagicMock
        g.adk.agents.callback_context.CallbackContext = object
    if _missing("google.api_core"):
        g = _mod("google")
        g.api_core = _mod("google.api_core")
        g.api_core.exceptions = _mod("google.api_core.exceptions")
        g.api_core.client_options = _mod("google.api_core.client_options")
        g.api_core.exceptions.GoogleAPIError = type(
            "GoogleAPIError", (Exception,), {}
        )
        g.api_core.client_options.ClientOptions = mock.MagicMock
    if _missing("google.genai"):
        g = _mod("google")
        g.genai = _mod("google.genai")
        g.genai.types = _mod("google.genai.types")
        g.genai.Client = mock.MagicMock
        g.genai.types.GenerateContentConfig = mock.MagicMock
        g.genai.types.Part = mock.MagicMock()
    if _missing("google.cloud.storage"):
        g = _mod("google")
        c = _mod("google.cloud")
        g.cloud = c
        c.storage = _mod("google.cloud.storage")
        c.bigquery = _mod("google.cloud.bigquery")
        c.bigquery_migration_v2 = _mod("google.cloud.bigquery_migration_v2")
        c.videointelligence = _mod("google.cloud.videointelligence")
        c.speech_v2 = _mod("google.cloud.speech_v2")
        c.exceptions = _mod("google.cloud.exceptions")
        c.storage.Client = mock.MagicMock
        c.bigquery.Client = mock.MagicMock
        c.bigquery.Dataset = mock.MagicMock
        c.bigquery.Table = mock.MagicMock
        c.bigquery.SchemaField = mock.MagicMock
        c.bigquery_migration_v2.MigrationServiceClient = mock.MagicMock
        for name in (
            "TranslationConfigDetails",
            "Dialect",
            "OracleDialect",
            "BigQueryDialect",
            "MigrationTask",
            "MigrationWorkflow",
            "CreateMigrationWorkflowRequest",
        ):
            setattr(c.bigquery_migration_v2, name, types.SimpleNamespace)
        c.videointelligence.VideoIntelligenceServiceClient = mock.MagicMock
        c.videointelligence.Feature = types.SimpleNamespace(
            SHOT_CHANGE_DETECTION="SHOT"
        )
        c.speech_v2.SpeechClient = mock.MagicMock
        c.speech_v2.RecognitionFeatures = mock.MagicMock()
        c.speech_v2.BatchRecognizeResults = object
        c.exceptions.GoogleCloudError = type(
            "GoogleCloudError", (Exception,), {}
        )
        c.exceptions.NotFound = type(
            "NotFound", (c.exceptions.GoogleCloudError,), {}
        )
    if _missing("vertexai"):
        v = _mod("vertexai")
        v.generative_models = _mod("vertexai.generative_models")
        v.generative_models.GenerativeModel = mock.MagicMock

    if _missing("google.adk"):
        for pkg in (
            "agent_bar_v2",
            "agent_bar_v2.subagents",
            "agent_bar_v2.subagents.utils",
        ):
            m = _mod(pkg)
            m.__path__ = [str(REPO_ROOT / pkg.replace(".", "/"))]
        spec = importlib.util.spec_from_file_location(
            "agent_bar_v2.subagents.utils.security", _SECURITY_PATH
        )
        assert spec and spec.loader
        sec_mod = importlib.util.module_from_spec(spec)
        saved[spec.name] = sys.modules.get(spec.name)
        sys.modules[spec.name] = sec_mod
        spec.loader.exec_module(sec_mod)
        sys.modules["agent_bar_v2.subagents.utils"].security = sec_mod
    else:
        if str(REPO_ROOT) not in sys.path:
            sys.path.insert(0, str(REPO_ROOT))
        import agent_bar_v2.subagents.utils.security  # noqa: F401
    return saved


def restore_modules(saved: dict[str, types.ModuleType | None]) -> None:
    """Restores sys.modules entries modified by install_sdk_stubs."""
    for name, orig in saved.items():
        if orig is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = orig


def load_subagent_module(rel_path: str, tag: str, extras=None):
    """Loads a subagent module with stubbed relative config/siblings."""
    file_path = REPO_ROOT / rel_path
    pkg = f"_sec_test_{tag}"
    pkg_mod = types.ModuleType(pkg)
    pkg_mod.__path__ = [str(file_path.parent)]
    sys.modules[pkg] = pkg_mod
    cfg = types.ModuleType(f"{pkg}.config")
    cfg.PROJECT_ID = None
    cfg.LOCATION = "us-central1"
    cfg.BUCKET_NAME = None
    sys.modules[f"{pkg}.config"] = cfg
    for sib, attrs in (extras or {}).items():
        sm = types.ModuleType(f"{pkg}.{sib}")
        for key, val in attrs.items():
            setattr(sm, key, val)
        sys.modules[f"{pkg}.{sib}"] = sm
    spec = importlib.util.spec_from_file_location(f"{pkg}.mod", file_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod
