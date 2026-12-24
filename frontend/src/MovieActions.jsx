import { Bookmark, BookmarkCheck, ThumbsDown, ThumbsUp } from 'lucide-react'

// Both stop propagation: they sit on cards that open the movie when clicked.

export function RateButtons({ movie, rating, onRate }) {
  return (
    <div className="rate-buttons" role="group" aria-label={`Rate ${movie.title}`}>
      <button
        type="button"
        className={rating === 'up' ? 'rated-up' : ''}
        aria-pressed={rating === 'up'}
        aria-label={`Like ${movie.title}`}
        onClick={(event) => { event.stopPropagation(); onRate(movie, 'up') }}
      >
        <ThumbsUp size={16} />
      </button>
      <button
        type="button"
        className={rating === 'down' ? 'rated-down' : ''}
        aria-pressed={rating === 'down'}
        aria-label={`Not for me: ${movie.title}`}
        onClick={(event) => { event.stopPropagation(); onRate(movie, 'down') }}
      >
        <ThumbsDown size={16} />
      </button>
    </div>
  )
}

export function SaveButton({ movie, saved, onToggle, labelled = false }) {
  const Icon = saved ? BookmarkCheck : Bookmark
  const visibleText = saved ? 'On your watchlist' : 'Save to watchlist'
  // A spoken name has to contain the visible text, so voice control can find it.
  const name = labelled
    ? `${visibleText}: ${movie.title}`
    : saved ? `Remove ${movie.title} from watchlist` : `Save ${movie.title} to watchlist`
  return (
    <button
      type="button"
      className={`save-button${saved ? ' is-saved' : ''}${labelled ? ' save-button-labelled' : ''}`}
      aria-pressed={saved}
      aria-label={name}
      onClick={(event) => { event.stopPropagation(); onToggle(movie) }}
    >
      <Icon size={16} />
      {labelled && <span>{visibleText}</span>}
    </button>
  )
}
