import { useState } from 'react'
import { Crosshair, RotateCcw, Shield, AlertTriangle } from 'lucide-react'
import type { SiegeState } from '../types'
import { ActivityPanel } from './ActivityPanel'
import { AgentGrid } from './AgentGrid'
import { AgentDetail } from './AgentDetail'
import { Sidebar } from './Sidebar'

interface Props {
  state: SiegeState
  onAttack: (url: string) => void
  isStarting: boolean
  error: string | null
  onReset: () => void
}

const PHASE_LABELS: Record<string, { label: string; dotClass: string }> = {
  idle: { label: 'Ready', dotClass: 'bg-gray-400' },
  starting: { label: 'Initializing', dotClass: 'bg-yellow-500 animate-pulse' },
  fingerprinting: { label: 'Fingerprinting', dotClass: 'bg-amber-500 animate-pulse' },
  attacking: { label: 'Attacking', dotClass: 'bg-[var(--color-accent)] animate-pulse' },
  complete: { label: 'Complete', dotClass: 'bg-[var(--color-green)]' },
  error: { label: 'Error', dotClass: 'bg-[var(--color-accent)]' },
  cancelled: { label: 'Cancelled', dotClass: 'bg-gray-400' },
}

export function Dashboard({ state, onAttack, isStarting, error, onReset }: Props) {
  const [targetUrl, setTargetUrl] = useState('')
  const [inputUrl, setInputUrl] = useState('')
  const [selectedAgent, setSelectedAgent] = useState<string | null>(null)

  const isLanding = state.phase === 'idle'

  const handleAttack = (url: string) => {
    setTargetUrl(url)
    onAttack(url)
  }

  // --- Landing screen ---
  if (isLanding) {
    const disabled = isStarting || !inputUrl.trim()
    return (
      <div className="h-screen flex">
        <Sidebar />
        <div className="flex-1 flex flex-col items-center justify-center gap-8 p-4">
          <div className="text-center">
            <div className="flex items-center justify-center gap-3 mb-3">
              <Shield size={28} className="text-[var(--color-accent)]" />
              <h1 className="text-4xl font-black uppercase tracking-[0.2em] text-[var(--color-text)]">
                Siege
              </h1>
            </div>
            <p className="text-xs text-[var(--color-text-dim)] tracking-widest uppercase">
              Adversarial Security Agent
            </p>
          </div>

          <div className="w-full max-w-lg flex items-center gap-3">
            <input
              type="url"
              value={inputUrl}
              onChange={(e) => setInputUrl(e.target.value)}
              placeholder="https://target.example.com"
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !disabled) handleAttack(inputUrl.trim())
              }}
              className="flex-1 bg-white border border-[var(--color-border)] rounded-lg
                px-4 py-3 text-[var(--color-text)] placeholder:text-[var(--color-text-dim)]
                focus:outline-none focus:border-[var(--color-accent)] focus:ring-1 focus:ring-[var(--color-accent)]
                text-sm"
            />
            <button
              onClick={() => handleAttack(inputUrl.trim())}
              disabled={disabled}
              className="flex items-center gap-2 bg-[var(--color-accent)] hover:brightness-110 text-white
                font-semibold px-6 py-3 rounded-lg transition-all disabled:opacity-40 disabled:cursor-not-allowed
                text-sm uppercase tracking-wider shrink-0"
            >
              <Crosshair size={15} />
              {isStarting ? 'Starting...' : 'Attack'}
            </button>
          </div>

          {error && (
            <span className="text-[var(--color-accent)] text-xs">{error}</span>
          )}
        </div>
      </div>
    )
  }

  // --- Attack layout ---
  const phase = PHASE_LABELS[state.phase] || PHASE_LABELS.idle
  const isFinished = state.phase === 'complete' || state.phase === 'error' || state.phase === 'cancelled'

  const agentCount = Object.keys(state.agents).length
  const runningCount = Object.values(state.agents).filter((a) => a.status === 'running').length
  const vulnCount = state.findings.length

  const selectedAgentState = selectedAgent ? state.agents[selectedAgent] : null
  const selectedAgentEntries = selectedAgent
    ? state.eventLog.filter((e) => e.agent_id === selectedAgent)
    : []

  return (
    <div className="h-screen flex">
      <Sidebar />
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top bar */}
        <div className="flex items-center gap-3 px-4 py-2.5 border-b border-[var(--color-border)] bg-[var(--color-surface)] shrink-0">
          <div className="flex items-center gap-2 shrink-0">
            <Shield size={14} className="text-[var(--color-accent)]" />
            <span className="text-xs font-bold uppercase tracking-widest text-[var(--color-text)]">
              Siege
            </span>
          </div>

          <div className="h-4 w-px bg-[var(--color-border)]" />

          <span className="text-[11px] text-[var(--color-text-dim)] font-mono truncate">
            {targetUrl}
          </span>

          <div className="h-4 w-px bg-[var(--color-border)]" />

          {/* Phase */}
          <div className="flex items-center gap-1.5 bg-[var(--color-surface-2)] px-2 py-1 rounded-md">
            <div className={`w-1.5 h-1.5 rounded-full ${phase.dotClass}`} />
            <span className="text-[10px] font-semibold uppercase tracking-wider text-[var(--color-text)]">
              {phase.label}
            </span>
          </div>

          {/* Stats */}
          <div className="flex items-center gap-2 text-[10px] text-[var(--color-text-dim)]">
            <span>{runningCount}/{agentCount} agents</span>
            {vulnCount > 0 && (
              <span className="flex items-center gap-1 text-[var(--color-severity-critical)] font-semibold">
                <AlertTriangle size={10} />
                {vulnCount} vuln{vulnCount !== 1 ? 's' : ''}
              </span>
            )}
          </div>

          <div className="flex-1" />

          {isFinished && (
            <button
              onClick={onReset}
              className="flex items-center gap-1.5 text-[11px] text-[var(--color-text-dim)] hover:text-[var(--color-text)]
                transition-colors uppercase tracking-wider px-2 py-1 rounded-md hover:bg-[var(--color-surface-2)]"
            >
              <RotateCcw size={11} />
              New Attack
            </button>
          )}
        </div>

        {/* Main: left panel + right panel */}
        <div className="flex-1 flex min-h-0">
          {/* Left: Activity panel */}
          <div className="w-[380px] shrink-0 border-r border-[var(--color-border)]">
            <ActivityPanel state={state} />
          </div>

          {/* Right: Agent grid or detail */}
          <div className="flex-1 min-w-0">
            {selectedAgentState ? (
              <AgentDetail
                agent={selectedAgentState}
                entries={selectedAgentEntries}
                onBack={() => setSelectedAgent(null)}
              />
            ) : (
              <AgentGrid agents={state.agents} onSelect={setSelectedAgent} />
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
