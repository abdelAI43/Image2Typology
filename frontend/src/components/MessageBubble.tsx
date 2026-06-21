import { Wrench, User, Bot } from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkBreaks from 'remark-breaks';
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

/** Markdown renderer for assistant messages — tight inline styles to match the bubble design. */
const mdComponents: React.ComponentProps<typeof ReactMarkdown>['components'] = {
  p: ({ children }) => (
    <p style={{ margin: '0 0 6px 0', lineHeight: 1.7 }}>{children}</p>
  ),
  ul: ({ children }) => (
    <ul style={{ paddingLeft: 18, margin: '4px 0 6px 0', lineHeight: 1.7 }}>{children}</ul>
  ),
  ol: ({ children }) => (
    <ol style={{ paddingLeft: 18, margin: '4px 0 6px 0', lineHeight: 1.7 }}>{children}</ol>
  ),
  li: ({ children }) => (
    <li style={{ margin: '2px 0' }}>{children}</li>
  ),
  strong: ({ children }) => (
    <strong style={{ fontWeight: 600, color: 'var(--text-primary)' }}>{children}</strong>
  ),
  em: ({ children }) => (
    <em style={{ fontStyle: 'italic', color: 'var(--text-secondary)' }}>{children}</em>
  ),
  code: ({ children, className }) => {
    const isBlock = className?.startsWith('language-');
    if (isBlock) {
      return (
        <code
          style={{
            display: 'block',
            background: 'var(--bg-base)',
            border: '1px solid var(--border-subtle)',
            borderRadius: 4,
            padding: '8px 10px',
            fontFamily: 'var(--font-mono)',
            fontSize: 11,
            color: 'var(--text-code)',
            overflowX: 'auto',
            margin: '6px 0',
            whiteSpace: 'pre',
          }}
        >
          {children}
        </code>
      );
    }
    return (
      <code
        style={{
          background: 'var(--bg-base)',
          border: '1px solid var(--border-subtle)',
          borderRadius: 3,
          padding: '1px 4px',
          fontFamily: 'var(--font-mono)',
          fontSize: 11,
          color: 'var(--text-code)',
        }}
      >
        {children}
      </code>
    );
  },
  pre: ({ children }) => (
    <pre style={{ margin: '6px 0', background: 'none', border: 'none', padding: 0 }}>{children}</pre>
  ),
  table: ({ children }) => (
    <table
      style={{
        borderCollapse: 'collapse',
        width: '100%',
        fontSize: 11,
        margin: '6px 0',
        fontFamily: 'var(--font-mono)',
      }}
    >
      {children}
    </table>
  ),
  th: ({ children }) => (
    <th
      style={{
        border: '1px solid var(--border-mid)',
        padding: '4px 8px',
        textAlign: 'left',
        background: 'var(--bg-elevated)',
        color: 'var(--text-secondary)',
        fontWeight: 500,
      }}
    >
      {children}
    </th>
  ),
  td: ({ children }) => (
    <td
      style={{
        border: '1px solid var(--border-subtle)',
        padding: '4px 8px',
        color: 'var(--text-primary)',
      }}
    >
      {children}
    </td>
  ),
  a: ({ children, href }) => (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      style={{ color: 'var(--amber)', textDecoration: 'underline', textDecorationStyle: 'dotted' }}
    >
      {children}
    </a>
  ),
  blockquote: ({ children }) => (
    <blockquote
      style={{
        borderLeft: '2px solid var(--border-accent)',
        paddingLeft: 10,
        margin: '4px 0',
        color: 'var(--text-secondary)',
        fontStyle: 'italic',
      }}
    >
      {children}
    </blockquote>
  ),
  h1: ({ children }) => (
    <h1 style={{ fontFamily: 'var(--font-display)', fontSize: 16, fontWeight: 600, margin: '8px 0 4px', color: 'var(--text-primary)' }}>{children}</h1>
  ),
  h2: ({ children }) => (
    <h2 style={{ fontFamily: 'var(--font-display)', fontSize: 14, fontWeight: 600, margin: '6px 0 3px', color: 'var(--text-primary)' }}>{children}</h2>
  ),
  h3: ({ children }) => (
    <h3 style={{ fontFamily: 'var(--font-display)', fontSize: 13, fontWeight: 600, margin: '4px 0 2px', color: 'var(--text-secondary)' }}>{children}</h3>
  ),
  hr: () => (
    <hr style={{ border: 'none', borderTop: '1px solid var(--border-subtle)', margin: '8px 0' }} />
  ),
};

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
            {isAssistant ? (
              <>
                <ReactMarkdown
                  remarkPlugins={[remarkGfm, remarkBreaks]}
                  components={mdComponents}
                >
                  {message.content}
                </ReactMarkdown>
                {streaming && <StreamingCursor />}
              </>
            ) : (
              <>
                {message.content}
                {streaming && isAssistant && <StreamingCursor />}
              </>
            )}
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
