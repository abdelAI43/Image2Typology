import { Wrench, User, Bot } from 'lucide-react';
import type { Message, Artifact, ArtifactAction } from '../types';
import ArtifactCard from './ArtifactCard';

interface Props {
  message: Message;
  streaming?: boolean;
  onArtifactAction: (action: ArtifactAction, artifact: Artifact) => void;
  onFloorEditor?: (artifact: Artifact) => void;
}

function ToolTag({ name }: { name: string }) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 5, marginBottom: 6 }}>
      <div
        style={{
          background: 'rgba(129, 199, 132, 0.12)',
          border: '1px solid rgba(129, 199, 132, 0.3)',
          borderRadius: 3,
          padding: '2px 7px',
          display: 'inline-flex',
          alignItems: 'center',
          gap: 4,
        }}
      >
        <Wrench size={9} color="#81c784" />
        <span
          style={{
            fontFamily: 'var(--font-mono)',
            fontSize: 10,
            color: '#81c784',
            letterSpacing: '0.06em',
          }}
        >
          {name}
        </span>
      </div>
    </div>
  );
}

function StreamingCursor() {
  return (
    <span
      style={{
        display: 'inline-block',
        width: 7,
        height: 13,
        background: 'var(--amber)',
        marginLeft: 2,
        verticalAlign: 'text-bottom',
        borderRadius: 1,
      }}
      className="animate-pulse-amber"
    />
  );
}

export default function MessageBubble({ message, streaming, onArtifactAction, onFloorEditor }: Props) {
  const isUser      = message.role === 'user';
  const isAssistant = message.role === 'assistant';
  const isTool      = message.role === 'tool';

  return (
    <div
      className="animate-fade-in"
      style={{
        display: 'flex',
        gap: 10,
        alignItems: 'flex-start',
        flexDirection: isUser ? 'row-reverse' : 'row',
        padding: '4px 0',
      }}
    >
      {/* Avatar */}
      <div
        style={{
          width: 28,
          height: 28,
          borderRadius: 4,
          background: isUser
            ? 'var(--amber-dim)'
            : isTool
            ? 'rgba(129, 199, 132, 0.12)'
            : 'var(--bg-elevated)',
          border: `1px solid ${
            isUser
              ? 'var(--border-accent)'
              : isTool
              ? 'rgba(129, 199, 132, 0.3)'
              : 'var(--border-subtle)'
          }`,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          flexShrink: 0,
          marginTop: 2,
        }}
      >
        {isUser ? (
          <User size={13} color="var(--amber)" />
        ) : isTool ? (
          <Wrench size={12} color="#81c784" />
        ) : (
          <Bot size={13} color="var(--text-secondary)" />
        )}
      </div>

      {/* Bubble */}
      <div
        style={{
          maxWidth: isTool ? '100%' : '78%',
          flex: isTool ? 1 : undefined,
          display: 'flex',
          flexDirection: 'column',
          gap: 6,
          alignItems: isUser ? 'flex-end' : 'flex-start',
        }}
      >
        {/* Tool tag */}
        {isTool && message.tool_name && <ToolTag name={message.tool_name} />}

        {/* Text content */}
        {message.content && (
          <div
            style={{
              background: isUser
                ? 'var(--bg-active)'
                : isTool
                ? 'transparent'
                : 'var(--bg-elevated)',
              border: isUser
                ? '1px solid var(--border-mid)'
                : isTool
                ? 'none'
                : '1px solid var(--border-subtle)',
              borderRadius: isUser ? '6px 2px 6px 6px' : '2px 6px 6px 6px',
              padding: isTool ? '0' : '8px 12px',
              fontFamily: isAssistant ? 'var(--font-serif)' : 'var(--font-mono)',
              fontSize: isAssistant ? 14 : 11,
              lineHeight: isAssistant ? 1.7 : 1.5,
              color: isTool ? 'var(--text-muted)' : 'var(--text-primary)',
              letterSpacing: isAssistant ? '0.01em' : 0,
            }}
          >
            {message.content}
            {streaming && isAssistant && <StreamingCursor />}
          </div>
        )}

        {/* Artifact card */}
        {message.artifact && (
          <div style={{ width: '100%' }}>
            <ArtifactCard
              artifact={message.artifact}
              toolName={message.tool_name ?? undefined}
              onAction={onArtifactAction}
              onFloorEditor={onFloorEditor}
            />
          </div>
        )}

        {/* Timestamp */}
        <span
          style={{
            fontSize: 9,
            color: 'var(--text-muted)',
            fontFamily: 'var(--font-mono)',
          }}
        >
          {new Date(message.created_at).toLocaleTimeString('en-GB', {
            hour: '2-digit',
            minute: '2-digit',
          })}
        </span>
      </div>
    </div>
  );
}
