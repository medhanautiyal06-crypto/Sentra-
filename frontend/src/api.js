// All backend calls go through /api, which Vite proxies to FastAPI.
async function request(path, options = {}) {
  const res = await fetch(`/api${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`)
  return res.json()
}

export const api = {
  hospitals: () => request('/hospitals'),
  hospital: (id) => request(`/hospitals/${id}`),
}
