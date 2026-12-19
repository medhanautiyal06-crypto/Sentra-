import { useEffect, useRef, useState } from 'react'
import { MapContainer, TileLayer, Marker, Polyline, CircleMarker, useMap, useMapEvents } from 'react-leaflet'
import L from 'leaflet'
import { api } from '../api.js'
import { useLiveUpdates, useNow } from '../live.js'
import {
  DemoClockNote, LiveDot, SeverityBadge, StateChip, describeAssessment, formatCountdown,
} from '../components.jsx'
import { DEHRADUN_CENTER, TILE_ATTRIBUTION, TILE_URL } from '../mapConfig.js'

// Demo pick-up points on real Dehradun district roads.
const PRESETS = [
  { name: 'Clock Tower', lat: 30.3245, lon: 78.0418 },
  { name: 'ISBT (NH-307)', lat: 30.2887, lon: 77.9988 },
  { name: 'Rishikesh road', lat: 30.1990, lon: 78.1570 },
  { name: 'Mussoorie road', lat: 30.4000, lon: 78.0720 },
  { name: 'Chakrata (remote)', lat: 30.7016, lon: 77.8687 },
]

const INJURIES = [
  ['head_injury', 'Head injury'],
  ['heavy_bleeding', 'Heavy bleeding'],
  ['breathing_trouble', 'Breathing trouble'],
  ['spine_injury', 'Spine / neck injury'],
  ['limb_fracture', 'Limb fracture'],
  ['minor_only', 'Minor cuts only'],
]

const patientIcon = L.divIcon({ className: 'patient-icon', html: '✚', iconSize: [22, 22] })
const STORAGE_KEY = 'lifelink.currentCase'

function ClickToPick({ onPick }) {
  useMapEvents({ click: (e) => onPick({ name: 'Picked on map', lat: e.latlng.lat, lon: e.latlng.lng }) })
  return null
}

function FitTo({ points }) {
  const map = useMap()
  const key = JSON.stringify(points)
  useEffect(() => {
    if (points.length > 1) map.fitBounds(points, { padding: [30, 30] })
    else if (points.length === 1) map.setView(points[0], 13)
  }, [key]) // eslint-disable-line react-hooks/exhaustive-deps
  return null
}

// ---------------------------------------------------------------- step 1
function AssessmentForm({ onSubmit }) {
  const [conscious, setConscious] = useState(null)
  const [injuries, setInjuries] = useState({})
  const [location, setLocation] = useState(null)
  const [startedAt, setStartedAt] = useState(null)
  const [busy, setBusy] = useState(false)
  const now = useNow(1000)

  const touch = () => setStartedAt((t) => t ?? Date.now())
  const toggle = (key) => {
    touch()
    setInjuries((prev) => {
      // "Minor only" excludes every other injury, and the other way round.
      if (key === 'minor_only') return prev.minor_only ? {} : { minor_only: true }
      return { ...prev, minor_only: false, [key]: !prev[key] }
    })
  }
  const ready = conscious !== null && location
  const elapsed = startedAt ? Math.round((now - startedAt) / 1000) : 0

  const submit = async () => {
    setBusy(true)
    try {
      await onSubmit({ lat: location.lat, lon: location.lon, assessment: { conscious, ...injuries } },
        Math.round((Date.now() - (startedAt ?? Date.now())) / 1000))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="amb">
      <div className="amb-step">
        <h2>1. Conscious and talking normally?</h2>
        <div className="big-row">
          <button className={`big ${conscious === true ? 'on yes' : ''}`} onClick={() => { touch(); setConscious(true) }}>Yes</button>
          <button className={`big ${conscious === false ? 'on no' : ''}`} onClick={() => { touch(); setConscious(false) }}>No / confused</button>
        </div>
      </div>
      <div className="amb-step">
        <h2>2. Injuries (tap all that apply)</h2>
        <div className="big-grid">
          {INJURIES.map(([key, label]) => (
            <button key={key} className={`big ${injuries[key] ? 'on' : ''}`} onClick={() => toggle(key)}>{label}</button>
          ))}
        </div>
      </div>
      <div className="amb-step">
        <h2>3. Location</h2>
        <div className="preset-row">
          {PRESETS.map((p) => (
            <button key={p.name} className={`preset ${location?.name === p.name ? 'on' : ''}`}
              onClick={() => { touch(); setLocation(p) }}>{p.name}</button>
          ))}
        </div>
        <MapContainer center={DEHRADUN_CENTER} zoom={10} className="amb-map small-map">
          <TileLayer url={TILE_URL} attribution={TILE_ATTRIBUTION} />
          <ClickToPick onPick={(p) => { touch(); setLocation(p) }} />
          {location && <Marker position={[location.lat, location.lon]} icon={patientIcon} />}
        </MapContainer>
        <div className="muted small">{location ? `${location.name}: ${location.lat.toFixed(4)}, ${location.lon.toFixed(4)}` : 'Tap a preset or the map'}</div>
      </div>
      <button className="big submit" disabled={!ready || busy} onClick={submit}>
        {busy ? 'Finding hospitals…' : 'Find hospital'}
      </button>
      {startedAt && <div className="muted small center">Assessment time: {elapsed} s (target under 30 s)</div>}
    </div>
  )
}

// ---------------------------------------------------------------- step 2
function WhyThisHospital({ c, hospitalId }) {
  const entry = c.ranked.find((r) => r.hospital_id === hospitalId)
  if (!entry) return null
  const b = entry.breakdown
  return (
    <details className="why">
      <summary>Why this hospital?</summary>
      <ul className="plain small">{entry.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
      <div className="small">
        Score {entry.score} = 0.40×match {b.match} + 0.25×beds {b.resources} + 0.20×time {b.time} + 0.15×freshness {b.freshness}
      </div>
      <div className="muted small">{c.excluded.length} hospitals excluded (missing a must-have, full, or too far).</div>
    </details>
  )
}

function etaMethodLabel(method) {
  return method === 'osrm' ? 'road route (OSRM, no live traffic)' : 'estimate: straight line ×1.4 at 40 km/h'
}

function LiveCase({ c, assessmentSeconds, onNewPatient }) {
  const now = useNow()
  const [route, setRoute] = useState(null)
  const [approving, setApproving] = useState(false)
  const target = c.confirmed || c.proposed || c.recommended_fallback
  const targetId = target?.id

  useEffect(() => {
    if (!targetId) return setRoute(null)
    api.route(c.case_id).then(setRoute).catch(() => setRoute(null))
  }, [targetId, c.case_id, c.flow_no])

  const approve = async () => {
    setApproving(true)
    try { await api.approveReallocation(c.case_id) } finally { setApproving(false) }
  }

  const points = [[c.origin.lat, c.origin.lon], ...(target ? [[target.lat, target.lon]] : [])]
  return (
    <div className="amb">
      <div className="card-head">
        <strong>{c.patient_ref}</strong>
        <SeverityBadge severity={c.severity} />
        <StateChip state={c.status} />
      </div>
      <div className="small">{describeAssessment(c.assessment)}</div>
      {assessmentSeconds != null && <div className="muted small">Assessment took {assessmentSeconds} s</div>}
      {c.flags.map((f) => <div key={f} className="flag small">⚠ {f}</div>)}

      {c.status === 'awaiting_crew_approval' && c.proposed && (
        <div className="banner realloc">
          <div>Your destination became full. <strong>New destination:</strong></div>
          <div className="dest">{c.proposed.name}</div>
          <div>ETA {c.proposed.eta_min} min · {etaMethodLabel(c.proposed.eta_method)}</div>
          <button className="big submit" disabled={approving} onClick={approve}>Approve new destination</button>
        </div>
      )}

      {c.status === 'exhausted' && c.recommended_fallback && (
        <div className="banner danger">
          No hospital accepted. Go to the nearest ER for stabilisation:
          <div className="dest">{c.recommended_fallback.name}</div>
          <div>ETA {c.recommended_fallback.eta_min ?? '?'} min. Coordinator has been alerted.</div>
        </div>
      )}

      {c.confirmed && (
        <div className={`banner ${c.status === 'arrived' ? 'done' : 'ok-banner'}`}>
          <div>{c.status === 'arrived' ? 'Arrived at' : 'Go to'}</div>
          <div className="dest">{c.confirmed.name}</div>
          {c.status !== 'arrived' && (
            <div className="eta">
              ETA {c.confirmed.eta_min} min · arriving in {formatCountdown(c.confirmed.expected_arrival_ms, now)}
              <DemoClockNote speed={c.demo_speed} />
            </div>
          )}
          <div className="small">ETA from {etaMethodLabel(c.confirmed.eta_method)}</div>
          {c.mode === 'stabilise_and_transfer' && <div className="small">Stabilise here, then transfer.</div>}
        </div>
      )}

      {['requesting', 'reallocating'].includes(c.status) && (
        <div className="banner wait">Asking {c.requests.filter((r) => r.state === 'pending').length} hospitals at the same time…</div>
      )}

      <h3>Requests</h3>
      <ul className="plain requests">
        {c.requests.map((r) => (
          <li key={r.hospital_id}>
            <span>#{r.rank} {r.name}</span>
            <span>
              <StateChip state={r.state} />
              {r.state === 'pending' && <span className="muted small"> {formatCountdown(r.deadline_ms, now)}</span>}
            </span>
          </li>
        ))}
      </ul>

      {target && <WhyThisHospital c={c} hospitalId={target.id} />}

      <MapContainer center={DEHRADUN_CENTER} zoom={12} className="amb-map">
        <TileLayer url={TILE_URL} attribution={TILE_ATTRIBUTION} />
        <FitTo points={route?.coordinates?.length ? route.coordinates : points} />
        <Marker position={[c.origin.lat, c.origin.lon]} icon={patientIcon} />
        {target && <CircleMarker center={[target.lat, target.lon]} radius={10}
          pathOptions={{ color: '#fff', weight: 2, fillColor: '#1f8a4c', fillOpacity: 0.95 }} />}
        {route?.coordinates?.length > 1 && (
          <Polyline positions={route.coordinates}
            pathOptions={{ color: '#1d4ed8', weight: 5, dashArray: route.method === 'fallback' ? '8 8' : null }} />
        )}
      </MapContainer>
      {route?.method && (
        <div className="muted small">
          Route: {route.method === 'osrm' ? `road route, ${route.distance_km} km (OSRM)` : 'straight line (OSRM unavailable)'}
        </div>
      )}
      <button className="btn ghost" onClick={onNewPatient}>New patient</button>
    </div>
  )
}

export default function Ambulance() {
  const [c, setCase] = useState(null)
  const [assessmentSeconds, setAssessmentSeconds] = useState(null)
  const [error, setError] = useState(null)
  const caseIdRef = useRef(null)
  caseIdRef.current = c?.case_id

  // Keep the current case across page reloads.
  useEffect(() => {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved) api.case(saved).then(setCase).catch(() => localStorage.removeItem(STORAGE_KEY))
  }, [])

  const connected = useLiveUpdates((msg) => {
    if (msg.type === 'case' && msg.case.case_id === caseIdRef.current) setCase(msg.case)
  })

  const submit = async (body, seconds) => {
    setError(null)
    try {
      const created = await api.createCase(body)
      localStorage.setItem(STORAGE_KEY, created.case_id)
      setAssessmentSeconds(seconds)
      setCase(created)
    } catch (e) {
      setError(e.message)
    }
  }

  const reset = () => {
    localStorage.removeItem(STORAGE_KEY)
    setCase(null)
    setAssessmentSeconds(null)
  }

  return (
    <section className="page phone">
      <div className="page-head">
        <h1>Ambulance</h1>
        <LiveDot connected={connected} />
      </div>
      {error && <p className="error">{error}</p>}
      {c ? <LiveCase c={c} assessmentSeconds={assessmentSeconds} onNewPatient={reset} />
        : <AssessmentForm onSubmit={submit} />}
    </section>
  )
}
