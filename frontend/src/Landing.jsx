import { useEffect, useState } from 'react'
import { ArrowRight } from 'lucide-react'
import Logo from './Logo.jsx'
import { STRAND_A, STRAND_B } from './Intro.jsx'

const API = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')

/** One screen, one button: what CineDNA is, then straight into the app. */
export default function Landing({ onStart }) {
  const [posters, setPosters] = useState([])

  useEffect(() => {
    const controller = new AbortController()
    fetch(`${API}/api/trending?limit=20`, { signal: controller.signal })
      .then((res) => (res.ok ? res.json() : []))
      .then((movies) => setPosters(
        (Array.isArray(movies) ? movies : []).map((m) => m.poster_url).filter(Boolean).slice(0, 18),
      ))
      .catch(() => {})
    return () => controller.abort()
  }, [])

  return (
    <main className="landing">
      {posters.length > 0 && (
        <div className="landing-wall" aria-hidden="true">
          {posters.map((src) => <img key={src} src={src} alt="" />)}
        </div>
      )}
      <svg className="landing-helix" viewBox="0 0 1600 400" preserveAspectRatio="none" aria-hidden="true">
        <path d={STRAND_B} className="landing-helix-b" />
        <path d={STRAND_A} className="landing-helix-a" />
      </svg>
      <div className="landing-content">
        <span className="landing-brand"><Logo size={56} /> CineDNA</span>
        <h1>Find a movie by how it feels.</h1>
        <p>Type a mood or a movie you loved. Get picks, trailers and where to stream them.</p>
        <button type="button" className="landing-start" onClick={onStart} autoFocus>
          Start finding movies <ArrowRight size={20} aria-hidden="true" />
        </button>
      </div>
    </main>
  )
}
