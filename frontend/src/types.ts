// ─── Core domain types — mirror the API contract exactly ───────────────────

export type ArtifactType =
  | 'image'
  | 'mesh'
  | 'footprint'
  | 'typology'
  | 'graph'
  | 'plan2d'
  | 'cad_image'
  | 'model3d';

export type ArtifactSource = 'uploaded' | 'generated' | 'cached';

export interface Artifact {
  id: string;
  session_id: string;
  type: ArtifactType;
  parent_id: string | null;
  branch_label: string | null;
  step: string | null;
  source: ArtifactSource;
  payload_json: Record<string, unknown> | null;
  file_path: string | null;
  file_hash: string | null;
  mime: string | null;
  created_at: string;
}

export interface Session {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export type MessageRole = 'user' | 'assistant' | 'tool';

export interface Message {
  id: string;
  session_id: string;
  role: MessageRole;
  content: string;
  tool_name: string | null;
  tool_args: Record<string, unknown> | null;
  artifact_id: string | null;
  artifact?: Artifact;           // hydrated client-side
  created_at: string;
}

// ─── Pipeline steps in order ────────────────────────────────────────────────

export type PipelineStep =
  | 'prompt'
  | 'image'
  | 'mesh'
  | 'footprint'
  | 'typology'
  | 'graph'
  | 'plan'
  | 'cad'
  | '3d';

export type StepStatus = 'pending' | 'active' | 'done' | 'error';

export interface PipelineStepState {
  step: PipelineStep;
  label: string;
  status: StepStatus;
  artifact?: Artifact;
}

// ─── SSE stream event types ──────────────────────────────────────────────────

export type SSEEvent =
  | { type: 'token'; content: string }
  | { type: 'tool_start'; tool_name: string; args: Record<string, unknown> }
  | { type: 'tool_result'; tool_name: string; artifact: Artifact }
  | { type: 'done'; message_id: string; artifact_ids: string[] }
  | { type: 'error'; message: string };

// ─── Action button semantics ─────────────────────────────────────────────────

export type ArtifactAction = 'confirm' | 'regenerate' | 'edit' | 'fork';
