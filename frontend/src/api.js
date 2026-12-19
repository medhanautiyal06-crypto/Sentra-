// All backend calls go through /api, which Vite proxies to FastAPI.
async function request(path, options = {}) {
  const res = await fetch(`/api${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`)
  return res.json()
}

const post = (path, body) => request(path, { method: 'POST', body: JSON.stringify(body ?? {}) })

export const api = {
  hospitals: () => request('/hospitals'),
  hospital: (id) => request(`/hospitals/${id}`),
  updateStatus: (id, changes) =>
    request(`/hospitals/${id}/status`, { method: 'PATCH', body: JSON.stringify(changes) }),
  markFull: (id) => post(`/hospitals/${id}/full`),
  cases: () => request('/cases'),
  case: (id) => request(`/cases/${id}`),
  route: (id) => request(`/cases/${id}/route`),
  createCase: (body) => post('/cases', body),
  respond: (caseId, hospitalId, accept, reason) =>
    post(`/cases/${caseId}/responses`, { hospital_id: hospitalId, accept, reason }),
  approveReallocation: (caseId) => post(`/cases/${caseId}/approve-reallocation`),
}
