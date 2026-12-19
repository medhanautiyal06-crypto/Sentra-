import { Routes, Route, Navigate, useNavigate, useLocation } from 'react-router-dom'
import Ambulance from './pages/Ambulance.jsx'
import Hospital from './pages/Hospital.jsx'
import CoordinatorMap from './pages/CoordinatorMap.jsx'

// No login for the proof of concept: the role dropdown just switches route.
function RolePicker() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const current = pathname.startsWith('/hospital') ? '/hospital/1' : pathname
  return (
    <label className="role-picker">
      Role:{' '}
      <select value={current} onChange={(e) => navigate(e.target.value)}>
        <option value="/ambulance">Ambulance crew</option>
        <option value="/hospital/1">Hospital emergency desk</option>
        <option value="/map">Coordinator map</option>
      </select>
    </label>
  )
}

export default function App() {
  return (
    <div className="app">
      <header className="topbar">
        <strong>LifeLink</strong>
        <span className="sim-badge">Simulated hospital data · not for clinical use</span>
        <RolePicker />
      </header>
      <main>
        <Routes>
          <Route path="/" element={<Navigate to="/map" replace />} />
          <Route path="/ambulance" element={<Ambulance />} />
          <Route path="/hospital/:id" element={<Hospital />} />
          <Route path="/map" element={<CoordinatorMap />} />
        </Routes>
      </main>
    </div>
  )
}
