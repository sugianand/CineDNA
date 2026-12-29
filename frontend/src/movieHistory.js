/**
 * History entries for movies opened inside the app. Each entry keeps its movie,
 * so Back and Forward between suggestions need no lookup, and counts how many
 * movie entries are stacked, so closing the page can step over all of them.
 */
import { getMovieProfileHref, parseMovieProfileLink } from './movieLinks.js'
import { canStepBackFromProfile, profileHistoryState } from './viewNavigation.js'

/** State for a newly pushed movie entry, given the entry it is pushed on. */
export function movieHistoryState(currentState, currentSearch, selected) {
  const onMovie = Boolean(parseMovieProfileLink(currentSearch))
  const inApp = canStepBackFromProfile(currentState)
  return {
    // Keeps the search behind the movie, such as a "More like this" reference.
    ...currentState,
    ...profileHistoryState(),
    cinednaMovie: selected,
    cinednaDepth: onMovie && inApp ? (currentState.cinednaDepth ?? 1) + 1 : 1,
    // Under a movie opened from a shared link is another movie, not the app.
    cinednaOverLink: onMovie && (!inApp || Boolean(currentState.cinednaOverLink)),
  }
}

/** How many entries closing should step back over; 0 means rewrite this one instead. */
export function getCloseSteps(state) {
  if (!canStepBackFromProfile(state) || state.cinednaOverLink) return 0
  return state.cinednaDepth ?? 1
}

/** The movie kept in this entry, if it is the one the URL names. */
export function getStoredMovie(state, search) {
  const stored = state?.cinednaMovie
  if (!stored?.movie?.title || !Array.isArray(stored.movie.genres)) return null
  const expected = new URLSearchParams(getMovieProfileHref(stored.movie, search))
  const actual = new URLSearchParams(search)
  const same = ['movie', 'source', 'source_id', 'year'].every((key) => expected.get(key) === actual.get(key))
  return same ? stored : null
}
