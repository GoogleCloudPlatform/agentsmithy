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

import os
import re
from google.adk.agents.callback_context import CallbackContext


def _sanitize_display_name(
    display_name: str, default_stem: str, default_ext: str
) -> tuple[str, str]:
    """Strips directory components and unsafe chars from inline display_name."""
    safe_base = os.path.basename(display_name.replace("\\", "/"))
    stem, ext = os.path.splitext(safe_base)
    safe_stem = re.sub(r"[^A-Za-z0-9_-]", "_", stem).strip("_") or default_stem
    safe_ext = (
        re.sub(r"[^A-Za-z0-9]", "", ext.lstrip(".")) or default_ext
    )
    return safe_stem, safe_ext

async def inline_data_processing(callback_context: CallbackContext) -> None:
    """
    Processed any inline data files that are provided by the user and sets the state so that the data can be picked by the tools.
    """
    agent_name = callback_context.agent_name
    invocation_id = callback_context.invocation_id
    user_content = callback_context.user_content

    print(f"\\n[Callback] Entering agent: {agent_name} (Inv: {invocation_id})")

    if user_content and user_content.parts:
        for i, part in enumerate(user_content.parts):
            if part.inline_data:
                mime_type = part.inline_data.mime_type
                print(mime_type)
                if not mime_type:
                    continue
                if mime_type.startswith("text/") and isinstance(
                    part.inline_data.data, str
                ):
                    if isinstance(part.inline_data.display_name, str):
                        display_name, file_extension = _sanitize_display_name(
                            part.inline_data.display_name, "text", "txt"
                        )
                        filename = (
                            f"{display_name}_{invocation_id}_{i}.{file_extension}"
                        )
                    else:
                        filename = f"image_{invocation_id}_{i}.txt"
                    await callback_context.save_artifact(filename, part)
                    print(f"Uploaded text artifact to: {filename}")
                    txt_files_list = callback_context.state.get("text_files", [])
                    txt_files_list.append(filename)
                    callback_context.state["text_files"] = txt_files_list
                    print(f"Set text files in the state variable to: {filename}")

                elif mime_type.startswith("image/"):
                    file_extension = (
                        re.sub(r"[^A-Za-z0-9]", "", mime_type.split("/")[-1])
                        or "png"
                    )
                    if isinstance(part.inline_data.display_name, str):
                        display_name, _ = _sanitize_display_name(
                            part.inline_data.display_name,
                            "image",
                            file_extension,
                        )
                    else:
                        display_name = "image"
                    filename = f"{display_name}_{invocation_id}_{i}.{file_extension}"
                    await callback_context.save_artifact(filename, part)
                    print(f"uploaded image artifact to: {filename}")
                    image_files_list = callback_context.state.get("image_file", [])
                    image_files_list.append(filename)
                    callback_context.state["image_file"] = image_files_list
                    print(f"set image file in the state variable to: {filename}")

                elif mime_type.startswith("video/"):
                    file_extension = (
                        re.sub(r"[^A-Za-z0-9]", "", mime_type.split("/")[-1])
                        or "mp4"
                    )
                    if isinstance(part.inline_data.display_name, str):
                        display_name, _ = _sanitize_display_name(
                            part.inline_data.display_name,
                            "video",
                            file_extension,
                        )
                    else:
                        display_name = "video"
                    filename = f"{display_name}_{invocation_id}_{i}.{file_extension}"
                    await callback_context.save_artifact(filename, part)
                    print(f"uploaded video artifact to: {filename}")
                    video_files_list = callback_context.state.get("video_files", [])
                    video_files_list.append(filename)
                    callback_context.state["video_files"] = video_files_list
                    print(f"set video file in the state variable to: {filename}")

                elif mime_type.startswith("audio/"):
                    file_extension = (
                        re.sub(r"[^A-Za-z0-9]", "", mime_type.split("/")[-1])
                        or "wav"
                    )
                    if isinstance(part.inline_data.display_name, str):
                        display_name, _ = _sanitize_display_name(
                            part.inline_data.display_name,
                            "audio",
                            file_extension,
                        )
                    else:
                        display_name = "audio"
                    filename = f"{display_name}_{invocation_id}_{i}.{file_extension}"
                    await callback_context.save_artifact(filename, part)
                    print(f"uploaded audio artifact to: {filename}")
                    audio_files_list = callback_context.state.get("audio_files", [])
                    audio_files_list.append(filename)
                    callback_context.state["audio_files"] = audio_files_list
                    print(f"set audio file in the state variable to: {filename}")

                else:
                    print(
                        f"Found inline data with unknown MIME type: {mime_type}. Skipping."
                    )
    else:
        print("[Callback] No user content found.")
    return None
