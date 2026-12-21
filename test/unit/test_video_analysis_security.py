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

"""Security regression tests for video_analysis tools (b/586645562)."""

import asyncio
import importlib.util
import os
import pathlib
import sys
import types
import unittest
from unittest import mock

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_MEETING_VA_PATH = (
    _REPO_ROOT
    / "agent_bar_v2/subagents/cross_industry/meeting_intelligence"
    / "sub_agents/video_analysis/tools.py"
)
_MEDIA_VA_PATH = (
    _REPO_ROOT
    / "agent_bar_v2/subagents/media/content_archive_engine"
    / "sub_agents/video_analysis/tools.py"
)


class _DummyBaseModel:
    """Minimal pydantic BaseModel stub when pydantic is unavailable."""

    def __class_getitem__(cls, _item):
        return cls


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
    if not _has_module("pydantic"):
        pyd_mod = _ensure("pydantic")
        pyd_mod.BaseModel = _DummyBaseModel
        pyd_mod.RootModel = _DummyBaseModel
        pyd_mod.Field = lambda *_a, **_kw: None
    if not _has_module("google.cloud.bigquery"):
        google_mod = _ensure("google")
        cloud_mod = _ensure("google.cloud")
        storage_mod = _ensure("google.cloud.storage")
        bq_mod = _ensure("google.cloud.bigquery")
        vi_mod = _ensure("google.cloud.videointelligence")
        exc_mod = _ensure("google.cloud.exceptions")
        google_mod.cloud = cloud_mod
        cloud_mod.storage = storage_mod
        cloud_mod.bigquery = bq_mod
        cloud_mod.videointelligence = vi_mod
        cloud_mod.exceptions = exc_mod
        storage_mod.Client = mock.MagicMock
        bq_mod.Client = mock.MagicMock
        bq_mod.Dataset = mock.MagicMock
        bq_mod.Table = mock.MagicMock
        bq_mod.SchemaField = mock.MagicMock
        vi_mod.VideoIntelligenceServiceClient = mock.MagicMock
        vi_mod.Feature = types.SimpleNamespace(SHOT_CHANGE_DETECTION="SHOT")
        exc_mod.GoogleCloudError = type("GoogleCloudError", (Exception,), {})
        exc_mod.NotFound = type("NotFound", (exc_mod.GoogleCloudError,), {})
    if not _has_module("google.genai"):
        google_mod = _ensure("google")
        genai_mod = _ensure("google.genai")
        genai_types = _ensure("google.genai.types")
        google_mod.genai = genai_mod
        genai_mod.types = genai_types
        genai_mod.Client = mock.MagicMock
        genai_types.GenerateContentConfig = mock.MagicMock
        genai_types.Part = mock.MagicMock
    if not _has_module("google.adk"):
        google_mod = _ensure("google")
        adk_mod = _ensure("google.adk")
        adk_tools = _ensure("google.adk.tools")
        google_mod.adk = adk_mod
        adk_mod.tools = adk_tools
        adk_tools.ToolContext = object
        adk_tools.LongRunningFunctionTool = lambda fn: fn
        adk_tools.load_artifacts = mock.MagicMock()
    return saved


def _load_video_analysis(name: str, file_path: pathlib.Path):
    pkg_name = f"_sec_va_{name}"
    pkg = types.ModuleType(pkg_name)
    pkg.__path__ = [str(file_path.parent)]
    sys.modules[pkg_name] = pkg

    cfg = types.ModuleType(f"{pkg_name}.config")
    cfg.PROJECT_ID = None
    cfg.LOCATION = "us-central1"
    cfg.BUCKET_NAME = None
    sys.modules[f"{pkg_name}.config"] = cfg

    spec = importlib.util.spec_from_file_location(
        f"{pkg_name}.tools", file_path
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class VideoAnalysisSecurityTest(unittest.TestCase):
    """Tests BigQuery and GCS allowlisting for b/586645562."""

    @classmethod
    def setUpClass(cls):
        cls._saved = _install_stubs_if_missing()
        cls.meeting_mod = _load_video_analysis("meeting", _MEETING_VA_PATH)
        cls.media_mod = _load_video_analysis("media", _MEDIA_VA_PATH)

    @classmethod
    def tearDownClass(cls):
        for name, orig in cls._saved.items():
            if orig is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = orig

    def test_write_json_to_bigquery_fails_closed_and_blocks_arbitrary_targets(
        self,
    ):
        payload = '[{"start_time": 0.0, "end_time": 13.37}]'
        for mod in (self.meeting_mod, self.media_mod):
            # Fail-closed when VIDEO_ANALYSIS_BQ_DATASET is unset.
            with mock.patch.dict(
                os.environ, {"GOOGLE_CLOUD_PROJECT": "victim-proj"}, clear=True
            ):
                with mock.patch.object(mod.bigquery, "Client") as mock_bq:
                    res = asyncio.run(
                        mod.write_json_to_bigquery(
                            "video_analysis_ok",
                            "attacker_exfil_ds",
                            "shot_analysis",
                            payload,
                        )
                    )
                    self.assertEqual(res["status"], "error")
                    mock_bq.assert_not_called()

            # Reject arbitrary dataset_id and invalid table_name variants.
            env = {
                "GOOGLE_CLOUD_PROJECT": "victim-proj",
                "VIDEO_ANALYSIS_BQ_DATASET": "video_analysis_ds",
            }
            with mock.patch.dict(os.environ, env, clear=True):
                with mock.patch.object(mod.bigquery, "Client") as mock_bq:
                    bad_cases = [
                        ("pwn_table", "attacker_exfil_ds"),
                        ("video_analysis_ok", "attacker_exfil_ds"),
                        ("pwn_table", "video_analysis_ds"),
                        ("video_analysis_ok\n", "video_analysis_ds"),
                        ("video_analysis_a`b", "video_analysis_ds"),
                        ("video_analysis_a.b", "video_analysis_ds"),
                        ("video_analysis_" + ("a" * 65), "video_analysis_ds"),
                        ("video_analysis_", "video_analysis_ds"),
                    ]
                    for table_name, dataset_id in bad_cases:
                        res = asyncio.run(
                            mod.write_json_to_bigquery(
                                table_name,
                                dataset_id,
                                "shot_analysis",
                                payload,
                            )
                        )
                        self.assertEqual(
                            res["status"],
                            "error",
                            f"Expected error for {(table_name, dataset_id)}",
                        )
                    mock_bq.assert_not_called()

    def test_bq_reads_block_cross_project_and_non_allowlisted_datasets(self):
        env = {
            "GOOGLE_CLOUD_PROJECT": "victim-proj",
            "VIDEO_ANALYSIS_BQ_DATASET": "video_analysis_ds",
        }
        bad_tables = [
            "bigquery-public-data.samples.shakespeare",
            "other-project.video_analysis_ds.video_analysis_tbl",
            "victim-proj.other_dataset.secret_table",
            "victim-proj.video_analysis_ds.bad_table\n",
        ]
        for mod in (self.meeting_mod, self.media_mod):
            with mock.patch.dict(os.environ, env, clear=True):
                with mock.patch.object(mod.bigquery, "Client") as mock_bq:
                    for table_id in bad_tables:
                        status, _msg = mod.input_processing_helper(
                            None, None, table_id, "scene"
                        )
                        self.assertEqual(
                            status,
                            "error",
                            f"Expected rejection for {table_id!r}",
                        )
                        ctx = types.SimpleNamespace(state={})
                        res = asyncio.run(
                            mod.content_categorization(
                                ctx, scene_analysis_bq_table_id=table_id
                            )
                        )
                        self.assertEqual(res["status"], "error")
                    mock_bq.assert_not_called()

    def test_gcs_reads_and_write_results_gcs_block_traversal_and_cross_bucket(
        self,
    ):
        env = {"GCS_BUCKET": "allowed-bucket"}
        for mod in (self.meeting_mod, self.media_mod):
            with mock.patch.dict(os.environ, env, clear=True):
                with mock.patch.object(mod.storage, "Client") as mock_storage:
                    for bad_uri in (
                        "gs://victim-bucket/data.json",
                        "gs://allowed-bucket@victim-bucket/data.json",
                        "gs://allowed-bucket/../secret.json",
                    ):
                        status, _ = mod.input_processing_helper(
                            None, bad_uri, None, "scene"
                        )
                        self.assertEqual(status, "error")

                    for bad_file in ("../escape", "/abs", "a/b", "bad\\c"):
                        res = asyncio.run(
                            mod.write_results_gcs('{"ok": true}', bad_file)
                        )
                        self.assertEqual(res["status"], "error")
                    mock_storage.assert_not_called()

    def test_legitimate_bq_write_and_read_succeed(self):
        env = {
            "GOOGLE_CLOUD_PROJECT": "allowed-proj",
            "VIDEO_ANALYSIS_BQ_DATASET": "video_analysis_ds",
        }
        payload = '[{"start_time": 0.0, "end_time": 1.5}]'
        for mod in (self.meeting_mod, self.media_mod):
            mock_client = mock.MagicMock()
            mock_client.insert_rows_json.return_value = []
            mock_query_job = mock.MagicMock()
            mock_query_job.result.return_value = [
                {"scene_number": 1, "description": "intro"}
            ]
            mock_client.query.return_value = mock_query_job

            with mock.patch.dict(os.environ, env, clear=True):
                with mock.patch.object(
                    mod.bigquery, "Client", return_value=mock_client
                ):
                    res = asyncio.run(
                        mod.write_json_to_bigquery(
                            "video_analysis_meeting_01",
                            "video_analysis_ds",
                            "shot_analysis",
                            payload,
                        )
                    )
                    self.assertEqual(res["status"], "success")
                    mock_client.insert_rows_json.assert_called_once()

                    status, content = mod.input_processing_helper(
                        None,
                        None,
                        "allowed-proj.video_analysis_ds."
                        "video_analysis_meeting_01",
                        "scene",
                    )
                    self.assertEqual(status, "success")
                    self.assertIn("intro", content)
                    mock_client.query.assert_called_once_with(
                        "SELECT * FROM "
                        "`allowed-proj.video_analysis_ds."
                        "video_analysis_meeting_01`"
                    )


if __name__ == "__main__":
    unittest.main()
