"""
Phase 1: Typology Classification using CLIP zero-shot.

Classifies building photographs into architectural typologies
(Haussmannian, Moroccan Riad, etc.) using CLIP cosine similarity
against descriptive text prompts.
"""

import logging
import os
from pathlib import Path
from typing import Optional

# Fix OpenMP duplicate library error on Windows
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

import numpy as np
from PIL import Image

logger = logging.getLogger("CLAUDE_V2.classifier")

# Lazy-loaded globals
_model = None
_preprocess = None
_tokenizer = None


def _load_clip():
    """Lazy-load CLIP model (ViT-B-32, ~400MB VRAM)."""
    global _model, _preprocess, _tokenizer
    if _model is not None:
        return _model, _preprocess, _tokenizer

    import open_clip
    import torch

    device = "cuda" if torch.cuda.is_available() else "cpu"
    logger.info(f"Loading CLIP model on {device}...")

    from ..config import CLIP_MODEL_NAME, CLIP_PRETRAINED

    model, _, preprocess = open_clip.create_model_and_transforms(
        CLIP_MODEL_NAME, pretrained=CLIP_PRETRAINED, device=device
    )
    tokenizer = open_clip.get_tokenizer(CLIP_MODEL_NAME)

    model.eval()
    _model, _preprocess, _tokenizer = model, preprocess, tokenizer
    logger.info("CLIP model loaded.")
    return model, preprocess, tokenizer


def classify_typology(
    image: Image.Image,
    typology_prompts: Optional[dict] = None,
) -> dict:
    """
    Classify a building image into an architectural typology.

    Args:
        image: PIL Image of a building facade or courtyard.
        typology_prompts: Optional override for prompts per typology.
            Default uses config.TYPOLOGY_PROMPTS.

    Returns:
        {
            "typology": str,          # e.g. "haussmannian"
            "confidence": float,       # 0-1, cosine similarity
            "scores": {str: float},    # all typology scores
            "best_prompt": str,        # which prompt matched best
        }
    """
    import torch

    if typology_prompts is None:
        from ..config import TYPOLOGY_PROMPTS
        typology_prompts = TYPOLOGY_PROMPTS

    model, preprocess, tokenizer = _load_clip()
    device = next(model.parameters()).device

    # Encode image
    image_tensor = preprocess(image).unsqueeze(0).to(device)
    with torch.no_grad():
        image_features = model.encode_image(image_tensor)
        image_features = image_features / image_features.norm(dim=-1, keepdim=True)

    # Score each typology (max across its prompts)
    scores = {}
    best_prompts = {}
    for typology, prompts in typology_prompts.items():
        text_tokens = tokenizer(prompts).to(device)
        with torch.no_grad():
            text_features = model.encode_text(text_tokens)
            text_features = text_features / text_features.norm(dim=-1, keepdim=True)

        # Cosine similarity: image vs each prompt
        similarities = (image_features @ text_features.T).squeeze(0).cpu().numpy()
        best_idx = int(np.argmax(similarities))
        scores[typology] = float(similarities[best_idx])
        best_prompts[typology] = prompts[best_idx]

    # Pick winner
    best_typology = max(scores, key=scores.get)
    confidence = scores[best_typology]

    # Normalize scores to sum to 1 (softmax-like)
    total = sum(np.exp(s * 10) for s in scores.values())  # temperature-scaled
    normalized = {k: float(np.exp(v * 10) / total) for k, v in scores.items()}

    logger.info(
        f"Classification: {best_typology} (confidence={confidence:.3f}, "
        f"normalized={normalized[best_typology]:.3f})"
    )

    return {
        "typology": best_typology,
        "confidence": confidence,
        "normalized_scores": normalized,
        "raw_scores": scores,
        "best_prompt": best_prompts[best_typology],
    }


def classify_from_path(image_path: str | Path, **kwargs) -> dict:
    """Convenience wrapper that loads an image from a file path."""
    image = Image.open(image_path).convert("RGB")
    return classify_typology(image, **kwargs)
