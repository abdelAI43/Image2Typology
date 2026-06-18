# API Contract

This document is the single source of truth for all planned endpoints.
Tracks implement their stubs against this contract; the frontend mocks against it.

**Base URL**: `http://localhost:8000`

---

## Artifact shape (reused everywhere)

```json
{
  "id":           "string (uuid4 hex)",
  "session_id":   "string",
  "type":         "image|mesh|footprint|typology|graph|plan2d|cad_image|model3d",
  "parent_id":    "string|null   (fork parent)",
  "branch_label": "string|null",
  "step":         "string|null   (pipeline step: classify|footprint|retrieve|solve|...)",
  "source":       "uploaded|generated|cached",
  "payload_json": "object|null   (small structured data, e.g. scores, labels)",
  "file_path":    "string|null   (relative path, served via /files/<file_path>)",
  "file_hash":    "string|null   (sha256 hex)",
  "mime":         "string|null",
  "created_at":   "ISO-8601 datetime"
}
```

---

## Static files

| Method | Path | Description |
|--------|------|-------------|
| GET | `/files/{relative_path}` | Serve any artifact file from DATA_DIR. `file_path` in the Artifact shape is the `relative_path`. |

---

## Meta

| Method | Path | Response | Owner |
|--------|------|----------|-------|
| GET | `/health` | `{"status":"ok"}` | Foundation |

---

## Sessions & Messages

| Method | Path | Request body | Response | Owner |
|--------|------|--------------|----------|-------|
| POST | `/api/chat/sessions` | `{"title": "string"}` | Session object | Integration |
| GET | `/api/chat/sessions` | — | `[Session]` | Integration |
| GET | `/api/chat/sessions/{session_id}` | — | Session object | Integration |
| GET | `/api/chat/sessions/{session_id}/messages` | — | `[Message]` | Integration |
| GET | `/api/chat/sessions/{session_id}/artifacts` | — | `[Artifact]` | Integration |

Session shape:
```json
{ "id": "string", "title": "string", "created_at": "...", "updated_at": "..." }
```

Message shape:
```json
{
  "id": "string", "session_id": "string",
  "role": "user|assistant|tool", "content": "string",
  "tool_name": "string|null", "tool_args": "object|null",
  "artifact_id": "string|null", "created_at": "..."
}
```

---

## Track A — Pipeline Tools (`/api/tools`)

### POST `/api/tools/extract_footprint`
**Owned by**: Track A

Request (multipart/form-data or JSON):
```json
{
  "session_id": "string",
  "mesh_artifact_id": "string|null",   // use an already-uploaded mesh artifact
  "width_m": "float|null",             // OR provide dims directly
  "depth_m": "float|null",
  "area_m2": "float|null"              // optional rescale target
}
```
Response:
```json
{
  "artifact": { ...Artifact, "type": "footprint" },
  "footprint": {
    "area_m2": 54.0, "aspect_ratio": 1.1, "shape": "rectangle",
    "bbox": [0, 0, 7.7, 7.0], "source": "dims"
  }
}
```

---

### POST `/api/tools/classify_typology`
**Owned by**: Track A

Request (multipart/form-data):
```
session_id: string
image: File  (the building photo)
```
Response:
```json
{
  "artifact": { ...Artifact, "type": "typology" },
  "typology": "haussmannian|existenzminimum|...",
  "confidence": 0.87,
  "normalized_scores": { "haussmannian": 0.91, "existenzminimum": 0.09 }
}
```

---

### POST `/api/tools/retrieve_graph`
**Owned by**: Track A

Request:
```json
{
  "session_id": "string",
  "typology": "haussmannian",
  "area_m2": 120.0,
  "bed_count": null,
  "aspect_ratio": 1.4,
  "shape": "rectangle",
  "k": 3
}
```
Response:
```json
{
  "artifact": { ...Artifact, "type": "graph" },
  "results": [
    {
      "graph_id": "haussmannian_etage_noble_v5",
      "score": 0.82,
      "detail": { "area_inside": true, "per_dimension": { "area": 0.9 } },
      "explanation": "string (template or LLM narration)"
    }
  ]
}
```

---

### POST `/api/tools/solve_layout`
**Owned by**: Track A

Request:
```json
{
  "session_id": "string",
  "graph_artifact_id": "string",
  "footprint_artifact_id": "string",
  "n_max": 20000,
  "seed": 42
}
```
Response:
```json
{
  "artifact": { ...Artifact, "type": "plan2d" },
  "rooms_m": { "n_living": [0.0, 0.0, 3.5, 5.0], "..." : "..." },
  "footprint_m": [7.7, 7.0],
  "ok": true,
  "mode": "exact|structure_ok|best_effort|infeasible_min_width",
  "report": { "struct_ok": true, "area_ok": true, "..." : "..." }
}
```

---

### POST `/api/tools/render_plan_2d`
**Owned by**: Track A

Request:
```json
{
  "session_id": "string",
  "plan_artifact_id": "string",
  "graph_artifact_id": "string",
  "dpi": 160
}
```
Response:
```json
{
  "artifact": { ...Artifact, "type": "image", "mime": "image/png",
                "file_path": "sessions/.../xxx.png" }
}
```

---

### POST `/api/tools/build_3d_from_solver`
**Owned by**: Track A

Request:
```json
{
  "session_id": "string",
  "plan_artifact_id": "string",
  "graph_artifact_id": "string",
  "floor_height_m": 2.7
}
```
Response:
```json
{
  "artifact": { ...Artifact, "type": "model3d" },
  "cell_count": 12,
  "door_count": 8,
  "kind": "cellcomplex|cluster"
}
```

---

## Track B — Plan Image → 3D (`/api/clients`)

### POST `/api/clients/plan_image_to_3d`
**Owned by**: Track B

Request (multipart/form-data):
```
session_id: string
plan_image: File  (PNG/JPG floor-plan image)
scale_m_per_px: float (optional, for georeferencing)
```
Response:
```json
{
  "artifact": { ...Artifact, "type": "model3d" },
  "rooms_detected": 8,
  "walls_detected": true
}
```

---

## Track C — External Clients (`/api/clients`)

### POST `/api/clients/generate_building_image`
**Owned by**: Track C

Request:
```json
{
  "session_id": "string",
  "prompt": "Haussmannian apartment building facade, Paris, 19th century",
  "provider": "gemini",
  "aspect_ratio": "4:3"
}
```
Response:
```json
{
  "artifact": { ...Artifact, "type": "image", "mime": "image/png" }
}
```

---

### POST `/api/clients/generate_mesh`
**Owned by**: Track C

Request:
```json
{
  "session_id": "string",
  "image_artifact_id": "string|null",
  "prompt": "string|null",
  "mode": "pro|rapid",
  "model": "3.1",
  "face_count": 500000
}
```
Response:
```json
{
  "artifact": { ...Artifact, "type": "mesh", "mime": "model/gltf-binary" },
  "job_id": "string",
  "status": "DONE|FAIL|TIMEOUT"
}
```

---

### POST `/api/clients/render_cad`
**Owned by**: Track C

Request:
```json
{
  "session_id": "string",
  "plan_artifact_id": "string",
  "style": "architectural|technical|isometric",
  "provider": "gemini"
}
```
Response:
```json
{
  "artifact": { ...Artifact, "type": "cad_image", "mime": "image/png" }
}
```

---

### POST `/api/clients/edit_plan`
**Owned by**: Track C

Request:
```json
{
  "session_id": "string",
  "plan_artifact_id": "string",
  "instruction": "Make the living room bigger",
  "provider": "gemini"
}
```
Response:
```json
{
  "artifact": { ...Artifact, "type": "plan2d" },
  "diff_summary": "string"
}
```

---

## Integration — Chat Orchestrator (`/api/chat`)

### POST `/api/chat`
**Owned by**: Integration track

Streaming endpoint. Accepts a user message and returns a Server-Sent Events
(SSE) stream of assistant/tool tokens and artifact references.

Request:
```json
{
  "session_id": "string",
  "message": "Give me a Haussmannian layout for a 120 m² apartment",
  "image_artifact_id": "string|null",
  "mesh_artifact_id": "string|null"
}
```
SSE event stream (each event is JSON):
```json
// token chunk
{ "type": "token", "content": "..." }

// tool call starting
{ "type": "tool_start", "tool_name": "retrieve_graph", "args": {...} }

// tool result with artifact
{ "type": "tool_result", "tool_name": "retrieve_graph", "artifact": { ...Artifact } }

// final message with all artifact ids produced
{ "type": "done", "message_id": "string", "artifact_ids": ["..."] }

// error
{ "type": "error", "message": "..." }
```

---

## Forking (`/api/fork`)

### POST `/api/fork`
**Owned by**: Forking track

Create a fork of an existing artifact (e.g. explore an alternative layout).

Request:
```json
{
  "session_id": "string",
  "parent_artifact_id": "string",
  "branch_label": "variant-A",
  "instruction": "Try with wider corridor"
}
```
Response:
```json
{
  "artifact": { ...Artifact, "parent_id": "...", "branch_label": "variant-A" },
  "fork_tree": [
    { "id": "parent_id", "branch_label": null, "children": ["..."] }
  ]
}
```

---

## /files static convention

Artifact `file_path` values are **relative** paths with forward slashes, e.g.:
```
sessions/abc123/def456.png
```
These are served directly at:
```
GET /files/sessions/abc123/def456.png
```
The frontend can construct image `src` and download `href` attributes as:
```
http://localhost:8000/files/{artifact.file_path}
```
