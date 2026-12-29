import MoviePoster from './MoviePoster.jsx'
import './poster-card.css'

/** One search result: the poster, then a few lines and the actions. */
export default function PosterCard({ movie, score, why, matchLabel, href, onOpen, actions }) {
  return (
    <article className="movie-card poster-card" onClick={onOpen}>
      <div className="poster-sheet">
        <MoviePoster key={movie.poster_url} movie={movie} />
        {why && <div className="poster-why" aria-hidden="true"><p>{why}</p></div>}
      </div>

      <div className="movie-card-body">
        <h2>
          <a
            href={href}
            className="movie-title-link"
            onClick={(event) => {
              event.stopPropagation()
              if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
              event.preventDefault()
              onOpen()
            }}
          >
            {movie.title}
          </a>
        </h2>
        <div className="meta">
          <span>{movie.year || 'Year unknown'}</span>
          {movie.country && <span>{movie.country}</span>}
          {movie.genres.length > 0 && <span>{movie.genres.slice(0, 2).join(', ')}</span>}
        </div>

        {why && <p className="why">{why}</p>}

        <div className="movie-card-foot">
          {score != null && <p className="match"><strong>{score}%</strong> {matchLabel}</p>}
          <div className="card-actions">{actions}</div>
        </div>
      </div>
    </article>
  )
}
