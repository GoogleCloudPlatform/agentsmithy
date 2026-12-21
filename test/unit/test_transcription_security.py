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

"""Security regression tests for transcription tools and sibling callbacks."""

import asyncio
import importlib.util
import os
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_MEETING_TRANSCRIPTION_PATH = (
    _REPO_ROOT
    / "agent_bar_v2/subagents/cross_industry/meeting_intelligence"
    / "sub_agents/transcription/tools.py"
)
_RETAIL_TRANSCRIPTION_PATH = (
    _REPO_ROOT
    / "agent_bar_v2/subagents/retail/global_campaign_manager"
    / "sub_agents/video_transcription/tools.py"
)

_CALLBACK_PATHS = [
    (
        _REPO_ROOT
        / "agent_bar_v2/subagents/media/content_archive_engine"
        / "sub_agents/content_moderation/callbacks.py",
        "text/plain",
    ),
    (
        _REPO_ROOT
        / "agent_bar_v2/subagents/media/content_archive_engine"
        / "sub_agents/content_moderation/callbacks.py",
        "video/mp4",
    ),
    (
        _REPO_ROOT
        / "agent_bar_v2/subagents/retail/global_campaign_manager"
        / "sub_agents/product_ad_generation/callbacks.py",
        "image/png",
    ),
    (
        _REPO_ROOT
        / "agent_bar_v2/subagents/cross_industry/proposal_pitch_factory"
        / "sub_agents/product_ad_generation/agent.py",
        "image/png",
    ),
    (
        _REPO_ROOT
        / "agent_bar_v2/subagents/cross_industry/meeting_intelligence"
        / "sub_agents/transcription/callbacks.py",
        "text/plain",
    ),
    (
        _REPO_ROOT
        / "agent_bar_v2/subagents/retail/global_campaign_manager"
        / "sub_agents/video_transcription/callbacks.py",
        "text/plain",
    ),
    (
        _REPO_ROOT
        / "agent_bar_v2/subagents/cross_industry/meeting_intelligence"
        / "sub_agents/video_analysis/callbacks.py",
        "text/plain",
    ),
    (
        _REPO_ROOT
        / "agent_bar_v2/subagents/media/content_archive_engine"
        / "sub_agents/video_analysis/callbacks.py",
        "text/plain",
    ),
    (
        _REPO_ROOT
        / "agent_bar_v2/subagents/media/global_content_localizer"
        / "sub_agents/translation/callbacks.py",
        "text/plain",
    ),
]


class _FakeFPDF:
    """Minimal FPDF stub that writes PDF bytes to the given output path."""

    def add_page(self):
        return None

    def set_font(self, *_args, **_kwargs):
        return None

    def multi_cell(self, *_args, **_kwargs):
        return None

    def output(self, dest_path):
        with open(dest_path, "wb") as handle:
            handle.write(b"%PDF-1.3 fake")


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

    if not _has_module("dotenv"):
        dotenv_mod = _ensure("dotenv")
        dotenv_mod.load_dotenv = lambda: None
    if not _has_module("fpdf"):
        fpdf_mod = _ensure("fpdf")
        fpdf_mod.FPDF = _FakeFPDF
    if not _has_module("google.cloud.storage"):
        google_mod = _ensure("google")
        cloud_mod = _ensure("google.cloud")
        storage_mod = _ensure("google.cloud.storage")
        speech_mod = _ensure("google.cloud.speech_v2")
        google_mod.cloud = cloud_mod
        cloud_mod.storage = storage_mod
        cloud_mod.speech_v2 = speech_mod
        storage_mod.Client = mock.MagicMock
        speech_mod.SpeechClient = mock.MagicMock
        speech_mod.RecognitionFeatures = mock.MagicMock()
        speech_mod.RecognitionConfig = mock.MagicMock
        speech_mod.AutoDetectDecodingConfig = mock.MagicMock
        speech_mod.BatchRecognizeFileMetadata = mock.MagicMock
        speech_mod.OutputFormatConfig = mock.MagicMock
        speech_mod.VttOutputFileFormatConfig = mock.MagicMock
        speech_mod.BatchRecognizeRequest = mock.MagicMock
        speech_mod.RecognitionOutputConfig = mock.MagicMock
        speech_mod.InlineOutputConfig = mock.MagicMock
        speech_mod.BatchRecognizeResults = object
    if not _has_module("google.api_core"):
        google_mod = _ensure("google")
        api_core = _ensure("google.api_core")
        client_opts = _ensure("google.api_core.client_options")
        google_mod.api_core = api_core
        api_core.client_options = client_opts
        client_opts.ClientOptions = mock.MagicMock
    if not _has_module("google.genai"):
        google_mod = _ensure("google")
        genai_mod = _ensure("google.genai")
        genai_types = _ensure("google.genai.types")
        google_mod.genai = genai_mod
        genai_mod.types = genai_types
        genai_mod.Client = mock.MagicMock
        genai_types.GenerateContentConfig = mock.MagicMock
    if not _has_module("google.adk"):
        google_mod = _ensure("google")
        adk_mod = _ensure("google.adk")
        adk_tools = _ensure("google.adk.tools")
        adk_agents = _ensure("google.adk.agents")
        adk_cb = _ensure("google.adk.agents.callback_context")
        google_mod.adk = adk_mod
        adk_mod.tools = adk_tools
        adk_mod.agents = adk_agents
        adk_agents.callback_context = adk_cb
        adk_agents.LlmAgent = mock.MagicMock
        adk_tools.ToolContext = object
        adk_tools.LongRunningFunctionTool = lambda fn: fn
        adk_tools.load_artifacts = mock.MagicMock()
        adk_cb.CallbackContext = object
    return saved


def _load_module_with_config(
    module_name: str, file_path: pathlib.Path, extra_siblings=None
):
    """Loads a subagent module with stubbed relative config/siblings."""
    pkg_name = f"_sec_pkg_{module_name}"
    pkg = types.ModuleType(pkg_name)
    pkg.__path__ = [str(file_path.parent)]
    sys.modules[pkg_name] = pkg

    cfg = types.ModuleType(f"{pkg_name}.config")
    cfg.BUCKET_NAME = None
    cfg.LOCATION = "us-central1"
    cfg.PROJECT_ID = None
    sys.modules[f"{pkg_name}.config"] = cfg

    for sib_name, attrs in (extra_siblings or {}).items():
        sib = types.ModuleType(f"{pkg_name}.{sib_name}")
        for key, val in attrs.items():
            setattr(sib, key, val)
        sys.modules[f"{pkg_name}.{sib_name}"] = sib

    spec = importlib.util.spec_from_file_location(
        f"{pkg_name}.{module_name}", file_path
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class _FakeToolContext:
    """Minimal ToolContext test double."""

    def __init__(self, state=None, artifacts=None):
        self.state = dict(state or {})
        self._artifacts = dict(artifacts or {})
        self.loaded_names = []

    async def load_artifact(self, name):
        self.loaded_names.append(name)
        return self._artifacts.get(name)


class _FakeCallbackContext:
    """Minimal CallbackContext test double."""

    def __init__(self, display_name: str, mime_type: str):
        self.agent_name = "test_agent"
        self.invocation_id = "inv123"
        self.state = {}
        self.saved = []
        inline_data = types.SimpleNamespace(
            mime_type=mime_type,
            display_name=display_name,
            data="hello" if mime_type.startswith("text/") else b"bytes",
        )
        self.user_content = types.SimpleNamespace(
            parts=[types.SimpleNamespace(inline_data=inline_data)]
        )

    async def save_artifact(self, filename, part):
        self.saved.append((filename, part))


class TranscriptionSecurityTest(unittest.TestCase):
    """Tests path traversal and GCS allowlist controls for b/585251835."""

    @classmethod
    def setUpClass(cls):
        cls._saved = _install_stubs_if_missing()
        cls.meeting_mod = _load_module_with_config(
            "meeting_tools", _MEETING_TRANSCRIPTION_PATH
        )
        cls.retail_mod = _load_module_with_config(
            "retail_tools", _RETAIL_TRANSCRIPTION_PATH
        )

    @classmethod
    def tearDownClass(cls):
        for name, orig in cls._saved.items():
            if orig is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = orig

    def test_write_results_gcs_blocks_pdf_and_object_traversal(self):
        with tempfile.TemporaryDirectory() as sentinel_dir:
            sentinel = pathlib.Path(sentinel_dir) / "victim.pdf"
            sentinel.write_bytes(b"ORIGINAL SENTINEL")
            rel_escape = os.path.relpath(
                str(sentinel.with_suffix("")), "/tmp"
            )
            bad_names = [
                "../app/victim",
                rel_escape,
                str(sentinel.with_suffix("")),
                "..\\app\\victim",
                "....//victim",
                "%2e%2e%2fvictim",
                "%252e%252e%252fvictim",
                "sub/dir",
                "bad\x00name",
                ".hidden",
                "-flag",
                "trailing/",
            ]
            env = {"GCS_BUCKET": "allowed-bucket"}
            for mod in (self.meeting_mod, self.retail_mod):
                with mock.patch.dict(os.environ, env, clear=True):
                    with mock.patch.object(
                        mod.storage, "Client"
                    ) as mock_storage:
                        for fmt in ("pdf", "txt", "vtt"):
                            for name in bad_names:
                                res = asyncio.run(
                                    mod.write_results_gcs(
                                        "hello", fmt, file_name=name
                                    )
                                )
                                self.assertEqual(
                                    res["status"],
                                    "error",
                                    f"Expected error for {fmt}/{name!r}",
                                )
                        mock_storage.assert_not_called()
            self.assertEqual(sentinel.read_bytes(), b"ORIGINAL SENTINEL")

    def test_extract_audio_blocks_artifact_traversal(self):
        with tempfile.TemporaryDirectory() as sentinel_dir:
            sentinel = pathlib.Path(sentinel_dir) / "sessions.db"
            sentinel.write_bytes(b"LIVE SESSION DB")
            bad_artifacts = [
                str(sentinel),
                "/app/sessions.db",
                "../../sessions.db",
                "..\\..\\sessions.db",
                "....//sessions.db",
                "%2e%2e%2fsessions.db",
                "bad\x00.mp4",
                "-i.mp4",
            ]
            env = {"GCS_BUCKET": "allowed-bucket"}
            for mod in (self.meeting_mod, self.retail_mod):
                with mock.patch.dict(os.environ, env, clear=True):
                    for bad in bad_artifacts:
                        part = types.SimpleNamespace(
                            inline_data=types.SimpleNamespace(
                                data=b"ATTACKER BYTES", mime_type="video/mp4"
                            )
                        )
                        ctx = _FakeToolContext(artifacts={bad: part})
                        res = asyncio.run(
                            mod.extract_audio(
                                ctx, video_gcs_uri="", artifact_name=bad
                            )
                        )
                        self.assertEqual(
                            res["status"],
                            "error",
                            f"Expected error for artifact {bad!r}",
                        )
                        self.assertEqual(ctx.loaded_names, [])
            self.assertEqual(sentinel.read_bytes(), b"LIVE SESSION DB")

    def test_gcs_uris_fail_closed_and_block_cross_bucket(self):
        bad_uris = [
            "gs://victim-bucket/secret.mp4",
            "gs://allowed-bucket@victim-bucket/secret.mp4",
            "gs://allowed-bucket/../secret.mp4",
            "gs://allowed-bucket/%2e%2e/secret.mp4",
            "http://allowed-bucket/video.mp4",
        ]
        for mod in (self.meeting_mod, self.retail_mod):
            # Fail-closed when no bucket env is set
            with mock.patch.dict(os.environ, {}, clear=True):
                with mock.patch.object(mod.storage, "Client") as mock_storage:
                    ctx = _FakeToolContext()
                    res = asyncio.run(
                        mod.write_synopsis(
                            ctx, gcs_uri="gs://any-bucket/file.txt"
                        )
                    )
                    self.assertEqual(res["status"], "error")
                    mock_storage.assert_not_called()

            # Reject unallowlisted / crafted URIs when allowlist is set
            env = {"TRANSCRIPTION_ALLOWED_BUCKETS": "allowed-bucket"}
            with mock.patch.dict(os.environ, env, clear=True):
                with mock.patch.object(
                    mod.storage, "Client"
                ) as mock_storage, mock.patch.object(
                    mod.cloud_speech, "SpeechClient"
                ) as mock_stt:
                    for uri in bad_uris:
                        ctx = _FakeToolContext()
                        res_ext = asyncio.run(
                            mod.extract_audio(ctx, video_gcs_uri=uri)
                        )
                        self.assertEqual(res_ext["status"], "error")
                        res_syn = asyncio.run(
                            mod.write_synopsis(ctx, gcs_uri=uri)
                        )
                        self.assertEqual(res_syn["status"], "error")
                        res_stt = asyncio.run(
                            mod.transcribe_batch_gcs_input_inline_output_v2(
                                language="en-US",
                                tool_context=ctx,
                                audio_gcs_uri=uri,
                            )
                        )
                        self.assertEqual(res_stt["status"], "error")
                    mock_storage.assert_not_called()
                    mock_stt.assert_not_called()

    def test_transcribe_blocks_artifact_object_traversal(self):
        env = {"GCS_BUCKET": "allowed-bucket"}
        for mod in (self.meeting_mod, self.retail_mod):
            with mock.patch.dict(os.environ, env, clear=True):
                with mock.patch.object(mod.storage, "Client") as mock_storage:
                    ctx = _FakeToolContext()
                    res = asyncio.run(
                        mod.transcribe_batch_gcs_input_inline_output_v2(
                            language="en-US",
                            tool_context=ctx,
                            artifact_name="../../poison.wav",
                        )
                    )
                    self.assertEqual(res["status"], "error")
                    self.assertEqual(ctx.loaded_names, [])
                    mock_storage.assert_not_called()

    def test_write_results_gcs_legitimate_pdf_succeeds(self):
        env = {"GCS_BUCKET": "gs://allowed-bucket/"}
        for mod in (self.meeting_mod, self.retail_mod):
            uploaded = {}

            def _capture_upload(local_path, content_type=None, _u=uploaded):
                _u["path"] = local_path
                _u["exists_during_upload"] = os.path.isfile(local_path)
                _u["content_type"] = content_type

            mock_blob = mock.MagicMock()
            mock_blob.upload_from_filename.side_effect = _capture_upload
            mock_bucket = mock.MagicMock()
            mock_bucket.blob.return_value = mock_blob
            mock_client = mock.MagicMock()
            mock_client.bucket.return_value = mock_bucket

            with mock.patch.dict(os.environ, env, clear=True):
                with mock.patch.object(
                    mod.storage, "Client", return_value=mock_client
                ):
                    res = asyncio.run(
                        mod.write_results_gcs(
                            "Valid transcript text",
                            "pdf",
                            file_name="meeting_notes_01",
                        )
                    )
                    self.assertEqual(res["status"], "success")
                    mock_client.bucket.assert_called_once_with("allowed-bucket")
                    mock_bucket.blob.assert_called_once_with(
                        "transcripts/meeting_notes_01.pdf"
                    )
                    self.assertTrue(uploaded["exists_during_upload"])
                    # Temp directory must be cleaned up after return.
                    self.assertFalse(os.path.exists(uploaded["path"]))

    def test_sibling_callbacks_sanitize_malicious_display_names(self):
        malicious_names = [
            "/app/sessions.db",
            "../../../../etc/passwd",
            "..\\..\\windows\\evil.mp4",
            "../../no_extension_payload",
            "dir/sub/file.name.txt",
        ]
        for idx, (cb_path, mime_type) in enumerate(_CALLBACK_PATHS):
            extras = {}
            if cb_path.name == "agent.py":
                extras = {
                    "prompt": {"SYSTEM_INSTRUCTIONS": "test"},
                    "tools": {
                        "generate_and_display_images": mock.MagicMock(),
                        "generate_music_from_prompt": mock.MagicMock(),
                        "produce_final_video_with_sound": mock.MagicMock(),
                        "save_script_to_state": mock.MagicMock(),
                    },
                }
            mod = _load_module_with_config(f"cb_{idx}", cb_path, extras)
            for bad_name in malicious_names:
                ctx = _FakeCallbackContext(bad_name, mime_type)
                mock_storage = mock.MagicMock()
                patch_target = (
                    mock.patch.object(
                        mod.storage, "Client", return_value=mock_storage
                    )
                    if hasattr(mod, "storage")
                    else mock.MagicMock()
                )
                with patch_target:
                    asyncio.run(mod.inline_data_processing(ctx))
                self.assertEqual(
                    len(ctx.saved),
                    1,
                    f"{cb_path} failed to save artifact for {bad_name}",
                )
                saved_name = ctx.saved[0][0]
                self.assertNotIn("/", saved_name)
                self.assertNotIn("\\", saved_name)
                self.assertNotIn("..", saved_name)
                self.assertEqual(os.path.basename(saved_name), saved_name)


if __name__ == "__main__":
    unittest.main()
