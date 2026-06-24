# From Image to Typology — Interactive Prototype

A chat-first web application that turns a building **image, text prompt, or 3D mesh**
into a **theory-grounded, habitability-checked floor plan and 3D model**.

It is the interactive prototype for the master's thesis *“From Image to Typology:
A Computational Framework for Inferring Architectural Spatial Organization from
Visual Input”* (Abdellah Choufani, IAAC). A **FastAPI** backend wraps the thesis's
V3 **Graph-RAG** pipeline and drives it with **DeepSeek** (function-calling, with the
user confirming each step); a **React + Vite** frontend provides the chat, the asset
library, the Floor Editor, and a live 3D viewer.

![System architecture](assets/architecture.png)

---

## What it does

The core idea: typology graphs (rooms + adjacencies + zoning) are **extracted from
architectural-theory texts** — not from a floor-plan dataset — so historical
typologies with no exterior↔plan dataset (Haussmannian, Existenzminimum) can still be
inferred and cited.

```
image / text / mesh  →  typology  →  footprint  →  retrieve graph (RAG)
   →  solve layout  →  2D plan  →  CAD render (Gemini)  →  3D model  →  export
```

The **solver is the source of truth** for the room arrangement; the image model only
makes it photorealistic. All typology knowledge lives in cited JSON graphs — never
hard-coded in Python.

### Three ways in

You can start from a text description, an uploaded/pasted image, or a 3D mesh. Every
entry point converges on the same backbone (`retrieve → solve → render → 3D`):

![Pipeline entry flows](assets/pipeline_flows.png)

- **Text** → generate a building image (Gemini) → classify → (optional, cost-gated)
  mesh → Floor Editor → footprint → backbone.
- **Image** → classify typology (CLIP, overridable) → mesh or footprint dimensions →
  backbone.
- **Mesh** → Floor Editor (set height/floors, pick the floor outline) → choose a
  typology → backbone.

> Shortcut: at any point you can type footprint dimensions like `12 x 10 m` to skip
> mesh generation entirely (fastest, zero-cost path).

---

## Requirements

- **Python 3.11+** (backend) and **Node 18+** (frontend).
- The thesis **pipeline packages** must be importable — see
  [Pipeline packages](#pipeline-packages) below.
- **API keys are optional**: with `APP_DEMO_MODE=true` the whole app runs offline with
  cached fallbacks. For live generation you need DeepSeek, Gemini and/or Tencent keys.
- A GPU is **not** required (CLIP runs fine on CPU; it is only used when you classify
  an uploaded photo).

---

## Setup & run

```bash
git clone <your-repo-url>
cd APP
```

### 1. Backend

```bash
cd backend
python -m venv .venv && . .venv/Scripts/activate   # Windows
#   or:  python3 -m venv .venv && source .venv/bin/activate   # macOS / Linux
pip install -r requirements.txt

# configure environment (see API keys below)
cp ../.env.example ../.env        # then edit APP/.env

python -m uvicorn main:app --reload --port 8000
# API  → http://localhost:8000
# Docs → http://localhost:8000/docs
```

### 2. Frontend

```bash
cd ../frontend
cp .env.example .env              # VITE_USE_MOCK=false → talk to the real backend
npm install
npm run dev                       # http://localhost:5173
```

### Offline demo (no keys, can't fail)

Set `APP_DEMO_MODE=true` in `APP/.env` (it is the default in `.env.example`). Every
external call returns a cached fallback: no DeepSeek → a deterministic planner
advances the pipeline one step per turn; no Gemini → cached placeholder images; no
Hunyuan → a bundled Haussmann test mesh. Ideal for a first run or a live presentation.

> **Windows / PowerShell note:** PowerShell 5.1 has no `&&` chaining — run each command
> on its own line. `cp` is an alias for `Copy-Item`.

---

## API keys

Copy `APP/.env.example` → `APP/.env` and fill in what you have (all optional):

| Variable | Service | Used for | Get a key |
|----------|---------|----------|-----------|
| `APP_DEMO_MODE` | — | `true` = fully offline cached fallbacks | — |
| `DEEPSEEK_API_KEY` | DeepSeek | chat orchestration (function-calling) | https://platform.deepseek.com |
| `GEMINI_API_KEY` | Google Gemini | building image + CAD plan render | https://aistudio.google.com/apikey |
| `TENCENT_SECRET_ID` / `TENCENT_SECRET_KEY` | Tencent Hunyuan 3D | image → mesh (region `ap-singapore`) | https://console.tencentcloud.com/cam/capi |

The backend looks for `.env` in `APP/.env`, then `APP/backend/.env`, then the parent
project root — so a standalone clone just needs `APP/.env`. Secrets are never
committed (`.env` is gitignored).

---

## Using the platform

1. Start a new chat. Provide input: type a description, upload/paste an image, or
   upload a `.glb`/`.obj` mesh (or pick one from the **Asset Library**).
2. The orchestrator picks the **single next step** and streams it over SSE. Each
   result appears as a card with **Confirm / Regenerate / Edit / Fork**.
3. **Confirm** advances one step; asking a question (e.g. “why this typology?”) is
   answered in text without advancing. Mesh generation is **cost-gated** — it only
   runs after you confirm.
4. For a mesh, open the **Floor Editor** to set the building height and floor levels
   and pick the floor outline that becomes the footprint.
5. Watch the right-hand viewer tabs fill in: **Mesh · CAD Plan · 3D Layout**. The 2D
   labeled plan and the CAD render appear inline in the chat.
6. **Export** the result to `.glb` or `.3dm`.

---

## Project structure

```
APP/
├── backend/                  FastAPI app
│   ├── main.py               app + routers + static /files
│   ├── app_config.py         .env loading, paths, DEMO_MODE
│   ├── models.py             SQLModel tables: Session / Message / Artifact
│   ├── store.py              DB + CRUD + content-addressed blobs + asset library
│   ├── pipeline_bridge.py    re-exports the V3/V2/V1 pipeline (single import surface)
│   ├── mesh_io.py            OBJ/etc. → textured GLB
│   ├── routers/              orchestrator · tools · clients · cv · fork · assets
│   ├── clients/              deepseek · gemini · hunyuan
│   ├── render/plan2d.py      solver rooms → labeled 2D plan PNG
│   ├── cv/plan_to_3d.py      classical-CV plan → 3D + faithfulness metric
│   └── tests/                pytest suite (isolated temp DB)
├── frontend/                 React 19 + Vite + TypeScript
│   └── src/
│       ├── App.tsx           layout shell, SSE handling, 3 viewer tabs
│       ├── components/       Sidebar · MessageBubble · ArtifactCard · Stage3D
│       │                     · FloorEditorModal · AssetLibrary · Lightbox
│       └── services/api.ts   typed API client + SSE reader
├── assets/                   images used by this README
├── API_CONTRACT.md           endpoint reference
└── .env.example              backend environment template
```

Data model: **Session → Messages + Artifacts**; artifacts form a fork tree via
`parent_id` and are content-addressed by sha256. Small structured data lives in the
DB; large blobs (images, GLB meshes, PNGs) live on disk and are served at `/files`.

---

## Tech stack

**Frontend:** React 19, Vite, TypeScript, three.js + @react-three/fiber/drei (3D),
axios, react-markdown.
**Backend:** FastAPI + uvicorn (SSE), SQLModel/SQLite, trimesh, shapely, numpy,
networkx, matplotlib, opencv, topologicpy + kuzu, rhino3dm.
**External:** DeepSeek (`deepseek-chat`), Gemini (`gemini-3-pro-image-preview`),
Tencent Hunyuan 3D (`3.1`, Pro), CLIP (`ViT-B-32`).

---

## Tests

```bash
cd APP/backend
python -m pytest -q            # 55 tests, isolated temp DB (no live data touched)
```

---

<a name="pipeline-packages"></a>
## Pipeline packages

The backend imports the thesis's V3/V2/V1 pipeline (footprint extraction, the RAG
retriever, the layout solver, the TopologicPy 3D builder, the CLIP classifier and the
Hunyuan client) through `pipeline_bridge.py`. A **self-contained copy** of just the
needed modules + typology graphs is vendored at **`backend/vendor/`**, so a standalone
clone of this repo runs out of the box — nothing extra to fetch.

When the app is run *inside the full thesis tree*, the live packages one level above
`APP/` take precedence automatically (so ongoing research edits apply); otherwise the
vendored copy is used. Set `APP_VENDOR_ONLY=1` to force the vendored copy (used to
verify the clone is complete). The vendored typology graphs live in
`backend/vendor/CLAUDE_V3/extractions/`.

---

## Credits

Master's thesis, IAAC 2025–2026 — Abdellah Choufani, advised by Wassim Jabi.
Theory sources: Alexander Klein (Existenzminimum) and François Loyer (Haussmannian).
