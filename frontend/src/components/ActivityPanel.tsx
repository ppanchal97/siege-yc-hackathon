import { useEffect, useRef, useState } from 'react'
import { Shield, Brain, ScrollText, ChevronDown, ChevronRight, AlertTriangle } from 'lucide-react'
import type { SiegeState, Finding } from '../types'

interface Props {
  state: SiegeState
}

const TYPE_COLORS: Record<string, string> = {
  tool_call: 'text-blue-600',
  text: 'text-[var(--color-text-dim)]',
  vuln: 'text-[var(--color-severity-critical)] font-bold',
  memory: 'text-purple-600',
  status: 'text-[var(--color-text-dim)]',
}

const AGENT_COLORS: Record<string, string> = {
  'fingerprint-1': 'text-amber-600',
  'browser-1': 'text-cyan-600',
  'browser-2': 'text-green-600',
  'browser-3': 'text-amber-600',
  'browser-4': 'text-orange-600',
  'terminal-1': 'text-pink-600',
  'terminal-2': 'text-violet-600',
  'terminal-3': 'text-teal-600',
  'terminal-4': 'text-rose-600',
  'terminal-5': 'text-lime-600',
  'terminal-6': 'text-sky-600',
  system: 'text-[var(--color-text-dim)]',
}

const SEVERITY_COLORS: Record<string, { text: string; bg: string }> = {
  critical: { text: 'text-[var(--color-severity-critical)]', bg: 'bg-[var(--color-severity-critical)]' },
  high: { text: 'text-[var(--color-severity-high)]', bg: 'bg-[var(--color-severity-high)]' },
  medium: { text: 'text-[var(--color-severity-medium)]', bg: 'bg-[var(--color-severity-medium)]' },
  low: { text: 'text-[var(--color-severity-low)]', bg: 'bg-[var(--color-severity-low)]' },
  info: { text: 'text-[var(--color-severity-info)]', bg: 'bg-[var(--color-severity-info)]' },
}

/* ─── Collapsible section wrapper ─── */
function Section({
  icon: Icon,
  title,
  count,
  countColor,
  defaultOpen = true,
  children,
}: {
  icon: React.ComponentType<{ size?: number; className?: string }>
  title: string
  count?: number
  countColor?: string
  defaultOpen?: boolean
  children: React.ReactNode
}) {
  const [open, setOpen] = useState(defaultOpen)

  return (
    <div className="border-b border-[var(--color-border)]">
      <button
        onClick={() => setOpen(!open)}
        className="w-full flex items-center gap-2 px-3 py-2.5 hover:bg-[var(--color-surface-2)] transition-colors"
      >
        {open
          ? <ChevronDown size={12} className="text-[var(--color-text-dim)] shrink-0" />
          : <ChevronRight size={12} className="text-[var(--color-text-dim)] shrink-0" />
        }
        <Icon size={12} className={countColor || 'text-[var(--color-text-dim)]'} />
        <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text)]">
          {title}
        </span>
        {count !== undefined && count > 0 && (
          <span className={`ml-auto text-[10px] font-bold px-1.5 py-0.5 rounded-full ${countColor || 'text-[var(--color-text-dim)]'} bg-[var(--color-surface-2)]`}>
            {count}
          </span>
        )}
      </button>
      {open && children}
    </div>
  )
}

export function ActivityPanel({ state }: Props) {
  const bottomRef = useRef<HTMLDivElement>(null)
  const [expandedFinding, setExpandedFinding] = useState<string | null>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [state.eventLog.length])

  // Severity summary
  const severityCounts = state.findings.reduce<Record<string, number>>((acc, f) => {
    acc[f.severity] = (acc[f.severity] || 0) + 1
    return acc
  }, {})

  return (
    <div className="h-full flex flex-col bg-[var(--color-surface)]">
      {/* ── Vulnerabilities ── */}
      <Section
        icon={Shield}
        title="Vulnerabilities"
        count={state.findings.length}
        countColor="text-[var(--color-accent)]"
        defaultOpen={state.findings.length > 0}
      >
        {state.findings.length === 0 ? (
          <p className="px-3 pb-3 text-[11px] text-[var(--color-text-dim)]">No vulnerabilities found yet.</p>
        ) : (
          <div className="px-3 pb-3 space-y-2">
            {/* Severity bar */}
            <div className="flex items-center gap-1.5">
              {(['critical', 'high', 'medium', 'low', 'info'] as const).map((sev) => {
                const c = severityCounts[sev]
                if (!c) return null
                const colors = SEVERITY_COLORS[sev]
                return (
                  <span key={sev} className={`text-[9px] font-bold uppercase px-1.5 py-0.5 rounded ${colors.text} ${colors.bg}/15`}>
                    {c} {sev}
                  </span>
                )
              })}
            </div>

            {/* Finding cards */}
            <div className="space-y-1.5 max-h-60 overflow-y-auto">
              {state.findings.map((f) => (
                <FindingCard
                  key={f.id}
                  finding={f}
                  expanded={expandedFinding === f.id}
                  onToggle={() => setExpandedFinding(expandedFinding === f.id ? null : f.id)}
                />
              ))}
            </div>
          </div>
        )}
      </Section>

      {/* ── Shared Memory ── */}
      <Section
        icon={Brain}
        title="Shared Memory"
        count={state.memoryFacts.length}
        countColor="text-purple-600"
        defaultOpen={false}
      >
        {state.memoryFacts.length === 0 ? (
          <p className="px-3 pb-3 text-[11px] text-[var(--color-text-dim)]">Agents haven't shared any findings yet.</p>
        ) : (
          <div className="px-3 pb-3 max-h-52 overflow-y-auto space-y-1">
            {state.memoryFacts.map((fact, i) => (
              <div key={i} className="flex gap-2 text-[10px] leading-relaxed">
                <span className={`shrink-0 ${AGENT_COLORS[fact.agent_id] || 'text-gray-400'}`}>
                  [{fact.agent_id}]
                </span>
                <span className="text-[var(--color-text)]">{fact.fact}</span>
              </div>
            ))}
          </div>
        )}
      </Section>

      {/* ── Event Log ── */}
      <Section icon={ScrollText} title="Event Log" count={state.eventLog.length} defaultOpen>
        <div className="flex-1" />
      </Section>

      {/* Event log entries — fills remaining space */}
      <div className="flex-1 overflow-y-auto px-3 py-2 space-y-0.5 font-mono min-h-0">
        {state.eventLog.length === 0 && (
          <p className="text-[10px] text-[var(--color-text-dim)]">Waiting for events...</p>
        )}
        {state.eventLog.map((entry, i) => {
          const time = new Date(entry.timestamp).toLocaleTimeString('en-US', {
            hour12: false,
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit',
          })
          return (
            <div key={i} className="text-[10px] leading-relaxed flex gap-2">
              <span className="text-[var(--color-text-dim)] shrink-0">{time}</span>
              <span className={`shrink-0 ${AGENT_COLORS[entry.agent_id] || 'text-gray-400'}`}>
                [{entry.agent_id}]
              </span>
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

/* ─── Finding card ─── */
function FindingCard({
  finding,
  expanded,
  onToggle,
}: {
  finding: Finding
  expanded: boolean
  onToggle: () => void
}) {
  const colors = SEVERITY_COLORS[finding.severity] || SEVERITY_COLORS.info

  return (
    <div className="bg-white rounded-lg border border-[var(--color-border)]">
      <button
        onClick={onToggle}
        className="w-full flex items-center gap-2 px-2.5 py-2 text-left"
      >
        <AlertTriangle size={11} className={colors.text} />
        <span className={`text-[9px] font-bold uppercase px-1.5 py-0.5 rounded ${colors.text} ${colors.bg}/15 shrink-0`}>
          {finding.severity}
        </span>
        <span className="text-[11px] text-[var(--color-text)] flex-1 truncate">
          {finding.title}
        </span>
        {expanded
          ? <ChevronDown size={12} className="text-[var(--color-text-dim)]" />
          : <ChevronRight size={12} className="text-[var(--color-text-dim)]" />
        }
      </button>
      {expanded && (
        <div className="px-2.5 pb-2.5 space-y-2 border-t border-[var(--color-border)] pt-2">
          <p className="text-[11px] text-[var(--color-text-dim)] leading-relaxed">{finding.description}</p>
          {finding.evidence && (
            <div>
              <p className="text-[9px] font-bold text-[var(--color-text)] uppercase tracking-wider mb-0.5">Evidence</p>
              <pre className="text-[10px] text-[var(--color-text-dim)] font-mono whitespace-pre-wrap break-all bg-[var(--color-surface-2)] rounded p-2">
                {finding.evidence}
              </pre>
            </div>
          )}
          {finding.remediation && (
            <div>
              <p className="text-[9px] font-bold text-[var(--color-text)] uppercase tracking-wider mb-0.5">Remediation</p>
              <p className="text-[11px] text-[var(--color-text-dim)] leading-relaxed">{finding.remediation}</p>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
