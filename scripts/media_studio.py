#!/usr/bin/env python3
"""BYOK Image & Video generation engine and local media gallery store."""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any, Mapping
from urllib.parse import urljoin, urlparse
import uuid

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from env_utils import resolve_provider_keys  # noqa: E402
from media_store import (  # noqa: E402
    PROJECT_ROOT as PROJECT_ROOT,
    _MEDIA_SCHEMA_SQL as _MEDIA_SCHEMA_SQL,
    _MIME_EXTENSIONS as _MIME_EXTENSIONS,
    MediaStore as MediaStore,
    _ext_for_mime as _ext_for_mime,
    get_media_db_path as get_media_db_path,
    get_media_root as get_media_root,
)

__all__ = [
    "SCRIPTS_DIR",
    "PROJECT_ROOT",
    "_MEDIA_SCHEMA_SQL",
    "_MIME_EXTENSIONS",
    "get_media_root",
    "get_media_db_path",
    "MediaStore",
    "_ext_for_mime",
    "_image_candidates",
    "_video_candidates",
    "generate_image",
    "start_video_job",
]


def _image_candidates(
    environ: Mapping[str, str], preferred_provider: str = "auto", preferred_model: str = ""
) -> list[dict[str, str]]:
    provider_defs = [
        ("gemini", "GEMINI_API_KEY", preferred_model or "gemini-2.5-flash-image"),
        ("openai", "OPENAI_API_KEY", preferred_model or "gpt-image-1"),
        ("fal", "FAL_KEY", preferred_model or "fal-ai/flux/schnell"),
    ]
    if preferred_provider and preferred_provider != "auto":
        provider_defs = [p for p in provider_defs if p[0] == preferred_provider]

    candidates: list[dict[str, str]] = []
    for prov, env_var, model in provider_defs:
        for idx, key_val in enumerate(resolve_provider_keys(env_var, environ), start=1):
            candidates.append(
                {
                    "provider": prov,
                    "model": model,
                    "api_key": key_val,
                    "key_label": f"{prov}#{idx}",
                }
            )
    return candidates


def _video_candidates(
    environ: Mapping[str, str], preferred_provider: str = "auto", preferred_model: str = ""
) -> list[dict[str, str]]:
    provider_defs = [
        ("gemini", "GEMINI_API_KEY", preferred_model or "veo-3.1-generate-preview"),
        ("fal", "FAL_KEY", preferred_model or "fal-ai/ltx-video"),
    ]
    if preferred_provider and preferred_provider != "auto":
        provider_defs = [p for p in provider_defs if p[0] == preferred_provider]

    candidates: list[dict[str, str]] = []
    for prov, env_var, model in provider_defs:
        for idx, key_val in enumerate(resolve_provider_keys(env_var, environ), start=1):
            candidates.append(
                {
                    "provider": prov,
                    "model": model,
                    "api_key": key_val,
                    "key_label": f"{prov}#{idx}",
                }
            )
    return candidates


async def generate_image(
    *,
    store: MediaStore,
    media_root: Path,
    environ: Mapping[str, str],
    prompt: str,
    provider: str = "auto",
    model: str = "",
    aspect_ratio: str = "1:1",
) -> dict[str, Any]:
    """Generate an image via configured BYOK providers with multi-key failover."""
    import httpx

    clean_prompt = prompt.strip()
    if not clean_prompt:
        raise ValueError("Image prompt cannot be empty.")

    candidates = _image_candidates(environ, provider, model)
    if not candidates:
        raise RuntimeError(
            "No image-capable API key configured (add GEMINI_API_KEY, OPENAI_API_KEY, or FAL_KEY in Key Vault)."
        )

    images_dir = media_root / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []

    async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=10.0)) as client:
        for cand in candidates:
            prov = cand["provider"]
            mdl = cand["model"]
            key = cand["api_key"]
            try:
                raw_bytes: bytes | None = None
                mime_type = "image/png"

                if prov == "gemini":
                    if mdl.startswith("imagen"):
                        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:predict"
                        body = {
                            "instances": [{"prompt": clean_prompt}],
                            "parameters": {"sampleCount": 1, "aspectRatio": aspect_ratio},
                        }
                        resp = await client.post(
                            url,
                            headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                            json=body,
                        )
                        if resp.status_code >= 400:
                            errors.append(f"{cand['key_label']} HTTP {resp.status_code}")
                            continue
                        data = resp.json()
                        pred = (data.get("predictions") or [{}])[0]
                        b64 = pred.get("bytesBase64Encoded")
                        mime_type = pred.get("mimeType") or "image/png"
                        if b64:
                            raw_bytes = base64.b64decode(b64)
                    else:
                        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent"
                        body = {
                            "contents": [{"parts": [{"text": clean_prompt}]}],
                            "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
                        }
                        resp = await client.post(
                            url,
                            headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                            json=body,
                        )
                        if resp.status_code >= 400:
                            errors.append(f"{cand['key_label']} HTTP {resp.status_code}")
                            continue
                        data = resp.json()
                        for cand_item in data.get("candidates") or []:
                            parts = (cand_item.get("content") or {}).get("parts") or []
                            for part in parts:
                                inline = part.get("inlineData") or part.get("inline_data")
                                if isinstance(inline, dict) and inline.get("data"):
                                    raw_bytes = base64.b64decode(inline["data"])
                                    mime_type = inline.get("mimeType") or inline.get("mime_type") or "image/png"
                                    break
                            if raw_bytes:
                                break

                elif prov == "openai":
                    size_map = {
                        "16:9": "1536x1024",
                        "9:16": "1024x1536",
                        "1:1": "1024x1024",
                    }
                    resp = await client.post(
                        "https://api.openai.com/v1/images/generations",
                        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                        json={
                            "model": mdl,
                            "prompt": clean_prompt,
                            "n": 1,
                            "size": size_map.get(aspect_ratio, "1024x1024"),
                        },
                    )
                    if resp.status_code >= 400:
                        errors.append(f"{cand['key_label']} HTTP {resp.status_code}")
                        continue
                    item = (resp.json().get("data") or [{}])[0]
                    if item.get("b64_json"):
                        raw_bytes = base64.b64decode(item["b64_json"])
                    elif item.get("url"):
                        dl = await client.get(item["url"])
                        dl.raise_for_status()
                        raw_bytes = dl.content
                        mime_type = dl.headers.get("content-type", "image/png")

                elif prov == "fal":
                    resp = await client.post(
                        f"https://fal.run/{mdl}",
                        headers={"Authorization": f"Key {key}", "Content-Type": "application/json"},
                        json={"prompt": clean_prompt},
                    )
                    if resp.status_code >= 400:
                        errors.append(f"{cand['key_label']} HTTP {resp.status_code}")
                        continue
                    images = resp.json().get("images") or []
                    if images and isinstance(images[0], dict) and images[0].get("url"):
                        dl = await client.get(images[0]["url"])
                        dl.raise_for_status()
                        raw_bytes = dl.content
                        mime_type = images[0].get("content_type") or dl.headers.get("content-type", "image/png")

                if not raw_bytes:
                    errors.append(f"{cand['key_label']} returned no image bytes")
                    continue

                ext = _ext_for_mime(mime_type, ".png")
                fname = f"img_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}{ext}"
                (images_dir / fname).write_bytes(raw_bytes)
                return store.create_asset(
                    kind="image",
                    prompt=clean_prompt,
                    provider=prov,
                    model=mdl,
                    status="completed",
                    aspect_ratio=aspect_ratio,
                    key_label=cand["key_label"],
                    file_name=fname,
                    mime_type=mime_type,
                )
            except Exception as exc:
                errors.append(f"{cand['key_label']}: {type(exc).__name__}")
                continue

    store.create_asset(
        kind="image",
        prompt=clean_prompt,
        provider=candidates[0]["provider"],
        model=candidates[0]["model"],
        status="failed",
        aspect_ratio=aspect_ratio,
        error=" | ".join(errors[:3]),
    )
    raise RuntimeError("Image generation failed: " + " | ".join(errors[:3]))


async def _download_google_video(client: Any, raw_url: str, api_key: str) -> bytes:
    current_url = raw_url
    for _ in range(5):
        host = (urlparse(current_url).hostname or "").lower()
        headers = {"x-goog-api-key": api_key} if host.endswith("googleapis.com") else {}
        resp = await client.get(current_url, headers=headers, follow_redirects=False)
        if resp.status_code in (301, 302, 303, 307, 308):
            location = resp.headers.get("location")
            if not location:
                break
            current_url = urljoin(current_url, location)
            continue
        resp.raise_for_status()
        return bytes(resp.content)
    raise RuntimeError("Too many redirects while downloading generated video.")


async def _poll_gemini_video_operation(
    *,
    client: Any,
    store: MediaStore,
    videos_dir: Path,
    asset_id: str,
    operation_name: str,
    api_key: str,
) -> None:
    base = "https://generativelanguage.googleapis.com/v1beta"
    op_url = operation_name if operation_name.startswith("http") else f"{base}/{operation_name.lstrip('/')}"
    try:
        for _ in range(90):
            await asyncio.sleep(4)
            resp = await client.get(op_url, headers={"x-goog-api-key": api_key})
            if resp.status_code >= 400:
                store.update_asset(asset_id, status="failed", error=f"Polling HTTP {resp.status_code}")
                return
            payload = resp.json()
            if payload.get("error"):
                err_msg = str((payload["error"] or {}).get("message") or payload["error"])
                store.update_asset(asset_id, status="failed", error=err_msg)
                return
            if not payload.get("done"):
                continue

            result = payload.get("response") or {}
            gen_resp = result.get("generateVideoResponse") or result
            samples = gen_resp.get("generatedSamples") or result.get("videos") or []
            if not samples:
                store.update_asset(asset_id, status="failed", error="Operation finished with no video sample.")
                return
            sample = samples[0]
            video_obj = sample.get("video") if isinstance(sample.get("video"), dict) else sample
            fname = f"vid_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.mp4"
            if isinstance(video_obj, dict) and video_obj.get("bytesBase64Encoded"):
                (videos_dir / fname).write_bytes(base64.b64decode(video_obj["bytesBase64Encoded"]))
                store.update_asset(asset_id, status="completed", file_name=fname, mime_type="video/mp4")
                return
            if isinstance(video_obj, dict) and video_obj.get("uri"):
                video_bytes = await _download_google_video(client, str(video_obj["uri"]), api_key)
                (videos_dir / fname).write_bytes(video_bytes)
                store.update_asset(asset_id, status="completed", file_name=fname, mime_type="video/mp4")
                return
            store.update_asset(asset_id, status="failed", error="Unsupported video payload format.")
            return

        store.update_asset(asset_id, status="failed", error="Timed out waiting for video operation.")
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        store.update_asset(asset_id, status="failed", error=f"{type(exc).__name__}: {exc}")


async def _poll_fal_video_job(
    *,
    client: Any,
    store: MediaStore,
    videos_dir: Path,
    asset_id: str,
    status_url: str,
    response_url: str,
    api_key: str,
) -> None:
    headers = {"Authorization": f"Key {api_key}"}
    try:
        for _ in range(90):
            await asyncio.sleep(4)
            st = await client.get(status_url, headers=headers)
            if st.status_code >= 400:
                store.update_asset(asset_id, status="failed", error=f"Polling HTTP {st.status_code}")
                return
            state = str(st.json().get("status", "")).upper()
            if state in ("IN_QUEUE", "IN_PROGRESS", "PENDING"):
                continue
            if state != "COMPLETED":
                store.update_asset(asset_id, status="failed", error=f"fal.ai job ended with {state}")
                return
            res = await client.get(response_url, headers=headers)
            res.raise_for_status()
            video = res.json().get("video") or {}
            if video.get("url"):
                dl = await client.get(video["url"], follow_redirects=True)
                dl.raise_for_status()
                fname = f"vid_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.mp4"
                (videos_dir / fname).write_bytes(dl.content)
                store.update_asset(asset_id, status="completed", file_name=fname, mime_type="video/mp4")
                return
            store.update_asset(asset_id, status="failed", error="fal.ai response contained no video URL.")
            return
        store.update_asset(asset_id, status="failed", error="Timed out waiting for fal.ai video.")
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        store.update_asset(asset_id, status="failed", error=f"{type(exc).__name__}: {exc}")


async def start_video_job(
    *,
    store: MediaStore,
    media_root: Path,
    environ: Mapping[str, str],
    prompt: str,
    provider: str = "auto",
    model: str = "",
    aspect_ratio: str = "16:9",
    duration_seconds: int = 8,
    background_tasks: set[asyncio.Task[Any]] | None = None,
) -> dict[str, Any]:
    """Submit an asynchronous BYOK video generation job and poll in background."""
    import httpx

    clean_prompt = prompt.strip()
    if not clean_prompt:
        raise ValueError("Video prompt cannot be empty.")

    candidates = _video_candidates(environ, provider, model)
    if not candidates:
        raise RuntimeError(
            "No video-capable API key configured (add GEMINI_API_KEY or FAL_KEY in Key Vault)."
        )

    videos_dir = media_root / "videos"
    videos_dir.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []

    async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0)) as submit_client:
        for cand in candidates:
            prov = cand["provider"]
            mdl = cand["model"]
            key = cand["api_key"]
            try:
                if prov == "gemini":
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:predictLongRunning"
                    body = {
                        "instances": [{"prompt": clean_prompt}],
                        "parameters": {
                            "sampleCount": 1,
                            "aspectRatio": aspect_ratio,
                            "durationSeconds": duration_seconds,
                        },
                    }
                    resp = await submit_client.post(
                        url,
                        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                        json=body,
                    )
                    if resp.status_code >= 400:
                        errors.append(f"{cand['key_label']} HTTP {resp.status_code}")
                        continue
                    op_name = str(resp.json().get("name", ""))
                    if not op_name:
                        errors.append(f"{cand['key_label']} returned empty operation name")
                        continue
                    asset = store.create_asset(
                        kind="video",
                        prompt=clean_prompt,
                        provider=prov,
                        model=mdl,
                        status="running",
                        aspect_ratio=aspect_ratio,
                        duration_seconds=duration_seconds,
                        key_label=cand["key_label"],
                        operation_name=op_name,
                    )

                    async def _bg_gemini() -> None:
                        async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=10.0)) as poll_client:
                            await _poll_gemini_video_operation(
                                client=poll_client,
                                store=store,
                                videos_dir=videos_dir,
                                asset_id=asset["id"],
                                operation_name=op_name,
                                api_key=key,
                            )

                    task = asyncio.create_task(_bg_gemini())
                    if background_tasks is not None:
                        background_tasks.add(task)
                        task.add_done_callback(background_tasks.discard)
                    return asset

                if prov == "fal":
                    resp = await submit_client.post(
                        f"https://queue.fal.run/{mdl}",
                        headers={"Authorization": f"Key {key}", "Content-Type": "application/json"},
                        json={"prompt": clean_prompt},
                    )
                    if resp.status_code >= 400:
                        errors.append(f"{cand['key_label']} HTTP {resp.status_code}")
                        continue
                    qdata = resp.json()
                    status_url = str(qdata.get("status_url", ""))
                    response_url = str(qdata.get("response_url", ""))
                    if not status_url or not response_url:
                        errors.append(f"{cand['key_label']} missing queue status URLs")
                        continue
                    asset = store.create_asset(
                        kind="video",
                        prompt=clean_prompt,
                        provider=prov,
                        model=mdl,
                        status="running",
                        aspect_ratio=aspect_ratio,
                        duration_seconds=duration_seconds,
                        key_label=cand["key_label"],
                        operation_name=str(qdata.get("request_id", "")),
                    )

                    async def _bg_fal() -> None:
                        async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=10.0)) as poll_client:
                            await _poll_fal_video_job(
                                client=poll_client,
                                store=store,
                                videos_dir=videos_dir,
                                asset_id=asset["id"],
                                status_url=status_url,
                                response_url=response_url,
                                api_key=key,
                            )

                    task = asyncio.create_task(_bg_fal())
                    if background_tasks is not None:
                        background_tasks.add(task)
                        task.add_done_callback(background_tasks.discard)
                    return asset
            except Exception as exc:
                errors.append(f"{cand['key_label']}: {type(exc).__name__}")
                continue

    store.create_asset(
        kind="video",
        prompt=clean_prompt,
        provider=candidates[0]["provider"],
        model=candidates[0]["model"],
        status="failed",
        aspect_ratio=aspect_ratio,
        duration_seconds=duration_seconds,
        error=" | ".join(errors[:3]),
    )
    raise RuntimeError("Video generation failed: " + " | ".join(errors[:3]))
