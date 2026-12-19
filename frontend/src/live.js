// Live updates over one WebSocket, shared by every screen.
import { useEffect, useRef, useState } from 'react'
import { api } from './api.js'

// Calls onMessage(msg) for every server message; reconnects if dropped.
export function useLiveUpdates(onMessage) {
  const handler = useRef(onMessage)
  handler.current = onMessage
  const [connected, setConnected] = useState(false)

  useEffect(() => {
    let ws
    let retry
    let stopped = false
    const connect = () => {
      const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
      ws = new WebSocket(`${proto}://${window.location.host}/ws`)
      ws.onopen = () => setConnected(true)
      ws.onmessage = (e) => handler.current(JSON.parse(e.data))
      ws.onclose = () => {
        setConnected(false)
        if (!stopped) retry = setTimeout(connect, 2000)
      }
    }
    connect()
    return () => {
      stopped = true
      clearTimeout(retry)
      ws?.close()
    }
  }, [])
  return connected
}

// All active cases, kept up to date. Also tells you when hospital data changed.
export function useCasesAndHospitals() {
  const [cases, setCases] = useState({})
  const [hospitals, setHospitals] = useState([])
  const [error, setError] = useState(null)

  const loadHospitals = () => api.hospitals().then(setHospitals).catch((e) => setError(e.message))

  useEffect(() => {
    loadHospitals()
    api.cases()
      .then((list) => setCases(Object.fromEntries(list.map((c) => [c.case_id, c]))))
      .catch((e) => setError(e.message))
  }, [])

  const connected = useLiveUpdates((msg) => {
    if (msg.type === 'case') setCases((prev) => ({ ...prev, [msg.case.case_id]: msg.case }))
    if (msg.type === 'hospital') loadHospitals()
  })

  const caseList = Object.values(cases).sort((a, b) => (b.created_at || '').localeCompare(a.created_at || ''))
  return { cases: caseList, hospitals, connected, error, reloadHospitals: loadHospitals }
}

// Re-render every `ms` milliseconds, for countdowns.
export function useNow(ms = 500) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), ms)
    return () => clearInterval(id)
  }, [ms])
  return now
}
