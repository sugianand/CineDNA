import { useEffect, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useSimilarMovies } from './hooks/useSimilarMovies.js'
import MoviePoster from './MoviePoster.jsx'
import { getMovieProfileHref } from './movieLinks.js'
import './similar-row.css'

const SKELETON_TILES = 6

// The w342 rendition is plenty for posters this small.
const smallPoster = (url) => url?.replace('//image.tmdb.org/t/p/w500/', '//image.tmdb.org/t/p/w342/')

/** "You might also like": a scrolling strip of movies close to the open one. */
export default function SimilarRow({ api, movie, onOpen }) {
  const movies = useSimilarMovies(api, movie)
  const [edges, setEdges] = useState({ start: true, end: true })
  const row = useRef(null)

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

  // Left and Right step between posters; the focused one scrolls into view.
  function handleKeyDown(event) {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
    const links = [...row.current.querySelectorAll('a')]
    const next = links[links.indexOf(event.target) + (event.key === 'ArrowRight' ? 1 : -1)]
    if (!next) return
    event.preventDefault()
    next.focus()
  }

  if (movies?.length === 0) return null

  // aria-disabled, not disabled: a button that reaches the end keeps keyboard focus.
  const arrow = (direction, label, Icon, atEdge) => (
    <button type="button" aria-label={label} aria-disabled={atEdge} onClick={() => scroll(direction)}>
      <Icon size={20} aria-hidden="true" />
    </button>
  )

  return (
    <section className="similar" aria-labelledby="similar-title" aria-busy={movies === null}>
      <div className="similar-head">
        <h3 id="similar-title">You might also like</h3>
        {!(edges.start && edges.end) && (
          <div className="similar-arrows">
            {arrow(-1, 'Previous suggestions', ChevronLeft, edges.start)}
            {arrow(1, 'Next suggestions', ChevronRight, edges.end)}
          </div>
        )}
      </div>
      {movies === null ? (
        <ul key="loading" className="similar-row" aria-hidden="true">
          {Array.from({ length: SKELETON_TILES }, (_, tile) => (
            <li key={tile}>
              <div className="skeleton skeleton-poster" />
              <div className="skeleton skeleton-title" />
            </li>
          ))}
        </ul>
      ) : (
        <ul key="loaded" ref={row} className="similar-row" onScroll={updateEdges} onKeyDown={handleKeyDown}>
          {movies.map((item) => (
            <li key={`${item.source_id || item.title}-${item.year}`}>
              <a
                href={getMovieProfileHref(item, window.location.search)}
                onClick={(event) => {
                  if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
                  event.preventDefault()
                  onOpen(item)
                }}
              >
                <span className="similar-poster" aria-hidden="true">
                  <MoviePoster movie={{ ...item, poster_url: smallPoster(item.poster_url) }} />
                </span>
                <strong>{item.title}</strong>
                <span className="similar-year">{item.year || ''}</span>
              </a>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
