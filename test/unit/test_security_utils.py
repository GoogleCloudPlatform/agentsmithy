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

"""Unit tests for agent_bar_v2.subagents.utils.security."""

import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

_UNIT_DIR = str(pathlib.Path(__file__).resolve().parent)
if _UNIT_DIR not in sys.path:
    sys.path.insert(0, _UNIT_DIR)

from _sdk_stubs import install_sdk_stubs, restore_modules  # noqa: E402


class SecurityUtilsTest(unittest.TestCase):
    """Tests shared GCS, filename, path confinement, and BigQuery helpers."""

    @classmethod
    def setUpClass(cls):
        cls._saved = install_sdk_stubs()
        cls.sec = sys.modules["agent_bar_v2.subagents.utils.security"]

    @classmethod
    def tearDownClass(cls):
        restore_modules(cls._saved)

    def test_gcs_uri_validation_blocks_bypasses_and_accepts_valid_uris(self):
        allowed = {"allowed-bucket"}
        for bad in (
            "gs://evil-bucket/a.txt",
            "gs://allowed-bucket@evil-bucket/a.txt",
            "gs://allowed-bucket:443/a.txt",
            "gs://allowed-bucket/../secret.txt",
            "gs://allowed-bucket/%2e%2e/secret.txt",
            "gs://allowed-bucket/%252e%252e/secret.txt",
            "gs://allowed-bucket/a//b.txt",
            "gs://allowed-bucket/a?q=1",
            "gs://allowed-bucket/a#frag",
            "http://allowed-bucket/a.txt",
            "gs://allowed-bucket/",
        ):
            with self.assertRaises(ValueError, msg=bad):
                self.sec.validate_gcs_uri(bad, allowed)

        self.assertEqual(
            self.sec.validate_gcs_uri("gs://allowed-bucket/dir/a.txt", allowed),
            ("allowed-bucket", "dir/a.txt", "gs://allowed-bucket/dir/a.txt"),
        )
        self.assertEqual(
            self.sec.validate_gcs_uri(
                "gs://allowed-bucket/in/", allowed, allow_prefix=True
            ),
            ("allowed-bucket", "in/", "gs://allowed-bucket/in/"),
        )

    def test_filename_and_dir_confinement(self):
        for bad in (
            "../app/victim",
            "/app/sessions.db",
            "..\\evil",
            "....//evil",
            "%2e%2e%2fevil",
            "bad\x00.pdf",
            ".hidden",
            "-flag",
            "",
        ):
            with self.assertRaises(ValueError, msg=bad):
                self.sec.validate_safe_filename(bad)

        with tempfile.TemporaryDirectory() as tmp:
            resolved = self.sec.safe_path_in_dir(tmp, "meeting_notes.pdf")
            self.assertEqual(
                os.path.dirname(resolved), os.path.realpath(tmp)
            )

    def test_sanitize_display_name(self):
        self.assertEqual(
            self.sec.sanitize_display_name("../../evil/noext", "doc", "txt"),
            ("noext", "txt"),
        )
        self.assertEqual(
            self.sec.sanitize_display_name(
                "..\\..\\win\\clip.mp4", "video", "mp4"
            ),
            ("clip", "mp4"),
        )

    def test_bigquery_validators_pin_project_dataset_and_prefix(self):
        env = {
            "GOOGLE_CLOUD_PROJECT": "good-proj",
            "VIDEO_ANALYSIS_BQ_DATASET": "video_ds",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(
                self.sec.validate_bq_write_target(
                    "video_ds", "video_analysis_clip1"
                ),
                ("good-proj", "video_ds", "video_analysis_clip1"),
            )
            self.assertEqual(
                self.sec.validate_bq_table_id(
                    "good-proj.video_ds.video_analysis_clip1"
                ),
                ("good-proj", "video_ds", "video_analysis_clip1"),
            )
            for ds, tbl in (
                ("other_ds", "video_analysis_clip1"),
                ("video_ds", "arbitrary_table"),
                ("video_ds", "video_analysis_clip1\n"),
            ):
                with self.assertRaises(ValueError):
                    self.sec.validate_bq_write_target(ds, tbl)
            for bq_id in (
                "bigquery-public-data.samples.shakespeare",
                "good-proj.other_ds.secret",
            ):
                with self.assertRaises(ValueError):
                    self.sec.validate_bq_table_id(bq_id)


if __name__ == "__main__":
    unittest.main()
