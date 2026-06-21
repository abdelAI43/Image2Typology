import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Send, Paperclip, Boxes, Cuboid, Loader2, Check, Image as ImageIcon, Box, ChevronDown } from 'lucide-react';
import Sidebar from './components/Sidebar';
import MessageBubble from './components/MessageBubble';
import Stage3D from './components/Stage3D';
import FloorEditorModal from './components/FloorEditorModal';
import AssetLibrary from './components/AssetLibrary';
import Lightbox from './components/Lightbox';
import {
  getSessions, createSession, getMessages, getArtifacts,
  sendChatMessage, classifyTypology, uploadMesh, fileUrl,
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

// Aside width clamp
const ASIDE_MIN = 320;
const ASIDE_MAX = 820;
const ASIDE_DEFAULT = 420;

type ViewerTab = 'mesh' | 'cad' | 'layout';

export default function App() {
  const [sessions, setSessions]           = useState<Session[]>([]);
  const [activeId, setActiveId]           = useState<string | null>(null);
  const [messages, setMessages]           = useState<Message[]>([]);
  const [artifacts, setArtifacts]         = useState<Artifact[]>([]);
  const [input, setInput]                 = useState('');
  const [streaming, setStreaming]         = useState(false);
  const [liveTokens, setLiveTokens]       = useState('');
  const [liveTools, setLiveTools]         = useState<LiveTool[]>([]);
  const [collapsed, setCollapsed]         = useState(false);
  const [floorEditorMesh, setFloorEditorMesh] = useState<Artifact | null>(null);

  const [attachments, setAttachments]     = useState<{ name: string; status: 'uploading' | 'done' }[]>([]);
  const [dragOver, setDragOver]           = useState(false);

  // Resizable aside
  const [asideWidth, setAsideWidth]       = useState(ASIDE_DEFAULT);
  const [dragging, setDragging]           = useState(false);
  const dragStartX                        = useRef(0);
  const dragStartW                        = useRef(ASIDE_DEFAULT);

  // Viewer tabs
  const [viewerTab, setViewerTab]         = useState<ViewerTab>('mesh');

  // Lightbox for CAD plan in viewer
  const [cadLightbox, setCadLightbox]     = useState(false);

  // Paperclip popover
  const [clipMenuOpen, setClipMenuOpen]   = useState(false);
  const clipMenuRef                       = useRef<HTMLDivElement>(null);
  const clipBtnRef                        = useRef<HTMLButtonElement>(null);

  // Asset library modal
  const [assetLibOpen, setAssetLibOpen]   = useState(false);

  const scrollRef   = useRef<HTMLDivElement>(null);
  const fileRef     = useRef<HTMLInputElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const activeIdRef = useRef<string | null>(null);
  activeIdRef.current = activeId;

  // ── auto-grow textarea ──
  const TEXTAREA_MAX_PX = 200;
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, TEXTAREA_MAX_PX) + 'px';
  }, [input]);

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

  // ── close clip menu on outside click ──
  useEffect(() => {
    if (!clipMenuOpen) return;
    function onDown(e: MouseEvent) {
      if (
        clipMenuRef.current && !clipMenuRef.current.contains(e.target as Node) &&
        clipBtnRef.current && !clipBtnRef.current.contains(e.target as Node)
      ) {
        setClipMenuOpen(false);
      }
    }
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [clipMenuOpen]);

  // ── resizable divider mouse handlers ──
  const onDividerMouseDown = useCallback((e: React.MouseEvent) => {
    e.preventDefault();
    dragStartX.current = e.clientX;
    dragStartW.current = asideWidth;
    setDragging(true);
  }, [asideWidth]);

  useEffect(() => {
    if (!dragging) return;
    const onMove = (e: MouseEvent) => {
      const delta = dragStartX.current - e.clientX;
      const newW = Math.max(ASIDE_MIN, Math.min(ASIDE_MAX, dragStartW.current + delta));
      setAsideWidth(newW);
    };
    const onUp = () => setDragging(false);
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    return () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
  }, [dragging]);

  const hydrate = (msgs: Message[], arts: Artifact[]): Message[] => {
    const byId = Object.fromEntries(arts.map((a) => [a.id, a]));
    return msgs.map((m) => ({ ...m, artifact: m.artifact_id ? byId[m.artifact_id] : undefined }));
  };

  const isGlb = (fp: string | null | undefined) => {
    const s = (fp || '').toLowerCase();
    return s.endsWith('.glb') || s.endsWith('.gltf');
  };

  const latestMesh = useMemo<Artifact | null>(() => {
    for (let i = artifacts.length - 1; i >= 0; i--) {
      const a = artifacts[i];
      if (a.type === 'mesh' && isGlb(a.file_path)) return a;
    }
    return null;
  }, [artifacts]);

  const latestModel3d = useMemo<Artifact | null>(() => {
    for (let i = artifacts.length - 1; i >= 0; i--) {
      const a = artifacts[i];
      if (a.type === 'model3d' && isGlb(a.file_path)) return a;
    }
    return null;
  }, [artifacts]);

  const latestCad = useMemo<Artifact | null>(() => {
    for (let i = artifacts.length - 1; i >= 0; i--) {
      const a = artifacts[i];
      if (a.type === 'cad_image' && a.file_path) return a;
    }
    return null;
  }, [artifacts]);

  const selectSession = useCallback(async (id: string) => {
    setActiveId(id);
    const [msgs, arts] = await Promise.all([getMessages(id), getArtifacts(id)]);
    setArtifacts(arts);
    setMessages(hydrate(msgs, arts));
  }, []);

  const newSession = useCallback(async () => {
    const s = await createSession('New analysis');
    setSessions((prev) => [s, ...prev]);
    setActiveId(s.id);
    setMessages([]); setArtifacts([]);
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
          // Auto-switch viewer tab based on the arriving artifact type
          if (ev.artifact.type === 'mesh' && isGlb(ev.artifact.file_path)) setViewerTab('mesh');
          else if (ev.artifact.type === 'cad_image') setViewerTab('cad');
          else if (ev.artifact.type === 'model3d' && isGlb(ev.artifact.file_path)) setViewerTab('layout');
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
      if (sid) await selectSession(sid);
    }
  }, [streaming, selectSession]);

  // ── session management ──
  const onRenameSession = useCallback(async (id: string, title: string) => {
    try {
      const updated = await renameSession(id, title);
      setSessions((prev) => prev.map((s) => s.id === id ? updated : s));
    } catch {
      /* silent */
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
            setArtifacts([]);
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

  // ── image upload → classify ──
  const onPickImage = useCallback(async (file: File) => {
    let sid = activeIdRef.current;
    if (!sid) {
      const s = await createSession('Image analysis');
      setSessions((prev) => [s, ...prev]);
      setActiveId(s.id);
      sid = s.id;
    }
    setMessages((prev) => [...prev, mkMsg(sid!, 'user', `Uploaded image: ${file.name}`)]);
    setAttachments((prev) => [...prev, { name: file.name, status: 'uploading' }]);
    setStreaming(true);
    try {
      await classifyTypology(sid, file);
      setAttachments((prev) => prev.map((a) => a.name === file.name ? { ...a, status: 'done' } : a));
      setTimeout(() => setAttachments((prev) => prev.filter((a) => a.name !== file.name)), 1500);
    } catch (e) {
      const errMsg = `⚠ Upload failed: ${e instanceof Error ? e.message : 'unknown error'}`;
      setMessages((prev) => [...prev, mkMsg(sid!, 'assistant', errMsg)]);
      setAttachments((prev) => prev.filter((a) => a.name !== file.name));
    } finally {
      setStreaming(false);
      if (sid) await selectSession(sid);
    }
  }, [selectSession]);

  // ── mesh upload ──
  const onPickMesh = useCallback(async (file: File) => {
    let sid = activeIdRef.current;
    if (!sid) {
      const s = await createSession('Mesh analysis');
      setSessions((prev) => [s, ...prev]);
      setActiveId(s.id);
      sid = s.id;
    }
    setMessages((prev) => [...prev, mkMsg(sid!, 'user', `Uploaded mesh: ${file.name}`)]);
    setAttachments((prev) => [...prev, { name: file.name, status: 'uploading' }]);
    setStreaming(true);
    try {
      await uploadMesh(sid, file);
      setAttachments((prev) => prev.map((a) => a.name === file.name ? { ...a, status: 'done' } : a));
      setTimeout(() => setAttachments((prev) => prev.filter((a) => a.name !== file.name)), 1500);
    } catch (e) {
      const errMsg = `⚠ Mesh upload failed: ${e instanceof Error ? e.message : 'unknown error'}`;
      setMessages((prev) => [...prev, mkMsg(sid!, 'assistant', errMsg)]);
      setAttachments((prev) => prev.filter((a) => a.name !== file.name));
    } finally {
      setStreaming(false);
      if (sid) await selectSession(sid);
    }
  }, [selectSession]);

  // ── file routing helper ──
  const MESH_EXTS = new Set(['.glb', '.gltf', '.obj', '.stl', '.fbx', '.ply']);
  const routeFile = useCallback((file: File) => {
    if (file.type.startsWith('image/')) {
      void onPickImage(file);
    } else {
      const ext = '.' + file.name.split('.').pop()?.toLowerCase();
      if (MESH_EXTS.has(ext)) {
        void onPickMesh(file);
      }
    }
  }, [onPickImage, onPickMesh]);

  // ── drag-and-drop ──
  const onDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(true);
  }, []);

  const onDragLeave = useCallback((e: React.DragEvent) => {
    if (!e.currentTarget.contains(e.relatedTarget as Node)) {
      setDragOver(false);
    }
  }, []);

  const onDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    const files = Array.from(e.dataTransfer.files);
    files.forEach(routeFile);
  }, [routeFile]);

  // ── paste image into chat ──
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      if (!activeIdRef.current) return; // only when a session is active
      const items = e.clipboardData?.items;
      if (!items) return;
      for (const item of Array.from(items)) {
        if (item.type.startsWith('image/')) {
          const file = item.getAsFile();
          if (file) {
            e.preventDefault();
            void onPickImage(file);
            return;
          }
        }
      }
    };
    window.addEventListener('paste', onPaste);
    return () => window.removeEventListener('paste', onPaste);
  }, [onPickImage]);

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeId) ?? null,
    [sessions, activeId],
  );

  const meshUrl    = latestMesh?.file_path    ? fileUrl(latestMesh.file_path)    : null;
  const layoutUrl  = latestModel3d?.file_path ? fileUrl(latestModel3d.file_path) : null;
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
      <main
        style={{ flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0, background: 'var(--bg-base)', position: 'relative' }}
        onDragOver={onDragOver}
        onDragLeave={onDragLeave}
        onDrop={onDrop}
      >
        {/* Drag-over overlay */}
        {dragOver && (
          <div style={{
            position: 'absolute', inset: 0, zIndex: 50,
            border: '2px dashed var(--amber)',
            borderRadius: 4,
            background: 'var(--amber-glow)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            pointerEvents: 'none',
          }}>
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: 13, color: 'var(--amber)', letterSpacing: '0.06em' }}>
              Drop image or 3D mesh
            </span>
          </div>
        )}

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
                  e.g. "generate a Haussmannian apartment building" · "footprint 12 x 10 m"<br />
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
          <div style={{ maxWidth: 760, margin: '0 auto' }}>
            {/* Attachment chips */}
            {attachments.length > 0 && (
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8 }}>
                {attachments.map((a) => (
                  <div
                    key={a.name}
                    style={{
                      display: 'flex', alignItems: 'center', gap: 5,
                      background: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)',
                      borderRadius: 4, padding: '3px 8px',
                      fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text-secondary)',
                    }}
                  >
                    {a.status === 'uploading'
                      ? <Loader2 size={10} style={{ animation: 'spin-slow 1s linear infinite' }} />
                      : <Check size={10} color="var(--status-done)" />}
                    <span style={{ maxWidth: 160, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {a.name}
                    </span>
                  </div>
                ))}
              </div>
            )}
            <div style={{ display: 'flex', alignItems: 'flex-end', gap: 8 }}>
              {/* Hidden file input */}
              <input
                ref={fileRef} type="file"
                accept="image/*,.glb,.gltf,.obj,.stl,.fbx,.ply"
                style={{ display: 'none' }}
                onChange={(e) => { const f = e.target.files?.[0]; if (f) routeFile(f); e.currentTarget.value = ''; }}
              />

              {/* Paperclip — popover menu */}
              <div style={{ position: 'relative', flexShrink: 0 }}>
                <button
                  ref={clipBtnRef}
                  onClick={() => setClipMenuOpen((o) => !o)}
                  title="Attach file or choose from library"
                  disabled={streaming}
                  style={{
                    background: clipMenuOpen ? 'var(--bg-active)' : 'var(--bg-elevated)',
                    border: `1px solid ${clipMenuOpen ? 'var(--border-accent)' : 'var(--border-subtle)'}`,
                    borderRadius: 6,
                    padding: 9,
                    color: clipMenuOpen ? 'var(--amber)' : 'var(--text-secondary)',
                    cursor: streaming ? 'not-allowed' : 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: 3,
                    transition: 'background 0.12s, border-color 0.12s, color 0.12s',
                  }}
                >
                  <Paperclip size={15} />
                  <ChevronDown size={10} />
                </button>

                {clipMenuOpen && (
                  <div
                    ref={clipMenuRef}
                    style={{
                      position: 'absolute',
                      bottom: 'calc(100% + 6px)',
                      left: 0,
                      background: 'var(--bg-elevated)',
                      border: '1px solid var(--border-mid)',
                      borderRadius: 6,
                      overflow: 'hidden',
                      minWidth: 190,
                      boxShadow: '0 4px 20px rgba(0,0,0,0.4)',
                      animation: 'menuReveal 0.12s ease both',
                      zIndex: 200,
                    }}
                  >
                    {/* Upload from computer */}
                    <button
                      onClick={() => {
                        setClipMenuOpen(false);
                        fileRef.current?.click();
                      }}
                      style={{
                        width: '100%',
                        display: 'flex',
                        alignItems: 'center',
                        gap: 8,
                        background: 'none',
                        border: 'none',
                        padding: '9px 12px',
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
                      <Box size={12} />
                      Upload from computer
                    </button>

                    <div style={{ height: 1, background: 'var(--border-subtle)', margin: '0 8px' }} />

                    {/* Choose from library */}
                    <button
                      onClick={() => {
                        setClipMenuOpen(false);
                        // Ensure we have a session
                        if (!activeIdRef.current) {
                          createSession('Asset import').then((s) => {
                            setSessions((prev) => [s, ...prev]);
                            setActiveId(s.id);
                            setAssetLibOpen(true);
                          }).catch(() => {});
                        } else {
                          setAssetLibOpen(true);
                        }
                      }}
                      style={{
                        width: '100%',
                        display: 'flex',
                        alignItems: 'center',
                        gap: 8,
                        background: 'none',
                        border: 'none',
                        padding: '9px 12px',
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
                      <ImageIcon size={12} />
                      Choose from library
                    </button>
                  </div>
                )}
              </div>

              <textarea
                ref={textareaRef}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void send(input); } }}
                placeholder="Message the pipeline…"
                rows={1}
                disabled={streaming}
                style={{
                  flex: 1, resize: 'none', background: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)',
                  borderRadius: 6, padding: '10px 12px', color: 'var(--text-primary)', fontFamily: 'var(--font-mono)',
                  fontSize: 12, lineHeight: 1.5, outline: 'none', overflowY: 'auto',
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
        </div>
      </main>

      {/* ── Resizable divider handle ── */}
      <div
        onMouseDown={onDividerMouseDown}
        style={{
          width: 6,
          flexShrink: 0,
          cursor: 'col-resize',
          background: dragging ? 'var(--border-accent)' : 'transparent',
          borderLeft: `1px solid ${dragging ? 'var(--amber)' : 'var(--border-subtle)'}`,
          transition: 'background 0.12s, border-color 0.12s',
          position: 'relative',
          zIndex: 10,
        }}
        onMouseEnter={(e) => {
          if (!dragging) {
            e.currentTarget.style.background = 'var(--amber-glow)';
            e.currentTarget.style.borderLeftColor = 'var(--amber)';
          }
        }}
        onMouseLeave={(e) => {
          if (!dragging) {
            e.currentTarget.style.background = 'transparent';
            e.currentTarget.style.borderLeftColor = 'var(--border-subtle)';
          }
        }}
      />

      {/* ── Right panel: tabbed 3D / CAD viewer ── */}
      <aside
        style={{
          width: asideWidth,
          minWidth: asideWidth,
          flexShrink: 0,
          background: 'var(--bg-surface)',
          display: 'flex',
          flexDirection: 'column',
        }}
      >
        {/* Tab header */}
        <div style={{
          height: 52, flexShrink: 0, borderBottom: '1px solid var(--border-subtle)',
          display: 'flex', alignItems: 'center', gap: 0, padding: '0 0 0 4px',
        }}>
          {/* Mesh tab */}
          {(['mesh', 'cad', 'layout'] as const).map((tab) => {
            const labels: Record<typeof tab, string> = { mesh: 'Mesh', cad: 'CAD Plan', layout: '3D Layout' };
            const icons: Record<typeof tab, ReactNode> = {
              mesh: <Cuboid size={13} />,
              cad: <Box size={13} />,
              layout: <Boxes size={13} />,
            };
            const dots: Record<typeof tab, boolean> = {
              mesh: !!latestMesh,
              cad: !!latestCad,
              layout: !!latestModel3d,
            };
            return (
              <button
                key={tab}
                onClick={() => setViewerTab(tab)}
                style={{
                  display: 'flex', alignItems: 'center', gap: 6, padding: '0 12px',
                  height: '100%',
                  background: 'none', border: 'none', cursor: 'pointer',
                  borderBottom: viewerTab === tab ? '2px solid var(--amber)' : '2px solid transparent',
                  color: viewerTab === tab ? 'var(--amber)' : 'var(--text-muted)',
                  fontFamily: 'var(--font-display)', fontSize: 11, fontWeight: 600,
                  letterSpacing: '0.08em', textTransform: 'uppercase',
                  transition: 'color 0.12s, border-color 0.12s',
                }}
              >
                {icons[tab]}
                {labels[tab]}
                {dots[tab] && (
                  <span style={{ width: 6, height: 6, borderRadius: '50%', background: 'var(--status-done)', marginLeft: 2 }} />
                )}
              </button>
            );
          })}

          {/* Info / cell count for layout tab */}
          {viewerTab === 'layout' && latestModel3d?.payload_json?.kind != null && (
            <span style={{ marginLeft: 'auto', marginRight: 12, fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text-muted)' }}>
              {String(latestModel3d.payload_json.kind)} · {String(latestModel3d.payload_json.cell_count ?? '')} cells
            </span>
          )}
        </div>

        {/* Tab content */}
        <div style={{ flex: 1, minHeight: 0, position: 'relative' }}>
          {/* Mesh tab — kept mounted, visibility toggled */}
          <div style={{ position: 'absolute', inset: 0, visibility: viewerTab === 'mesh' ? 'visible' : 'hidden' }}>
            {meshUrl ? (
              <Stage3D url={meshUrl} />
            ) : (
              <div style={{ height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 10, color: 'var(--text-muted)' }}>
                <Cuboid size={28} strokeWidth={1.2} />
                <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, letterSpacing: '0.06em' }}>No mesh yet</span>
              </div>
            )}
          </div>

          {/* 3D Layout tab — kept mounted, visibility toggled */}
          <div style={{ position: 'absolute', inset: 0, visibility: viewerTab === 'layout' ? 'visible' : 'hidden' }}>
            {layoutUrl ? (
              <Stage3D url={layoutUrl} edges />
            ) : (
              <div style={{ height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 10, color: 'var(--text-muted)' }}>
                <Boxes size={28} strokeWidth={1.2} />
                <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, letterSpacing: '0.06em' }}>No 3D layout yet</span>
              </div>
            )}
          </div>

          {/* CAD tab */}
          {viewerTab === 'cad' && (
            <div style={{
              position: 'absolute', inset: 0,
              background: 'var(--bg-base)',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
            }}>
              {latestCad && latestCad.file_path ? (
                <>
                  <img
                    src={fileUrl(latestCad.file_path)}
                    alt="CAD plan"
                    onClick={() => setCadLightbox(true)}
                    style={{
                      maxWidth: '100%', maxHeight: '100%',
                      objectFit: 'contain',
                      cursor: 'pointer',
                      display: 'block',
                    }}
                    title="Click to enlarge"
                  />
                  {cadLightbox && (
                    <Lightbox
                      src={fileUrl(latestCad.file_path)}
                      filename={latestCad.file_path.split('/').pop()}
                      onClose={() => setCadLightbox(false)}
                    />
                  )}
                </>
              ) : (
                <div style={{
                  display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10,
                  color: 'var(--text-muted)',
                }}>
                  <Box size={28} strokeWidth={1.2} />
                  <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, letterSpacing: '0.06em' }}>
                    No CAD plan yet
                  </span>
                </div>
              )}
            </div>
          )}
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

      {/* ── Asset Library Modal ── */}
      {assetLibOpen && activeId && (
        <AssetLibrary
          sessionId={activeId}
          onClose={() => setAssetLibOpen(false)}
          onAttached={() => { void selectSession(activeId); }}
        />
      )}
    </>
  );
}
