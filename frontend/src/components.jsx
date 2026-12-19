// Small pieces shared by the three screens.

export function SeverityBadge({ severity }) {
  return <span className={`badge sev-${severity}`}>{severity}</span>
}

export function StateChip({ state }) {
  return <span className={`chip state-${state}`}>{state.replace('_', ' ')}</span>
}

export function LiveDot({ connected }) {
  return (
    <span className={`live ${connected ? 'on' : 'off'}`} title="WebSocket connection">
      {connected ? 'live' : 'reconnecting…'}
    </span>
  )
}

// "m:ss" until a Unix-ms deadline (never negative).
export function formatCountdown(deadlineMs, nowMs) {
  const s = Math.max(0, Math.round((deadlineMs - nowMs) / 1000))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

const INJURY_LABELS = {
  head_injury: 'head injury',
  heavy_bleeding: 'heavy bleeding',
  breathing_trouble: 'breathing trouble',
  spine_injury: 'suspected spine injury',
  limb_fracture: 'limb fracture',
  minor_only: 'minor injuries only',
}

export function describeAssessment(a) {
  const parts = [a.conscious ? 'conscious' : 'UNCONSCIOUS / confused']
  for (const [key, label] of Object.entries(INJURY_LABELS)) if (a[key]) parts.push(label)
  return parts.join(' · ')
}

export function DemoClockNote({ speed }) {
  if (!speed || speed === 1) return null
  return <span className="muted small"> (demo clock ×{speed})</span>
}
