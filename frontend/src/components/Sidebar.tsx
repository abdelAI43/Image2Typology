import { useEffect, useRef, useState } from 'react';
import {
  PlusIcon, MessageSquare, ChevronLeft, ChevronRight, Search,
  MoreVertical, Pencil, Trash2, Check, X,
} from 'lucide-react';
import type { Session } from '../types';

interface Props {
  sessions: Session[];
  activeSessionId: string | null;
  onSelectSession: (id: string) => void;
  onNewSession: () => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  onRenameSession: (id: string, title: string) => void;
  onDeleteSession: (id: string) => void;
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

interface SessionRowProps {
  session: Session;
  isActive: boolean;
  onSelect: () => void;
  onRename: (title: string) => void;
  onDelete: () => void;
}

function SessionRow({ session, isActive, onSelect, onRename, onDelete }: SessionRowProps) {
  const [menuOpen, setMenuOpen]     = useState(false);
  const [renaming, setRenaming]     = useState(false);
  const [draftTitle, setDraftTitle] = useState(session.title);
  const [hovering, setHovering]     = useState(false);
  const [confirmDel, setConfirmDel] = useState(false);
  const inputRef  = useRef<HTMLInputElement>(null);
  const menuRef   = useRef<HTMLDivElement>(null);
  const kebabRef  = useRef<HTMLButtonElement>(null);

  // Focus input when entering rename mode
  useEffect(() => {
    if (renaming) {
      setDraftTitle(session.title);
      setTimeout(() => inputRef.current?.select(), 0);
    }
  }, [renaming, session.title]);

  // Close menu on outside click
  useEffect(() => {
    if (!menuOpen) return;
    function onDown(e: MouseEvent) {
      if (
        menuRef.current && !menuRef.current.contains(e.target as Node) &&
        kebabRef.current && !kebabRef.current.contains(e.target as Node)
      ) {
        setMenuOpen(false);
        setConfirmDel(false);
      }
    }
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [menuOpen]);

  function commitRename() {
    const trimmed = draftTitle.trim();
    if (trimmed && trimmed !== session.title) onRename(trimmed);
    setRenaming(false);
    setMenuOpen(false);
  }

  function cancelRename() {
    setDraftTitle(session.title);
    setRenaming(false);
  }

  const showKebab = (hovering || isActive || menuOpen) && !renaming;

  return (
    <div
      style={{ position: 'relative', marginBottom: 2 }}
      onMouseEnter={() => setHovering(true)}
      onMouseLeave={() => { setHovering(false); }}
    >
      <button
        onClick={() => { if (!renaming) onSelect(); }}
        style={{
          width: '100%',
          textAlign: 'left',
          background: isActive ? 'var(--bg-active)' : hovering ? 'var(--bg-hover)' : 'none',
          border: isActive ? '1px solid var(--border-mid)' : '1px solid transparent',
          borderRadius: 5,
          padding: '8px 10px',
          cursor: renaming ? 'default' : 'pointer',
          display: 'flex',
          alignItems: 'flex-start',
          gap: 8,
          transition: 'background 0.12s, border-color 0.12s',
          paddingRight: showKebab ? 30 : 10,
        }}
      >
        <MessageSquare
          size={12}
          color={isActive ? 'var(--amber)' : 'var(--text-muted)'}
          style={{ marginTop: renaming ? 6 : 2, flexShrink: 0 }}
        />
        <div style={{ minWidth: 0, flex: 1 }}>
          {renaming ? (
            <input
              ref={inputRef}
              value={draftTitle}
              onChange={(e) => setDraftTitle(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') { e.preventDefault(); commitRename(); }
                if (e.key === 'Escape') { e.preventDefault(); cancelRename(); }
              }}
              onBlur={commitRename}
              onClick={(e) => e.stopPropagation()}
              style={{
                background: 'var(--bg-base)',
                border: '1px solid var(--border-accent)',
                borderRadius: 3,
                color: 'var(--text-primary)',
                fontFamily: 'var(--font-mono)',
                fontSize: 11,
                width: '100%',
                padding: '2px 6px',
                outline: 'none',
                lineHeight: 1.4,
              }}
            />
          ) : (
            <>
              <div
                style={{
                  fontFamily: 'var(--font-mono)',
                  fontSize: 11,
                  fontWeight: isActive ? 500 : 400,
                  color: isActive ? 'var(--text-primary)' : 'var(--text-secondary)',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  whiteSpace: 'nowrap',
                  lineHeight: 1.4,
                }}
              >
                {session.title}
              </div>
              <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 2 }}>
                {formatDate(session.updated_at)}
              </div>
            </>
          )}
        </div>
      </button>

      {/* Kebab trigger — floats at row right edge */}
      {showKebab && (
        <button
          ref={kebabRef}
          onClick={(e) => {
            e.stopPropagation();
            setMenuOpen((o) => !o);
            setConfirmDel(false);
          }}
          title="Session options"
          style={{
            position: 'absolute',
            right: 6,
            top: '50%',
            transform: 'translateY(-50%)',
            background: menuOpen ? 'var(--bg-elevated)' : 'transparent',
            border: menuOpen ? '1px solid var(--border-mid)' : '1px solid transparent',
            borderRadius: 4,
            padding: '3px 3px',
            color: menuOpen ? 'var(--amber)' : 'var(--text-muted)',
            cursor: 'pointer',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            transition: 'color 0.12s, background 0.12s, border-color 0.12s',
            zIndex: 1,
          }}
          onMouseEnter={(e) => {
            const el = e.currentTarget;
            if (!menuOpen) {
              el.style.color = 'var(--text-secondary)';
              el.style.background = 'var(--bg-elevated)';
              el.style.borderColor = 'var(--border-subtle)';
            }
          }}
          onMouseLeave={(e) => {
            const el = e.currentTarget;
            if (!menuOpen) {
              el.style.color = 'var(--text-muted)';
              el.style.background = 'transparent';
              el.style.borderColor = 'transparent';
            }
          }}
        >
          <MoreVertical size={12} />
        </button>
      )}

      {/* Dropdown menu */}
      {menuOpen && (
        <div
          ref={menuRef}
          style={{
            position: 'absolute',
            right: 0,
            top: 'calc(100% + 2px)',
            zIndex: 100,
            background: 'var(--bg-elevated)',
            border: '1px solid var(--border-mid)',
            borderRadius: 5,
            overflow: 'hidden',
            minWidth: 130,
            boxShadow: '0 4px 16px rgba(0,0,0,0.35)',
            animation: 'menuReveal 0.12s ease both',
          }}
        >
          {!confirmDel ? (
            <>
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  setMenuOpen(false);
                  setRenaming(true);
                }}
                style={{
                  width: '100%',
                  display: 'flex',
                  alignItems: 'center',
                  gap: 7,
                  background: 'none',
                  border: 'none',
                  padding: '8px 12px',
                  color: 'var(--text-secondary)',
                  fontFamily: 'var(--font-mono)',
                  fontSize: 11,
                  cursor: 'pointer',
                  textAlign: 'left',
                  transition: 'background 0.1s, color 0.1s',
                }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.background = 'var(--bg-hover)';
                  e.currentTarget.style.color = 'var(--text-primary)';
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.background = 'none';
                  e.currentTarget.style.color = 'var(--text-secondary)';
                }}
              >
                <Pencil size={11} />
                Rename
              </button>
              <div style={{ height: '1px', background: 'var(--border-subtle)', margin: '0 8px' }} />
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  setConfirmDel(true);
                }}
                style={{
                  width: '100%',
                  display: 'flex',
                  alignItems: 'center',
                  gap: 7,
                  background: 'none',
                  border: 'none',
                  padding: '8px 12px',
                  color: 'var(--status-error)',
                  fontFamily: 'var(--font-mono)',
                  fontSize: 11,
                  cursor: 'pointer',
                  textAlign: 'left',
                  transition: 'background 0.1s',
                }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.background = 'rgba(224,92,92,0.10)';
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.background = 'none';
                }}
              >
                <Trash2 size={11} />
                Delete
              </button>
            </>
          ) : (
            /* Confirm-delete row */
            <div
              style={{
                padding: '8px 10px',
                display: 'flex',
                alignItems: 'center',
                gap: 6,
                fontFamily: 'var(--font-mono)',
                fontSize: 10,
                color: 'var(--text-secondary)',
              }}
            >
              <span style={{ flex: 1, color: 'var(--status-error)' }}>Delete?</span>
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  setMenuOpen(false);
                  setConfirmDel(false);
                  onDelete();
                }}
                title="Confirm delete"
                style={{
                  background: 'rgba(224,92,92,0.15)',
                  border: '1px solid rgba(224,92,92,0.35)',
                  borderRadius: 3,
                  padding: '3px 6px',
                  color: 'var(--status-error)',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                }}
              >
                <Check size={10} />
              </button>
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  setConfirmDel(false);
                }}
                title="Cancel"
                style={{
                  background: 'var(--bg-surface)',
                  border: '1px solid var(--border-subtle)',
                  borderRadius: 3,
                  padding: '3px 6px',
                  color: 'var(--text-muted)',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                }}
              >
                <X size={10} />
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function Sidebar({
  sessions,
  activeSessionId,
  onSelectSession,
  onNewSession,
  collapsed,
  onToggleCollapse,
  onRenameSession,
  onDeleteSession,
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
            transition: 'border-color 0.12s, color 0.12s',
          }}
          onMouseEnter={(e) => {
            e.currentTarget.style.borderColor = 'var(--border-mid)';
            e.currentTarget.style.color = 'var(--text-secondary)';
          }}
          onMouseLeave={(e) => {
            e.currentTarget.style.borderColor = 'var(--border-subtle)';
            e.currentTarget.style.color = 'var(--text-muted)';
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
                transition: 'border-color 0.12s',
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
            {filtered.map((s) => (
              <SessionRow
                key={s.id}
                session={s}
                isActive={s.id === activeSessionId}
                onSelect={() => onSelectSession(s.id)}
                onRename={(title) => onRenameSession(s.id, title)}
                onDelete={() => onDeleteSession(s.id)}
              />
            ))}
          </div>
        </>
      )}

      {/* Collapsed: just icon buttons — kebab hidden as specified */}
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
              transition: 'background 0.12s',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'rgba(255,175,60,0.22)'; }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'var(--amber-dim)'; }}
          >
            <PlusIcon size={14} />
          </button>
          {sessions.slice(0, 8).map((s) => (
            <button
              key={s.id}
              onClick={() => onSelectSession(s.id)}
              title={s.title}
              style={{
                background: s.id === activeSessionId ? 'var(--bg-active)' : 'none',
                border: s.id === activeSessionId ? '1px solid var(--border-mid)' : '1px solid transparent',
                borderRadius: 4,
                padding: 6,
                color: s.id === activeSessionId ? 'var(--amber)' : 'var(--text-muted)',
                cursor: 'pointer',
                display: 'flex',
                transition: 'background 0.12s, color 0.12s',
              }}
              onMouseEnter={(e) => {
                if (s.id !== activeSessionId) {
                  e.currentTarget.style.color = 'var(--text-secondary)';
                  e.currentTarget.style.background = 'var(--bg-hover)';
                }
              }}
              onMouseLeave={(e) => {
                if (s.id !== activeSessionId) {
                  e.currentTarget.style.color = 'var(--text-muted)';
                  e.currentTarget.style.background = 'none';
                }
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
