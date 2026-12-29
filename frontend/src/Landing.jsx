import { useEffect, useRef, useState } from 'react'
import { ArrowRight } from 'lucide-react'
import Logo from './Logo.jsx'
import LandingDetails from './LandingDetails.jsx'
import { STRAND_A, STRAND_B } from './helix.js'
import { getExampleHref } from './landingContent.js'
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
      if (!allowed.matches || element.classList.contains('landing-paused')) return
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

/** Holds the lobby's animations while they can't be seen: tab hidden, or scrolled past. */
function usePauseWhenUnseen(ref) {
  useEffect(() => {
    const element = ref.current
    let onScreen = true
    const update = () => element.classList.toggle('landing-paused', document.hidden || !onScreen)
    const observer = new IntersectionObserver(([entry]) => {
      onScreen = entry.isIntersecting
      update()
    })
    observer.observe(element)
    update()
    document.addEventListener('visibilitychange', update)
    return () => {
      observer.disconnect()
      document.removeEventListener('visibilitychange', update)
    }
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

// The stylesheet makes this scroll smooth, except with reduced motion.
function showHowItWorks(event) {
  event.preventDefault()
  document.getElementById('landing-how').scrollIntoView()
  document.getElementById('landing-how-title').focus({ preventScroll: true })
}

/** A first screen with one button, then a short explanation for anyone who scrolls. */
export default function Landing({ onStart }) {
  const [movies, setMovies] = useState([])
  const hero = useRef(null)
  usePointerParallax(hero)
  usePauseWhenUnseen(hero)

  useEffect(() => {
    const controller = new AbortController()
    fetch(`${API}/api/trending?limit=${PER_WALL * 2}`, { signal: controller.signal })
      .then((res) => (res.ok ? res.json() : []))
      .then((data) => setMovies(
        (Array.isArray(data) ? data : [])
          .filter((m) => m.poster_url)
          .map((m) => ({ ...m, poster_url: smallPoster(m.poster_url) })),
      ))
      .catch(() => {})
    return () => controller.abort()
  }, [])

  const posters = movies.map((m) => m.poster_url)

  // The app reads the search from the address when it mounts, during the intro.
  function search(query) {
    window.history.replaceState(window.history.state, '', getExampleHref(window.location.href, query))
    onStart()
  }

  return (
    <main className="landing-page">
      <div className="landing" ref={hero}>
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
          <a className="landing-more" href="#landing-how" onClick={showHowItWorks}>See how it works</a>
        </div>
      </div>
      <LandingDetails movie={movies[0]} onSearch={search} />
    </main>
  )
}
