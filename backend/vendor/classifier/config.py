"""
Classifier configuration
Typological floor plan inference pipeline settings.
"""

import logging

logger = logging.getLogger("classifier")

# --- Typology Classification (Phase 1) ---
CLIP_MODEL_NAME = "ViT-B-32"
CLIP_PRETRAINED = "laion2b_s34b_b79k"

TYPOLOGY_PROMPTS = {
    "haussmannian": [
        "a photograph of a Haussmannian apartment building in Paris",
        "a Haussmannian building facade with wrought iron balconies and stone exterior",
        "a 19th century Parisian residential building with ornate balconies",
    ],
    "riad": [
        "a photograph of a Moroccan Riad central courtyard",
        "a traditional Moroccan Riad interior courtyard with fountain",
        "a Riad courtyard surrounded by rooms with arched doorways",
    ],
}

CLASSIFICATION_CONFIDENCE_THRESHOLD = 0.6  # below this, flag as uncertain

# --- Floor Plan Generation (Phase 2) ---
DEFAULT_FLOOR_HEIGHT = 3.0  # meters, floor-to-floor
DEFAULT_WALL_THICKNESS = 0.2  # meters
CORRIDOR_WIDTH = 1.5  # meters (Haussmannian)
MIN_ROOM_AREA = 4.0  # m², smallest room allowed
STAIRCASE_WIDTH = 2.5  # meters
STAIRCASE_DEPTH = 3.0  # meters

# Haussmannian room area targets (as fraction of usable floor area)
HAUSSMANNIAN_ROOM_RATIOS = {
    "salon": (0.20, 0.30),       # largest room, street-facing
    "dining_room": (0.12, 0.20), # second largest, street-facing
    "bedroom": (0.10, 0.18),     # mid-size, courtyard-facing
    "kitchen": (0.08, 0.14),     # medium, courtyard-facing
    "bathroom": (0.03, 0.06),    # smallest
    "entrance_hall": (0.04, 0.08),
}

# Riad courtyard ratio (of total footprint)
RIAD_COURTYARD_RATIO = (0.25, 0.35)
RIAD_ROOM_RATIOS = {
    "courtyard": (0.25, 0.35),     # central open space
    "reception": (0.15, 0.25),     # largest room, opposite entrance
    "bedroom": (0.10, 0.18),
    "kitchen": (0.06, 0.12),
    "hammam": (0.04, 0.08),
    "vestibule": (0.03, 0.06),     # entry passage
}

# --- Graph Validation (Phase 4) ---
MAX_GRAPH_EDIT_DISTANCE = 0.40      # normalized GED, pass if below
MIN_DEGREE_CORRELATION = 0.70       # degree sequence correlation
MAX_SPECTRAL_DISTANCE = 0.50        # Laplacian eigenvalue distance
ADJACENCY_BUFFER_M = 0.1            # buffer for detecting shared walls (meters)
MIN_SHARED_WALL_LENGTH = 0.5        # minimum shared boundary to count as adjacent (meters)

# --- Visualization ---
ROOM_COLORS = {
    "salon": "#E8D4B8",
    "dining_room": "#D4C4A8",
    "bedroom": "#B8CCE0",
    "kitchen": "#C8E0B8",
    "bathroom": "#D0E8E8",
    "entrance_hall": "#E0D0C0",
    "corridor": "#F0E8D8",
    "main_stairs": "#C0B0A0",
    "service_stairs": "#B0A090",
    "courtyard": "#E8F0D0",
    "reception": "#E8D4B8",
    "hammam": "#D0E8E8",
    "vestibule": "#E0D0C0",
}

# --- Experiment Storage ---
EXPERIMENTS_DIR = "experiments"
