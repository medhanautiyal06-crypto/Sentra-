import { useEffect, useState } from 'react'
import { MapContainer, TileLayer, CircleMarker, Popup, useMap } from 'react-leaflet'
import { api } from '../api.js'
import { AVAILABILITY_COLOURS, DEHRADUN_CENTER, TILE_ATTRIBUTION, TILE_URL } from '../mapConfig.js'

const yesNo = (v) => (v ? 'yes' : 'no')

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
    </div>
  )
}

// Zoom the map once so every hospital (Chakrata to Rishikesh) is in view.
function FitToHospitals({ hospitals }) {
  const map = useMap()
  useEffect(() => {
    if (hospitals.length) map.fitBounds(hospitals.map((h) => [h.lat, h.lon]), { padding: [20, 20] })
  }, [hospitals, map])
  return null
}

export default function CoordinatorMap() {
  const [hospitals, setHospitals] = useState([])
  const [error, setError] = useState(null)

  useEffect(() => {
    api.hospitals().then(setHospitals).catch((e) => setError(e.message))
  }, [])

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
      </div>
      {error && <p className="error">Could not load hospitals: {error}</p>}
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
      </MapContainer>
      <p className="muted small">
        {hospitals.length} hospitals. Locations: OpenStreetMap (real). Beds and facilities: simulated.
      </p>
    </section>
  )
}
