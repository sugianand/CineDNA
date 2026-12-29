import { useEffect, useState } from 'react'
import { ArrowRight } from 'lucide-react'
import Logo from './Logo.jsx'
import LandingDetails from './LandingDetails.jsx'
import PosterReel from './PosterReel.jsx'
import { parsePool, reelPosterSize, trendingPosters } from './posterReel.js'
import { getExampleHref } from './landingContent.js'
import './landing.css'

const API = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')

// For the example result card further down; the w342 rendition is plenty there.
const smallPoster = (url) => url.replace('//image.tmdb.org/t/p/w500/', '//image.tmdb.org/t/p/w342/')

// The stylesheet makes this scroll smooth, except with reduced motion.
function showHowItWorks(event) {
  event.preventDefault()
  document.getElementById('landing-how').scrollIntoView()
  document.getElementById('landing-how-title').focus({ preventScroll: true })
}

/** A first screen with one button, then a short explanation for anyone who scrolls. */
export default function Landing({ onStart }) {
  const [movies, setMovies] = useState([])
  const [reel, setReel] = useState({ posters: [], fromPool: false })

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    const get = (path) => fetch(`${API}${path}`, { signal })
      .then((res) => (res.ok ? res.json() : null))
      .catch(() => null)
    const trending = get('/api/trending?limit=20').then((data) => (Array.isArray(data) ? data : []))

    trending.then((data) => {
      if (!signal.aborted) setMovies(data.filter((m) => m.poster_url).map((m) => ({ ...m, poster_url: smallPoster(m.poster_url) })))
    })
    get('/api/poster-pool').then(async (data) => {
      const size = reelPosterSize(window.devicePixelRatio)
      const pool = parsePool(data, size)
      const posters = pool.length ? pool : trendingPosters(await trending, size)
      if (!signal.aborted) setReel({ posters, fromPool: pool.length > 0 })
    })
    return () => controller.abort()
  }, [])

  // The app reads the search from the address when it mounts, during the intro.
  function search(query) {
    window.history.replaceState(window.history.state, '', getExampleHref(window.location.href, query))
    onStart()
  }

  return (
    <main className="landing-page">
      <div className="landing">
        <PosterReel posters={reel.posters} />
        <div className="landing-shade" aria-hidden="true" />
        <div className="landing-projector" aria-hidden="true">
          <div className="landing-beam" />
        </div>
        <div className="landing-content">
          <span className="landing-brand"><Logo size={56} /> CineDNA</span>
          <h1>Find a movie <span>by how it feels.</span></h1>
          <p>Type a mood or a movie you loved. Get picks, trailers and where to stream them.</p>
          <button type="button" className="landing-start" onClick={onStart} autoFocus>
            Start finding movies <ArrowRight size={20} aria-hidden="true" />
          </button>
          <a className="landing-more" href="#landing-how" onClick={showHowItWorks}>See how it works</a>
        </div>
        {reel.fromPool && (
          <p className="landing-caption">The best of Tamil, Telugu, Malayalam, Kannada and Hollywood cinema, plus top TV</p>
        )}
      </div>
      <LandingDetails movie={movies[0]} onSearch={search} />
    </main>
  )
}
