import { useEffect, useState } from 'react';
import { X, Box, Image as ImageIcon, Loader2 } from 'lucide-react';
import { listAssets, attachAsset, fileUrl } from '../services/api';
import type { AssetItem } from '../services/api';

interface Props {
  sessionId: string;
  onClose: () => void;
  onAttached: () => void;
}

function AssetTile({ artifact, onSelect }: { artifact: AssetItem; onSelect: () => void }) {
  const [hover, setHover] = useState(false);
  const [imgErr, setImgErr] = useState(false);

  // A mesh's thumbnail is its source building image (if any); images use their own file.
  const thumb = artifact.thumbnail ?? (artifact.type === 'image' ? artifact.file_path : null);
  const label = artifact.label || artifact.type.replace('_', ' ');
  const isMesh = artifact.type === 'mesh' || artifact.type === 'model3d';

  const dateStr = new Date(artifact.created_at).toLocaleDateString('en-GB', {
    day: 'numeric', month: 'short', year: '2-digit',
  });

  return (
    <button
      onClick={onSelect}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        background: hover ? 'var(--bg-active)' : 'var(--bg-elevated)',
        border: `1px solid ${hover ? 'var(--border-accent)' : 'var(--border-subtle)'}`,
        borderRadius: 6,
        overflow: 'hidden',
        cursor: 'pointer',
        display: 'flex',
        flexDirection: 'column',
        transition: 'background 0.12s, border-color 0.12s',
        textAlign: 'left',
        padding: 0,
      }}
    >
      {/* Thumbnail */}
      <div
        style={{
          width: '100%',
          height: 104,
          background: 'var(--bg-base)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          overflow: 'hidden',
          position: 'relative',
          flexShrink: 0,
        }}
      >
        {thumb && !imgErr ? (
          <img
            src={fileUrl(thumb)}
            alt={label}
            onError={() => setImgErr(true)}
            style={{ width: '100%', height: '100%', objectFit: 'cover' }}
          />
        ) : (
          <div style={{ color: 'var(--text-muted)', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4 }}>
            <Box size={28} strokeWidth={1.2} />
            <span style={{ fontSize: 8, letterSpacing: '0.08em', textTransform: 'uppercase' }}>
              {isMesh ? '3D mesh' : artifact.type}
            </span>
          </div>
        )}
        {/* type badge */}
        <span style={{
          position: 'absolute', top: 5, left: 5,
          background: 'rgba(13,17,23,0.78)', color: 'var(--text-secondary)',
          fontFamily: 'var(--font-mono)', fontSize: 8, letterSpacing: '0.08em',
          textTransform: 'uppercase', padding: '2px 5px', borderRadius: 3,
        }}>
          {isMesh ? 'mesh' : 'image'}
        </span>
      </div>

      {/* Label */}
      <div style={{ height: 40, padding: '5px 8px', display: 'flex', flexDirection: 'column', justifyContent: 'center', flexShrink: 0 }}>
        <div
          title={label}
          style={{
            fontFamily: 'var(--font-mono)', fontSize: 10, fontWeight: 500,
            color: 'var(--text-secondary)',
            whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
          }}
        >
          {label}
        </div>
        <div style={{ fontFamily: 'var(--font-mono)', fontSize: 9, color: 'var(--text-muted)', marginTop: 2 }}>
          {dateStr}
        </div>
      </div>
    </button>
  );
}

export default function AssetLibrary({ sessionId, onClose, onAttached }: Props) {
  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [attaching, setAttaching] = useState<string | null>(null);

  useEffect(() => {
    listAssets()
      .then((r) => setAssets(r.assets))
      .catch(() => setAssets([]))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    const handler = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [onClose]);

  const handleSelect = async (asset: AssetItem) => {
    if (attaching) return;
    setAttaching(asset.id);
    try {
      await attachAsset(sessionId, asset.id);
      onAttached();
      onClose();
    } catch {
      setAttaching(null);
    }
  };

  return (
    <div
      onClick={onClose}
      style={{
        position: 'fixed', inset: 0, zIndex: 900,
        background: 'rgba(8,10,14,0.80)', backdropFilter: 'blur(6px)',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
      }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          width: '70vw', maxWidth: 860, height: '75vh',
          background: 'var(--bg-surface)', border: '1px solid var(--border-mid)',
          borderRadius: 10, display: 'flex', flexDirection: 'column',
          overflow: 'hidden', boxShadow: '0 24px 80px rgba(0,0,0,0.55)',
        }}
      >
        {/* Header */}
        <div style={{
          height: 52, flexShrink: 0, borderBottom: '1px solid var(--border-subtle)',
          display: 'flex', alignItems: 'center', padding: '0 18px', gap: 10,
        }}>
          <ImageIcon size={14} color="var(--amber)" />
          <span style={{
            fontFamily: 'var(--font-display)', fontSize: 13, fontWeight: 600,
            letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--text-primary)',
          }}>
            Asset Library
          </span>
          <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text-muted)', marginLeft: 4 }}>
            {loading ? '' : `${assets.length} unique asset${assets.length !== 1 ? 's' : ''}`}
          </span>
          <button
            onClick={onClose} title="Close"
            style={{
              marginLeft: 'auto', background: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)',
              borderRadius: 5, padding: 6, color: 'var(--text-secondary)', cursor: 'pointer',
              display: 'flex', alignItems: 'center',
            }}
          >
            <X size={14} />
          </button>
        </div>

        {/* Body */}
        <div style={{ flex: 1, overflowY: 'auto', padding: 16 }}>
          {loading ? (
            <div style={{
              display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%',
              gap: 10, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)', fontSize: 12,
            }}>
              <Loader2 size={16} style={{ animation: 'spin-slow 1s linear infinite' }} />
              Loading assets…
            </div>
          ) : assets.length === 0 ? (
            <div style={{
              display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%',
              color: 'var(--text-muted)', fontFamily: 'var(--font-mono)', fontSize: 12,
            }}>
              No assets found across sessions.
            </div>
          ) : (
            <div style={{
              display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', gap: 10,
            }}>
              {assets.map((a) => (
                <div key={a.id} style={{ position: 'relative' }}>
                  <AssetTile artifact={a} onSelect={() => void handleSelect(a)} />
                  {attaching === a.id && (
                    <div style={{
                      position: 'absolute', inset: 0, background: 'rgba(13,17,23,0.7)',
                      borderRadius: 6, display: 'flex', alignItems: 'center', justifyContent: 'center',
                    }}>
                      <Loader2 size={20} color="var(--amber)" style={{ animation: 'spin-slow 1s linear infinite' }} />
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Footer */}
        <div style={{
          height: 36, flexShrink: 0, borderTop: '1px solid var(--border-subtle)',
          display: 'flex', alignItems: 'center', padding: '0 18px',
        }}>
          <span style={{ fontFamily: 'var(--font-mono)', fontSize: 9, color: 'var(--text-muted)', letterSpacing: '0.06em' }}>
            Click any asset to attach it to the current session · Esc or backdrop to close
          </span>
        </div>
      </div>
    </div>
  );
}
