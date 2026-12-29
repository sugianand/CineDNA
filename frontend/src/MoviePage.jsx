import { useEffect, useRef, useState } from 'react'
import { ArrowRight, X } from 'lucide-react'
import { DetailsBackdrop, DetailsCast, DetailsCredits, DetailsFacts, DetailsTrailer } from './MovieDetails.jsx'
import ShareButton from './ShareButton.jsx'
import SimilarRow from './SimilarRow.jsx'
import WhereToWatch from './WhereToWatch.jsx'
import { handleDialogKeyDown } from './dialogFocus.js'
import { getMovieShareUrl } from './shareLinks.js'
import './movie-page.css'

const DNA_CELLS = 20

function prettyTrait(name) {
  return name
    .split('_')
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ')
}

/** Long titles step down so they stay a headline and not a paragraph. */
function titleSize(title) {
  if (title.length > 34) return ' is-very-long'
  if (title.length > 16) return ' is-long'
  return ''
}

/** Trait strengths as rows of marquee bulbs, lit the first time they are seen. */
function DnaReadout({ dimensions }) {
  const list = useRef(null)
  const [seen, setSeen] = useState(false)

  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') {
      setSeen(true)
      return undefined
    }
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return
      setSeen(true)
      observer.disconnect()
    })
    observer.observe(list.current)
    return () => observer.disconnect()
  }, [])

  return (
    <section className="mp-section" aria-labelledby="mp-dna-heading">
      <div className="mp-heading">
        <h3 id="mp-dna-heading">Movie DNA</h3>
        <p>How strongly each trait shows up, from 0 to 100.</p>
      </div>
      <ul ref={list} className={`mp-dna${seen ? ' is-seen' : ''}`}>
        {Object.entries(dimensions)
          .sort((a, b) => b[1] - a[1])
          .map(([name, value]) => {
            const lit = Math.round((value / 100) * DNA_CELLS)
            return (
              <li key={name}>
                <span className="mp-dna-name">{prettyTrait(name)}</span>
                <span className="mp-dna-cells" aria-hidden="true">
                  {Array.from({ length: DNA_CELLS }, (_, cell) => (
                    <i key={cell} className={cell < lit ? 'lit' : undefined} style={{ '--cell': cell }} />
                  ))}
                </span>
                <span className="mp-dna-value">{value}<span className="mp-sr"> out of 100</span></span>
              </li>
            )
          })}
      </ul>
    </section>
  )
}

/** The movie dialog, laid out like a film's one-sheet. */
export default function MoviePage({ api, selected, details, panelRef, poster, actions, onClose, onFindMore, onOpenMovie }) {
  const { movie, score, why } = selected
  const movieKey = movie.source_id || movie.title
  const shownKey = useRef(movieKey)

  // Another movie in the same dialog starts at its top, with focus inside:
  // the suggestion that was clicked has gone.
  useEffect(() => {
    if (shownKey.current === movieKey) return
    shownKey.current = movieKey
    const panel = panelRef.current
    panel.parentElement.scrollTop = 0
    panel.querySelector('.mp-close')?.focus({ preventScroll: true })
  }, [movieKey, panelRef])

  return (
    <div
      className="profile-backdrop mp-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <section
        ref={panelRef}
        className="profile-panel mp-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="movie-dna-title"
        onKeyDown={(event) => handleDialogKeyDown(event, event.currentTarget, onClose)}
      >
        <div className="mp-close-rail">
          <button type="button" className="profile-close mp-close" aria-label="Close Movie DNA profile" onClick={onClose}>
            <X size={20} />
          </button>
        </div>

        <header className="mp-marquee">
          <DetailsBackdrop details={details} />
          <div className="mp-billing">
            <h2 id="movie-dna-title" className={`mp-title${titleSize(movie.title)}`}>{movie.title}</h2>
            <p className="mp-meta">
              <span>{movie.year || 'Year unknown'}</span>
              <span>{movie.country}</span>
              <span>{movie.genres.join(' / ')}</span>
            </p>
          </div>
        </header>

        <div className="mp-lead">
          <div className="mp-poster">{poster}</div>
          <div className="mp-copy">
            {score != null && (
              <p className="mp-match"><strong>{Math.round(score)}%</strong> match for your search</p>
            )}
            <DetailsFacts details={details} />
            <p className="mp-overview">{details?.overview || movie.summary}</p>
            <p className="mp-why">{why}</p>
            {movie.themes.length > 0 && (
              <ul className="mp-themes" aria-label="Themes">
                {movie.themes.map((theme) => <li key={theme}>{theme}</li>)}
              </ul>
            )}
          </div>
          <div className="mp-actions">
            {actions}
            <ShareButton
              key={movieKey}
              title={`${movie.title} on CineDNA`}
              url={getMovieShareUrl(window.location.href, movie)}
              label={`Share ${movie.title}`}
              className="mp-share"
            />
          </div>
        </div>

        <div className="mp-sheet">
          <WhereToWatch api={api} movie={movie} />
          <DetailsTrailer key={`trailer-${movieKey}`} details={details} title={movie.title} />
          <DetailsCast key={`cast-${movieKey}`} details={details} />
          <DnaReadout key={`dna-${movieKey}`} dimensions={movie.dimensions} />
          <DetailsCredits details={details} title={movie.title} />
          <button type="button" className="mp-similar" onClick={() => onFindMore(movie)}>
            Find more like {movie.title} <ArrowRight size={17} aria-hidden="true" />
          </button>
          <SimilarRow key={`similar-${movieKey}`} api={api} movie={movie} onOpen={onOpenMovie} />
        </div>
      </section>
    </div>
  )
}
