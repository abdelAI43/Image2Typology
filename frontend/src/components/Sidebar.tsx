import { useState } from 'react';
import { PlusIcon, MessageSquare, ChevronLeft, ChevronRight, Search } from 'lucide-react';
import type { Session } from '../types';

interface Props {
  sessions: Session[];
  activeSessionId: string | null;
  onSelectSession: (id: string) => void;
  onNewSession: () => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
}

function formatDate(iso: string) {
  const d = new Date(iso);
  const now = new Date();
  const diffMs = now.getTime() - d.getTime();
  const diffDays = Math.floor(diffMs / 86400000);
  if (diffDays === 0) return 'Today';
  if (diffDays === 1) return 'Yesterday';
  if (diffDays < 7) return `${diffDays}d ago`;
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
}

export default function Sidebar({
  sessions,
  activeSessionId,
  onSelectSession,
  onNewSession,
  collapsed,
  onToggleCollapse,
}: Props) {
  const [query, setQuery] = useState('');

  const filtered = sessions.filter((s) =>
    s.title.toLowerCase().includes(query.toLowerCase())
  );

  return (
    <aside
      style={{
        width: collapsed ? 48 : 240,
        minWidth: collapsed ? 48 : 240,
        transition: 'width 0.22s ease, min-width 0.22s ease',
        background: 'var(--bg-surface)',
        borderRight: '1px solid var(--border-subtle)',
        display: 'flex',
        flexDirection: 'column',
        overflow: 'hidden',
        position: 'relative',
        flexShrink: 0,
      }}
    >
      {/* Header */}
      <div
        style={{
          padding: collapsed ? '16px 10px' : '16px 14px',
          borderBottom: '1px solid var(--border-subtle)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: collapsed ? 'center' : 'space-between',
          gap: 8,
          flexShrink: 0,
        }}
      >
        {!collapsed && (
          <span
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: 12,
              fontWeight: 600,
              letterSpacing: '0.14em',
              textTransform: 'uppercase',
              color: 'var(--text-muted)',
            }}
          >
            Sessions
          </span>
        )}
        <button
          onClick={onToggleCollapse}
          title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          style={{
            background: 'none',
            border: '1px solid var(--border-subtle)',
            borderRadius: 4,
            color: 'var(--text-muted)',
            cursor: 'pointer',
            padding: 4,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            flexShrink: 0,
          }}
        >
          {collapsed ? <ChevronRight size={13} /> : <ChevronLeft size={13} />}
        </button>
      </div>

      {!collapsed && (
        <>
          {/* New chat button */}
          <div style={{ padding: '10px 12px 6px', flexShrink: 0 }}>
            <button
              onClick={onNewSession}
              style={{
                width: '100%',
                display: 'flex',
                alignItems: 'center',
                gap: 7,
                background: 'var(--amber-dim)',
                border: '1px solid var(--border-accent)',
                borderRadius: 5,
                padding: '7px 10px',
                color: 'var(--amber)',
                fontFamily: 'var(--font-mono)',
                fontSize: 12,
                cursor: 'pointer',
                fontWeight: 500,
                letterSpacing: '0.05em',
                transition: 'background 0.15s',
              }}
              onMouseEnter={(e) =>
                ((e.currentTarget as HTMLButtonElement).style.background =
                  'rgba(255,175,60,0.22)')
              }
              onMouseLeave={(e) =>
                ((e.currentTarget as HTMLButtonElement).style.background =
                  'var(--amber-dim)')
              }
            >
              <PlusIcon size={13} />
              New analysis
            </button>
          </div>

          {/* Search */}
          <div style={{ padding: '4px 12px 8px', flexShrink: 0 }}>
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 6,
                background: 'var(--bg-elevated)',
                border: '1px solid var(--border-subtle)',
                borderRadius: 4,
                padding: '5px 8px',
              }}
            >
              <Search size={11} color="var(--text-muted)" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Filter…"
                style={{
                  background: 'none',
                  border: 'none',
                  outline: 'none',
                  color: 'var(--text-primary)',
                  fontFamily: 'var(--font-mono)',
                  fontSize: 11,
                  width: '100%',
                }}
              />
            </div>
          </div>

          {/* Session list */}
          <div style={{ flex: 1, overflowY: 'auto', padding: '0 8px 12px' }}>
            {filtered.length === 0 && (
              <p
                style={{
                  color: 'var(--text-muted)',
                  fontSize: 11,
                  textAlign: 'center',
                  padding: '20px 8px',
                  fontFamily: 'var(--font-mono)',
                }}
              >
                No sessions yet
              </p>
            )}
            {filtered.map((s) => {
              const isActive = s.id === activeSessionId;
              return (
                <button
                  key={s.id}
                  onClick={() => onSelectSession(s.id)}
                  style={{
                    width: '100%',
                    textAlign: 'left',
                    background: isActive ? 'var(--bg-active)' : 'none',
                    border: isActive
                      ? '1px solid var(--border-mid)'
                      : '1px solid transparent',
                    borderRadius: 5,
                    padding: '8px 10px',
                    marginBottom: 2,
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'flex-start',
                    gap: 8,
                    transition: 'background 0.12s',
                  }}
                  onMouseEnter={(e) => {
                    if (!isActive)
                      (e.currentTarget as HTMLButtonElement).style.background =
                        'var(--bg-hover)';
                  }}
                  onMouseLeave={(e) => {
                    if (!isActive)
                      (e.currentTarget as HTMLButtonElement).style.background =
                        'none';
                  }}
                >
                  <MessageSquare
                    size={12}
                    color={isActive ? 'var(--amber)' : 'var(--text-muted)'}
                    style={{ marginTop: 2, flexShrink: 0 }}
                  />
                  <div style={{ minWidth: 0 }}>
                    <div
                      style={{
                        fontFamily: 'var(--font-mono)',
                        fontSize: 11,
                        fontWeight: isActive ? 500 : 400,
                        color: isActive
                          ? 'var(--text-primary)'
                          : 'var(--text-secondary)',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                        lineHeight: 1.4,
                      }}
                    >
                      {s.title}
                    </div>
                    <div
                      style={{
                        fontSize: 10,
                        color: 'var(--text-muted)',
                        marginTop: 2,
                      }}
                    >
                      {formatDate(s.updated_at)}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        </>
      )}

      {/* Collapsed: just icon buttons */}
      {collapsed && (
        <div
          style={{
            flex: 1,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            padding: '8px 0',
            gap: 4,
          }}
        >
          <button
            onClick={onNewSession}
            title="New analysis"
            style={{
              background: 'var(--amber-dim)',
              border: '1px solid var(--border-accent)',
              borderRadius: 4,
              padding: 6,
              color: 'var(--amber)',
              cursor: 'pointer',
              display: 'flex',
            }}
          >
            <PlusIcon size={14} />
          </button>
          {sessions.slice(0, 8).map((s) => (
            <button
              key={s.id}
              onClick={() => onSelectSession(s.id)}
              title={s.title}
              style={{
                background:
                  s.id === activeSessionId
                    ? 'var(--bg-active)'
                    : 'none',
                border:
                  s.id === activeSessionId
                    ? '1px solid var(--border-mid)'
                    : '1px solid transparent',
                borderRadius: 4,
                padding: 6,
                color:
                  s.id === activeSessionId
                    ? 'var(--amber)'
                    : 'var(--text-muted)',
                cursor: 'pointer',
                display: 'flex',
              }}
            >
              <MessageSquare size={14} />
            </button>
          ))}
        </div>
      )}
    </aside>
  );
}
