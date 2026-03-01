import { useState } from 'react'
import { Monitor, TerminalSquare, AlertTriangle, ChevronDown, ChevronRight, Radar } from 'lucide-react'
import type { AgentState } from '../types'

interface Props {
  agents: Record<string, AgentState>
  onSelect: (id: string) => void
}

const BROWSER_ORDER = ['browser-1', 'browser-2', 'browser-3', 'browser-4']
const TERMINAL_ORDER = [
  'terminal-1', 'terminal-2', 'terminal-3',
  'terminal-4', 'terminal-5', 'terminal-6',
]

const STATUS_DOT: Record<string, string> = {
  idle: 'bg-gray-400',
  running: 'bg-[var(--color-green)] animate-pulse',
  complete: 'bg-[var(--color-green)]',
  error: 'bg-[var(--color-accent)]',
}

const PLACEHOLDER: Omit<AgentState, 'id' | 'label'> = {
  status: 'idle',
  screenshot: null,
  currentAction: '',
  vulnCount: 0,
}

/* ─── Collapsible grid section ─── */
function GridSection({
  icon: Icon,
  title,
  iconColor,
  runningCount,
  totalCount,
  defaultOpen = true,
  children,
}: {
  icon: React.ComponentType<{ size?: number; className?: string }>
  title: string
  iconColor: string
  runningCount: number
  totalCount: number
  defaultOpen?: boolean
  children: React.ReactNode
}) {
  const [open, setOpen] = useState(defaultOpen)

  return (
    <div>
      <button
        onClick={() => setOpen(!open)}
        className="flex items-center gap-2 w-full px-1 py-1.5 rounded-md hover:bg-[var(--color-surface)] transition-colors mb-2"
      >
        {open
          ? <ChevronDown size={12} className="text-[var(--color-text-dim)]" />
          : <ChevronRight size={12} className="text-[var(--color-text-dim)]" />
        }
        <Icon size={13} className={iconColor} />
        <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text)]">
          {title}
        </span>
        <span className="text-[10px] text-[var(--color-text-dim)] ml-auto">
          {runningCount > 0 ? `${runningCount} active` : `${totalCount} agents`}
        </span>
      </button>
      {open && children}
    </div>
  )
}

/* ─── Agent card ─── */
function AgentCard({ agent, onClick }: { agent: AgentState; onClick: () => void }) {
  const isBrowser = agent.id.startsWith('browser-')

  return (
    <button
      onClick={onClick}
      className={`text-left bg-white border border-[var(--color-border)] rounded-lg
        overflow-hidden flex flex-col hover:border-[var(--color-text-dim)] hover:shadow-sm
        transition-all cursor-pointer ${agent.vulnCount > 0 ? 'vuln-pulse' : ''}`}
    >
      {/* Header */}
      <div className="flex items-center justify-between px-3 py-2">
        <div className="flex items-center gap-2 min-w-0">
          <div className={`w-2 h-2 rounded-full shrink-0 ${STATUS_DOT[agent.status] || STATUS_DOT.idle}`} />
          <span className="text-[11px] font-semibold text-[var(--color-text)] truncate">
            {agent.label || agent.id}
          </span>
        </div>
        {agent.vulnCount > 0 && (
          <div className="flex items-center gap-1 bg-[var(--color-severity-critical)]/15 text-[var(--color-severity-critical)] px-1.5 py-0.5 rounded-full text-[9px] font-bold shrink-0">
            <AlertTriangle size={9} />
            {agent.vulnCount}
          </div>
        )}
      </div>

      {/* Content */}
      {isBrowser ? (
        <div className="bg-[var(--color-surface-2)] flex items-center justify-center aspect-video border-t border-[var(--color-border)]">
          {agent.screenshot ? (
            <img
              src={`data:image/jpeg;base64,${agent.screenshot}`}
              alt={agent.label}
              className="w-full h-full object-contain"
            />
          ) : (
            <Monitor size={20} className="text-[var(--color-text-dim)]" />
          )}
        </div>
      ) : (
        <div className="flex items-center gap-2 px-3 py-3 border-t border-[var(--color-border)] bg-[var(--color-surface)]">
          <TerminalSquare size={13} className="text-[var(--color-text-dim)] shrink-0" />
          <span className="text-[10px] text-[var(--color-text-dim)] font-mono truncate">
            {agent.currentAction || 'Waiting...'}
          </span>
        </div>
      )}
    </button>
  )
}

export function AgentGrid({ agents, onSelect }: Props) {
  const hasFingerprint = !!agents['fingerprint-1']

  const countRunning = (ids: string[]) =>
    ids.filter((id) => agents[id]?.status === 'running').length

  return (
    <div className="h-full overflow-y-auto p-4 space-y-4">
      {/* Fingerprint Agent */}
      {hasFingerprint && (
        <GridSection
          icon={Radar}
          title="Reconnaissance"
          iconColor="text-amber-600"
          runningCount={agents['fingerprint-1']?.status === 'running' ? 1 : 0}
          totalCount={1}
        >
          <div className="grid grid-cols-1 gap-3 max-w-sm">
            <AgentCard
              agent={agents['fingerprint-1']}
              onClick={() => onSelect('fingerprint-1')}
            />
          </div>
        </GridSection>
      )}

      {/* Browser Agents */}
      <GridSection
        icon={Monitor}
        title="Browser Agents"
        iconColor="text-cyan-600"
        runningCount={countRunning(BROWSER_ORDER)}
        totalCount={4}
      >
        <div className="grid grid-cols-2 gap-3">
          {BROWSER_ORDER.map((id) => {
            const agent = agents[id] || { ...PLACEHOLDER, id, label: id }
            return <AgentCard key={id} agent={agent} onClick={() => onSelect(id)} />
          })}
        </div>
      </GridSection>

      {/* Terminal Agents */}
      <GridSection
        icon={TerminalSquare}
        title="Terminal Agents"
        iconColor="text-pink-600"
        runningCount={countRunning(TERMINAL_ORDER)}
        totalCount={6}
      >
        <div className="grid grid-cols-3 gap-3">
          {TERMINAL_ORDER.map((id) => {
            const agent = agents[id] || { ...PLACEHOLDER, id, label: id }
            return <AgentCard key={id} agent={agent} onClick={() => onSelect(id)} />
          })}
        </div>
      </GridSection>
    </div>
  )
}
