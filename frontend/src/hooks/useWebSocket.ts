import { useCallback, useEffect, useReducer, useRef } from 'react'
import type { SiegeState, SiegeEvent, AgentState, Finding, MemoryFact, EventLogEntry } from '../types'

const INITIAL_AGENT: AgentState = {
  id: '',
  status: 'idle',
  screenshot: null,
  label: '',
  currentAction: '',
  vulnCount: 0,
}

const INITIAL_STATE: SiegeState = {
  phase: 'idle',
  runId: null,
  agents: {},
  findings: [],
  memoryFacts: [],
  eventLog: [],
  plan: null,
}

type Action =
  | { type: 'RESET' }
  | { type: 'EVENT'; event: SiegeEvent }

function getOrCreateAgent(agents: Record<string, AgentState>, id: string): AgentState {
  return agents[id] || { ...INITIAL_AGENT, id, label: id }
}

function formatToolCall(payload: Record<string, any>): string {
  const tool = (payload.tool || '')
    .replace('mcp__browser__', '')
    .replace('mcp__siege__', '')
  const input = payload.input || {}
  if (tool === 'Bash') {
    const cmd = (input.command || '').slice(0, 120)
    return `$ ${cmd}`
  }
  if (input.url) return `${tool} → ${input.url}`
  if (input.uid) return `${tool} (${input.uid})`
  if (input.query) return `${tool}: "${input.query}"`
  if (input.fact) return `${tool}: "${input.fact.slice(0, 60)}..."`
  if (input.title) return `${tool}: ${input.title}`
  return tool
}

function reducer(state: SiegeState, action: Action): SiegeState {
  if (action.type === 'RESET') return { ...INITIAL_STATE }

  const { event } = action
  const { agent_id, event_type, payload, timestamp } = event

  switch (event_type) {
    case 'screenshot': {
      const agent = getOrCreateAgent(state.agents, agent_id)
      return {
        ...state,
        agents: {
          ...state.agents,
          [agent_id]: { ...agent, screenshot: payload.image },
        },
      }
    }

    case 'tool_call': {
      const agent = getOrCreateAgent(state.agents, agent_id)
      const actionText = formatToolCall(payload)
      const entry: EventLogEntry = {
        agent_id,
        text: actionText,
        timestamp,
        type: 'tool_call',
      }
      return {
        ...state,
        agents: {
          ...state.agents,
          [agent_id]: { ...agent, currentAction: actionText },
        },
        eventLog: [...state.eventLog.slice(-200), entry],
      }
    }

    case 'agent_text': {
      return state
    }

    case 'agent_thinking': {
      const thinkingText = (payload.text || '').trim()
      if (!thinkingText) return state
      const entry: EventLogEntry = {
        agent_id,
        text: `Thinking: ${thinkingText.slice(0, 200)}${thinkingText.length > 200 ? '...' : ''}`,
        timestamp,
        type: 'status',
      }
      return {
        ...state,
        eventLog: [...state.eventLog.slice(-200), entry],
      }
    }

    case 'memory_read': {
      const entry: EventLogEntry = {
        agent_id,
        text: `Search memory: "${payload.query}" (${payload.results_count} results)`,
        timestamp,
        type: 'memory',
      }
      return {
        ...state,
        eventLog: [...state.eventLog.slice(-200), entry],
      }
    }

    case 'vulnerability_found': {
      const finding = payload as Finding
      const agent = getOrCreateAgent(state.agents, agent_id)
      const entry: EventLogEntry = {
        agent_id,
        text: `VULNERABILITY: ${finding.title} (${finding.severity.toUpperCase()})`,
        timestamp,
        type: 'vuln',
      }
      return {
        ...state,
        findings: [...state.findings, finding],
        agents: {
          ...state.agents,
          [agent_id]: { ...agent, vulnCount: agent.vulnCount + 1 },
        },
        eventLog: [...state.eventLog.slice(-200), entry],
      }
    }

    case 'memory_write': {
      const fact: MemoryFact = {
        agent_id,
        category: payload.category,
        fact: payload.fact,
        timestamp,
      }
      const entry: EventLogEntry = {
        agent_id,
        text: `Memory: [${payload.category}] ${payload.fact.slice(0, 80)}`,
        timestamp,
        type: 'memory',
      }
      return {
        ...state,
        memoryFacts: [...state.memoryFacts, fact],
        eventLog: [...state.eventLog.slice(-200), entry],
      }
    }

    case 'agent_status': {
      const agent = getOrCreateAgent(state.agents, agent_id)
      return {
        ...state,
        agents: {
          ...state.agents,
          [agent_id]: {
            ...agent,
            status: payload.status,
            label: payload.label || agent.label,
          },
        },
      }
    }

    case 'run_status': {
      return {
        ...state,
        phase: payload.phase,
        runId: payload.run_id || state.runId,
      }
    }

    default:
      return state
  }
}

export function useSiegeWebSocket() {
  const [state, dispatch] = useReducer(reducer, INITIAL_STATE)
  const wsRef = useRef<WebSocket | null>(null)

  const reset = useCallback(() => dispatch({ type: 'RESET' }), [])

  useEffect(() => {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const wsUrl = `${protocol}//${window.location.host}/ws`
    let reconnectTimer: ReturnType<typeof setTimeout>
    let disposed = false

    function connect() {
      if (disposed) return
      const ws = new WebSocket(wsUrl)
      wsRef.current = ws

      ws.onmessage = (e) => {
        try {
          const event = JSON.parse(e.data) as SiegeEvent
          if (event.event_type) {
            dispatch({ type: 'EVENT', event })
          }
        } catch {
          // ignore non-JSON messages
        }
      }

      ws.onclose = () => {
        if (!disposed) {
          reconnectTimer = setTimeout(connect, 2000)
        }
      }

      ws.onerror = () => {
        ws.close()
      }
    }

    connect()

    return () => {
      disposed = true
      clearTimeout(reconnectTimer)
      wsRef.current?.close()
    }
  }, [])

  return { state, reset }
}
