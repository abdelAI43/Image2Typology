import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Send, Paperclip, Boxes, Cuboid } from 'lucide-react';
import Sidebar from './components/Sidebar';
import MessageBubble from './components/MessageBubble';
import Stage3D from './components/Stage3D';
import FloorEditorModal from './components/FloorEditorModal';
import {
  getSessions, createSession, getMessages, getArtifacts,
  sendChatMessage, classifyTypology, fileUrl,
  renameSession, deleteSession, forkArtifact,
} from './services/api';
import type { Session, Message, Artifact, ArtifactAction } from './types';

let _localSeq = 0;
function mkMsg(session_id: string, role: Message['role'], content: string, extra: Partial<Message> = {}): Message {
  return {
    id: `local-${Date.now()}-${_localSeq++}`,
    session_id, role, content,
    tool_name: null, tool_args: null, artifact_id: null,
    created_at: new Date().toISOString(),
    ...extra,
  };
}

interface LiveTool { name: string; status: 'running' | 'done'; artifact: Artifact | null; }

export default function App() {
  const [sessions, setSessions]           = useState<Session[]>([]);
  const [activeId, setActiveId]           = useState<string | null>(null);
  const [messages, setMessages]           = useState<Message[]>([]);
  const [view3d, setView3d]               = useState<Artifact | null>(null);
  const [input, setInput]                 = useState('');
  const [streaming, setStreaming]         = useState(false);
  const [liveTokens, setLiveTokens]       = useState('');
  const [liveTools, setLiveTools]         = useState<LiveTool[]>([]);
  const [collapsed, setCollapsed]         = useState(false);
  const [floorEditorMesh, setFloorEditorMesh] = useState<Artifact | null>(null);

  const scrollRef = useRef<HTMLDivElement>(null);
  const fileRef   = useRef<HTMLInputElement>(null);
  const activeIdRef = useRef<string | null>(null);
  activeIdRef.current = activeId;

  // ── load sessions on mount ──
  useEffect(() => {
    getSessions()
      .then((ss) => {
        setSessions(ss);
        if (ss.length && !activeIdRef.current) void selectSession(ss[0].id);
      })
      .catch(() => { /* backend offline → empty state */ });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ── auto-scroll on new content ──
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [messages, liveTokens, liveTools, streaming]);

  const hydrate = (msgs: Message[], arts: Artifact[]): Message[] => {
    const byId = Object.fromEntries(arts.map((a) => [a.id, a]));
    return msgs.map((m) => ({ ...m, artifact: m.artifact_id ? byId[m.artifact_id] : undefined }));
  };

  const isViewable3d = (a: Artifact): boolean => {
    const fp = (a.file_path || '').toLowerCase();
    return (a.type === 'model3d' || a.type === 'mesh') && (fp.endsWith('.glb') || fp.endsWith('.gltf'));
  };

  const latest3d = (arts: Artifact[]): Artifact | null => {
    for (let i = arts.length - 1; i >= 0; i--) {
      if (isViewable3d(arts[i])) return arts[i];
    }
    return null;
  };

  const selectSession = useCallback(async (id: string) => {
    setActiveId(id);
    const [msgs, arts] = await Promise.all([getMessages(id), getArtifacts(id)]);
    setMessages(hydrate(msgs, arts));
    setView3d(latest3d(arts));
  }, []);

  const newSession = useCallback(async () => {
    const s = await createSession('New analysis');
    setSessions((prev) => [s, ...prev]);
    setActiveId(s.id);
    setMessages([]); setView3d(null);
  }, []);

  // ── send one turn ──
  const send = useCallback(async (text: string) => {
    if (!text.trim() || streaming) return;

    let sid = activeIdRef.current;
    if (!sid) {
      const s = await createSession(text.slice(0, 40) || 'New analysis');
      setSessions((prev) => [s, ...prev]);
      setActiveId(s.id);
      sid = s.id;
    }

    setMessages((prev) => [...prev, mkMsg(sid!, 'user', text)]);
    setInput('');
    setStreaming(true);
    setLiveTokens('');
    setLiveTools([]);

    try {
      await sendChatMessage(sid, text, (ev) => {
        if (ev.type === 'token') {
          setLiveTokens((t) => t + ev.content);
        } else if (ev.type === 'tool_start') {
          setLiveTools((ts) => [...ts, { name: ev.tool_name, status: 'running', artifact: null }]);
        } else if (ev.type === 'tool_result') {
          setLiveTools((ts) =>
            ts.map((t) => (t.name === ev.tool_name && t.status === 'running')
              ? { ...t, status: 'done', artifact: ev.artifact } : t));
          if (isViewable3d(ev.artifact)) setView3d(ev.artifact);
        } else if (ev.type === 'error') {
          setLiveTokens((t) => `${t}\n⚠ ${ev.message}`);
        }
      });
    } catch (e) {
      setLiveTokens((t) => `${t}\n⚠ ${e instanceof Error ? e.message : 'stream failed'}`);
    } finally {
      setStreaming(false);
      setLiveTokens('');
      setLiveTools([]);
      if (sid) await selectSession(sid);   // reconcile with persisted server state
    }
  }, [streaming, selectSession]);

  // ── session management ──
  const onRenameSession = useCallback(async (id: string, title: string) => {
    try {
      const updated = await renameSession(id, title);
      setSessions((prev) => prev.map((s) => s.id === id ? updated : s));
    } catch {
      /* silent — rename is low-stakes */
    }
  }, []);

  const onDeleteSession = useCallback(async (id: string) => {
    try {
      await deleteSession(id);
      setSessions((prev) => {
        const next = prev.filter((s) => s.id !== id);
        if (activeIdRef.current === id) {
          if (next.length) {
            void selectSession(next[0].id);
          } else {
            setActiveId(null);
            setMessages([]);
            setView3d(null);
          }
        }
        return next;
      });
    } catch {
      /* silent */
    }
  }, [selectSession]);

  // ── artifact actions (human-in-the-loop) ──
  const onArtifactAction = useCallback((action: ArtifactAction, artifact: Artifact) => {
    if (action === 'confirm')         void send('Confirmed — continue to the next step.');
    else if (action === 'regenerate') void send(`Regenerate the ${artifact.type} step.`);
    else if (action === 'edit') {
      const instr = window.prompt('Describe the change to the plan:');
      if (instr) void send(`Edit the current plan: ${instr}`);
    } else if (action === 'fork') {
      const sid = activeIdRef.current;
      if (!sid) return;
      const label = window.prompt('Branch label for this fork (e.g. "wider-salon"):');
      if (!label) return;
      forkArtifact(sid, artifact.id, label, '')
        .then(() => selectSession(sid))
        .catch((err: unknown) => {
          const axiosDetail =
            err != null &&
            typeof err === 'object' &&
            'response' in err
              ? (err as { response?: { data?: { detail?: unknown } } }).response?.data?.detail
              : undefined;
          window.alert(
            axiosDetail != null
              ? String(axiosDetail)
              : 'Fork failed — only plan2d and cad_image artifacts can be forked.'
          );
        });
    }
  }, [send, selectSession]);

  // ── floor editor ──
  const onFloorEditor = useCallback((artifact: Artifact) => {
    setFloorEditorMesh(artifact);
  }, []);

  const onFloorEditorSaved = useCallback(async (footprint: Artifact, summary: string) => {
    setFloorEditorMesh(null);
    const sid = activeIdRef.current;
    if (sid) {
      await selectSession(sid);
      setMessages((prev) => [
        ...prev,
        mkMsg(sid, 'assistant', summary, { artifact_id: footprint.id, artifact: footprint }),
      ]);
    }
  }, [selectSession]);

  // ── image upload → classify (creates image + typology artifacts) ──
  const onPickImage = useCallback(async (file: File) => {
    let sid = activeIdRef.current;
    if (!sid) {
      const s = await createSession('Image analysis');
      setSessions((prev) => [s, ...prev]);
      setActiveId(s.id);
      sid = s.id;
    }
    setMessages((prev) => [...prev, mkMsg(sid!, 'user', `Uploaded image: ${file.name}`)]);
    setStreaming(true);
    try {
      await classifyTypology(sid, file);
    } catch (e) {
      setLiveTokens(`⚠ ${e instanceof Error ? e.message : 'upload failed'}`);
    } finally {
      setStreaming(false);
      if (sid) await selectSession(sid);
    }
  }, [selectSession]);

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeId) ?? null,
    [sessions, activeId],
  );

  const model3dUrl = view3d?.file_path ? fileUrl(view3d.file_path) : null;
  const hasContent = messages.length > 0 || streaming;

  // synthesized live messages during streaming
  const liveMessages: Message[] = streaming
    ? [
        ...liveTools
          .filter((t) => t.artifact)
          .map((t) => mkMsg(activeId ?? '', 'tool', '', { tool_name: t.name, artifact: t.artifact! })),
        ...(liveTokens
          ? [mkMsg(activeId ?? '', 'assistant', liveTokens)]
          : liveTools.some((t) => t.status === 'running')
            ? [mkMsg(activeId ?? '', 'assistant', `Running ${liveTools[liveTools.length - 1].name}…`)]
            : []),
      ]
    : [];

  return (
    <>
      <Sidebar
        sessions={sessions}
        activeSessionId={activeId}
        onSelectSession={(id) => void selectSession(id)}
        onNewSession={() => void newSession()}
        collapsed={collapsed}
        onToggleCollapse={() => setCollapsed((c) => !c)}
        onRenameSession={(id, title) => void onRenameSession(id, title)}
        onDeleteSession={(id) => void onDeleteSession(id)}
      />

      {/* ── Chat column ── */}
      <main style={{ flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0, background: 'var(--bg-base)' }}>
        {/* header */}
        <header
          style={{
            height: 52, flexShrink: 0, borderBottom: '1px solid var(--border-subtle)',
            display: 'flex', alignItems: 'center', gap: 10, padding: '0 18px', background: 'var(--bg-surface)',
          }}
        >
          <Cuboid size={16} color="var(--amber)" />
          <div style={{ display: 'flex', flexDirection: 'column' }}>
            <span style={{ fontFamily: 'var(--font-display)', fontSize: 13, fontWeight: 600, letterSpacing: '0.04em', color: 'var(--text-primary)' }}>
              {activeSession?.title ?? 'From Image to Typology'}
            </span>
            <span style={{ fontSize: 9, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)', letterSpacing: '0.1em', textTransform: 'uppercase' }}>
              {streaming ? 'Running pipeline…' : 'Graph-RAG typology pipeline'}
            </span>
          </div>
          <span style={{
            marginLeft: 'auto', width: 8, height: 8, borderRadius: '50%',
            background: streaming ? 'var(--status-active)' : 'var(--status-done)',
          }} className={streaming ? 'animate-pulse-amber' : undefined} />
        </header>

        {/* messages */}
        <div ref={scrollRef} className="blueprint-bg" style={{ flex: 1, overflowY: 'auto', padding: '20px 18px' }}>
          <div style={{ maxWidth: 760, margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 14 }}>
            {!hasContent && (
              <div style={{ textAlign: 'center', padding: '60px 20px', color: 'var(--text-muted)' }}>
                <Boxes size={32} strokeWidth={1.1} style={{ marginBottom: 14, color: 'var(--amber)' }} />
                <h2 style={{ fontFamily: 'var(--font-serif)', fontSize: 22, color: 'var(--text-secondary)', fontWeight: 400, marginBottom: 8 }}>
                  Describe a building, or give footprint dimensions
                </h2>
                <p style={{ fontFamily: 'var(--font-mono)', fontSize: 11, lineHeight: 1.8 }}>
                  e.g. “generate a Haussmannian apartment building” · “footprint 12 x 10 m”<br />
                  The pipeline classifies the typology, retrieves a theory-grounded graph,<br />
                  solves a habitable layout, and renders a CAD plan + 3D model.
                </p>
              </div>
            )}
            {messages.map((m) => (
              <MessageBubble
                key={m.id}
                message={m}
                onArtifactAction={onArtifactAction}
                onFloorEditor={onFloorEditor}
              />
            ))}
            {liveMessages.map((m, i) => (
              <MessageBubble
                key={`live-${i}`}
                message={m}
                streaming={m.role === 'assistant'}
                onArtifactAction={onArtifactAction}
                onFloorEditor={onFloorEditor}
              />
            ))}
          </div>
        </div>

        {/* input */}
        <div style={{ flexShrink: 0, borderTop: '1px solid var(--border-subtle)', padding: '12px 18px', background: 'var(--bg-surface)' }}>
          <div style={{ maxWidth: 760, margin: '0 auto', display: 'flex', alignItems: 'flex-end', gap: 8 }}>
            <input
              ref={fileRef} type="file" accept="image/*" style={{ display: 'none' }}
              onChange={(e) => { const f = e.target.files?.[0]; if (f) void onPickImage(f); e.currentTarget.value = ''; }}
            />
            <button
              onClick={() => fileRef.current?.click()}
              title="Upload a building image"
              disabled={streaming}
              style={{
                background: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)', borderRadius: 6,
                padding: 9, color: 'var(--text-secondary)', cursor: streaming ? 'not-allowed' : 'pointer', display: 'flex', flexShrink: 0,
              }}
            >
              <Paperclip size={15} />
            </button>
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void send(input); } }}
              placeholder="Message the pipeline…"
              rows={1}
              disabled={streaming}
              style={{
                flex: 1, resize: 'none', background: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)',
                borderRadius: 6, padding: '10px 12px', color: 'var(--text-primary)', fontFamily: 'var(--font-mono)',
                fontSize: 12, lineHeight: 1.5, maxHeight: 120, outline: 'none',
              }}
            />
            <button
              onClick={() => void send(input)}
              disabled={streaming || !input.trim()}
              style={{
                background: input.trim() && !streaming ? 'var(--amber)' : 'var(--bg-elevated)',
                border: '1px solid var(--border-accent)', borderRadius: 6, padding: '9px 12px',
                color: input.trim() && !streaming ? '#0d1117' : 'var(--text-muted)',
                cursor: input.trim() && !streaming ? 'pointer' : 'not-allowed', display: 'flex', flexShrink: 0,
              }}
            >
              <Send size={15} />
            </button>
          </div>
        </div>
      </main>

      {/* ── Right panel: 3D viewer ── */}
      <aside
        style={{
          width: 400, minWidth: 400, flexShrink: 0, borderLeft: '1px solid var(--border-subtle)',
          background: 'var(--bg-surface)', display: 'flex', flexDirection: 'column',
        }}
      >
        <div style={{
          height: 52, flexShrink: 0, borderBottom: '1px solid var(--border-subtle)',
          display: 'flex', alignItems: 'center', gap: 8, padding: '0 16px',
        }}>
          <Cuboid size={14} color="var(--amber)" />
          <span style={{ fontFamily: 'var(--font-display)', fontSize: 11, fontWeight: 600, letterSpacing: '0.1em', textTransform: 'uppercase', color: 'var(--text-secondary)' }}>
            3D Model
          </span>
          {view3d?.payload_json?.kind != null && (
            <span style={{ marginLeft: 'auto', fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text-muted)' }}>
              {String(view3d.payload_json.kind)} · {String(view3d.payload_json.cell_count ?? '')} cells
            </span>
          )}
        </div>
        <div style={{ flex: 1, minHeight: 0 }}>
          <Stage3D url={model3dUrl} />
        </div>
      </aside>

      {/* ── Floor Editor Modal ── */}
      {floorEditorMesh && activeId && (
        <FloorEditorModal
          sessionId={activeId}
          meshArtifact={floorEditorMesh}
          onClose={() => setFloorEditorMesh(null)}
          onSaved={(footprint, summary) => void onFloorEditorSaved(footprint, summary)}
        />
      )}
    </>
  );
}
