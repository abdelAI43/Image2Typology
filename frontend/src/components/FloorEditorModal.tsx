import {
  Suspense, Component, type ReactNode,
  useState, useEffect, useRef, useCallback,
} from 'react';
import { Canvas } from '@react-three/fiber';
import { OrbitControls, Bounds, useGLTF } from '@react-three/drei';
import { X, Plus, Trash2, Layers, AlertTriangle, Loader2, CheckCircle2 } from 'lucide-react';
import type { Artifact } from '../types';
import { sliceMesh, selectFloor } from '../services/api';
import type { FloorSlice } from '../services/api';
import { fileUrl } from '../services/api';

// ─── Types ────────────────────────────────────────────────────────────────────

interface Props {
  sessionId: string;
  meshArtifact: Artifact;
  onClose: () => void;
  onSaved: (footprint: Artifact, summary: string) => void;
}

// ─── WKT polygon → SVG path helper ──────────────────────────────────────────

function wktToPoints(wkt: string): Array<[number, number]> {
  // Handles simple POLYGON((x y, x y, ...)) — no holes
  const inner = wkt.match(/POLYGON\s*\(\(([^)]+)\)\)/i)?.[1];
  if (!inner) return [];
  return inner.split(',').map((pair) => {
    const [x, y] = pair.trim().split(/\s+/).map(Number);
    return [x, y] as [number, number];
  });
}

function PolygonPreview({ wkt, selected }: { wkt: string; selected: boolean }) {
  const pts = wktToPoints(wkt);
  if (pts.length < 3) {
    return (
      <div style={{
        width: 80, height: 52, background: 'var(--bg-base)',
        border: '1px solid var(--border-subtle)', borderRadius: 3,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        fontSize: 9, color: 'var(--text-muted)',
      }}>
        no shape
      </div>
    );
  }
  const xs = pts.map(([x]) => x);
  const ys = pts.map(([, y]) => y);
  const minX = Math.min(...xs), maxX = Math.max(...xs);
  const minY = Math.min(...ys), maxY = Math.max(...ys);
  const pw = maxX - minX || 1;
  const ph = maxY - minY || 1;
  const pad = 4;
  const vw = 80, vh = 52;
  const scaleX = (vw - pad * 2) / pw;
  const scaleY = (vh - pad * 2) / ph;
  const scale = Math.min(scaleX, scaleY);
  const offX = (vw - pw * scale) / 2;
  const offY = (vh - ph * scale) / 2;
  const d = pts
    .map(([x, y], i) => {
      const sx = offX + (x - minX) * scale;
      const sy = offY + (y - minY) * scale;
      return `${i === 0 ? 'M' : 'L'}${sx.toFixed(1)},${sy.toFixed(1)}`;
    })
    .join(' ') + ' Z';

  return (
    <svg
      width={vw}
      height={vh}
      viewBox={`0 0 ${vw} ${vh}`}
      style={{
        background: 'var(--bg-base)',
        border: `1px solid ${selected ? 'var(--amber)' : 'var(--border-subtle)'}`,
        borderRadius: 3,
        flexShrink: 0,
      }}
    >
      <path
        d={d}
        fill={selected ? 'rgba(255,175,60,0.12)' : 'rgba(99,130,180,0.10)'}
        stroke={selected ? 'var(--amber)' : '#6382b4'}
        strokeWidth={1.2}
      />
    </svg>
  );
}

// ─── 3D model loader ─────────────────────────────────────────────────────────

function ModelMesh({ url }: { url: string }) {
  const { scene } = useGLTF(url);
  return <primitive object={scene} />;
}

class GLBBoundary extends Component<
  { children: ReactNode; onError: () => void },
  { failed: boolean }
> {
  constructor(props: { children: ReactNode; onError: () => void }) {
    super(props);
    this.state = { failed: false };
  }
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch() { this.props.onError(); }
  render() {
    if (this.state.failed) return null;
    return this.props.children;
  }
}

// Cut-plane lines overlay — horizontal lines across a transparent plane
function CutPlanes({
  floors,
  selectedIndex,
  targetH,
}: {
  floors: FloorSlice[];
  selectedIndex: number;
  targetH: number;
}) {
  return (
    <group>
      {floors.map((f) => {
        const yFrac = targetH > 0 ? f.z_m / targetH : 0;
        // Map to model space: Bounds normalises the mesh to ~1 unit height.
        // We use yFrac * 2 - 1 as a rough position in the bounding box.
        const y = yFrac * 2;
        const isSelected = f.index === selectedIndex;
        return (
          <mesh key={f.index} position={[0, y, 0]} rotation={[0, 0, 0]}>
            <planeGeometry args={[6, 6]} />
            <meshBasicMaterial
              color={isSelected ? '#ffaf3c' : '#6382b4'}
              opacity={isSelected ? 0.18 : 0.08}
              transparent
              depthWrite={false}
            />
          </mesh>
        );
      })}
    </group>
  );
}

// ─── Spinner ─────────────────────────────────────────────────────────────────

function Spinner({ size = 16 }: { size?: number }) {
  return (
    <span style={{ display: 'inline-flex', animation: 'spin-slow 0.9s linear infinite' }}>
      <Loader2 size={size} />
    </span>
  );
}

// ─── Numeric input ────────────────────────────────────────────────────────────

function NumInput({
  value, min, max, step = 0.1, onChange, width = 64,
}: {
  value: number; min: number; max: number; step?: number;
  onChange: (v: number) => void; width?: number;
}) {
  return (
    <input
      type="number"
      value={value.toFixed(1)}
      min={min}
      max={max}
      step={step}
      onChange={(e) => {
        const v = parseFloat(e.target.value);
        if (!isNaN(v)) onChange(Math.min(max, Math.max(min, v)));
      }}
      style={{
        width,
        background: 'var(--bg-base)',
        border: '1px solid var(--border-mid)',
        borderRadius: 3,
        padding: '3px 6px',
        color: 'var(--text-primary)',
        fontFamily: 'var(--font-mono)',
        fontSize: 11,
        outline: 'none',
        textAlign: 'right',
      }}
    />
  );
}

// ─── Slider ───────────────────────────────────────────────────────────────────

function Slider({
  value, min, max, step = 0.5, onChange,
}: {
  value: number; min: number; max: number; step?: number;
  onChange: (v: number) => void;
}) {
  return (
    <input
      type="range"
      min={min}
      max={max}
      step={step}
      value={value}
      onChange={(e) => onChange(parseFloat(e.target.value))}
      style={{ flex: 1, accentColor: 'var(--amber)', height: 3, cursor: 'pointer' }}
    />
  );
}

// ─── Main component ───────────────────────────────────────────────────────────

export default function FloorEditorModal({ sessionId, meshArtifact, onClose, onSaved }: Props) {
  const glbUrl = meshArtifact.file_path ? fileUrl(meshArtifact.file_path) : null;

  const [targetHeight, setTargetHeight] = useState(10);
  const [sameHeight, setSameHeight] = useState(true);
  const [floors, setFloors] = useState<FloorSlice[]>([]);
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [customLevels, setCustomLevels] = useState<number[] | undefined>(undefined);
  const [glbFailed, setGlbFailed] = useState(false);

  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const doSlice = useCallback(
    async (h: number, lvls: number[] | undefined) => {
      setLoading(true);
      setError(null);
      try {
        const res = await sliceMesh(sessionId, meshArtifact.id, h, lvls);
        setFloors(res.floors);
        setSelectedIndex(0);
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Slicing failed');
      } finally {
        setLoading(false);
      }
    },
    [sessionId, meshArtifact.id]
  );

  // Initial slice on mount
  useEffect(() => {
    void doSlice(10, undefined);
  }, [doSlice]);

  // Debounced re-slice when height or levels change
  const scheduleSlice = useCallback(
    (h: number, lvls: number[] | undefined) => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
      debounceRef.current = setTimeout(() => void doSlice(h, lvls), 250);
    },
    [doSlice]
  );

  // Height slider change
  const onHeightChange = (v: number) => {
    setTargetHeight(v);
    scheduleSlice(v, customLevels);
  };

  // Per-floor z_m edit
  const onFloorZChange = (idx: number, newZ: number) => {
    const sorted = [...floors];
    sorted[idx] = { ...sorted[idx], z_m: newZ };
    const newLevels = sorted.map((f) => f.z_m).sort((a, b) => a - b);
    setCustomLevels(newLevels);
    scheduleSlice(targetHeight, newLevels);
  };

  // Add floor
  const addFloor = () => {
    const existing = floors.map((f) => f.z_m).sort((a, b) => a - b);
    const last = existing[existing.length - 1] ?? 0;
    const newZ = parseFloat(Math.min(last + targetHeight / (floors.length + 1), targetHeight * 0.95).toFixed(1));
    const newLevels = [...existing, newZ].sort((a, b) => a - b);
    setCustomLevels(newLevels);
    scheduleSlice(targetHeight, newLevels);
  };

  // Delete floor
  const deleteFloor = (idx: number) => {
    if (floors.length <= 1) return;
    const newLevels = floors
      .filter((_, i) => i !== idx)
      .map((f) => f.z_m)
      .sort((a, b) => a - b);
    setCustomLevels(newLevels);
    setSelectedIndex(0);
    scheduleSlice(targetHeight, newLevels);
  };

  // Esc = close
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [onClose]);

  // Save
  const onSave = async () => {
    const floor = floors[selectedIndex];
    if (!floor) return;
    setSaving(true);
    setError(null);
    try {
      const floorConfig = {
        target_height_m: targetHeight,
        n_floors: floors.length,
        selected_index: selectedIndex,
        same_height: sameHeight,
        floors: floors.map((f) => ({ z_m: f.z_m, floor_height_m: f.floor_height_m })),
      };
      const result = await selectFloor(sessionId, meshArtifact.id, floor, floorConfig);
      const summary = `Set building to ${targetHeight.toFixed(0)} m, ${floors.length} floor${floors.length !== 1 ? 's' : ''}; selected floor ${selectedIndex + 1} (${floor.area_m2.toFixed(0)} m²) as the footprint.`;
      onSaved(result.artifact, summary);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Save failed');
    } finally {
      setSaving(false);
    }
  };

  const selectedFloor = floors[selectedIndex];

  return (
    <div
      style={{
        position: 'fixed', inset: 0, zIndex: 9999,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        background: 'rgba(10, 13, 20, 0.72)',
        backdropFilter: 'blur(8px)',
        WebkitBackdropFilter: 'blur(8px)',
        animation: 'fadeSlideIn 0.2s ease both',
      }}
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div
        style={{
          width: '90vw',
          maxWidth: 1200,
          height: '88vh',
          maxHeight: 820,
          background: 'var(--bg-surface)',
          border: '1px solid var(--border-mid)',
          borderRadius: 10,
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
          boxShadow: '0 32px 80px rgba(0,0,0,0.6)',
        }}
      >
        {/* ── Header ── */}
        <div style={{
          height: 52, flexShrink: 0,
          borderBottom: '1px solid var(--border-subtle)',
          display: 'flex', alignItems: 'center', gap: 10, padding: '0 20px',
          background: 'var(--bg-elevated)',
        }}>
          <Layers size={15} color="var(--amber)" />
          <span style={{
            fontFamily: 'var(--font-display)',
            fontSize: 13, fontWeight: 600,
            letterSpacing: '0.08em', textTransform: 'uppercase',
            color: 'var(--text-primary)',
          }}>
            Floor Editor
          </span>
          <span style={{ color: 'var(--text-muted)', fontSize: 10, fontFamily: 'var(--font-mono)', marginLeft: 4 }}>
            — set building height · detect floor levels · pick base footprint
          </span>
          {loading && (
            <span style={{ marginLeft: 8, color: 'var(--amber)', display: 'flex', alignItems: 'center', gap: 5, fontSize: 10, fontFamily: 'var(--font-mono)' }}>
              <Spinner size={11} /> slicing…
            </span>
          )}
          <button
            onClick={onClose}
            style={{
              marginLeft: 'auto', background: 'none', border: '1px solid var(--border-subtle)',
              borderRadius: 4, padding: '4px 8px', color: 'var(--text-muted)',
              cursor: 'pointer', display: 'flex', alignItems: 'center',
            }}
            title="Exit without saving (Esc)"
          >
            <X size={14} />
          </button>
        </div>

        {/* ── Body: two columns ── */}
        <div style={{ flex: 1, display: 'flex', minHeight: 0 }}>

          {/* ── LEFT: 3D preview ── */}
          <div style={{
            width: '44%', minWidth: 0, flexShrink: 0,
            borderRight: '1px solid var(--border-subtle)',
            position: 'relative', background: '#0a0e16',
          }}>
            {glbUrl ? (
              <Canvas
                key={glbUrl}
                camera={{ position: [5, 4, 6], fov: 45 }}
                dpr={[1, 2]}
                style={{ width: '100%', height: '100%' }}
              >
                <color attach="background" args={['#0a0e16']} />
                <hemisphereLight args={['#cfe0ff', '#0a0e16', 0.7]} />
                <ambientLight intensity={0.4} />
                <directionalLight position={[6, 12, 6]} intensity={1.0} />
                <directionalLight position={[-5, 3, -3]} intensity={0.3} />
                <gridHelper args={[30, 30, '#1e2a3a', '#111926']} position={[0, -0.01, 0]} />
                <GLBBoundary onError={() => setGlbFailed(true)}>
                  <Suspense fallback={null}>
                    <Bounds fit clip observe margin={1.3}>
                      <ModelMesh url={glbUrl} />
                    </Bounds>
                  </Suspense>
                </GLBBoundary>
                {floors.length > 0 && !glbFailed && (
                  <CutPlanes floors={floors} selectedIndex={selectedIndex} targetH={targetHeight} />
                )}
                <OrbitControls makeDefault enableDamping dampingFactor={0.08} />
              </Canvas>
            ) : (
              <div style={{
                width: '100%', height: '100%',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                color: 'var(--text-muted)', fontFamily: 'var(--font-mono)', fontSize: 11,
              }}>
                No mesh file attached
              </div>
            )}

            {/* Legend overlay */}
            {floors.length > 0 && (
              <div style={{
                position: 'absolute', top: 12, left: 12,
                background: 'rgba(13,17,23,0.82)', backdropFilter: 'blur(6px)',
                border: '1px solid var(--border-subtle)', borderRadius: 5,
                padding: '8px 10px', fontFamily: 'var(--font-mono)', fontSize: 10,
                display: 'flex', flexDirection: 'column', gap: 4,
                pointerEvents: 'none',
              }}>
                <span style={{ color: 'var(--text-muted)', letterSpacing: '0.08em', textTransform: 'uppercase', fontSize: 9 }}>Cut planes</span>
                {floors.map((f) => (
                  <div key={f.index} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <span style={{
                      width: 20, height: 2,
                      background: f.index === selectedIndex ? 'var(--amber)' : '#6382b4',
                      borderRadius: 1, display: 'inline-block',
                    }} />
                    <span style={{ color: f.index === selectedIndex ? 'var(--amber)' : 'var(--text-secondary)' }}>
                      F{f.index + 1} · {f.z_m.toFixed(1)} m
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* ── RIGHT: controls ── */}
          <div style={{
            flex: 1, minWidth: 0, overflowY: 'auto',
            padding: '18px 22px', display: 'flex', flexDirection: 'column', gap: 20,
          }}>

            {/* Error banner */}
            {error && (
              <div style={{
                background: 'rgba(224,92,92,0.10)',
                border: '1px solid rgba(224,92,92,0.35)',
                borderRadius: 5, padding: '8px 12px',
                display: 'flex', alignItems: 'center', gap: 8,
                fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--status-error)',
              }}>
                <AlertTriangle size={13} /> {error}
              </div>
            )}

            {/* Overall height */}
            <section>
              <div style={{
                fontFamily: 'var(--font-display)', fontSize: 10,
                letterSpacing: '0.12em', textTransform: 'uppercase',
                color: 'var(--text-muted)', marginBottom: 10,
                borderBottom: '1px solid var(--border-subtle)', paddingBottom: 6,
              }}>
                Building Height
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <Slider value={targetHeight} min={3} max={60} step={0.5} onChange={onHeightChange} />
                <NumInput value={targetHeight} min={3} max={60} step={0.5} onChange={onHeightChange} width={68} />
                <span style={{ color: 'var(--text-muted)', fontFamily: 'var(--font-mono)', fontSize: 10 }}>m</span>
              </div>
            </section>

            {/* Same-height toggle */}
            <section>
              <label style={{
                display: 'flex', alignItems: 'center', gap: 10, cursor: 'pointer',
                fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--text-secondary)',
                userSelect: 'none',
              }}>
                <input
                  type="checkbox"
                  checked={sameHeight}
                  onChange={(e) => setSameHeight(e.target.checked)}
                  style={{ accentColor: 'var(--amber)', width: 13, height: 13, cursor: 'pointer' }}
                />
                Equal floor heights (uniform slab-to-slab)
              </label>
            </section>

            {/* Floor rows */}
            <section>
              <div style={{
                display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                fontFamily: 'var(--font-display)', fontSize: 10,
                letterSpacing: '0.12em', textTransform: 'uppercase',
                color: 'var(--text-muted)', marginBottom: 10,
                borderBottom: '1px solid var(--border-subtle)', paddingBottom: 6,
              }}>
                <span>Floor Levels {floors.length > 0 && `(${floors.length})`}</span>
                <button
                  onClick={addFloor}
                  title="Add floor level"
                  style={{
                    display: 'flex', alignItems: 'center', gap: 4,
                    background: 'var(--bg-elevated)', border: '1px solid var(--border-mid)',
                    borderRadius: 4, padding: '3px 8px',
                    color: 'var(--text-secondary)', fontFamily: 'var(--font-mono)',
                    fontSize: 10, cursor: 'pointer',
                  }}
                >
                  <Plus size={11} /> Add floor
                </button>
              </div>

              {loading && floors.length === 0 ? (
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)', fontSize: 11, padding: '16px 0' }}>
                  <Spinner size={13} /> Detecting floor levels…
                </div>
              ) : floors.length === 0 ? (
                <div style={{ color: 'var(--text-muted)', fontFamily: 'var(--font-mono)', fontSize: 11 }}>No floors detected. Try adjusting the height.</div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {floors.map((floor, idx) => {
                    const isSel = idx === selectedIndex;
                    const lowCeiling = floor.floor_height_m < 2.5;
                    return (
                      <div
                        key={`${floor.index}-${floor.z_m}`}
                        onClick={() => setSelectedIndex(idx)}
                        style={{
                          background: isSel ? 'rgba(255,175,60,0.06)' : 'var(--bg-elevated)',
                          border: `1px solid ${isSel ? 'var(--border-accent)' : 'var(--border-subtle)'}`,
                          borderLeft: `3px solid ${isSel ? 'var(--amber)' : 'transparent'}`,
                          borderRadius: 5, padding: '10px 12px',
                          cursor: 'pointer', transition: 'border-color 0.12s, background 0.12s',
                          display: 'flex', flexDirection: 'column', gap: 8,
                        }}
                      >
                        {/* Row header */}
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                          <span style={{
                            fontFamily: 'var(--font-display)', fontSize: 11, fontWeight: 600,
                            color: isSel ? 'var(--amber)' : 'var(--text-secondary)',
                            letterSpacing: '0.06em', minWidth: 24,
                          }}>
                            F{idx + 1}
                          </span>

                          {/* 2D outline */}
                          <PolygonPreview wkt={floor.polygon_wkt} selected={isSel} />

                          {/* Stats */}
                          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 3 }}>
                            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                              {[
                                ['Area', `${floor.area_m2.toFixed(0)} m²`],
                                ['Shape', floor.shape],
                                ['Ratio', floor.aspect_ratio.toFixed(2)],
                              ].map(([k, v]) => (
                                <div key={k} style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                                  <span style={{ fontSize: 8, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.1em' }}>{k}</span>
                                  <span style={{ fontSize: 11, color: 'var(--text-primary)', fontFamily: 'var(--font-mono)' }}>{v}</span>
                                </div>
                              ))}
                            </div>
                            {/* Height warning */}
                            {lowCeiling && (
                              <div style={{ display: 'flex', alignItems: 'center', gap: 4, color: 'var(--status-error)', fontSize: 10, fontFamily: 'var(--font-mono)' }}>
                                <AlertTriangle size={10} />
                                {floor.floor_height_m.toFixed(2)} m — below 2.5 m minimum
                              </div>
                            )}
                          </div>

                          {/* Select radio */}
                          <label
                            title="Use this floor as footprint"
                            onClick={(e) => { e.stopPropagation(); setSelectedIndex(idx); }}
                            style={{ display: 'flex', alignItems: 'center', gap: 4, cursor: 'pointer', flexShrink: 0 }}
                          >
                            <input
                              type="radio"
                              name="floor-select"
                              checked={isSel}
                              onChange={() => setSelectedIndex(idx)}
                              style={{ accentColor: 'var(--amber)', cursor: 'pointer' }}
                            />
                            <span style={{ fontSize: 9, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>use</span>
                          </label>

                          {/* Delete */}
                          {floors.length > 1 && (
                            <button
                              onClick={(e) => { e.stopPropagation(); deleteFloor(idx); }}
                              title="Remove this floor level"
                              style={{
                                background: 'none', border: '1px solid var(--border-subtle)',
                                borderRadius: 3, padding: '3px 5px',
                                color: 'var(--text-muted)', cursor: 'pointer', display: 'flex',
                              }}
                            >
                              <Trash2 size={11} />
                            </button>
                          )}
                        </div>

                        {/* Editable controls — only when selected */}
                        {isSel && (
                          <div style={{
                            borderTop: '1px solid var(--border-subtle)', paddingTop: 8,
                            display: 'flex', flexDirection: 'column', gap: 8,
                          }}>
                            {/* Z level */}
                            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                              <span style={{ fontSize: 9, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)', minWidth: 80, textTransform: 'uppercase', letterSpacing: '0.08em' }}>Height from ground</span>
                              <Slider
                                value={floor.z_m}
                                min={0}
                                max={Math.max(targetHeight - 0.5, 0)}
                                step={0.1}
                                onChange={(v) => onFloorZChange(idx, v)}
                              />
                              <NumInput
                                value={floor.z_m}
                                min={0}
                                max={Math.max(targetHeight - 0.5, 0)}
                                step={0.1}
                                onChange={(v) => onFloorZChange(idx, v)}
                                width={64}
                              />
                              <span style={{ fontSize: 10, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>m</span>
                            </div>

                            {/* Floor height (read-derived, shown as info) */}
                            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                              <span style={{ fontSize: 9, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)', minWidth: 80, textTransform: 'uppercase', letterSpacing: '0.08em' }}>Floor height</span>
                              <span style={{
                                fontFamily: 'var(--font-mono)', fontSize: 11,
                                color: lowCeiling ? 'var(--status-error)' : 'var(--text-primary)',
                                padding: '3px 8px',
                                background: 'var(--bg-base)',
                                border: '1px solid var(--border-subtle)',
                                borderRadius: 3,
                              }}>
                                {floor.floor_height_m.toFixed(2)} m
                              </span>
                              {lowCeiling && (
                                <span style={{ fontSize: 10, color: 'var(--status-error)', fontFamily: 'var(--font-mono)' }}>
                                  &lt; 2.5 m
                                </span>
                              )}
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </section>

            {/* Spacer */}
            <div style={{ flex: 1 }} />
          </div>
        </div>

        {/* ── Footer ── */}
        <div style={{
          height: 58, flexShrink: 0,
          borderTop: '1px solid var(--border-subtle)',
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          padding: '0 22px', background: 'var(--bg-elevated)',
          gap: 12,
        }}>
          {/* Summary of selection */}
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--text-muted)' }}>
            {selectedFloor ? (
              <>
                <span style={{ color: 'var(--text-secondary)' }}>Selected: </span>
                <span style={{ color: 'var(--amber)' }}>Floor {selectedIndex + 1}</span>
                <span> · {selectedFloor.area_m2.toFixed(0)} m² · {selectedFloor.shape}</span>
                <span style={{ color: 'var(--text-muted)' }}>  ·  {targetHeight.toFixed(0)} m total / {floors.length} floor{floors.length !== 1 ? 's' : ''}</span>
              </>
            ) : (
              <span>No floor selected</span>
            )}
          </div>

          <div style={{ display: 'flex', gap: 8, flexShrink: 0 }}>
            <button
              onClick={onClose}
              style={{
                background: 'var(--bg-surface)', border: '1px solid var(--border-mid)',
                borderRadius: 5, padding: '7px 16px',
                color: 'var(--text-secondary)', fontFamily: 'var(--font-mono)', fontSize: 11,
                cursor: 'pointer',
              }}
            >
              Exit without saving
            </button>
            <button
              onClick={() => void onSave()}
              disabled={saving || !selectedFloor || loading}
              style={{
                background: saving || !selectedFloor || loading ? 'var(--bg-elevated)' : 'var(--amber)',
                border: '1px solid var(--border-accent)',
                borderRadius: 5, padding: '7px 18px',
                color: saving || !selectedFloor || loading ? 'var(--text-muted)' : '#0d1117',
                fontFamily: 'var(--font-display)', fontSize: 11, fontWeight: 600,
                letterSpacing: '0.06em', textTransform: 'uppercase',
                cursor: saving || !selectedFloor || loading ? 'not-allowed' : 'pointer',
                display: 'flex', alignItems: 'center', gap: 6,
                transition: 'background 0.15s, color 0.15s',
              }}
            >
              {saving ? (
                <><Spinner size={12} /> Saving…</>
              ) : (
                <><CheckCircle2 size={13} /> Save &amp; Confirm</>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
