import { useEffect, useState } from 'react'
import { Play, Star } from 'lucide-react'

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
  if (!details?.backdrop_url) return <div className="detail-backdrop detail-backdrop-empty" aria-hidden="true" />
  return (
    <div className="detail-backdrop" aria-hidden="true">
      <img src={details.backdrop_url} alt="" />
    </div>
  )
}

export function DetailsFacts({ details }) {
  if (!details) return <p className="detail-loading">Loading cast and crew…</p>
  if (!details.found) return null
  const facts = [
    details.rating && { label: 'TMDB rating', value: (<><Star size={14} aria-hidden="true" /> {details.rating}<small>/10</small></>) },
    details.runtime && { label: 'Runtime', value: formatRuntime(details.runtime) },
    details.certification && { label: 'Rated', value: details.certification },
    details.release_date && { label: 'Released', value: new Date(`${details.release_date}T00:00:00`).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }) },
  ].filter(Boolean)
  return (
    <>
      {details.tagline && <p className="detail-tagline">“{details.tagline}”</p>}
      <dl className="detail-facts">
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

export function DetailsBody({ details, title }) {
  const [playing, setPlaying] = useState(false)
  useEffect(() => setPlaying(false), [details?.tmdb_id])
  if (!details?.found) return null

  const crew = [
    details.directors?.length && ['Directed by', details.directors.join(', ')],
    details.writers?.length && ['Written by', details.writers.join(', ')],
    details.cinematographer && ['Cinematography', details.cinematographer],
    details.composer && ['Music', details.composer],
    details.languages?.length && ['Language', details.languages.join(', ')],
    formatMoney(details.budget) && ['Budget', formatMoney(details.budget)],
    formatMoney(details.revenue) && ['Box office', formatMoney(details.revenue)],
  ].filter(Boolean)

  return (
    <div className="detail-body">
      {details.trailer_youtube_key && (
        <section className="detail-trailer" aria-label="Trailer">
          {playing ? (
            <iframe
              src={`https://www.youtube-nocookie.com/embed/${details.trailer_youtube_key}?autoplay=1&rel=0`}
              title={`${title} trailer`}
              allow="autoplay; encrypted-media; picture-in-picture"
              allowFullScreen
            />
          ) : (
            <button type="button" className="trailer-poster" onClick={() => setPlaying(true)}>
              <img src={`https://i.ytimg.com/vi/${details.trailer_youtube_key}/hqdefault.jpg`} alt="" />
              <span className="trailer-play"><Play size={22} fill="currentColor" /> Play trailer</span>
            </button>
          )}
        </section>
      )}

      {details.cast?.length > 0 && (
        <section className="detail-cast" aria-label="Cast">
          <h3>Cast</h3>
          <ul>
            {details.cast.map((person) => (
              <li key={`${person.name}-${person.character}`}>
                {person.profile_url ? (
                  <img src={person.profile_url} alt="" loading="lazy" />
                ) : (
                  <span className="cast-initial" aria-hidden="true">{person.name[0]}</span>
                )}
                <strong>{person.name}</strong>
                {person.character && <span>{person.character}</span>}
              </li>
            ))}
          </ul>
        </section>
      )}

      {crew.length > 0 && (
        <dl className="detail-crew">
          {crew.map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      )}

      {details.imdb_id && (
        <a className="detail-link" href={`https://www.imdb.com/title/${details.imdb_id}/`} target="_blank" rel="noreferrer">
          Open on IMDb
        </a>
      )}
    </div>
  )
}
