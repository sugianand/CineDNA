import { useEffect, useState } from 'react'

/** A horizontally scrolling row of this week's trending posters. */
export default function TrendingRow({ api, onOpen }) {
  const [movies, setMovies] = useState([])

  useEffect(() => {
    const controller = new AbortController()
    fetch(`${api}/api/trending?limit=16`, { signal: controller.signal })
      .then((res) => (res.ok ? res.json() : []))
      .then((data) => setMovies(Array.isArray(data) ? data.filter((m) => m.poster_url) : []))
      .catch(() => {})
    return () => controller.abort()
  }, [api])

  if (movies.length === 0) return null

  return (
    <section className="trending" aria-labelledby="trending-title">
      <div className="section-heading">
        <h2 id="trending-title">Trending this week</h2>
        <p>What people are watching right now. Tap one for cast, trailer and where to stream.</p>
      </div>
      <ul className="trending-row">
        {movies.map((movie) => (
          <li key={movie.source_id || movie.title}>
            <button type="button" onClick={() => onOpen(movie)} aria-label={`${movie.title} (${movie.year})`}>
              <img src={movie.poster_url} alt="" loading="lazy" />
              <strong>{movie.title}</strong>
              <span>{movie.year || ''}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
