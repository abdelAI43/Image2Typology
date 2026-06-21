/**
 * API client — all endpoints from the contract.
 * USE_MOCK=true (default): returns canned data with realistic delays.
 * USE_MOCK=false: hits http://localhost:8000 for real.
 *
 * To toggle at runtime, flip the env var or the constant below.
 */

import axios from 'axios';
import type { Artifact, Session, Message } from '../types';

const USE_MOCK: boolean =
  (import.meta.env.VITE_USE_MOCK ?? 'true') !== 'false';

const BASE_URL = 'http://localhost:8000';

// ─── Helpers ─────────────────────────────────────────────────────────────────

function delay(ms: number) {
  return new Promise((r) => setTimeout(r, ms));
}

let _idCounter = 1;
function mockId() {
  return `mock-${Date.now()}-${_idCounter++}`;
}

function mockArtifact(
  overrides: Partial<Artifact> & { type: Artifact['type']; session_id: string }
): Artifact {
  return {
    id: mockId(),
    parent_id: null,
    branch_label: null,
    step: null,
    source: 'generated',
    payload_json: null,
    file_path: null,
    file_hash: null,
    mime: null,
    created_at: new Date().toISOString(),
    ...overrides,
  };
}

// Placeholder asset URLs (freely-licensed images used as stand-ins)
const MOCK_ASSETS = {
  buildingImage:
    'https://upload.wikimedia.org/wikipedia/commons/thumb/4/4f/Haussmann_Boulevard_Paris.jpg/640px-Haussmann_Boulevard_Paris.jpg',
  floorPlan:
    'https://upload.wikimedia.org/wikipedia/commons/thumb/b/b5/Floorplan.svg/640px-Floorplan.svg.png',
  cadPlan:
    'https://upload.wikimedia.org/wikipedia/commons/thumb/e/ef/FloorPlan.png/640px-FloorPlan.png',
  // Small GLB from drei examples (model of a simple box)
  glbModel:
    'https://market-assets.fra1.cdn.digitaloceanspaces.com/market-assets/models/potted-plant/model.gltf',
};

// ─── Mock sessions ────────────────────────────────────────────────────────────

const MOCK_SESSIONS: Session[] = [
  {
    id: 'sess-001',
    title: 'Haussmannian 120m² layout',
    created_at: '2026-06-17T14:32:00Z',
    updated_at: '2026-06-17T14:58:00Z',
  },
  {
    id: 'sess-002',
    title: 'Existenzminimum C2 exploration',
    created_at: '2026-06-16T09:11:00Z',
    updated_at: '2026-06-16T10:05:00Z',
  },
  {
    id: 'sess-003',
    title: 'Riad variant — courtyard ring',
    created_at: '2026-06-15T16:00:00Z',
    updated_at: '2026-06-15T16:45:00Z',
  },
];

// ─── Mock messages for sess-001 ───────────────────────────────────────────────

function makeMockMessages(sessionId: string): Message[] {
  const arts: Artifact[] = [
    mockArtifact({
      id: 'art-img-001',
      session_id: sessionId,
      type: 'image',
      step: 'image',
      mime: 'image/jpeg',
      file_path: 'sessions/sess-001/building.jpg',
      source: 'uploaded',
    }),
    mockArtifact({
      id: 'art-typ-001',
      session_id: sessionId,
      type: 'typology',
      step: 'classify',
      payload_json: {
        typology: 'haussmannian',
        confidence: 0.91,
        normalized_scores: { haussmannian: 0.91, existenzminimum: 0.09 },
      },
    }),
    mockArtifact({
      id: 'art-fp-001',
      session_id: sessionId,
      type: 'footprint',
      step: 'footprint',
      payload_json: {
        area_m2: 120.0,
        aspect_ratio: 1.4,
        shape: 'rectangle',
        bbox: [0, 0, 12.0, 10.0],
        source: 'dims',
      },
    }),
    mockArtifact({
      id: 'art-graph-001',
      session_id: sessionId,
      type: 'graph',
      step: 'retrieve',
      payload_json: {
        graph_id: 'haussmannian_etage_noble_v5',
        score: 0.82,
        explanation:
          'The Haussmannian étage noble schema matches: 10-room corridor-hub with enfilade sequence along the salon axis.',
      },
    }),
    mockArtifact({
      id: 'art-plan-001',
      session_id: sessionId,
      type: 'plan2d',
      step: 'solve',
      payload_json: {
        ok: true,
        mode: 'exact',
        rooms_m: {
          salon: [0, 0, 6, 5],
          salle_a_manger: [6, 0, 4, 5],
          grand_cabinet: [10, 0, 2, 5],
        },
      },
    }),
    mockArtifact({
      id: 'art-cad-001',
      session_id: sessionId,
      type: 'cad_image',
      step: 'render_cad',
      mime: 'image/png',
      file_path: 'sessions/sess-001/cad_plan.png',
    }),
    mockArtifact({
      id: 'art-3d-001',
      session_id: sessionId,
      type: 'model3d',
      step: 'build_3d',
      mime: 'model/gltf-binary',
      file_path: 'sessions/sess-001/model.glb',
      payload_json: { cell_count: 12, door_count: 8, kind: 'cellcomplex' },
    }),
  ];

  return [
    {
      id: 'msg-001',
      session_id: sessionId,
      role: 'user',
      content:
        'I have a Haussmannian building facade. Give me a 120m² étage noble layout.',
      tool_name: null,
      tool_args: null,
      artifact_id: null,
      created_at: '2026-06-17T14:32:10Z',
    },
    {
      id: 'msg-002',
      session_id: sessionId,
      role: 'assistant',
      content:
        "I'll run the full pipeline: classify your building image, extract a footprint, retrieve the matching typology graph from the theory corpus, solve the layout, and produce a CAD plan + 3D model.",
      tool_name: null,
      tool_args: null,
      artifact_id: null,
      created_at: '2026-06-17T14:32:15Z',
    },
    {
      id: 'msg-003',
      session_id: sessionId,
      role: 'tool',
      content: 'classify_typology → haussmannian (confidence 0.91)',
      tool_name: 'classify_typology',
      tool_args: { session_id: sessionId },
      artifact_id: 'art-typ-001',
      artifact: arts[1],
      created_at: '2026-06-17T14:32:22Z',
    },
    {
      id: 'msg-004',
      session_id: sessionId,
      role: 'tool',
      content: 'extract_footprint → 120m², rectangle 12×10m',
      tool_name: 'extract_footprint',
      tool_args: { width_m: 12.0, depth_m: 10.0 },
      artifact_id: 'art-fp-001',
      artifact: arts[2],
      created_at: '2026-06-17T14:32:35Z',
    },
    {
      id: 'msg-005',
      session_id: sessionId,
      role: 'tool',
      content: 'retrieve_graph → haussmannian_etage_noble_v5 (score 0.82)',
      tool_name: 'retrieve_graph',
      tool_args: { typology: 'haussmannian', area_m2: 120.0 },
      artifact_id: 'art-graph-001',
      artifact: arts[3],
      created_at: '2026-06-17T14:32:48Z',
    },
    {
      id: 'msg-006',
      session_id: sessionId,
      role: 'tool',
      content: 'solve_layout → exact solution, 12 rooms placed',
      tool_name: 'solve_layout',
      tool_args: { n_max: 20000 },
      artifact_id: 'art-plan-001',
      artifact: arts[4],
      created_at: '2026-06-17T14:33:05Z',
    },
    {
      id: 'msg-007',
      session_id: sessionId,
      role: 'tool',
      content: 'render_plan_2d → CAD floor plan rendered at 160dpi',
      tool_name: 'render_plan_2d',
      tool_args: { dpi: 160 },
      artifact_id: 'art-cad-001',
      artifact: arts[5],
      created_at: '2026-06-17T14:33:20Z',
    },
    {
      id: 'msg-008',
      session_id: sessionId,
      role: 'tool',
      content: 'build_3d_from_solver → CellComplex, 12 cells, 8 doors',
      tool_name: 'build_3d_from_solver',
      tool_args: { floor_height_m: 2.7 },
      artifact_id: 'art-3d-001',
      artifact: arts[6],
      created_at: '2026-06-17T14:33:38Z',
    },
    {
      id: 'msg-009',
      session_id: sessionId,
      role: 'assistant',
      content:
        'Pipeline complete. The étage noble layout matches the Haussmannian corridor-hub schema (Loyer 1987) with an enfilade of salon → salle à manger → grand cabinet along the façade axis. 5/7 habitability criteria satisfied. The 3D CellComplex is ready for inspection.',
      tool_name: null,
      tool_args: null,
      artifact_id: null,
      created_at: '2026-06-17T14:33:45Z',
    },
  ];
}

// ─── API implementations ──────────────────────────────────────────────────────

// Sessions

export async function getSessions(): Promise<Session[]> {
  if (USE_MOCK) {
    await delay(200);
    return [...MOCK_SESSIONS];
  }
  const res = await axios.get(`${BASE_URL}/api/chat/sessions`);
  return res.data;
}

export async function createSession(title: string): Promise<Session> {
  if (USE_MOCK) {
    await delay(150);
    const s: Session = {
      id: mockId(),
      title,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    MOCK_SESSIONS.unshift(s);
    return s;
  }
  const res = await axios.post(`${BASE_URL}/api/chat/sessions`, { title });
  return res.data;
}

export async function getSession(sessionId: string): Promise<Session> {
  if (USE_MOCK) {
    await delay(100);
    const s = MOCK_SESSIONS.find((x) => x.id === sessionId);
    if (!s) throw new Error('Session not found');
    return s;
  }
  const res = await axios.get(`${BASE_URL}/api/chat/sessions/${sessionId}`);
  return res.data;
}

export async function renameSession(sessionId: string, title: string): Promise<Session> {
  if (USE_MOCK) {
    await delay(120);
    const s = MOCK_SESSIONS.find((x) => x.id === sessionId);
    if (!s) throw new Error('Session not found');
    s.title = title;
    s.updated_at = new Date().toISOString();
    return { ...s };
  }
  const res = await axios.patch(`${BASE_URL}/api/chat/sessions/${sessionId}`, { title });
  return res.data;
}

export async function deleteSession(sessionId: string): Promise<void> {
  if (USE_MOCK) {
    await delay(100);
    const idx = MOCK_SESSIONS.findIndex((x) => x.id === sessionId);
    if (idx !== -1) MOCK_SESSIONS.splice(idx, 1);
    return;
  }
  await axios.delete(`${BASE_URL}/api/chat/sessions/${sessionId}`);
}

// Messages

export async function getMessages(sessionId: string): Promise<Message[]> {
  if (USE_MOCK) {
    await delay(300);
    if (sessionId === 'sess-001') return makeMockMessages(sessionId);
    return [];
  }
  const res = await axios.get(
    `${BASE_URL}/api/chat/sessions/${sessionId}/messages`
  );
  return res.data;
}

// Artifacts

export async function getArtifacts(sessionId: string): Promise<Artifact[]> {
  if (USE_MOCK) {
    await delay(150);
    if (sessionId === 'sess-001') {
      return makeMockMessages(sessionId)
        .filter((m) => m.artifact)
        .map((m) => m.artifact!);
    }
    return [];
  }
  const res = await axios.get(
    `${BASE_URL}/api/chat/sessions/${sessionId}/artifacts`
  );
  return res.data;
}

// File URL helper

export function fileUrl(filePath: string): string {
  if (USE_MOCK) {
    // Return a plausible mock asset based on extension / path heuristics
    if (filePath.endsWith('.glb') || filePath.endsWith('.gltf'))
      return MOCK_ASSETS.glbModel;
    if (filePath.includes('cad') || filePath.includes('plan'))
      return MOCK_ASSETS.cadPlan;
    if (filePath.includes('floor') || filePath.includes('fp'))
      return MOCK_ASSETS.floorPlan;
    return MOCK_ASSETS.buildingImage;
  }
  return `${BASE_URL}/files/${filePath}`;
}

// Chat (streaming) — stub that simulates SSE with delays in mock mode

export type StreamCallback = (
  event:
    | { type: 'token'; content: string }
    | { type: 'tool_start'; tool_name: string; args: Record<string, unknown> }
    | { type: 'tool_result'; tool_name: string; artifact: Artifact }
    | { type: 'done'; message_id: string; artifact_ids: string[] }
    | { type: 'error'; message: string }
) => void;

export async function sendChatMessage(
  sessionId: string,
  message: string,
  onEvent: StreamCallback,
  _imageArtifactId?: string,
  _meshArtifactId?: string
): Promise<void> {
  if (USE_MOCK) {
    // Simulate a streaming pipeline run
    const steps: Array<() => Promise<void>> = [
      async () => {
        await delay(300);
        onEvent({ type: 'token', content: "Running pipeline for: " });
        await delay(100);
        onEvent({ type: 'token', content: message });
      },
      async () => {
        await delay(500);
        onEvent({
          type: 'tool_start',
          tool_name: 'classify_typology',
          args: { session_id: sessionId },
        });
        await delay(800);
        onEvent({
          type: 'tool_result',
          tool_name: 'classify_typology',
          artifact: mockArtifact({
            session_id: sessionId,
            type: 'typology',
            step: 'classify',
            payload_json: { typology: 'haussmannian', confidence: 0.88 },
          }),
        });
      },
      async () => {
        await delay(400);
        onEvent({
          type: 'tool_start',
          tool_name: 'extract_footprint',
          args: { width_m: 12, depth_m: 10 },
        });
        await delay(700);
        onEvent({
          type: 'tool_result',
          tool_name: 'extract_footprint',
          artifact: mockArtifact({
            session_id: sessionId,
            type: 'footprint',
            step: 'footprint',
            payload_json: { area_m2: 120, aspect_ratio: 1.4 },
          }),
        });
      },
      async () => {
        await delay(600);
        onEvent({
          type: 'tool_start',
          tool_name: 'retrieve_graph',
          args: { typology: 'haussmannian', area_m2: 120 },
        });
        await delay(900);
        onEvent({
          type: 'tool_result',
          tool_name: 'retrieve_graph',
          artifact: mockArtifact({
            session_id: sessionId,
            type: 'graph',
            step: 'retrieve',
            payload_json: {
              graph_id: 'haussmannian_etage_noble_v5',
              score: 0.82,
            },
          }),
        });
      },
      async () => {
        await delay(500);
        onEvent({
          type: 'tool_start',
          tool_name: 'solve_layout',
          args: { n_max: 20000 },
        });
        await delay(1200);
        onEvent({
          type: 'tool_result',
          tool_name: 'solve_layout',
          artifact: mockArtifact({
            session_id: sessionId,
            type: 'plan2d',
            step: 'solve',
            payload_json: { ok: true, mode: 'exact' },
          }),
        });
      },
      async () => {
        await delay(700);
        onEvent({
          type: 'done',
          message_id: mockId(),
          artifact_ids: ['art-3d-001'],
        });
      },
    ];

    for (const step of steps) {
      await step();
    }
    return;
  }

  // Real SSE implementation
  const response = await fetch(`${BASE_URL}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      session_id: sessionId,
      message,
      image_artifact_id: _imageArtifactId ?? null,
      mesh_artifact_id: _meshArtifactId ?? null,
    }),
  });

  if (!response.body) throw new Error('No response body');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split('\n');
    buffer = lines.pop() ?? '';
    for (const line of lines) {
      if (line.startsWith('data: ')) {
        try {
          const event = JSON.parse(line.slice(6));
          onEvent(event);
        } catch {
          // ignore malformed
        }
      }
    }
  }
}

// Tool stubs (typed but not wired to real endpoints in this shell)

export async function extractFootprint(
  sessionId: string,
  opts: { meshArtifactId?: string; widthM?: number; depthM?: number; areaM2?: number }
) {
  if (USE_MOCK) {
    await delay(900);
    return {
      artifact: mockArtifact({ session_id: sessionId, type: 'footprint' }),
      footprint: { area_m2: opts.areaM2 ?? 54, aspect_ratio: 1.1, shape: 'rectangle' },
    };
  }
  const res = await axios.post(`${BASE_URL}/api/tools/extract_footprint`, {
    session_id: sessionId,
    mesh_artifact_id: opts.meshArtifactId ?? null,
    width_m: opts.widthM ?? null,
    depth_m: opts.depthM ?? null,
    area_m2: opts.areaM2 ?? null,
  });
  return res.data;
}

export async function classifyTypology(sessionId: string, imageFile: File) {
  if (USE_MOCK) {
    await delay(800);
    return {
      artifact: mockArtifact({ session_id: sessionId, type: 'typology' }),
      typology: 'haussmannian',
      confidence: 0.87,
      normalized_scores: { haussmannian: 0.91, existenzminimum: 0.09 },
    };
  }
  const fd = new FormData();
  fd.append('session_id', sessionId);
  fd.append('image', imageFile);
  const res = await axios.post(`${BASE_URL}/api/tools/classify_typology`, fd);
  return res.data;
}

export async function retrieveGraph(
  sessionId: string,
  typology: string,
  areaM2: number,
  opts: { bedCount?: number; aspectRatio?: number; shape?: string; k?: number } = {}
) {
  if (USE_MOCK) {
    await delay(700);
    return {
      artifact: mockArtifact({ session_id: sessionId, type: 'graph' }),
      results: [{ graph_id: `${typology}_etage_noble_v5`, score: 0.82, explanation: 'Mock retrieval' }],
    };
  }
  const res = await axios.post(`${BASE_URL}/api/tools/retrieve_graph`, {
    session_id: sessionId, typology, area_m2: areaM2, ...opts,
  });
  return res.data;
}

export async function solveLayout(
  sessionId: string,
  graphArtifactId: string,
  footprintArtifactId: string
) {
  if (USE_MOCK) {
    await delay(1200);
    return {
      artifact: mockArtifact({ session_id: sessionId, type: 'plan2d' }),
      ok: true,
      mode: 'exact',
    };
  }
  const res = await axios.post(`${BASE_URL}/api/tools/solve_layout`, {
    session_id: sessionId,
    graph_artifact_id: graphArtifactId,
    footprint_artifact_id: footprintArtifactId,
  });
  return res.data;
}

export async function build3D(
  sessionId: string,
  planArtifactId: string,
  graphArtifactId: string
) {
  if (USE_MOCK) {
    await delay(1000);
    return {
      artifact: mockArtifact({ session_id: sessionId, type: 'model3d' }),
      cell_count: 12, door_count: 8, kind: 'cellcomplex',
    };
  }
  const res = await axios.post(`${BASE_URL}/api/tools/build_3d_from_solver`, {
    session_id: sessionId,
    plan_artifact_id: planArtifactId,
    graph_artifact_id: graphArtifactId,
  });
  return res.data;
}

export async function forkArtifact(
  sessionId: string,
  parentArtifactId: string,
  branchLabel: string,
  instruction: string
) {
  if (USE_MOCK) {
    await delay(600);
    return {
      artifact: mockArtifact({
        session_id: sessionId,
        type: 'plan2d',
        parent_id: parentArtifactId,
        branch_label: branchLabel,
      }),
      fork_tree: [{ id: parentArtifactId, branch_label: null, children: [] }],
    };
  }
  const res = await axios.post(`${BASE_URL}/api/fork`, {
    session_id: sessionId,
    parent_artifact_id: parentArtifactId,
    branch_label: branchLabel,
    instruction,
  });
  return res.data;
}

export async function generateBuildingImage(sessionId: string, prompt: string) {
  if (USE_MOCK) {
    await delay(2000);
    return { artifact: mockArtifact({ session_id: sessionId, type: 'image', mime: 'image/png' }) };
  }
  const res = await axios.post(`${BASE_URL}/api/clients/generate_building_image`, {
    session_id: sessionId, prompt, provider: 'gemini', aspect_ratio: '4:3',
  });
  return res.data;
}

export async function uploadMesh(sessionId: string, file: File): Promise<{ artifact: Artifact }> {
  if (USE_MOCK) {
    await delay(900);
    return {
      artifact: mockArtifact({
        session_id: sessionId,
        type: 'mesh',
        step: 'mesh',
        mime: 'model/gltf-binary',
        file_path: 'sessions/' + sessionId + '/model.glb',
        source: 'uploaded',
      }),
    };
  }
  const fd = new FormData();
  fd.append('session_id', sessionId);
  fd.append('mesh', file);
  const res = await axios.post(`${BASE_URL}/api/tools/upload_mesh`, fd);
  return res.data;
}

// ─── Asset library ────────────────────────────────────────────────────────────

// Server enriches each asset with a display label + a thumbnail path (a mesh's
// thumbnail is the source building image it was generated from, if any).
export type AssetItem = Artifact & { label?: string; thumbnail?: string | null };

export async function listAssets(): Promise<{ assets: AssetItem[] }> {
  if (USE_MOCK) {
    await delay(300);
    return {
      assets: [
        { ...mockArtifact({ id: 'asset-img-1', session_id: 'sess-001', type: 'image', step: 'image',
            mime: 'image/jpeg', file_path: 'sessions/sess-001/building.jpg', source: 'uploaded',
            created_at: '2026-06-17T14:32:00Z' }),
          label: 'image', thumbnail: 'sessions/sess-001/building.jpg' },
        { ...mockArtifact({ id: 'asset-mesh-1', session_id: 'sess-001', type: 'mesh', step: 'mesh',
            mime: 'model/gltf-binary', file_path: 'sessions/sess-001/model.glb', source: 'generated',
            created_at: '2026-06-17T14:35:00Z' }),
          label: 'haussmann.glb', thumbnail: 'sessions/sess-001/building.jpg' },
        { ...mockArtifact({ id: 'asset-mesh-2', session_id: 'sess-003', type: 'mesh', step: 'mesh',
            mime: 'model/gltf-binary', file_path: 'sessions/sess-003/model.glb', source: 'uploaded',
            created_at: '2026-06-16T09:11:00Z' }),
          label: 'villa.obj', thumbnail: null },
      ],
    };
  }
  const res = await axios.get(`${BASE_URL}/api/assets`);
  return res.data;
}

export async function attachAsset(
  sessionId: string,
  artifactId: string
): Promise<{ artifact: Artifact }> {
  if (USE_MOCK) {
    await delay(400);
    return {
      artifact: mockArtifact({
        session_id: sessionId,
        type: 'image',
        step: 'image',
        mime: 'image/jpeg',
        file_path: 'sessions/' + sessionId + '/attached.jpg',
        source: 'uploaded',
      }),
    };
  }
  const res = await axios.post(`${BASE_URL}/api/assets/attach`, {
    session_id: sessionId,
    artifact_id: artifactId,
  });
  return res.data;
}

export async function renderCAD(
  sessionId: string,
  planArtifactId: string,
  style: 'architectural' | 'technical' | 'isometric' = 'architectural'
) {
  if (USE_MOCK) {
    await delay(1500);
    return { artifact: mockArtifact({ session_id: sessionId, type: 'cad_image', mime: 'image/png' }) };
  }
  const res = await axios.post(`${BASE_URL}/api/clients/render_cad`, {
    session_id: sessionId, plan_artifact_id: planArtifactId, style, provider: 'gemini',
  });
  return res.data;
}

// ─── Floor Editor tools ───────────────────────────────────────────────────────

export interface FloorSlice {
  index: number;
  z_m: number;
  floor_height_m: number;
  area_m2: number;
  aspect_ratio: number;
  shape: string;
  bbox: [number, number, number, number];
  centroid: [number, number];
  polygon_wkt: string;
}

export interface SliceMeshResult {
  floors: FloorSlice[];
  scaled_height_m: number;
  n_floors: number;
}

export async function sliceMesh(
  sessionId: string,
  meshArtifactId: string,
  targetHeightM: number,
  levels?: number[]
): Promise<SliceMeshResult> {
  if (USE_MOCK) {
    await delay(600);
    const h = targetHeightM;
    const floors: FloorSlice[] = [
      {
        index: 0,
        z_m: 0,
        floor_height_m: h / 3,
        area_m2: 82.5,
        aspect_ratio: 1.65,
        shape: 'rectangle',
        bbox: [0, 0, 11, 7.5],
        centroid: [5.5, 3.75],
        polygon_wkt: 'POLYGON((0 0, 11 0, 11 7.5, 0 7.5, 0 0))',
      },
      {
        index: 1,
        z_m: h / 3,
        floor_height_m: h / 3,
        area_m2: 76.0,
        aspect_ratio: 1.58,
        shape: 'rectangle',
        bbox: [0, 0, 11, 7.0],
        centroid: [5.5, 3.5],
        polygon_wkt: 'POLYGON((0 0, 11 0, 11 7, 0 7, 0 0))',
      },
      {
        index: 2,
        z_m: (2 * h) / 3,
        floor_height_m: h / 3,
        area_m2: 62.0,
        aspect_ratio: 1.48,
        shape: 'rectangle',
        bbox: [0, 0, 10, 6.2],
        centroid: [5, 3.1],
        polygon_wkt: 'POLYGON((0 0, 10 0, 10 6.2, 0 6.2, 0 0))',
      },
    ];
    if (levels && levels.length > 0) {
      return {
        floors: levels.map((z, i) => ({
          index: i,
          z_m: z,
          floor_height_m: i + 1 < levels.length ? levels[i + 1] - z : h - z,
          area_m2: 80 - i * 6,
          aspect_ratio: 1.5,
          shape: 'rectangle',
          bbox: [0, 0, 10, (80 - i * 6) / 10],
          centroid: [5, (80 - i * 6) / 20],
          polygon_wkt: `POLYGON((0 0, 10 0, 10 ${(80 - i * 6) / 10}, 0 ${(80 - i * 6) / 10}, 0 0))`,
        })),
        scaled_height_m: h,
        n_floors: levels.length,
      };
    }
    return { floors, scaled_height_m: h, n_floors: floors.length };
  }
  const res = await axios.post(`${BASE_URL}/api/tools/slice_mesh`, {
    session_id: sessionId,
    mesh_artifact_id: meshArtifactId,
    target_height_m: targetHeightM,
    ...(levels !== undefined ? { levels } : {}),
  });
  return res.data as SliceMeshResult;
}

export interface SelectFloorResult {
  artifact: Artifact;
  footprint: Record<string, unknown>;
}

export async function selectFloor(
  sessionId: string,
  meshArtifactId: string,
  floor: FloorSlice,
  floorConfig: Record<string, unknown>
): Promise<SelectFloorResult> {
  if (USE_MOCK) {
    await delay(500);
    return {
      artifact: mockArtifact({
        session_id: sessionId,
        type: 'footprint',
        step: 'footprint',
        payload_json: {
          area_m2: floor.area_m2,
          aspect_ratio: floor.aspect_ratio,
          shape: floor.shape,
          bbox: floor.bbox,
          source: 'mesh_slice',
          floor_index: floor.index,
          floor_config: floorConfig,
        },
      }),
      footprint: {
        area_m2: floor.area_m2,
        aspect_ratio: floor.aspect_ratio,
        shape: floor.shape,
        polygon_wkt: floor.polygon_wkt,
      },
    };
  }
  const res = await axios.post(`${BASE_URL}/api/tools/select_floor`, {
    session_id: sessionId,
    mesh_artifact_id: meshArtifactId,
    polygon_wkt: floor.polygon_wkt,
    area_m2: floor.area_m2,
    aspect_ratio: floor.aspect_ratio,
    shape: floor.shape,
    floor_config: floorConfig,
  });
  return res.data as SelectFloorResult;
}
