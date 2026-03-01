import { useSiegeWebSocket } from './hooks/useWebSocket'
import { useSiegeRun } from './hooks/useSiegeRun'
import { Dashboard } from './components/Dashboard'

export default function App() {
  const { state, reset } = useSiegeWebSocket()
  const { startRun, isStarting, error } = useSiegeRun()

  return <Dashboard state={state} onAttack={startRun} isStarting={isStarting} error={error} onReset={reset} />
}
