import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '../api.js'
import { useCasesAndHospitals, useNow } from '../live.js'
import {
  DemoClockNote, LiveDot, SeverityBadge, StateChip, describeAssessment, formatCountdown,
} from '../components.jsx'

const REJECT_REASONS = [
  'No ICU bed', 'No ER bed', 'Specialist not available', 'CT not working', 'Operation theatre busy', 'Other',
]

function IncomingRequest({ c, request, hospitalId, now }) {
  const [rejecting, setRejecting] = useState(false)
  const [reason, setReason] = useState(REJECT_REASONS[0])
  const [busy, setBusy] = useState(false)
  const send = async (accept) => {
    setBusy(true)
    try {
      await api.respond(c.case_id, hospitalId, accept, accept ? null : reason)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className={`card request sev-border-${c.severity}`}>
      <div className="card-head">
        <strong>{c.patient_ref}</strong>
        <SeverityBadge severity={c.severity} />
        <span className="muted">you are ranked #{request.rank}</span>
        <span className="countdown" title="Time left to respond">
          ⏱ {formatCountdown(request.deadline_ms, now)}<DemoClockNote speed={c.demo_speed} />
        </span>
      </div>
      <div>{describeAssessment(c.assessment)}</div>
      <div className="muted small">Matched rules: {c.matched_rules.join('; ')}</div>
      <div className="muted small">ETA {request.eta_min} min · sent to {c.requests.filter((r) => r.batch === request.batch).length} hospitals at once</div>
      {!rejecting ? (
        <div className="actions">
          <button className="btn accept" disabled={busy} onClick={() => send(true)}>Accept</button>
          <button className="btn reject" disabled={busy} onClick={() => setRejecting(true)}>Reject…</button>
        </div>
      ) : (
        <div className="actions">
          <select value={reason} onChange={(e) => setReason(e.target.value)}>
            {REJECT_REASONS.map((r) => <option key={r}>{r}</option>)}
          </select>
          <button className="btn reject" disabled={busy} onClick={() => send(false)}>Confirm reject</button>
          <button className="btn ghost" onClick={() => setRejecting(false)}>Cancel</button>
        </div>
      )}
    </div>
  )
}

function PreArrivalAlert({ c, now }) {
  const arrived = c.status === 'arrived'
  return (
    <div className={`card alert sev-border-${c.severity}`}>
      <div className="card-head">
        <strong>{c.patient_ref}</strong>
        <SeverityBadge severity={c.severity} />
        <span className="countdown big">
          {arrived ? 'ARRIVED' : <>ETA {formatCountdown(c.confirmed.expected_arrival_ms, now)}</>}
          {!arrived && <DemoClockNote speed={c.demo_speed} />}
        </span>
      </div>
      <div><strong>{describeAssessment(c.assessment)}</strong></div>
      <div className="muted small">Prepare: {c.must_have.map((m) => (typeof m === 'string' ? m : m.any_of.join(' or '))).join(', ')}</div>
      <div className="muted small">Road ETA {c.confirmed.eta_min} min ({c.confirmed.eta_method})</div>
    </div>
  )
}

const BED_FIELDS = [['icu_beds_free', 'ICU beds free'], ['er_beds_free', 'ER beds free']]
const BOOL_FIELDS = [
  ['has_ct', 'CT scanner'], ['neurosurgeon_on_duty', 'Neurosurgeon on duty'],
  ['emergency_surgery', 'Emergency surgery'], ['blood_bank', 'Blood bank'],
  ['orthopaedics', 'Orthopaedics'], ['has_xray', 'X-ray'], ['operation_theatre', 'Operation theatre'],
]

function StatusPanel({ hospital }) {
  const [form, setForm] = useState(hospital)
  const [saved, setSaved] = useState(null)
  useEffect(() => setForm(hospital), [hospital])
  const save = async () => {
    const changes = Object.fromEntries([...BED_FIELDS, ...BOOL_FIELDS].map(([k]) => [k, form[k]]))
    const res = await api.updateStatus(hospital.id, changes)
    setSaved(res.cases_reallocated ? `Saved. ${res.cases_reallocated} incoming patient(s) reallocated.` : 'Saved.')
  }
  const markFull = async () => {
    const res = await api.markFull(hospital.id)
    setSaved(`Marked full. ${res.cases_reallocated} incoming patient(s) reallocated.`)
  }
  return (
    <div className="card">
      <h3>Status panel</h3>
      <div className="sim-note">Starting values are simulated demo data</div>
      <div className="status-grid">
        {BED_FIELDS.map(([k, label]) => (
          <label key={k}>{label}
            <input type="number" min="0" value={form[k]}
              onChange={(e) => setForm({ ...form, [k]: Math.max(0, Number(e.target.value)) })} />
          </label>
        ))}
        {BOOL_FIELDS.map(([k, label]) => (
          <label key={k} className="check">
            <input type="checkbox" checked={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.checked })} />
            {label}
          </label>
        ))}
      </div>
      <div className="actions">
        <button className="btn accept" onClick={save}>Save status</button>
        <button className="btn reject" onClick={markFull}>Mark hospital full</button>
      </div>
      <div className={hospital.stale ? 'stale-text small' : 'muted small'}>
        Last updated {hospital.status_age_hours.toFixed(1)} h ago{hospital.stale ? ' (stale - please update)' : ''}
      </div>
      {saved && <div className="ok small">{saved}</div>}
    </div>
  )
}

export default function Hospital() {
  const { id } = useParams()
  const hospitalId = Number(id)
  const navigate = useNavigate()
  const now = useNow()
  const { cases, hospitals, connected, error } = useCasesAndHospitals()
  const hospital = hospitals.find((h) => h.id === hospitalId)

  const mine = (c) => c.requests.find((r) => r.hospital_id === hospitalId)
  const incoming = cases.filter((c) => mine(c)?.state === 'pending')
  const confirmed = cases.filter((c) => c.confirmed?.id === hospitalId && ['confirmed', 'arrived'].includes(c.status))
  const history = cases.filter((c) => mine(c) && mine(c).state !== 'pending')

  return (
    <section className="page">
      <div className="page-head">
        <h1>Hospital desk</h1>
        <select value={hospitalId} onChange={(e) => navigate(`/hospital/${e.target.value}`)}>
          {[...hospitals].sort((a, b) => a.name.localeCompare(b.name)).map((h) => (
            <option key={h.id} value={h.id}>{h.name}</option>
          ))}
        </select>
        <LiveDot connected={connected} />
      </div>
      {error && <p className="error">{error}</p>}
      <div className="columns">
        <div>
          <h2>Incoming requests ({incoming.length})</h2>
          {incoming.length === 0 && <p className="muted">No open requests.</p>}
          {incoming.map((c) => (
            <IncomingRequest key={c.case_id} c={c} request={mine(c)} hospitalId={hospitalId} now={now} />
          ))}
          <h2>Pre-arrival alerts ({confirmed.length})</h2>
          {confirmed.length === 0 && <p className="muted">No confirmed patients on the way.</p>}
          {confirmed.map((c) => <PreArrivalAlert key={c.case_id} c={c} now={now} />)}
          {history.length > 0 && (
            <>
              <h3>Recent requests</h3>
              <ul className="plain small">
                {history.map((c) => (
                  <li key={c.case_id}>{c.patient_ref} <StateChip state={mine(c).state} /> {mine(c).reason || ''}</li>
                ))}
              </ul>
            </>
          )}
        </div>
        <div>{hospital && <StatusPanel hospital={hospital} />}</div>
      </div>
    </section>
  )
}
