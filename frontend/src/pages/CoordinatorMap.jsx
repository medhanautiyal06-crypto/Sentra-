import { Fragment, useEffect, useRef } from 'react'
import { MapContainer, TileLayer, CircleMarker, Popup, Marker, Polyline, useMap } from 'react-leaflet'
import L from 'leaflet'
import { api } from '../api.js'
import { useCasesAndHospitals } from '../live.js'
import { LiveDot, SeverityBadge, StateChip, describeAssessment } from '../components.jsx'
import { AVAILABILITY_COLOURS, DEHRADUN_CENTER, TILE_ATTRIBUTION, TILE_URL } from '../mapConfig.js'

const yesNo = (v) => (v ? 'yes' : 'no')

// A small red cross marker for patients (no image files needed).
const patientIcon = L.divIcon({ className: 'patient-icon', html: '✚', iconSize: [22, 22] })

function HospitalPopup({ h }) {
  return (
    <div className="popup">
      <strong>{h.name}</strong>
      <div className="muted">{h.tier} · {h.type}{h.empanelled ? ' · cashless scheme' : ''}</div>
      <div className="sim-note">Capabilities below are SIMULATED</div>
      <table>
        <tbody>
          <tr><td>ICU beds free</td><td>{h.icu_beds_free}</td></tr>
          <tr><td>ER beds free</td><td>{h.er_beds_free}</td></tr>
          <tr><td>CT</td><td>{yesNo(h.has_ct)}</td></tr>
          <tr><td>Neurosurgeon on duty</td><td>{yesNo(h.neurosurgeon_on_duty)}</td></tr>
          <tr><td>Emergency surgery</td><td>{yesNo(h.emergency_surgery)}</td></tr>
          <tr><td>Blood bank</td><td>{yesNo(h.blood_bank)}</td></tr>
          <tr><td>Orthopaedics</td><td>{yesNo(h.orthopaedics)}</td></tr>
        </tbody>
      </table>
      <div className={h.stale ? 'stale-text' : 'muted'}>
        Updated {h.status_age_hours.toFixed(1)} h ago{h.stale ? ' · STALE' : ''}
      </div>
      <button className="btn reject small-btn" onClick={() => api.markFull(h.id)}>Mark full</button>{' '}
      <a href={`/hospital/${h.id}`}>open desk</a>
    </div>
  )
}

// Zoom once so every hospital (Chakrata to Rishikesh) is in view.
function FitToHospitals({ hospitals }) {
  const map = useMap()
  const done = useRef(false)
  useEffect(() => {
    if (hospitals.length && !done.current) {
      map.fitBounds(hospitals.map((h) => [h.lat, h.lon]), { padding: [20, 20] })
      done.current = true
    }
  }, [hospitals, map])
  return null
}

function CaseCard({ c }) {
  const target = c.confirmed || c.proposed || c.recommended_fallback
  return (
    <div className={`card case sev-border-${c.severity}`}>
      <div className="card-head">
        <strong>{c.patient_ref}</strong>
        <SeverityBadge severity={c.severity} />
        <StateChip state={c.status} />
      </div>
      <div className="small">{describeAssessment(c.assessment)}</div>
      {target && (
        <div className="small">
          {c.confirmed ? 'Destination' : c.proposed ? 'Proposed (crew to approve)' : 'Nearest ER (fallback)'}:{' '}
          <strong>{target.name}</strong>
        </div>
      )}
      <div className="chips">
        {c.requests.map((r) => (
          <span key={r.hospital_id} title={r.reason || ''}>
            #{r.rank} {r.name.slice(0, 22)} <StateChip state={r.state} />
          </span>
        ))}
      </div>
      {c.flags.map((f) => <div key={f} className="flag small">⚠ {f}</div>)}
      {c.confirmed && c.status === 'confirmed' && (
        <button className="btn reject small-btn" onClick={() => api.markFull(c.confirmed.id)}>
          Demo: mark {c.confirmed.name.slice(0, 20)} full
        </button>
      )}
    </div>
  )
}

export default function CoordinatorMap() {
  const { cases, hospitals, connected, error } = useCasesAndHospitals()
  const active = cases.filter((c) => c.status !== 'closed')

  const counts = hospitals.reduce((acc, h) => {
    acc[h.availability] = (acc[h.availability] || 0) + 1
    if (h.stale) acc.stale = (acc.stale || 0) + 1
    return acc
  }, {})

  return (
    <section className="page map-page">
      <div className="map-header">
        <h1>Coordinator map</h1>
        <div className="legend">
          {Object.entries(AVAILABILITY_COLOURS).map(([key, colour]) => (
            <span key={key}><i className="dot" style={{ background: colour }} />{key} ({counts[key] || 0})</span>
          ))}
          <span><i className="dot stale-dot" />stale &gt; 6 h ({counts.stale || 0})</span>
        </div>
        <LiveDot connected={connected} />
      </div>
      {error && <p className="error">Could not load data: {error}</p>}
      <div className="map-layout">
        <MapContainer center={DEHRADUN_CENTER} zoom={11} className="map">
          <TileLayer url={TILE_URL} attribution={TILE_ATTRIBUTION} />
          <FitToHospitals hospitals={hospitals} />
          {hospitals.map((h) => (
            <CircleMarker
              key={h.id}
              center={[h.lat, h.lon]}
              radius={h.tier === 'major' ? 10 : 7}
              // Stale hospitals get a dashed grey outline so old data stands out.
              pathOptions={{
                color: h.stale ? '#6b7280' : '#ffffff',
                dashArray: h.stale ? '3 3' : null,
                weight: h.stale ? 3 : 2,
                fillColor: AVAILABILITY_COLOURS[h.availability],
                fillOpacity: h.stale ? 0.45 : 0.9,
              }}
            >
              <Popup><HospitalPopup h={h} /></Popup>
            </CircleMarker>
          ))}
          {active.filter((c) => c.status !== 'arrived').map((c) => {
            const target = c.confirmed || c.proposed
            return (
              <Fragment key={c.case_id}>
                <Marker position={[c.origin.lat, c.origin.lon]} icon={patientIcon}>
                  <Popup>{c.patient_ref}: {c.severity}, {c.status}</Popup>
                </Marker>
                {target && (
                  <Polyline positions={[[c.origin.lat, c.origin.lon], [target.lat, target.lon]]}
                    pathOptions={{ color: '#c8102e', dashArray: '6 6', weight: 2 }} />
                )}
              </Fragment>
            )
          })}
        </MapContainer>
        <aside className="case-panel">
          <h2>Active cases ({active.length})</h2>
          {active.length === 0 && <p className="muted">No cases yet. Start one from the Ambulance screen.</p>}
          {active.map((c) => <CaseCard key={c.case_id} c={c} />)}
        </aside>
      </div>
      <p className="muted small">
        {hospitals.length} hospitals. Locations: OpenStreetMap (real). Beds and facilities: simulated.
        Dashed lines are straight-line links, not routes.
      </p>
    </section>
  )
}
