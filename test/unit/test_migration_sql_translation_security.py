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

"""Security regression tests for migration_agent sql_translation tools."""

import importlib.util
import os
import pathlib
import sys
import types
import unittest
from unittest import mock

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_MODULE_PATH = (
    _REPO_ROOT
    / "agent_bar_v2/subagents/fsi/banking_modernization_factory"
    / "migration/tools/sql_translation.py"
)


def _has_module(name: str) -> bool:
    """Returns True if module name can be imported without error."""
    try:
        return importlib.util.find_spec(name) is not None
    except (ModuleNotFoundError, ValueError):
        return False


def _install_stubs_if_missing() -> dict[str, types.ModuleType | None]:
    """Installs lightweight third-party SDK stubs when not installed locally."""
    saved: dict[str, types.ModuleType | None] = {}

    def _ensure_module(name: str) -> types.ModuleType:
        if name not in saved:
            saved[name] = sys.modules.get(name)
        if name not in sys.modules:
            mod = types.ModuleType(name)
            sys.modules[name] = mod
        return sys.modules[name]

    if not _has_module("yaml"):
        yaml_mod = _ensure_module("yaml")
        yaml_mod.dump = lambda obj: str(obj)
    if not _has_module("dotenv"):
        dotenv_mod = _ensure_module("dotenv")
        dotenv_mod.load_dotenv = lambda: None
    if not _has_module("google.adk.tools"):
        google_mod = _ensure_module("google")
        adk_mod = _ensure_module("google.adk")
        tools_mod = _ensure_module("google.adk.tools")
        google_mod.adk = adk_mod
        adk_mod.tools = tools_mod
        tools_mod.FunctionTool = lambda fn: fn
    if not _has_module("google.api_core.exceptions"):
        google_mod = _ensure_module("google")
        api_core = _ensure_module("google.api_core")
        exc_mod = _ensure_module("google.api_core.exceptions")
        google_mod.api_core = api_core
        api_core.exceptions = exc_mod
        exc_mod.GoogleAPIError = type("GoogleAPIError", (Exception,), {})
    if not _has_module("google.cloud.bigquery_migration_v2"):
        google_mod = _ensure_module("google")
        cloud_mod = _ensure_module("google.cloud")
        google_mod.cloud = cloud_mod
        cloud_mod.bigquery = _ensure_module("google.cloud.bigquery")
        cloud_mod.storage = _ensure_module("google.cloud.storage")
        mig_mod = _ensure_module("google.cloud.bigquery_migration_v2")
        cloud_mod.bigquery_migration_v2 = mig_mod
        mig_mod.MigrationServiceClient = mock.MagicMock
        for cls_name in (
            "TranslationConfigDetails",
            "Dialect",
            "OracleDialect",
            "BigQueryDialect",
            "MigrationTask",
            "MigrationWorkflow",
            "CreateMigrationWorkflowRequest",
        ):
            setattr(mig_mod, cls_name, types.SimpleNamespace)
        cloud_mod.storage.Client = mock.MagicMock
    if not _has_module("vertexai.generative_models"):
        vertexai_mod = _ensure_module("vertexai")
        gen_mod = _ensure_module("vertexai.generative_models")
        vertexai_mod.generative_models = gen_mod
        gen_mod.GenerativeModel = mock.MagicMock
    return saved


def _load_sql_translation():
    """Loads sql_translation.py directly from path."""
    saved = _install_stubs_if_missing()
    spec = importlib.util.spec_from_file_location(
        "_test_sql_translation", _MODULE_PATH
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, saved


class MigrationSqlTranslationSecurityTest(unittest.TestCase):
    """Tests allowlist and validation controls for b/585251142."""

    @classmethod
    def setUpClass(cls):
        cls.mod, cls._saved_modules = _load_sql_translation()

    @classmethod
    def tearDownClass(cls):
        for name, orig in cls._saved_modules.items():
            if orig is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = orig

    def test_fail_closed_when_env_unset(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch.object(
                self.mod.storage, "Client"
            ) as mock_storage, mock.patch.object(
                self.mod.bigquery_migration_v2, "MigrationServiceClient"
            ) as mock_mig:
                res1 = self.mod.upload_to_gcs(
                    "victim-bucket", "out.sql", "SELECT 1"
                )
                res2 = self.mod.parse_gcs_uri_and_find_errors(
                    "gs://victim-bucket/out/"
                )
                res3 = self.mod.run_sql_translationapi(
                    "gs://victim-bucket/in/",
                    "gs://victim-bucket/out/",
                    "victim-project",
                )
                self.assertTrue(res1.startswith("Error:"))
                self.assertTrue(res2.startswith("Error:"))
                self.assertTrue(res3.startswith("Error:"))
                mock_storage.assert_not_called()
                mock_mig.assert_not_called()

    def test_upload_to_gcs_rejects_unallowlisted_bucket_and_traversal(self):
        env = {"MIGRATION_AGENT_ALLOWED_BUCKETS": "allowed-migration-bucket"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch.object(
                self.mod.storage, "Client"
            ) as mock_storage:
                for bucket, blob in [
                    ("victim-prod-terraform-state", "poison/backdoor.sql"),
                    ("allowed-migration-bucket", "../escape.sql"),
                    ("allowed-migration-bucket", "dir/../../escape.sql"),
                    ("allowed-migration-bucket", "/abs/path.sql"),
                    ("allowed-migration-bucket", "dir/%2e%2e/escape.sql"),
                    ("allowed-migration-bucket", "dir/%252e%252e/escape.sql"),
                    ("allowed-migration-bucket", "dir\\escape.sql"),
                    ("allowed-migration-bucket", "bad\x00name.sql"),
                    ("allowed-migration-bucket", ""),
                ]:
                    res = self.mod.upload_to_gcs(bucket, blob, "SELECT 1")
                    self.assertTrue(
                        res.startswith("Error:"),
                        f"Expected rejection for {(bucket, blob)}, got {res}",
                    )
                mock_storage.assert_not_called()

    def test_parse_gcs_uri_rejects_bypass_variants(self):
        env = {"MIGRATION_AGENT_ALLOWED_BUCKETS": "allowed-migration-bucket"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch.object(
                self.mod.storage, "Client"
            ) as mock_storage:
                bad_uris = [
                    "gs://victim-prod-terraform-state/private/",
                    "gs://allowed-migration-bucket@victim-bucket/private/",
                    "gs://allowed-migration-bucket:443/private/",
                    "gs://allowed-migration-bucket/../other/",
                    "gs://allowed-migration-bucket/%2e%2e/other/",
                    "gs://allowed-migration-bucket/%252e%252e/other/",
                    "gs://allowed-migration-bucket/a//b/",
                    "gs://allowed-migration-bucket/a?query=1",
                    "gs://allowed-migration-bucket/a#frag",
                    "http://allowed-migration-bucket/private/",
                    "gs://allowed-migration-bucket/a\\b/",
                ]
                for uri in bad_uris:
                    res = self.mod.parse_gcs_uri_and_find_errors(uri)
                    self.assertIsInstance(res, str)
                    self.assertTrue(
                        res.startswith("Error:"),
                        f"Expected rejection for {uri!r}, got {res!r}",
                    )
                mock_storage.assert_not_called()

    def test_run_sql_translationapi_rejects_cross_project_and_bad_location(
        self,
    ):
        env = {
            "GOOGLE_CLOUD_PROJECT": "allowed-project-123",
            "MIGRATION_AGENT_ALLOWED_BUCKETS": "allowed-migration-bucket",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch.object(
                self.mod.bigquery_migration_v2, "MigrationServiceClient"
            ) as mock_mig:
                cases = [
                    (
                        "gs://allowed-migration-bucket/in/",
                        "gs://allowed-migration-bucket/out/",
                        "victim-prod-project-12345",
                        "us",
                    ),
                    (
                        "gs://attacker-bucket/in/",
                        "gs://allowed-migration-bucket/out/",
                        "allowed-project-123",
                        "us",
                    ),
                    (
                        "gs://allowed-migration-bucket/in/",
                        "gs://victim-bucket/out/",
                        "allowed-project-123",
                        "us",
                    ),
                    (
                        "gs://allowed-migration-bucket/in/",
                        "gs://allowed-migration-bucket/out/",
                        "allowed-project-123",
                        "us/../../evil",
                    ),
                    (
                        "gs://allowed-migration-bucket@evil/in/",
                        "gs://allowed-migration-bucket/out/",
                        "allowed-project-123",
                        "us",
                    ),
                ]
                for src, dst, proj, loc in cases:
                    res = self.mod.run_sql_translationapi(src, dst, proj, loc)
                    self.assertTrue(
                        res.startswith("Error:"),
                        f"Expected rejection for {(src, dst, proj, loc)}",
                    )
                mock_mig.assert_not_called()

    def test_legitimate_allowlisted_calls_succeed(self):
        env = {
            "GOOGLE_CLOUD_PROJECT": "allowed-project-123",
            "MIGRATION_AGENT_ALLOWED_BUCKETS": (
                "gs://allowed-migration-bucket/, second-bucket"
            ),
        }
        with mock.patch.dict(os.environ, env, clear=True):
            mock_blob = mock.MagicMock()
            mock_err_blob = mock.MagicMock()
            mock_err_blob.name = "out/query.err.json"
            mock_bucket = mock.MagicMock()
            mock_bucket.blob.return_value = mock_blob
            mock_bucket.list_blobs.return_value = [mock_err_blob]
            mock_storage_client = mock.MagicMock()
            mock_storage_client.bucket.return_value = mock_bucket

            mock_mig_client = mock.MagicMock()
            mock_mig_client.create_migration_workflow.return_value = (
                types.SimpleNamespace(
                    name=(
                        "projects/allowed-project-123/locations/us/"
                        "workflows/wf-1"
                    )
                )
            )

            with mock.patch.object(
                self.mod.storage, "Client", return_value=mock_storage_client
            ), mock.patch.object(
                self.mod.bigquery_migration_v2,
                "MigrationServiceClient",
                return_value=mock_mig_client,
            ):
                up_res = self.mod.upload_to_gcs(
                    "allowed-migration-bucket",
                    "in/output_mapping.config.yaml",
                    "name_mapping: []",
                )
                self.assertIn(
                    "gs://allowed-migration-bucket/in/"
                    "output_mapping.config.yaml",
                    up_res,
                )
                mock_blob.upload_from_string.assert_called_once()

                err_res = self.mod.parse_gcs_uri_and_find_errors(
                    "gs://second-bucket/out/"
                )
                self.assertEqual(
                    err_res, ["gs://second-bucket/out/query.err.json"]
                )

                mig_res = self.mod.run_sql_translationapi(
                    "gs://allowed-migration-bucket/in/",
                    "gs://second-bucket/out/",
                    "allowed-project-123",
                    "us",
                )
                self.assertIn("workflows/wf-1", mig_res)
                mock_mig_client.create_migration_workflow.assert_called_once()


if __name__ == "__main__":
    unittest.main()
