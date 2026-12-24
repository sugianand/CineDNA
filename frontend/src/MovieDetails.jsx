import { useCallback, useEffect, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight, Play, Star } from 'lucide-react'

function formatRuntime(minutes) {
  if (!minutes) return null
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  return h ? `${h}h ${m}m` : `${m}m`
}

function formatMoney(value) {
  if (!value) return null
  return value >= 1e9 ? `$${(value / 1e9).toFixed(1)}B` : `$${Math.round(value / 1e6)}M`
}

/** Loads cast, crew, trailer and artwork for one movie. */
export function useMovieDetails(api, movie) {
  const [details, setDetails] = useState(null)
  const title = movie?.title
  const year = movie?.year
  const source = movie?.source
  const sourceId = movie?.source_id
  useEffect(() => {
    if (!title) {
      setDetails(null)
      return undefined
    }
    const controller = new AbortController()
    const params = new URLSearchParams({ title })
    if (year) params.set('year', String(year))
    if (source === 'tmdb' && sourceId) params.set('source_id', sourceId)
    setDetails(null)
    fetch(`${api}/api/details?${params}`, { signal: controller.signal })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => setDetails(data && data.found ? data : { found: false }))
      .catch((error) => { if (error?.name !== 'AbortError') setDetails({ found: false }) })
    return () => controller.abort()
  }, [api, title, year, source, sourceId])
  return details
}

export function DetailsBackdrop({ details }) {
  if (!details?.backdrop_url) return <div className="mp-still mp-still-empty" aria-hidden="true" />
  return (
    <div className="mp-still" aria-hidden="true">
      <img src={details.backdrop_url} alt="" />
    </div>
  )
}

export function DetailsFacts({ details }) {
  if (!details) return <p className="mp-note" role="status">Loading cast and crew…</p>
  if (!details.found) return null
  const facts = [
    details.rating && { label: 'TMDB rating', value: (<><Star size={14} fill="currentColor" aria-hidden="true" /> {details.rating}<small>/10</small></>) },
    details.runtime && { label: 'Runtime', value: formatRuntime(details.runtime) },
    details.certification && { label: 'Rated', value: details.certification },
    details.release_date && { label: 'Released', value: new Date(`${details.release_date}T00:00:00`).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }) },
  ].filter(Boolean)
  return (
    <>
      {details.tagline && <p className="mp-tagline">“{details.tagline}”</p>}
      <dl className="mp-facts">
        {facts.map((fact) => (
          <div key={fact.label}>
            <dt>{fact.label}</dt>
            <dd>{fact.value}</dd>
          </div>
        ))}
      </dl>
    </>
  )
}

export function DetailsTrailer({ details, title }) {
  const [playing, setPlaying] = useState(false)
  const screen = useRef(null)

  // The play button disappears, so keep focus (and Escape) inside the dialog.
  useEffect(() => {
    if (playing) screen.current?.focus({ preventScroll: true })
  }, [playing])

  if (!details?.found || !details.trailer_youtube_key) return null
  return (
    <section className="mp-section" aria-label="Trailer">
      <div className="mp-heading"><h3>Trailer</h3></div>
      <div className="mp-screen" ref={screen} tabIndex={-1}>
        {playing ? (
          <iframe
            src={`https://www.youtube-nocookie.com/embed/${details.trailer_youtube_key}?autoplay=1&rel=0`}
            title={`${title} trailer`}
            allow="autoplay; encrypted-media; picture-in-picture"
            allowFullScreen
          />
        ) : (
          <button type="button" className="mp-play" onClick={() => setPlaying(true)}>
            <img src={`https://i.ytimg.com/vi/${details.trailer_youtube_key}/hqdefault.jpg`} alt="" />
            <span><Play size={20} fill="currentColor" aria-hidden="true" /> Play trailer</span>
          </button>
        )}
      </div>
    </section>
  )
}

/** Cast headshots as frames on a strip of film. */
export function DetailsCast({ details }) {
  const strip = useRef(null)
  const [edges, setEdges] = useState({ overflow: false, start: true, end: false })
  const count = details?.found ? details.cast?.length ?? 0 : 0

  const measure = useCallback(() => {
    const el = strip.current
    if (!el) return
    const max = el.scrollWidth - el.clientWidth
    setEdges({ overflow: max > 1, start: el.scrollLeft <= 1, end: el.scrollLeft >= max - 1 })
  }, [])

  useEffect(() => {
    measure()
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [count, measure])

  if (!count) return null

  // The global reduced-motion rule makes this scroll instant.
  const step = (direction) => strip.current.scrollBy({ left: direction * strip.current.clientWidth * 0.8 })

  return (
    <section className="mp-section" aria-label="Cast">
      <div className="mp-heading">
        <h3>Cast</h3>
        {edges.overflow && (
          <div className="mp-arrows">
            {/* aria-disabled, not disabled: a focused arrow must not drop focus. */}
            <button type="button" aria-label="Scroll cast back" aria-disabled={edges.start} onClick={() => step(-1)}>
              <ChevronLeft size={20} aria-hidden="true" />
            </button>
            <button type="button" aria-label="Scroll cast forward" aria-disabled={edges.end} onClick={() => step(1)}>
              <ChevronRight size={20} aria-hidden="true" />
            </button>
          </div>
        )}
      </div>
      <ul className="mp-strip" ref={strip} onScroll={measure} tabIndex={0} aria-label="Cast members">
        {details.cast.map((person) => (
          <li key={`${person.name}-${person.character}`}>
            {person.profile_url ? (
              <img src={person.profile_url} alt="" loading="lazy" />
            ) : (
              <span className="mp-initial" aria-hidden="true">{person.name[0]}</span>
            )}
            <strong>{person.name}</strong>
            {person.character && <span>{person.character}</span>}
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Crew set like the billing block at the foot of a poster, plus the IMDb link. */
export function DetailsCredits({ details, title }) {
  if (!details?.found) return null

  const crew = [
    details.directors?.length && ['Directed by', details.directors.join(', ')],
    details.writers?.length && ['Written by', details.writers.join(', ')],
    details.composer && ['Music', details.composer],
    details.cinematographer && ['Cinematography', details.cinematographer],
  ].filter(Boolean)
  const business = [
    details.languages?.length && ['Language', details.languages.join(', ')],
    formatMoney(details.budget) && ['Budget', formatMoney(details.budget)],
    formatMoney(details.revenue) && ['Box office', formatMoney(details.revenue)],
  ].filter(Boolean)

  if (!crew.length && !business.length && !details.imdb_id) return null

  const list = (rows, className) => rows.length > 0 && (
    <dl className={className}>
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  )

  return (
    <section className="mp-credits" aria-label={`Credits for ${title}`}>
      {list(crew, 'mp-crew')}
      {list(business, 'mp-business')}
      {details.imdb_id && (
        <a href={`https://www.imdb.com/title/${details.imdb_id}/`} target="_blank" rel="noreferrer">
          Open on IMDb
        </a>
      )}
    </section>
  )
}
