export interface SiegeEvent {
  agent_id: string
  event_type: string
  timestamp: string
  payload: Record<string, any>
}

export interface Finding {
  id: string
  title: string
  severity: 'critical' | 'high' | 'medium' | 'low' | 'info'
  category: string
  description: string
  evidence: string
  remediation: string
  cwe_id: string
}


export type RunPhase = 'idle' | 'starting' | 'fingerprinting' | 'attacking' | 'complete' | 'error' | 'cancelled'
export type AgentStatus = 'idle' | 'running' | 'complete' | 'error'

export interface AgentState {
  id: string
  status: AgentStatus
  screenshot: string | null
  label: string
  currentAction: string
  vulnCount: number
}

export interface MemoryFact {
  agent_id: string
  category: string
  fact: string
  timestamp: string
}

export interface EventLogEntry {
  agent_id: string
  text: string
  timestamp: string
  type: 'tool_call' | 'text' | 'vuln' | 'memory' | 'status'
}

export interface SiegeState {
  phase: RunPhase
  runId: string | null
  agents: Record<string, AgentState>
  findings: Finding[]
  memoryFacts: MemoryFact[]
  eventLog: EventLogEntry[]
  plan: null
}
