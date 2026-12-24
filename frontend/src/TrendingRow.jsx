import { useEffect, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'

// The w342 rendition is plenty for posters this small.
const smallPoster = (url) => url.replace('//image.tmdb.org/t/p/w500/', '//image.tmdb.org/t/p/w342/')

const SKELETON_TILES = 8

/** A horizontally scrolling strip of this week's trending posters. */
export default function TrendingRow({ api, onOpen }) {
  // null until the request has finished.
  const [movies, setMovies] = useState(null)
  const [edges, setEdges] = useState({ start: true, end: true })
  const row = useRef(null)

  useEffect(() => {
    const controller = new AbortController()
    fetch(`${api}/api/trending?limit=16`, { signal: controller.signal })
      .then((res) => (res.ok ? res.json() : []))
      .then((data) => setMovies(Array.isArray(data) ? data.filter((m) => m.poster_url) : []))
      .catch(() => { if (!controller.signal.aborted) setMovies([]) })
    return () => controller.abort()
  }, [api])

  function updateEdges() {
    const list = row.current
    if (!list) return
    const start = list.scrollLeft <= 1
    const end = list.scrollLeft >= list.scrollWidth - list.clientWidth - 1
    setEdges((current) => (current.start === start && current.end === end ? current : { start, end }))
  }

  useEffect(() => {
    if (!row.current) return undefined
    updateEdges()
    const observer = new ResizeObserver(updateEdges)
    observer.observe(row.current)
    return () => observer.disconnect()
  }, [movies])

  function scroll(direction) {
    row.current.scrollBy({ left: direction * row.current.clientWidth * 0.8 })
  }

  if (movies?.length === 0) return null

  // aria-disabled, not disabled: a button that reaches the end keeps keyboard focus.
  const arrow = (direction, label, Icon, atEdge) => (
    <button type="button" aria-label={label} aria-disabled={atEdge} onClick={() => scroll(direction)}>
      <Icon size={20} aria-hidden="true" />
    </button>
  )

  return (
    <section className="trending" aria-labelledby="trending-title" aria-busy={movies === null}>
      <div className="trending-head">
        <div>
          <h2 id="trending-title">Now showing</h2>
          <p>Trending this week. Tap one for cast, trailer and where to stream.</p>
        </div>
        {!(edges.start && edges.end) && (
          <div className="trending-arrows">
            {arrow(-1, 'Scroll to earlier movies', ChevronLeft, edges.start)}
            {arrow(1, 'Scroll to more movies', ChevronRight, edges.end)}
          </div>
        )}
      </div>
      {movies === null ? (
        <ul key="loading" className="trending-row" aria-hidden="true">
          {Array.from({ length: SKELETON_TILES }, (_, tile) => (
            <li key={tile}>
              <div className="skeleton skeleton-poster" />
              <div className="skeleton skeleton-title" />
              <div className="skeleton skeleton-line short" />
            </li>
          ))}
        </ul>
      ) : (
        <ul key="loaded" ref={row} className="trending-row" onScroll={updateEdges}>
          {movies.map((movie) => (
            <li key={movie.source_id || movie.title}>
              <button type="button" onClick={() => onOpen(movie)}>
                <img src={smallPoster(movie.poster_url)} alt="" loading="lazy" />
                <strong>{movie.title}</strong>
                <span>{movie.year || ''}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
