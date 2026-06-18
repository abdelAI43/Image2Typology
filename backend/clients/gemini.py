"""Track C — Gemini image client.

Uses the google-genai Python SDK (``from google import genai``) for:
  - text → image  (generate_building_image)
  - image + image + text → architectural CAD render  (render_cad)
  - image (+ optional sketch) + text → edited image  (edit_plan)

Model IDs
---------
Image generation / editing is handled through the ``generate_content`` method
with ``response_modalities=["IMAGE"]``.

GEMINI_IMAGE_MODEL: the highest-quality image model in the Gemini family.
  Source confirmed via google-genai Python SDK README (python-genai on GitHub,
  accessed 2026-06-18):
      README example:  model='gemini-3.1-flash-image'  (Flash — fast)
      Interactions API example: model='gemini-3-pro-image-preview'  (Pro — quality)

  The user asked for "Gemini 3 Pro Image" (highest quality, not Flash).
  Best candidate: ``gemini-3-pro-image-preview``
  This is a preview model that may require API allowlisting — see FLAG below.

  FLAG: this model ID appears in the SDK README examples but Google has not
  published a stable GA name publicly as of the training/doc cutoff. If the
  call fails with a 404 / model-not-found error, the single constant below is
  the only place to change it.  Suggested fallback order:
    1. gemini-3-pro-image-preview    (current constant)
    2. gemini-2.5-flash-image-preview (confirmed GA in docs)
    3. imagen-4.0-generate-001        (Imagen 4, separate generate_images API)

Aspect-ratio support
--------------------
``types.ImageConfig(aspect_ratio=...)`` is forwarded when the model supports it.
Supported values per SDK docs: "1:1", "3:4", "4:3", "16:9", "9:16".
"""

from __future__ import annotations

import io
import logging
import os
from pathlib import Path
from typing import Optional

import app_config

logger = logging.getLogger(__name__)

# ── Model constant — SINGLE place to update if the model id changes ───────────
# Confirmed from python-genai SDK README (github.com/googleapis/python-genai,
# Interactions API section, accessed 2026-06-18).
# FLAG: "gemini-3-pro-image-preview" is the Pro/quality image model;
# it may require API allowlisting. See module docstring for fallback order.
GEMINI_IMAGE_MODEL: str = "gemini-3-pro-image-preview"

# ── Paths ─────────────────────────────────────────────────────────────────────
_FALLBACK_DIR = Path(__file__).resolve().parents[1] / "data" / "fallbacks"
_FALLBACK_BUILDING = _FALLBACK_DIR / "building_placeholder.png"
_FALLBACK_CAD      = _FALLBACK_DIR / "cad_placeholder.png"


# ── Lazy SDK initialisation ───────────────────────────────────────────────────

_client = None


def _get_client():
    """Return a cached google.genai.Client, or raise if SDK not available."""
    global _client
    if _client is not None:
        return _client
    try:
        from google import genai                     # type: ignore[import]
        api_key = app_config.GEMINI_API_KEY
        if not api_key:
            raise ValueError(
                "GEMINI_API_KEY is not set — check repo-root .env"
            )
        _client = genai.Client(api_key=api_key)
        logger.debug("google.genai Client initialised with model=%s", GEMINI_IMAGE_MODEL)
        return _client
    except ImportError as exc:
        raise ImportError(
            "google-genai SDK not installed; run: python -m pip install google-genai"
        ) from exc


def _load_fallback(path: Path) -> bytes:
    """Read a cached fallback file; raise clearly if missing."""
    if not path.exists():
        raise FileNotFoundError(
            f"Fallback file not found: {path}. "
            "Re-run the Track C setup to regenerate placeholder files."
        )
    return path.read_bytes()


# ── Public API ────────────────────────────────────────────────────────────────

def generate_building_image(
    prompt: str,
    aspect_ratio: str = "4:3",
    *,
    timeout_s: float = 60.0,
) -> bytes:
    """Generate a building image from a text prompt.

    Args:
        prompt:       Text describing the building / scene.
        aspect_ratio: One of "1:1", "3:4", "4:3", "16:9", "9:16".
        timeout_s:    API call timeout in seconds.

    Returns:
        Raw PNG bytes of the generated image.

    Fallback:
        If DEMO_MODE is True OR the API errors/times out, returns the
        cached building_placeholder.png (source="cached").

    Raises:
        FileNotFoundError if DEMO_MODE and fallback file is missing.
    """
    if app_config.DEMO_MODE:
        logger.info("[DEMO_MODE] generate_building_image → returning cached fallback")
        return _load_fallback(_FALLBACK_BUILDING)

    try:
        from google import genai                     # type: ignore[import]
        from google.genai import types               # type: ignore[import]

        client = _get_client()
        logger.info(
            "generate_building_image: model=%s prompt=%.80s aspect_ratio=%s",
            GEMINI_IMAGE_MODEL, prompt, aspect_ratio,
        )

        response = client.models.generate_content(
            model=GEMINI_IMAGE_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
                image_config=types.ImageConfig(aspect_ratio=aspect_ratio),
            ),
        )

        return _extract_image_bytes(response)

    except Exception as exc:
        logger.warning(
            "generate_building_image failed (%s) — returning cached fallback", exc
        )
        return _load_fallback(_FALLBACK_BUILDING)


def render_cad(
    plan2d_png_bytes: bytes,
    node_png_bytes: Optional[bytes],
    typology: str,
    style: str,
    entry_dict: dict,
    *,
    timeout_s: float = 90.0,
) -> bytes:
    """Render a CAD floor-plan image from solver output + typology graph data.

    The text prompt is built entirely from ``entry_dict`` — no per-typology
    Python rules.  Display labels, topology_summary, and source citation are
    extracted and composed into a natural-language instruction.

    Args:
        plan2d_png_bytes: PNG of the solver's 2-D plan (required).
        node_png_bytes:   PNG of the node graph (optional — can be None).
        typology:         Typology label string (used in log messages).
        style:            One of "architectural", "technical", "isometric".
        entry_dict:       Typology graph entry dict (v5 schema) — the prompt
                          is built from its display_labels, topology_summary,
                          and source fields.
        timeout_s:        API call timeout.

    Returns:
        Raw PNG bytes of the CAD render.

    Fallback:
        Returns cad_placeholder.png on DEMO_MODE or API error.
    """
    if app_config.DEMO_MODE:
        logger.info("[DEMO_MODE] render_cad → returning cached fallback")
        return _load_fallback(_FALLBACK_CAD)

    try:
        from google import genai                     # type: ignore[import]
        from google.genai import types               # type: ignore[import]

        client = _get_client()

        # Build prompt from entry_dict — NO per-typology rules in Python
        text_prompt = _build_cad_prompt(typology, style, entry_dict)
        logger.info(
            "render_cad: model=%s typology=%s style=%s prompt=%.120s",
            GEMINI_IMAGE_MODEL, typology, style, text_prompt,
        )

        # Compose parts: plan image + optional graph image + text instruction
        parts = []
        parts.append(
            types.Part.from_bytes(data=plan2d_png_bytes, mime_type="image/png")
        )
        if node_png_bytes:
            parts.append(
                types.Part.from_bytes(data=node_png_bytes, mime_type="image/png")
            )
        parts.append(types.Part.from_text(text=text_prompt))

        response = client.models.generate_content(
            model=GEMINI_IMAGE_MODEL,
            contents=[types.Content(role="user", parts=parts)],
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
            ),
        )

        return _extract_image_bytes(response)

    except Exception as exc:
        logger.warning("render_cad failed (%s) — returning cached fallback", exc)
        return _load_fallback(_FALLBACK_CAD)


def edit_plan(
    cad_png_bytes: bytes,
    sketch_png_bytes: Optional[bytes],
    instruction: str,
    *,
    timeout_s: float = 90.0,
) -> bytes:
    """Edit a CAD floor-plan image given a text instruction (+ optional sketch).

    Args:
        cad_png_bytes:    The current plan image as PNG bytes.
        sketch_png_bytes: Optional hand-sketch or annotation overlay (PNG bytes).
        instruction:      Natural-language edit instruction.
        timeout_s:        API call timeout.

    Returns:
        Raw PNG bytes of the edited plan.

    Fallback:
        Returns the original cad_png_bytes on DEMO_MODE or API error (preserves
        round-trip instead of returning a generic placeholder).
    """
    if app_config.DEMO_MODE:
        logger.info("[DEMO_MODE] edit_plan → returning original image (no-op demo)")
        return cad_png_bytes

    try:
        from google import genai                     # type: ignore[import]
        from google.genai import types               # type: ignore[import]

        client = _get_client()
        logger.info(
            "edit_plan: model=%s instruction=%.80s sketch=%s",
            GEMINI_IMAGE_MODEL, instruction, sketch_png_bytes is not None,
        )

        parts = []
        parts.append(
            types.Part.from_bytes(data=cad_png_bytes, mime_type="image/png")
        )
        if sketch_png_bytes:
            parts.append(
                types.Part.from_bytes(data=sketch_png_bytes, mime_type="image/png")
            )
        parts.append(types.Part.from_text(text=instruction))

        response = client.models.generate_content(
            model=GEMINI_IMAGE_MODEL,
            contents=[types.Content(role="user", parts=parts)],
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE", "TEXT"],
            ),
        )

        return _extract_image_bytes(response)

    except Exception as exc:
        logger.warning(
            "edit_plan failed (%s) — returning original image as fallback", exc
        )
        return cad_png_bytes


# ── Internal helpers ──────────────────────────────────────────────────────────

def _extract_image_bytes(response) -> bytes:
    """Extract raw PNG bytes from a generate_content response.

    Iterates response.candidates[0].content.parts looking for a part with
    inline_data.  Returns the first image found as bytes.

    Raises:
        ValueError if no image part is found in the response.
    """
    # The SDK provides response.parts as a convenience shortcut
    candidates = getattr(response, "candidates", None)
    if candidates:
        for cand in candidates:
            content = getattr(cand, "content", None)
            if content:
                for part in getattr(content, "parts", []):
                    inline = getattr(part, "inline_data", None)
                    if inline is not None:
                        data = getattr(inline, "data", None)
                        if data:
                            # data is bytes or base64-encoded bytes
                            if isinstance(data, bytes):
                                return data
                            import base64
                            return base64.b64decode(data)

    # Fallback: try the .parts shortcut
    parts = getattr(response, "parts", [])
    for part in parts:
        inline = getattr(part, "inline_data", None)
        if inline is not None:
            data = getattr(inline, "data", None)
            if data:
                if isinstance(data, bytes):
                    return data
                import base64
                return base64.b64decode(data)

    raise ValueError(
        f"No image part found in Gemini response. "
        f"Candidates: {getattr(response, 'candidates', '?')}"
    )


def _build_cad_prompt(typology: str, style: str, entry_dict: dict) -> str:
    """Build a CAD rendering prompt from the typology graph entry dict.

    All typology knowledge comes from entry_dict — no Python rules.
    Reads: nodes[].display_label, topology_summary, source.theorist,
           source.work, source.year.

    The prompt is designed to guide Gemini toward a clean, labelled
    architectural floor-plan drawing.
    """
    # Collect room display labels from nodes
    nodes = entry_dict.get("nodes", [])
    room_labels = [
        n.get("display_label") or n.get("id", "room")
        for n in nodes
        if n.get("display_label") or n.get("id")
    ]
    rooms_str = ", ".join(room_labels) if room_labels else "rooms"

    # Topology summary
    topo_summary = entry_dict.get("topology_summary", "")
    if not topo_summary:
        sig = entry_dict.get("topology_signature", {})
        topo_summary = sig.get("topology_class", "")

    # Source citation
    source = entry_dict.get("source", {})
    theorist   = source.get("theorist", "")
    work_title = source.get("work", "")
    year       = source.get("year", "")
    citation   = (
        f"Based on {theorist}, '{work_title}' ({year})."
        if theorist else ""
    )

    # Style vocabulary
    style_map = {
        "architectural": (
            "Clean architectural floor-plan drawing with labelled rooms, "
            "thick outer walls, thin inner partitions, door swings shown, "
            "hatched solid elements."
        ),
        "technical":     (
            "Technical orthographic floor plan with precise linework, "
            "dimensioning, room labels, and architectural symbols."
        ),
        "isometric":     (
            "Isometric axonometric view of the floor plan with cut walls "
            "showing room layout and labels."
        ),
    }
    style_desc = style_map.get(style, style_map["architectural"])

    prompt = (
        f"Render a {style} floor plan drawing for a {typology} apartment.\n"
        f"Typology organisation: {topo_summary}.\n"
        f"The plan contains these rooms: {rooms_str}.\n"
        f"{citation}\n"
        f"{style_desc}\n"
        f"Use the provided 2D plan image as the spatial reference. "
        f"Output a clean, well-labelled architectural drawing on a white background."
    )
    return prompt.strip()
