import { useParams } from 'react-router-dom'

export default function Hospital() {
  const { id } = useParams()
  return (
    <section className="page">
      <h1>Hospital #{id}</h1>
      <p>Incoming requests and the status panel go here (Phase 4).</p>
    </section>
  )
}
