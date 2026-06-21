import { useEffect } from 'react';
import { createPortal } from 'react-dom';
import { X, Download, Image as ImageIcon } from 'lucide-react';

interface Props {
  src: string;
  filename?: string;
  onClose: () => void;
  title?: string;
}

export default function Lightbox({ src, filename, onClose, title }: Props) {
  // Close on Escape key
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [onClose]);

  const overlay = (
    /* Backdrop — click to close */
    <div
      onClick={onClose}
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 1000,
        background: 'rgba(8,10,14,0.92)',
        backdropFilter: 'blur(8px)',
        WebkitBackdropFilter: 'blur(8px)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
      }}
    >
      {/* Framed panel — stopPropagation so clicks inside don't close backdrop */}
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          width: '80vw',
          maxWidth: 1100,
          height: '86vh',
          background: 'var(--bg-surface)',
          border: '1px solid var(--border-mid)',
          borderRadius: 10,
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
          boxShadow: '0 32px 80px rgba(0,0,0,0.7)',
        }}
      >
        {/* ── Header bar ── */}
        <div style={{
          height: 48,
          flexShrink: 0,
          borderBottom: '1px solid var(--border-subtle)',
          background: 'var(--bg-elevated)',
          display: 'flex',
          alignItems: 'center',
          gap: 8,
          padding: '0 14px',
        }}>
          <ImageIcon size={13} color="var(--text-muted)" />
          <span style={{
            fontFamily: 'var(--font-display)',
            fontSize: 12,
            fontWeight: 600,
            letterSpacing: '0.08em',
            textTransform: 'uppercase',
            color: 'var(--text-secondary)',
          }}>
            {title ?? 'Preview'}
          </span>

          {/* Right-side controls */}
          <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 6 }}>
            {/* Download */}
            <a
              href={src}
              download={filename ?? true}
              target="_blank"
              rel="noreferrer"
              title="Download"
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                background: 'none',
                border: '1px solid var(--border-subtle)',
                borderRadius: 4,
                padding: '5px 7px',
                color: 'var(--text-muted)',
                cursor: 'pointer',
                textDecoration: 'none',
                transition: 'border-color 0.12s, color 0.12s',
              }}
              onMouseEnter={(e) => {
                (e.currentTarget as HTMLAnchorElement).style.borderColor = 'var(--border-mid)';
                (e.currentTarget as HTMLAnchorElement).style.color = 'var(--text-secondary)';
              }}
              onMouseLeave={(e) => {
                (e.currentTarget as HTMLAnchorElement).style.borderColor = 'var(--border-subtle)';
                (e.currentTarget as HTMLAnchorElement).style.color = 'var(--text-muted)';
              }}
            >
              <Download size={14} />
            </a>

            {/* Close */}
            <button
              onClick={onClose}
              title="Close (Esc)"
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                background: 'none',
                border: '1px solid var(--border-subtle)',
                borderRadius: 4,
                padding: '5px 7px',
                color: 'var(--text-muted)',
                cursor: 'pointer',
                transition: 'border-color 0.12s, color 0.12s',
              }}
              onMouseEnter={(e) => {
                (e.currentTarget as HTMLButtonElement).style.borderColor = 'var(--border-mid)';
                (e.currentTarget as HTMLButtonElement).style.color = 'var(--text-secondary)';
              }}
              onMouseLeave={(e) => {
                (e.currentTarget as HTMLButtonElement).style.borderColor = 'var(--border-subtle)';
                (e.currentTarget as HTMLButtonElement).style.color = 'var(--text-muted)';
              }}
            >
              <X size={14} />
            </button>
          </div>
        </div>

        {/* ── Image body ── */}
        <div style={{
          flex: 1,
          minHeight: 0,
          background: 'var(--bg-base)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          padding: 16,
        }}>
          <img
            src={src}
            alt={title ?? 'Preview'}
            onClick={(e) => e.stopPropagation()}
            style={{
              maxWidth: '100%',
              maxHeight: '100%',
              objectFit: 'contain',
              display: 'block',
            }}
          />
        </div>
      </div>
    </div>
  );

  return createPortal(overlay, document.body);
}
