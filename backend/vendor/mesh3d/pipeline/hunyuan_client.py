"""Phase 1: Tencent Hunyuan3D API wrapper.

Uses tencentcloud-sdk-python-intl-en for mesh generation from text or image.
Supports both Hunyuan3D Pro (quality) and Rapid (speed) endpoints.

API docs: https://www.tencentcloud.com/document/product/1284/75531
"""

import base64
import json
import logging
import time
from pathlib import Path

from .. import config

logger = logging.getLogger(__name__)

# Lazy imports — only fail when actually calling the API
_tc_imported = False
_cred = None
_client_cls = None
_models = None


def _ensure_sdk():
    global _tc_imported, _cred, _client_cls, _models
    if _tc_imported:
        return
    logger.debug("Importing tencentcloud SDK...")
    from tencentcloud.common import credential
    from tencentcloud.common.profile.client_profile import ClientProfile
    from tencentcloud.common.profile.http_profile import HttpProfile
    from tencentcloud.hunyuan.v20230901 import hunyuan_client, models as hunyuan_models

    _cred = credential
    _client_cls = hunyuan_client.HunyuanClient
    _models = hunyuan_models
    _tc_imported = True
    logger.debug("tencentcloud SDK loaded successfully")


def _get_client(region: str = "ap-singapore"):
    """Create an authenticated Tencent Cloud Hunyuan client."""
    _ensure_sdk()
    if not config.TENCENT_SECRET_ID or not config.TENCENT_SECRET_KEY:
        raise ValueError(
            "Tencent credentials not configured. Set TENCENT_SECRET_ID and "
            "TENCENT_SECRET_KEY env vars or place SecretKey.csv in material/."
        )
    cred = _cred.Credential(config.TENCENT_SECRET_ID, config.TENCENT_SECRET_KEY)
    logger.debug("Creating HunyuanClient for region=%s", region)
    return _client_cls(cred, region)


def submit_job(
    prompt: str = None,
    image_path: str = None,
    model: str = "3.1",
    face_count: int = 500000,
    mode: str = "pro",
    result_format: str = "GLB",
) -> str:
    """Submit a mesh generation job to Hunyuan3D.

    Args:
        prompt: Text description (for text-to-3D). Mutually exclusive with image_path.
        image_path: Path to input image (for image-to-3D). Mutually exclusive with prompt.
        model: Hunyuan3D model version ("3.0" or "3.1"). Only for Pro mode.
        face_count: Target polygon count (40000–1500000). Only for Pro mode.
        mode: "pro" (higher quality, slower) or "rapid" (faster, lower poly).
        result_format: Output format — "GLB", "OBJ", "STL", "USDZ", "FBX".

    Returns:
        Job ID string.
    """
    if not prompt and not image_path:
        raise ValueError("Provide either prompt or image_path (not both)")
    if prompt and image_path:
        raise ValueError("Prompt and image_path are mutually exclusive in the Hunyuan API")

    _ensure_sdk()
    client = _get_client()

    if mode == "rapid":
        # --- Rapid endpoint ---
        params = {}
        if prompt:
            params["Prompt"] = prompt
        if image_path:
            with open(image_path, "rb") as f:
                params["ImageBase64"] = base64.b64encode(f.read()).decode("utf-8")
        params["ResultFormat"] = result_format

        logger.info("Submitting Rapid job: prompt=%s, image=%s, format=%s",
                     prompt[:50] if prompt else None, image_path, result_format)

        req = _models.SubmitHunyuanTo3DRapidJobRequest()
        req.from_json_string(json.dumps(params))
        resp = client.SubmitHunyuanTo3DRapidJob(req)

    else:
        # --- Pro endpoint (default) ---
        # EnablePBR=True so the result carries PBR textures/materials (otherwise the
        # mesh comes back untextured). NOTE: the Pro API has NO ResultFormat option
        # (only the Rapid endpoint does), so Pro always returns OBJ + .mtl + texture
        # inside a ZIP — which we convert to a textured GLB downstream.
        params = {
            "Model": model,
            "FaceCount": face_count,
            "EnablePBR": True,
        }
        if prompt:
            params["Prompt"] = prompt
        if image_path:
            with open(image_path, "rb") as f:
                params["ImageBase64"] = base64.b64encode(f.read()).decode("utf-8")

        logger.info("Submitting Pro job: prompt=%s, image=%s, model=%s, faces=%d",
                     prompt[:50] if prompt else None, image_path, model, face_count)

        req = _models.SubmitHunyuanTo3DProJobRequest()
        req.from_json_string(json.dumps(params))
        resp = client.SubmitHunyuanTo3DProJob(req)

    job_id = resp.JobId
    logger.info("Job submitted successfully: job_id=%s", job_id)
    return job_id


def poll_job(
    job_id: str, mode: str = "pro", interval: int = 5, timeout: int = 300,
    progress_callback=None,
) -> dict:
    """Poll a job until completion or timeout.

    Args:
        job_id: Job ID from submit_job.
        mode: "pro" or "rapid" (must match the submit mode).
        interval: Seconds between polls.
        timeout: Max seconds to wait.
        progress_callback: Optional callable(status, elapsed) for UI updates.

    Returns:
        Dict with status, result_files (list of {url, type, preview_url}),
        error_code, error_message.
    """
    _ensure_sdk()
    client = _get_client()
    elapsed = 0

    logger.info("Polling job %s (mode=%s, timeout=%ds)...", job_id, mode, timeout)

    while elapsed < timeout:
        if mode == "rapid":
            req = _models.QueryHunyuanTo3DRapidJobRequest()
            req.from_json_string(json.dumps({"JobId": job_id}))
            resp = client.QueryHunyuanTo3DRapidJob(req)
        else:
            req = _models.QueryHunyuanTo3DProJobRequest()
            req.from_json_string(json.dumps({"JobId": job_id}))
            resp = client.QueryHunyuanTo3DProJob(req)

        status = resp.Status
        logger.debug("Job %s status: %s (elapsed: %ds)", job_id, status, elapsed)

        if progress_callback:
            progress_callback(status, elapsed)

        if status == "DONE":
            # Extract result file URLs
            result_files = []
            if hasattr(resp, "ResultFile3Ds") and resp.ResultFile3Ds:
                for f3d in resp.ResultFile3Ds:
                    result_files.append({
                        "url": f3d.Url if hasattr(f3d, "Url") else "",
                        "type": f3d.Type if hasattr(f3d, "Type") else "",
                        "preview_url": f3d.PreviewImageUrl if hasattr(f3d, "PreviewImageUrl") else "",
                    })
            logger.info("Job %s completed: %d result files", job_id, len(result_files))
            return {
                "status": "DONE",
                "result_files": result_files,
                "error_code": "",
                "error_message": "",
            }

        elif status == "FAIL":
            err_code = getattr(resp, "ErrorCode", "")
            err_msg = getattr(resp, "ErrorMessage", "")
            logger.error("Job %s failed: %s — %s", job_id, err_code, err_msg)
            return {
                "status": "FAIL",
                "result_files": [],
                "error_code": err_code,
                "error_message": err_msg,
            }

        # WAIT or RUN — keep polling
        time.sleep(interval)
        elapsed += interval

    logger.warning("Job %s timed out after %ds", job_id, timeout)
    return {
        "status": "TIMEOUT",
        "result_files": [],
        "error_code": "TIMEOUT",
        "error_message": f"Job did not complete within {timeout}s",
    }


def download_result(url: str, output_path: str) -> str:
    """Download a result file from URL, extracting ZIP archives automatically.

    The Hunyuan API returns compressed archives regardless of the declared file
    type.  If the downloaded file is a ZIP, this function extracts it and
    returns the path to the primary mesh file inside (OBJ preferred, then GLB).

    Args:
        url: Download URL from poll_job result.
        output_path: Where to save the raw downloaded file.

    Returns:
        Path to the usable mesh file (may differ from output_path if extracted).
    """
    import urllib.request
    import zipfile

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Downloading %s -> %s", url[:80], output_path)
    urllib.request.urlretrieve(url, str(output))
    logger.info("Download complete: %s (%d KB)", output_path, output.stat().st_size // 1024)

    # Hunyuan returns ZIP archives even when the URL/type says OBJ/GLB
    if zipfile.is_zipfile(str(output)):
        extract_dir = output.parent / output.stem
        extract_dir.mkdir(exist_ok=True)
        with zipfile.ZipFile(str(output), "r") as zf:
            members = zf.namelist()
            logger.info("ZIP archive contains: %s", members)
            zf.extractall(str(extract_dir))

        # Find the best mesh file to return
        for ext in (".glb", ".obj", ".fbx", ".stl", ".usdz"):
            candidates = list(extract_dir.glob(f"*{ext}"))
            if candidates:
                mesh_path = str(candidates[0])
                logger.info("Using extracted mesh: %s", mesh_path)
                return mesh_path

        raise RuntimeError(
            f"ZIP extracted but no supported mesh file found. Contents: {members}"
        )

    return str(output)


def generate_mesh(
    prompt: str = None,
    image_path: str = None,
    output_dir: str = None,
    model: str = "3.1",
    face_count: int = 500000,
    mode: str = "pro",
    result_format: str = "GLB",
    poll_interval: int = 5,
    poll_timeout: int = 300,
    progress_callback=None,
) -> str:
    """Full workflow: submit job → poll → download GLB.

    Args:
        prompt: Text prompt (mutually exclusive with image_path).
        image_path: Image path (mutually exclusive with prompt).
        output_dir: Directory to save result. Defaults to experiments/.
        model: Hunyuan3D model version ("3.0" or "3.1").
        face_count: Target polygon count.
        mode: "pro" or "rapid".
        result_format: "GLB", "OBJ", "STL", "USDZ", "FBX".
        poll_interval: Seconds between status checks.
        poll_timeout: Max wait time in seconds.
        progress_callback: Optional callable(status, elapsed) for UI updates.

    Returns:
        Path to downloaded GLB file.
    """
    if output_dir is None:
        output_dir = str(config.EXPERIMENTS_DIR / "hunyuan_output")

    logger.info("=== generate_mesh START === mode=%s, prompt=%s, image=%s",
                mode, prompt[:50] if prompt else None, image_path)

    job_id = submit_job(
        prompt=prompt, image_path=image_path,
        model=model, face_count=face_count,
        mode=mode, result_format=result_format,
    )

    result = poll_job(
        job_id, mode=mode,
        interval=poll_interval, timeout=poll_timeout,
        progress_callback=progress_callback,
    )

    if result["status"] != "DONE":
        error_detail = result.get("error_message", result["status"])
        raise RuntimeError(f"Hunyuan job failed: {error_detail}")

    if not result["result_files"]:
        raise RuntimeError("Job completed but no result files returned")

    # Download the first result file
    file_info = result["result_files"][0]
    file_url = file_info["url"]
    file_type = file_info.get("type", "GLB").lower()
    output_path = str(Path(output_dir) / f"{job_id}.{file_type}")

    downloaded = download_result(file_url, output_path)
    logger.info("=== generate_mesh DONE === saved to %s", downloaded)
    return downloaded
