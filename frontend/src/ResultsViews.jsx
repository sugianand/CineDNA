import { ArrowRight } from 'lucide-react'
import ShareButton from './ShareButton.jsx'
import './show-more.css'

/** What CineDNA understood from the search, printed as a screening ticket. */
export function SearchTicket({ label, explanation, highlights }) {
  return (
    <div className="search-ticket">
      <p className="search-ticket-stub">{label}</p>
      <div className="search-ticket-body">
        <p>{explanation}</p>
        {highlights.length > 0 && (
          <ul aria-label="Interpreted search details">
            {highlights.map(({ label: detail, kind }) => (
              <li className={`search-chip search-chip-${kind}`} key={`${kind}-${detail}`}>
                {detail}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

export function ResultsHeading({ headingRef, title, status, share, onStartOver }) {
  return (
    <div className="results-heading">
      <div>
        <h2 ref={headingRef} tabIndex={-1}>{title}</h2>
        {status && <p role="status">{status}</p>}
      </div>
      <div className="results-tools">
        {share && (
          <ShareButton
            key={share.url}
            title={share.title}
            url={share.url}
            label="Share these results"
            className="start-over"
          />
        )}
        <button type="button" className="start-over" onClick={onStartOver}>Start a new search</button>
      </div>
    </div>
  )
}

export function WatchlistHeading({ headingRef, count, note, onStartOver }) {
  return (
    <div className="watchlist-heading">
      <div className="watchlist-marquee">
        <h2 ref={headingRef} tabIndex={-1}>Your watchlist</h2>
        {count > 0 && <p>{count} {count === 1 ? 'movie' : 'movies'}</p>}
      </div>
      <div className="watchlist-note">
        {count > 0 && <p>{note}</p>}
        <button type="button" className="start-over" onClick={onStartOver}>Start a new search</button>
      </div>
    </div>
  )
}

/** A blank letterboard that says what happened and what to do next. */
export function EmptyState({ heading, description, action, onAction }) {
  return (
    <div className="empty-state">
      <h3>{heading}</h3>
      <p>{description}</p>
      <button type="button" onClick={onAction}>
        {action} <ArrowRight size={16} aria-hidden="true" />
      </button>
    </div>
  )
}

export function MoreResults({ count, shown, total, onShow }) {
  return (
    <>
      <div className="more-results">
        <button type="button" className="start-over" onClick={onShow}>
          Show {count} more {count === 1 ? 'movie' : 'movies'}
        </button>
      </div>
      <p className="more-count">Showing {shown} of {total}</p>
    </>
  )
}
