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

"""Shared input validation and resource allowlisting helpers for subagents."""

import os
import re
from urllib.parse import unquote, urlparse

BUCKET_NAME_RE = re.compile(r"\A[a-z0-9][a-z0-9._-]{1,61}[a-z0-9]\Z", re.ASCII)
PROJECT_ID_RE = re.compile(r"\A[a-z][a-z0-9-]{0,61}[a-z0-9]\Z", re.ASCII)
LOCATION_RE = re.compile(r"\A[a-z][a-z0-9-]{1,30}\Z", re.ASCII)
BQ_DATASET_RE = re.compile(r"\A[A-Za-z0-9_]{1,1024}\Z", re.ASCII)
BQ_TABLE_ID_RE = re.compile(
    r"\A([a-z0-9-]+)\.([A-Za-z0-9_]+)\.([A-Za-z0-9_]+)\Z", re.ASCII
)
VIDEO_ANALYSIS_TABLE_RE = re.compile(
    r"\Avideo_analysis_[A-Za-z0-9_]{1,64}\Z", re.ASCII
)
_SAFE_NAME_RE = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._-]{0,254}\Z", re.ASCII)
_SAFE_NAME_SPACE_RE = re.compile(
    r"\A[A-Za-z0-9][A-Za-z0-9._ -]{0,254}\Z", re.ASCII
)


def normalize_bucket(raw: str | None) -> str:
    """Strips optional gs:// prefix/slashes and validates GCS bucket format."""
    if not isinstance(raw, str):
        return ""
    cleaned = raw.strip().removeprefix("gs://").strip("/")
    return cleaned if cleaned and BUCKET_NAME_RE.fullmatch(cleaned) else ""


def get_allowed_project(fallback: str | None = None) -> str:
    """Returns server-configured GOOGLE_CLOUD_PROJECT (fail-closed if unset)."""
    raw = os.getenv("GOOGLE_CLOUD_PROJECT")
    project = (raw if raw is not None else fallback or "").strip()
    if not project or not PROJECT_ID_RE.fullmatch(project):
        raise ValueError("GOOGLE_CLOUD_PROJECT is not configured or invalid.")
    return project


def get_output_bucket(fallback: str | None = None) -> str:
    """Returns normalized GCS_BUCKET (fail-closed if unset)."""
    raw = os.getenv("GCS_BUCKET")
    bucket = normalize_bucket(raw if raw is not None else fallback)
    if not bucket:
        raise ValueError("GCS_BUCKET is not configured or invalid.")
    return bucket


def get_allowed_buckets(
    allowlist_env: str,
    fallback_envs: tuple[str, ...] = (),
    fallback_value: str | None = None,
) -> set[str]:
    """Returns allowlisted GCS buckets from env (fail-closed if none set)."""
    explicit = os.getenv(allowlist_env, "").strip()
    if explicit:
        return {
            b for b in (normalize_bucket(x) for x in explicit.split(",")) if b
        }
    buckets = {
        b for b in (normalize_bucket(os.getenv(k)) for k in fallback_envs) if b
    }
    if fallback_value:
        fb = normalize_bucket(fallback_value)
        if fb:
            buckets.add(fb)
    return buckets


def validate_bucket_name(
    bucket_name: str, allowed_buckets: set[str], env_hint: str
) -> str:
    """Validates a GCS bucket name against format and allowlist."""
    if not allowed_buckets:
        raise ValueError(f"{env_hint} is not configured.")
    if not isinstance(bucket_name, str) or not BUCKET_NAME_RE.fullmatch(
        bucket_name
    ):
        raise ValueError(f"Invalid GCS bucket name: {bucket_name!r}")
    if bucket_name not in allowed_buckets:
        raise ValueError(f"GCS bucket '{bucket_name}' is not allowed.")
    return bucket_name


def validate_blob_path(blob_path: str, allow_empty: bool = False) -> str:
    """Rejects traversal, empty segments, and control chars in GCS paths."""
    if not isinstance(blob_path, str):
        raise ValueError("GCS blob path must be a string.")
    if not allow_empty and (not blob_path or blob_path.startswith("/")):
        raise ValueError("Invalid GCS blob path.")
    if "//" in blob_path:
        raise ValueError("GCS blob path must not contain empty segments.")
    for cand in (blob_path, unquote(blob_path), unquote(unquote(blob_path))):
        if any(c in cand for c in ("\x00", "\\", "\r", "\n")):
            raise ValueError("GCS blob path contains forbidden characters.")
        segs = cand.strip("/").split("/") if cand else []
        if any(seg in (".", "..") for seg in segs):
            raise ValueError("GCS blob path contains traversal segments.")
    return blob_path


def validate_gcs_uri(
    uri: str,
    allowed_buckets: set[str],
    *,
    allow_prefix: bool = False,
    allowed_exact_uris: set[str] | None = None,
) -> tuple[str, str, str]:
    """Validates a gs:// URI against allowlisted buckets and traversal."""
    if not isinstance(uri, str) or not uri or any(c.isspace() for c in uri):
        raise ValueError("Invalid GCS URI.")
    if any(c in uri for c in ("\x00", "\\", "\r", "\n")):
        raise ValueError("Invalid GCS URI.")

    parsed = urlparse(uri)
    if parsed.scheme != "gs":
        raise ValueError("GCS URI must start with 'gs://'.")
    if (
        parsed.username is not None
        or parsed.password is not None
        or parsed.port is not None
        or "@" in parsed.netloc
        or parsed.params
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("GCS URI contains disallowed components.")

    bucket = parsed.netloc
    if not BUCKET_NAME_RE.fullmatch(bucket):
        raise ValueError("Invalid GCS bucket name.")
    if "//" in parsed.path:
        raise ValueError("GCS URI contains empty path segments.")
    blob = parsed.path.lstrip("/")
    if not allow_prefix and (not blob or blob.endswith("/")):
        raise ValueError("GCS URI must reference a file object.")
    validate_blob_path(blob, allow_empty=allow_prefix)

    canonical = f"gs://{bucket}/{blob}" if parsed.path else f"gs://{bucket}"
    if allowed_exact_uris and canonical in allowed_exact_uris:
        return bucket, blob, canonical
    if not allowed_buckets or bucket not in allowed_buckets:
        raise ValueError(f"GCS bucket '{bucket}' is not allowed.")
    return bucket, blob, canonical


def validate_safe_filename(
    name: str, field_name: str = "filename", allow_spaces: bool = False
) -> str:
    """Validates a single-segment filename with no traversal or path chars."""
    if not isinstance(name, str) or not name or name != name.strip():
        raise ValueError(f"Invalid {field_name}.")
    for cand in (name, unquote(name), unquote(unquote(name))):
        if (
            any(c in cand for c in ("\x00", "/", "\\", "\r", "\n"))
            or ".." in cand
        ):
            raise ValueError(f"Invalid {field_name}.")
    regex = _SAFE_NAME_SPACE_RE if allow_spaces else _SAFE_NAME_RE
    if os.path.basename(name) != name or not regex.fullmatch(name):
        raise ValueError(f"Invalid {field_name}.")
    return name


def safe_path_in_dir(
    base_dir: str, filename: str, allow_spaces: bool = False
) -> str:
    """Joins a validated filename under base_dir and asserts containment."""
    safe = validate_safe_filename(filename, allow_spaces=allow_spaces)
    real_base = os.path.realpath(base_dir)
    target = os.path.realpath(os.path.join(real_base, safe))
    if (
        os.path.commonpath([real_base, target]) != real_base
        or os.path.dirname(target) != real_base
    ):
        raise ValueError("Resolved path escapes target directory.")
    return target


def sanitize_display_name(
    display_name: str, default_stem: str, default_ext: str
) -> tuple[str, str]:
    """Strips directory components and unsafe chars from inline display_name."""
    base = os.path.basename(display_name.replace("\\", "/"))
    stem, ext = os.path.splitext(base)
    safe_stem = re.sub(r"[^A-Za-z0-9_-]", "_", stem).strip("_") or default_stem
    safe_ext = re.sub(r"[^A-Za-z0-9]", "", ext.lstrip(".")) or default_ext
    return safe_stem, safe_ext


def validate_bq_write_target(
    dataset_id: str, table_name: str, project_fallback: str | None = None
) -> tuple[str, str, str]:
    """Pins BQ writes to server project, allowlisted dataset, and prefix."""
    project = get_allowed_project(project_fallback)
    dataset = os.getenv("VIDEO_ANALYSIS_BQ_DATASET", "").strip()
    if not dataset or not BQ_DATASET_RE.fullmatch(dataset):
        raise ValueError("VIDEO_ANALYSIS_BQ_DATASET is not configured.")
    if not isinstance(dataset_id, str) or dataset_id != dataset:
        raise ValueError(
            f"Access denied: dataset '{dataset_id}' is not allowed."
        )
    if not isinstance(table_name, str) or not VIDEO_ANALYSIS_TABLE_RE.fullmatch(
        table_name
    ):
        raise ValueError(
            "Invalid table_name. Must match "
            "'^video_analysis_[A-Za-z0-9_]{1,64}$'."
        )
    return project, dataset, table_name


def validate_bq_table_id(
    bq_table_id: str, project_fallback: str | None = None
) -> tuple[str, str, str]:
    """Validates bq_table_id and pins project and dataset to server config."""
    match = (
        BQ_TABLE_ID_RE.fullmatch(bq_table_id)
        if isinstance(bq_table_id, str)
        else None
    )
    if not match:
        raise ValueError(
            "Invalid BQ Table ID. Expected `project_id.dataset_id.table_id`."
        )
    project_id, dataset_id, table_id = match.groups()
    allowed_project = get_allowed_project(project_fallback)
    if project_id != allowed_project:
        raise ValueError(
            f"Access denied: project '{project_id}' is not allowed."
        )
    allowed_dataset = os.getenv("VIDEO_ANALYSIS_BQ_DATASET", "").strip()
    if not allowed_dataset or not BQ_DATASET_RE.fullmatch(allowed_dataset):
        raise ValueError("VIDEO_ANALYSIS_BQ_DATASET is not configured.")
    if dataset_id != allowed_dataset:
        raise ValueError(
            f"Access denied: dataset '{dataset_id}' is not allowed."
        )
    return allowed_project, allowed_dataset, table_id
