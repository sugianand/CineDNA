import { Bookmark, BookmarkCheck, Play, Star } from 'lucide-react'
import { useMovieDetails } from './MovieDetails.jsx'
import './feature-pick.css'

const LONG_TITLE = 18
const VERY_LONG_TITLE = 32

function titleSize(title) {
  if (title.length > VERY_LONG_TITLE) return ' is-very-long'
  return title.length > LONG_TITLE ? ' is-long' : ''
}

/** The #1 result in the spotlight: a wide still with the film's poster and name. */
export default function FeaturePick({ api, result, saved, onOpen, onToggleSave }) {
  const { movie, score, why } = result
  const details = useMovieDetails(api, movie)
  const backdrop = details?.backdrop_url
  const poster = movie.poster_url || details?.poster_url
  const cast = details?.cast?.slice(0, 3) ?? []
  const facts = [
    movie.year,
    details?.runtime && `${Math.floor(details.runtime / 60)}h ${details.runtime % 60}m`,
    movie.genres.slice(0, 3).join(', '),
  ].filter(Boolean)

  return (
    // Keyed by movie, so the still settles in once for each new top pick.
    <article
      key={`${movie.source || 'cinedna'}-${movie.source_id || movie.title}`}
      className="feature-pick"
      aria-label={`Top pick: ${movie.title}`}
    >
      <div className="fp-still" aria-hidden="true">
        {backdrop && <img src={backdrop} alt="" />}
      </div>

      <div className="fp-inner">
        {poster && (
          <div className="fp-sheet">
            <button type="button" className="fp-poster" onClick={onOpen} aria-label={`Open ${movie.title}`}>
              <img src={poster} alt="" />
            </button>
          </div>
        )}

        <div className="fp-copy">
          <h3 className={`fp-title${titleSize(movie.title)}`}>{movie.title}</h3>
          <div className="fp-facts">
            {score != null && <p className="match"><strong>{Math.round(score)}%</strong> match</p>}
            {facts.map((fact) => <span key={fact}>{fact}</span>)}
            {details?.rating ? (
              <span className="fp-rating">
                <Star size={14} fill="currentColor" aria-hidden="true" /> {details.rating}
              </span>
            ) : null}
          </div>
          {why && <p className="fp-why">{why}</p>}
          {cast.length > 0 && (
            <p className="fp-cast">Starring {cast.map((person) => <span key={person.name}>{person.name}</span>)}</p>
          )}
          <div className="fp-actions">
            <button type="button" className="fp-primary" onClick={onOpen}>
              {details?.trailer_youtube_key ? <><Play size={17} fill="currentColor" aria-hidden="true" /> Trailer and details</> : 'See details'}
            </button>
            <button type="button" className={`fp-secondary${saved ? ' is-saved' : ''}`} onClick={() => onToggleSave(movie)} aria-pressed={saved}>
              {saved ? <BookmarkCheck size={17} aria-hidden="true" /> : <Bookmark size={17} aria-hidden="true" />}
              {saved ? 'On your watchlist' : 'Save for later'}
            </button>
          </div>
        </div>
      </div>
    </article>
  )
}
