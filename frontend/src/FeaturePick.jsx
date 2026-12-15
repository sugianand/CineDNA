import { Bookmark, BookmarkCheck, Play, Star } from 'lucide-react'
import { useMovieDetails } from './MovieDetails.jsx'

/** The #1 result, shown big: backdrop, poster, why it fits and quick actions. */
export default function FeaturePick({ api, result, saved, onOpen, onToggleSave }) {
  const { movie, score, why } = result
  const details = useMovieDetails(api, movie)
  const backdrop = details?.backdrop_url
  const poster = movie.poster_url || details?.poster_url
  const facts = [
    movie.year,
    details?.runtime && `${Math.floor(details.runtime / 60)}h ${details.runtime % 60}m`,
    movie.genres.slice(0, 3).join(', '),
  ].filter(Boolean)

  return (
    <article className="feature-pick" aria-label={`Top pick: ${movie.title}`}>
      {backdrop && <img className="feature-backdrop" src={backdrop} alt="" aria-hidden="true" />}
      <div className="feature-inner">
        {poster && (
          <button type="button" className="feature-poster" onClick={onOpen} aria-label={`Open ${movie.title}`}>
            <img src={poster} alt="" />
          </button>
        )}
        <div className="feature-copy">
          <p className="feature-label">
            Top pick{score != null && <> · <strong>{Math.round(score)}% match</strong></>}
          </p>
          <h3>{movie.title}</h3>
          <p className="feature-facts">
            {facts.join('  ·  ')}
            {details?.rating ? <span className="feature-rating"><Star size={14} aria-hidden="true" /> {details.rating}</span> : null}
          </p>
          {why && <p className="feature-why">{why}</p>}
          {details?.cast?.length > 0 && (
            <p className="feature-cast">With {details.cast.slice(0, 3).map((c) => c.name).join(', ')}</p>
          )}
          <div className="feature-actions">
            <button type="button" className="feature-primary" onClick={onOpen}>
              {details?.trailer_youtube_key ? <><Play size={17} fill="currentColor" aria-hidden="true" /> Trailer and details</> : 'See details'}
            </button>
            <button type="button" className={`feature-secondary${saved ? ' is-saved' : ''}`} onClick={() => onToggleSave(movie)} aria-pressed={saved}>
              {saved ? <BookmarkCheck size={17} aria-hidden="true" /> : <Bookmark size={17} aria-hidden="true" />}
              {saved ? 'On your watchlist' : 'Save for later'}
            </button>
          </div>
        </div>
      </div>
    </article>
  )
}
