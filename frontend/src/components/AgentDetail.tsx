import { useEffect, useRef } from 'react'
import { ArrowLeft, Monitor, TerminalSquare, AlertTriangle } from 'lucide-react'
import type { AgentState, EventLogEntry } from '../types'

interface Props {
  agent: AgentState
  entries: EventLogEntry[]
  onBack: () => void
}

const STATUS_DOT: Record<string, string> = {
  idle: 'bg-gray-400',
  running: 'bg-[var(--color-green)] animate-pulse',
  complete: 'bg-[var(--color-green)]',
  error: 'bg-[var(--color-accent)]',
}

const STATUS_LABEL: Record<string, string> = {
  idle: 'Idle',
  running: 'Running',
  complete: 'Complete',
  error: 'Error',
}

const TYPE_COLORS: Record<string, string> = {
  tool_call: 'text-blue-600',
  text: 'text-[var(--color-text-dim)]',
  vuln: 'text-[var(--color-severity-critical)] font-bold',
  memory: 'text-purple-600',
  status: 'text-[var(--color-text-dim)]',
}

export function AgentDetail({ agent, entries, onBack }: Props) {
  const isBrowser = agent.id.startsWith('browser-')
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [entries.length])

  return (
    <div className="h-full flex flex-col">
      {/* Header */}
      <div className="flex items-center gap-3 px-4 py-3 border-b border-[var(--color-border)] bg-[var(--color-surface)] shrink-0">
        <button
          onClick={onBack}
          className="text-[var(--color-text-dim)] hover:text-[var(--color-text)] transition-colors p-1 -ml-1 rounded-md hover:bg-[var(--color-surface-2)]"
        >
          <ArrowLeft size={16} />
        </button>
        <div className="flex items-center gap-2">
          {isBrowser ? (
            <Monitor size={14} className="text-cyan-600" />
          ) : (
            <TerminalSquare size={14} className="text-pink-600" />
          )}
          <span className="text-sm font-bold text-[var(--color-text)]">
            {agent.label || agent.id}
          </span>
        </div>

        <div className="h-4 w-px bg-[var(--color-border)]" />

        <div className="flex items-center gap-2">
          <div className={`w-2 h-2 rounded-full ${STATUS_DOT[agent.status] || STATUS_DOT.idle}`} />
          <span className="text-[11px] text-[var(--color-text-dim)] uppercase tracking-wider">
            {STATUS_LABEL[agent.status] || agent.status}
          </span>
        </div>

        {agent.vulnCount > 0 && (
          <div className="flex items-center gap-1 bg-[var(--color-severity-critical)]/15 text-[var(--color-severity-critical)] px-2 py-0.5 rounded-full text-[10px] font-bold">
            <AlertTriangle size={10} />
            {agent.vulnCount} vuln{agent.vulnCount !== 1 ? 's' : ''}
          </div>
        )}
      </div>

      {/* Screenshot for browser agents */}
      {isBrowser && (
        <div className="bg-[var(--color-surface-2)] flex items-center justify-center shrink-0 border-b border-[var(--color-border)]" style={{ maxHeight: '50%' }}>
          {agent.screenshot ? (
            <img
              src={`data:image/jpeg;base64,${agent.screenshot}`}
              alt={agent.label}
              className="w-full h-full object-contain"
            />
          ) : (
            <div className="flex flex-col items-center gap-2 text-[var(--color-text-dim)] py-16">
              <Monitor size={32} />
              <span className="text-[10px] uppercase tracking-wider">
                {agent.status === 'idle' ? 'Waiting' : 'Connecting...'}
              </span>
            </div>
          )}
        </div>
      )}

      {/* Current action */}
      {agent.currentAction && (
        <div className="px-4 py-2 bg-[var(--color-surface-2)] border-b border-[var(--color-border)] shrink-0">
          <p className="text-[11px] text-[var(--color-text-dim)] font-mono truncate">
            {agent.currentAction}
          </p>
        </div>
      )}

      {/* Agent activity log header */}
      <div className="px-4 py-2.5 border-b border-[var(--color-border)] shrink-0">
        <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text)]">
          Agent Activity
        </h4>
      </div>

      <div className="flex-1 overflow-y-auto px-4 py-2 space-y-0.5 font-mono">
        {entries.length === 0 && (
          <p className="text-[10px] text-[var(--color-text-dim)]">No activity yet...</p>
        )}
        {entries.map((entry, i) => {
          const time = new Date(entry.timestamp).toLocaleTimeString('en-US', {
            hour12: false,
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit',
          })
          return (
            <div key={i} className="text-[10px] leading-relaxed flex gap-2">
              <span className="text-[var(--color-text-dim)] shrink-0">{time}</span>
              <span className={`break-all ${TYPE_COLORS[entry.type] || 'text-[var(--color-text)]'}`}>
                {entry.text}
              </span>
            </div>
          )
        })}
        <div ref={bottomRef} />
      </div>
    </div>
  )
}
