import { useState } from 'react';
import {
  CheckCircle, RefreshCw, Edit3, GitBranch, Download,
  Box, Image as ImageIcon, Grid, Tag, Map, Layers, FileText, Cpu, Ruler,
} from 'lucide-react';
import type { Artifact, ArtifactAction } from '../types';
import { fileUrl } from '../services/api';
import Lightbox from './Lightbox';

interface Props {
  artifact: Artifact;
  toolName?: string;
  onAction: (action: ArtifactAction, artifact: Artifact) => void;
  onFloorEditor?: (artifact: Artifact) => void;
}

const TYPE_META: Record<
  Artifact['type'],
  { icon: React.ReactNode; label: string; accent: string }
> = {
  image:     { icon: <ImageIcon size={13} />,   label: 'Image',     accent: '#7ec8f4' },
  mesh:      { icon: <Box size={13} />,          label: 'Mesh',      accent: '#c084fc' },
  footprint: { icon: <Map size={13} />,          label: 'Footprint', accent: '#4db6ac' },
  typology:  { icon: <Tag size={13} />,          label: 'Typology',  accent: '#ffb74d' },
  graph:     { icon: <Grid size={13} />,         label: 'Graph',     accent: '#81c784' },
  plan2d:    { icon: <Layers size={13} />,       label: 'Plan 2D',   accent: '#64b5f6' },
  cad_image: { icon: <FileText size={13} />,     label: 'CAD Plan',  accent: '#b0bec5' },
  model3d:   { icon: <Cpu size={13} />,          label: '3D Model',  accent: '#ffaf3c' },
};

function PayloadSummary({ artifact }: { artifact: Artifact }) {
  const p = artifact.payload_json;
  if (!p) return null;

  if (artifact.type === 'typology') {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{ color: 'var(--text-muted)', fontSize: 10 }}>TYPOLOGY</span>
          <span style={{ color: 'var(--amber)', fontWeight: 500, fontSize: 12 }}>
            {String(p.typology).toUpperCase()}
          </span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <span style={{ color: 'var(--text-muted)', fontSize: 10 }}>CONFIDENCE</span>
          <div style={{ flex: 1, height: 3, background: 'var(--border-subtle)', borderRadius: 2 }}>
            <div
              style={{
                height: '100%',
                width: `${Math.round(Number(p.confidence) * 100)}%`,
                background: 'var(--amber)',
                borderRadius: 2,
                transition: 'width 0.5s ease',
              }}
            />
          </div>
          <span style={{ color: 'var(--text-secondary)', fontSize: 10, minWidth: 32 }}>
            {Math.round(Number(p.confidence) * 100)}%
          </span>
        </div>
      </div>
    );
  }

  if (artifact.type === 'footprint') {
    return (
      <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
        {Object.entries({
          'Area': `${p.area_m2} m²`,
          'Shape': String(p.shape),
          'Ratio': String(p.aspect_ratio),
        }).map(([k, v]) => (
          <div key={k} style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
            <span style={{ fontSize: 9, color: 'var(--text-muted)', letterSpacing: '0.1em', textTransform: 'uppercase' }}>{k}</span>
            <span style={{ fontSize: 12, color: 'var(--text-primary)' }}>{v}</span>
          </div>
        ))}
      </div>
    );
  }

  if (artifact.type === 'graph') {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{ color: 'var(--text-muted)', fontSize: 10 }}>GRAPH</span>
          <span style={{ color: '#81c784', fontSize: 11, fontFamily: 'var(--font-mono)' }}>
            {String(p.graph_id)}
          </span>
        </div>
        {p.score !== undefined && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <span style={{ color: 'var(--text-muted)', fontSize: 10 }}>MATCH</span>
            <div style={{ flex: 1, height: 3, background: 'var(--border-subtle)', borderRadius: 2 }}>
              <div style={{ height: '100%', width: `${Math.round(Number(p.score) * 100)}%`, background: '#81c784', borderRadius: 2 }} />
            </div>
            <span style={{ color: 'var(--text-secondary)', fontSize: 10 }}>
              {Math.round(Number(p.score) * 100)}%
            </span>
          </div>
        )}
        {Boolean(p.explanation) && (
          <p style={{ fontSize: 10, color: 'var(--text-secondary)', lineHeight: 1.5, marginTop: 2 }}>
            {String(p.explanation)}
          </p>
        )}
      </div>
    );
  }

  if (artifact.type === 'plan2d') {
    const mode = String(p.mode ?? 'unknown');
    const modeColor = mode === 'exact' ? '#4eaa7a'
      : mode.includes('infeasible') ? '#e05c5c' : 'var(--amber)';
    return (
      <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
        <span style={{ fontSize: 9, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.1em' }}>Status</span>
        <span style={{ fontSize: 11, color: modeColor, fontWeight: 500 }}>
          {mode.toUpperCase()}
        </span>
      </div>
    );
  }

  if (artifact.type === 'model3d') {
    return (
      <div style={{ display: 'flex', gap: 16 }}>
        {Object.entries({
          'Cells': String(p.cell_count),
          'Doors': String(p.door_count),
          'Kind': String(p.kind),
        }).map(([k, v]) => (
          <div key={k} style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
            <span style={{ fontSize: 9, color: 'var(--text-muted)', letterSpacing: '0.1em', textTransform: 'uppercase' }}>{k}</span>
            <span style={{ fontSize: 12, color: 'var(--text-primary)' }}>{v}</span>
          </div>
        ))}
      </div>
    );
  }

  return null;
}

function ImagePreview({ artifact, onOpenLightbox }: { artifact: Artifact; onOpenLightbox: () => void }) {
  const [err, setErr] = useState(false);
  if (!artifact.file_path) return null;
  const url = fileUrl(artifact.file_path);
  if (err) {
    return (
      <div style={{
        height: 120, background: 'var(--bg-elevated)', borderRadius: 4,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        color: 'var(--text-muted)', fontSize: 11,
      }}>
        Preview unavailable
      </div>
    );
  }
  return (
    <div
      style={{
        borderRadius: 4, overflow: 'hidden',
        border: '1px solid var(--border-subtle)', maxHeight: 180,
        cursor: 'pointer',
      }}
      onClick={onOpenLightbox}
      title="Click to enlarge"
    >
      <img
        src={url}
        alt={`${artifact.type} preview`}
        onError={() => setErr(true)}
        style={{ width: '100%', height: 'auto', maxHeight: 180, objectFit: 'contain', display: 'block' }}
      />
    </div>
  );
}

export default function ArtifactCard({ artifact, toolName, onAction, onFloorEditor }: Props) {
  const meta = TYPE_META[artifact.type];
  const [lightbox, setLightbox] = useState(false);
  const showImage =
    artifact.file_path &&
    (artifact.type === 'image' ||
      artifact.type === 'cad_image' ||
      (artifact.type === 'graph' && artifact.file_path.endsWith('.png')));

  const actions: Array<{ key: ArtifactAction; icon: React.ReactNode; label: string }> = [
    { key: 'confirm',    icon: <CheckCircle size={11} />,  label: 'Confirm' },
    { key: 'regenerate', icon: <RefreshCw size={11} />,    label: 'Regen' },
    { key: 'edit',       icon: <Edit3 size={11} />,        label: 'Edit' },
    { key: 'fork',       icon: <GitBranch size={11} />,    label: 'Fork' },
  ];

  return (
    <div
      className="animate-fade-in"
      style={{
        background: 'var(--bg-elevated)',
        border: `1px solid var(--border-subtle)`,
        borderLeft: `2px solid ${meta.accent}`,
        borderRadius: 6,
        padding: '10px 12px',
        display: 'flex',
        flexDirection: 'column',
        gap: 8,
      }}
    >
      {/* Header row */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
        <span style={{ color: meta.accent }}>{meta.icon}</span>
        <span
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: 11,
            fontWeight: 600,
            color: meta.accent,
            letterSpacing: '0.08em',
            textTransform: 'uppercase',
          }}
        >
          {meta.label}
        </span>
        {toolName && (
          <>
            <span style={{ color: 'var(--text-muted)', fontSize: 10 }}>·</span>
            <span style={{ color: 'var(--text-muted)', fontSize: 10, fontFamily: 'var(--font-mono)' }}>
              {toolName}
            </span>
          </>
        )}
        {artifact.branch_label && (
          <span
            style={{
              marginLeft: 'auto',
              background: 'var(--amber-dim)',
              border: '1px solid var(--border-accent)',
              borderRadius: 3,
              padding: '1px 6px',
              fontSize: 9,
              color: 'var(--amber)',
              fontFamily: 'var(--font-mono)',
              letterSpacing: '0.06em',
            }}
          >
            {artifact.branch_label}
          </span>
        )}
      </div>

      {/* Image preview */}
      {showImage && (
        <>
          <ImagePreview artifact={artifact} onOpenLightbox={() => setLightbox(true)} />
          {lightbox && artifact.file_path && (
            <Lightbox
              src={fileUrl(artifact.file_path)}
              filename={artifact.file_path.split('/').pop()}
              onClose={() => setLightbox(false)}
            />
          )}
        </>
      )}

      {/* Payload summary */}
      <PayloadSummary artifact={artifact} />

      {/* Artifact ID + download */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: 9, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
        <span>{artifact.id.slice(0, 20)}…</span>
        {artifact.file_path && (
          <a
            href={fileUrl(artifact.file_path)}
            download
            target="_blank"
            rel="noreferrer"
            style={{ color: meta.accent, textDecoration: 'none', display: 'flex', alignItems: 'center', gap: 3 }}
          >
            <Download size={10} /> {artifact.file_path.split('.').pop()?.toUpperCase()}
          </a>
        )}
      </div>

      {/* Action buttons */}
      <div style={{ display: 'flex', gap: 4, marginTop: 2, flexWrap: 'wrap' }}>
        {actions.map((a) => (
          <button
            key={a.key}
            onClick={() => onAction(a.key, artifact)}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 4,
              background: 'var(--bg-surface)',
              border: '1px solid var(--border-subtle)',
              borderRadius: 4,
              padding: '4px 8px',
              color: 'var(--text-secondary)',
              fontFamily: 'var(--font-mono)',
              fontSize: 10,
              cursor: 'pointer',
              transition: 'border-color 0.12s, color 0.12s',
            }}
            onMouseEnter={(e) => {
              (e.currentTarget as HTMLButtonElement).style.borderColor = meta.accent;
              (e.currentTarget as HTMLButtonElement).style.color = meta.accent;
            }}
            onMouseLeave={(e) => {
              (e.currentTarget as HTMLButtonElement).style.borderColor = 'var(--border-subtle)';
              (e.currentTarget as HTMLButtonElement).style.color = 'var(--text-secondary)';
            }}
          >
            {a.icon}
            {a.label}
          </button>
        ))}

        {/* Floor Editor button — mesh artifacts only */}
        {artifact.type === 'mesh' && onFloorEditor && (
          <button
            onClick={() => onFloorEditor(artifact)}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 4,
              background: 'var(--amber-dim)',
              border: '1px solid var(--border-accent)',
              borderRadius: 4,
              padding: '4px 8px',
              color: 'var(--amber)',
              fontFamily: 'var(--font-mono)',
              fontSize: 10,
              cursor: 'pointer',
              transition: 'background 0.12s, border-color 0.12s',
              fontWeight: 500,
            }}
            onMouseEnter={(e) => {
              (e.currentTarget as HTMLButtonElement).style.background = 'rgba(255,175,60,0.25)';
            }}
            onMouseLeave={(e) => {
              (e.currentTarget as HTMLButtonElement).style.background = 'var(--amber-dim)';
            }}
            title="Open Floor Editor to set building height and select base footprint"
          >
            <Ruler size={11} />
            Floor Editor
          </button>
        )}
      </div>
    </div>
  );
}
