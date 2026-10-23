#!/usr/bin/env python3
import argparse
import json
import os
import pathlib
import sys
import time
import urllib.parse

import requests

BASE = "https://openapi.tripo3d.ai/v3"
TERMINAL = {"success", "failed", "cancelled", "banned"}


def api_headers(api_key, json_body=False):
    h = {"Authorization": f"Bearer {api_key}"}
    if json_body:
        h["Content-Type"] = "application/json"
    return h


def require_ok(resp, label):
    try:
        data = resp.json()
    except Exception:
        raise RuntimeError(f"{label}: HTTP {resp.status_code}: {resp.text[:500]}")
    if resp.status_code >= 400 or data.get("code") not in (0, None):
        raise RuntimeError(f"{label}: HTTP {resp.status_code}: {json.dumps(data)[:1000]}")
    return data


def upload_image(api_key, image_path):
    with open(image_path, "rb") as f:
        resp = requests.post(
            f"{BASE}/files",
            headers=api_headers(api_key),
            files={"file": (pathlib.Path(image_path).name, f)},
            timeout=120,
        )
    data = require_ok(resp, "upload")
    token = data.get("data", {}).get("file_token")
    if not token:
        raise RuntimeError("upload: missing file_token")
    return token


def preset_payload(name, file_token, seed):
    common = {
        "input": file_token,
        "model": "v3.1-20260211",
        "model_seed": seed,
        "export_uv": True,
    }

    if name == "h31-ultra":
        return {
            **common,
            "texture": True,
            "pbr": True,
            "texture_quality": "detailed",
            "geometry_quality": "detailed",
            "face_limit": 2_000_000,
        }

    if name == "h31-max":
        return {
            **common,
            "texture": True,
            "pbr": True,
            "texture_quality": "extreme",
            "texture_version": "v3.5-20260815",
            "geometry_quality": "detailed",
            "face_limit": 2_000_000,
            "delight": True,
            "texture_alignment": "original_image",
        }

    if name == "h31-max-autofix":
        return {
            **common,
            "texture": True,
            "pbr": True,
            "texture_quality": "extreme",
            "texture_version": "v3.5-20260815",
            "geometry_quality": "detailed",
            "face_limit": 2_000_000,
            "delight": True,
            "texture_alignment": "original_image",
            "enable_image_autofix": True,
            "orientation": "align_image",
        }

    if name == "h31-ultra-autofix":
        return {
            **common,
            "texture": True,
            "pbr": True,
            "texture_quality": "detailed",
            "geometry_quality": "detailed",
            "face_limit": 2_000_000,
            "enable_image_autofix": True,
            "orientation": "align_image",
        }

    if name == "h31-parts":
        return {
            **common,
            "texture": False,
            "pbr": False,
            "geometry_quality": "detailed",
            "generate_parts": True,
        }

    if name == "h31-smart-lowpoly":
        return {
            **common,
            "texture": True,
            "pbr": True,
            "texture_quality": "detailed",
            "geometry_quality": "detailed",
            "smart_low_poly": True,
        }

    raise ValueError(f"unknown preset: {name}")


def create_task(api_key, payload):
    resp = requests.post(
        f"{BASE}/generation/image-to-model",
        headers=api_headers(api_key, json_body=True),
        json=payload,
        timeout=120,
    )
    data = require_ok(resp, "create_task")
    task_id = data.get("data", {}).get("task_id")
    if not task_id:
        raise RuntimeError("create_task: missing task_id")
    return task_id, data


def poll_task(api_key, task_id, timeout_s=1800):
    start = time.time()
    last_progress = None
    while True:
        resp = requests.get(
            f"{BASE}/tasks/{task_id}",
            headers=api_headers(api_key),
            timeout=60,
        )
        data = require_ok(resp, "task_status")
        task = data.get("data", {})
        status = task.get("status")
        progress = task.get("progress")
        if progress != last_progress:
            print(f"[tripo] status={status} progress={progress}")
            last_progress = progress
        if status in TERMINAL:
            return data
        if time.time() - start > timeout_s:
            raise TimeoutError(f"task {task_id} exceeded {timeout_s}s")
        time.sleep(3)


def guess_extension(url, key):
    path = urllib.parse.urlparse(url).path
    ext = pathlib.Path(path).suffix
    if ext and len(ext) <= 8:
        return ext
    key_l = key.lower()
    if "image" in key_l or "render" in key_l or "preview" in key_l:
        return ".png"
    return ".bin"


def collect_urls(value, prefix="output"):
    found = []
    if isinstance(value, dict):
        for k, v in value.items():
            found.extend(collect_urls(v, f"{prefix}.{k}"))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            found.extend(collect_urls(v, f"{prefix}[{i}]"))
    elif isinstance(value, str) and value.startswith(("https://", "http://")):
        found.append((prefix, value))
    return found


def download_outputs(task_json, out_dir):
    output = task_json.get("data", {}).get("output", {})
    urls = collect_urls(output)
    manifest = []
    used_names = set()

    for index, (key, url) in enumerate(urls, 1):
        safe = "".join(c if c.isalnum() else "_" for c in key).strip("_")[-80:] or f"output_{index}"
        ext = guess_extension(url, key)
        name = f"{index:02d}_{safe}{ext}"
        while name in used_names:
            name = f"{index:02d}_{safe}_{len(used_names)}{ext}"
        used_names.add(name)
        dest = out_dir / name

        with requests.get(url, stream=True, timeout=180) as r:
            r.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)

        manifest.append({
            "key": key,
            "file": name,
            "bytes": dest.stat().st_size,
        })
        print(f"[download] {key} -> {dest} ({dest.stat().st_size} bytes)")

    return manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--preset", default="h31-ultra",
                    choices=["h31-ultra", "h31-max", "h31-max-autofix", "h31-ultra-autofix", "h31-parts", "h31-smart-lowpoly"])
    ap.add_argument("--seed", type=int, default=1337)
    ap.add_argument("--out", default="benchmark-output")
    args = ap.parse_args()

    api_key = os.environ.get("TRIPO_API_KEY")
    if not api_key:
        print("TRIPO_API_KEY is required in the environment.", file=sys.stderr)
        return 2

    image_path = pathlib.Path(args.image)
    if not image_path.is_file():
        print(f"Input image not found: {image_path}", file=sys.stderr)
        return 2

    out_dir = pathlib.Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"[input] {image_path}")
    print(f"[preset] {args.preset}")
    file_token = upload_image(api_key, image_path)
    print("[upload] authorized file token received")

    payload = preset_payload(args.preset, file_token, args.seed)
    (out_dir / "request.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    task_id, create_json = create_task(api_key, payload)
    (out_dir / "create-task.json").write_text(json.dumps(create_json, indent=2), encoding="utf-8")
    print(f"[task] {task_id}")

    task_json = poll_task(api_key, task_id)
    (out_dir / "task-result.json").write_text(json.dumps(task_json, indent=2), encoding="utf-8")

    status = task_json.get("data", {}).get("status")
    if status != "success":
        print(f"[task] terminal status={status}; no download attempted", file=sys.stderr)
        return 3

    manifest = download_outputs(task_json, out_dir)
    (out_dir / "download-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    credits = task_json.get("data", {}).get("credits_consumed")
    print(f"[done] status=success credits_consumed={credits}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
