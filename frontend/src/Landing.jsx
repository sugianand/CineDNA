import { useEffect, useRef, useState } from 'react'
import { ArrowRight } from 'lucide-react'
import Logo from './Logo.jsx'
import { STRAND_A, STRAND_B } from './helix.js'
import './landing.css'

const API = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')

// Each side of the lobby hangs two rows of five one-sheets, nearest first.
const ROWS = 2
const COLUMNS = 5
const PER_WALL = ROWS * COLUMNS

// The w342 rendition is plenty for posters this small.
const smallPoster = (url) => url.replace('//image.tmdb.org/t/p/w500/', '//image.tmdb.org/t/p/w342/')

/** Feeds the pointer position to CSS as --px / --py (-1 to 1) so the lobby shifts with it. */
function usePointerParallax(ref) {
  useEffect(() => {
    const element = ref.current
    const allowed = window.matchMedia('(pointer: fine) and (prefers-reduced-motion: no-preference)')
    let frame = 0
    let x = 0
    let y = 0

    function apply() {
      frame = 0
      element.style.setProperty('--px', x.toFixed(3))
      element.style.setProperty('--py', y.toFixed(3))
    }
    function onMove(event) {
      if (!allowed.matches) return
      x = (event.clientX / window.innerWidth) * 2 - 1
      y = (event.clientY / window.innerHeight) * 2 - 1
      if (!frame) frame = window.requestAnimationFrame(apply)
    }

    window.addEventListener('pointermove', onMove, { passive: true })
    return () => {
      window.removeEventListener('pointermove', onMove)
      window.cancelAnimationFrame(frame)
    }
  }, [ref])
}

/** Holds the lobby's animations while the tab is hidden, so their run time is not spent unseen. */
function usePauseWhenHidden(ref) {
  useEffect(() => {
    const update = () => ref.current?.classList.toggle('landing-paused', document.hidden)
    update()
    document.addEventListener('visibilitychange', update)
    return () => document.removeEventListener('visibilitychange', update)
  }, [ref])
}

/** One wall of framed one-sheets. A frame with no poster stays a lit, empty lightbox. */
function Wall({ side, posters, offset }) {
  return (
    <div className={`landing-wall landing-wall-${side}`}>
      {Array.from({ length: PER_WALL }, (_, slot) => {
        const src = posters.length ? posters[(offset + slot) % posters.length] : null
        return (
          <span key={slot} className="landing-sheet" style={{ '--depth': Math.floor(slot / ROWS) }}>
            {src && <img src={src} alt="" onError={(e) => { e.currentTarget.hidden = true }} />}
          </span>
        )
      })}
    </div>
  )
}

/** One screen, one button: what CineDNA is, then straight into the app. */
export default function Landing({ onStart }) {
  const [posters, setPosters] = useState([])
  const root = useRef(null)
  usePointerParallax(root)
  usePauseWhenHidden(root)

  useEffect(() => {
    const controller = new AbortController()
    fetch(`${API}/api/trending?limit=${PER_WALL * 2}`, { signal: controller.signal })
      .then((res) => (res.ok ? res.json() : []))
      .then((movies) => setPosters(
        (Array.isArray(movies) ? movies : []).map((m) => m.poster_url).filter(Boolean).map(smallPoster),
      ))
      .catch(() => {})
    return () => controller.abort()
  }, [])

  return (
    <main className="landing" ref={root}>
      <div className="landing-lobby" aria-hidden="true">
        <Wall side="left" posters={posters} offset={0} />
        <Wall side="right" posters={posters} offset={PER_WALL} />
      </div>
      <div className="landing-projector" aria-hidden="true">
        <div className="landing-beam"><i /></div>
      </div>
      <div className="landing-content">
        <span className="landing-brand"><Logo size={56} /> CineDNA</span>
        <div className="landing-title">
          {/* The helix is drawn as motes of dust caught in the projector light. */}
          {/* The wrapper drifts, so the browser only composites and never redraws the path. */}
          <div className="landing-helix" aria-hidden="true">
            <svg viewBox="0 0 1600 400" preserveAspectRatio="none">
              <path d={STRAND_B} className="landing-helix-b" />
              <path d={STRAND_A} className="landing-helix-a" />
            </svg>
          </div>
          <h1>Find a movie <span>by how it feels.</span></h1>
        </div>
        <p>Type a mood or a movie you loved. Get picks, trailers and where to stream them.</p>
        <button type="button" className="landing-start" onClick={onStart} autoFocus>
          Start finding movies <ArrowRight size={20} aria-hidden="true" />
        </button>
      </div>
    </main>
  )
}
