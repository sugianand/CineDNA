import { Dna, X } from 'lucide-react'
import { API } from './api.js'
import { handleDialogKeyDown } from './dialogFocus.js'
import { RateButtons, SaveButton } from './MovieActions.jsx'
import MoviePage from './MoviePage.jsx'
import MoviePoster from './MoviePoster.jsx'
import { withFallbackPoster } from './posterHelpers.js'
import { ratingFor } from './taste.js'
import { isSaved } from './watchlist.js'

/** Stands in for the movie page while a linked movie loads, or if it cannot. */
function ProfileStatus({ panelRef, loading, error, onClose }) {
  return (
    <div className="profile-backdrop">
      <section
        ref={panelRef}
        className="profile-panel"
        role="dialog"
        aria-modal="true"
        aria-label="Movie details"
        onKeyDown={(event) => handleDialogKeyDown(event, event.currentTarget, onClose)}
      >
        <button className="profile-close" aria-label="Close movie details" onClick={onClose}>
          <X size={20} />
        </button>
        <div className="movie-profile-status" role="status">
          <Dna size={28} />
          <h2>{loading ? 'Loading movie details…' : 'Movie unavailable'}</h2>
          {error && <p>{error}</p>}
        </div>
      </section>
    </div>
  )
}

/** Renders whichever state the movie dialog is in, or nothing when closed. */
export default function MovieProfileDialog({
  profile, watchlist, taste, onToggleSave, onRate, onFindMore,
}) {
  const { selected, details, loading, error, panelRef, closeMovie } = profile

  return (
    <>
      {!selected && (loading || error) && (
        <ProfileStatus panelRef={panelRef} loading={loading} error={error} onClose={closeMovie} />
      )}

      {selected && (
        <MoviePage
          api={API}
          selected={selected}
          details={details}
          panelRef={panelRef}
          onClose={closeMovie}
          onFindMore={onFindMore}
          onOpenMovie={(movie) => profile.openMovie(movie, null, `Suggested because you opened ${selected.movie.title}.`)}
          poster={(
            <MoviePoster
              key={selected.movie.source_id || selected.movie.title}
              movie={withFallbackPoster(selected.movie, details)}
              large
            />
          )}
          actions={(
            <>
              <SaveButton saved={isSaved(watchlist, selected.movie)} movie={selected.movie} onToggle={onToggleSave} labelled />
              <span>Seen it? Rate it to tune your picks</span>
              <RateButtons movie={selected.movie} rating={ratingFor(taste, selected.movie)} onRate={onRate} />
            </>
          )}
        />
      )}
    </>
  )
}
