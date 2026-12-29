import { getEmptyResultsCopy } from './searchRouting.js'

export const INITIAL_VIBE_RESULTS = 12
/** How many more each "Show more" reveals. */
export const VIBE_RESULTS_STEP = 24
export const MAX_VIBE_RESULTS = 60
/** The most /api/for-you has accepted, for a server that still caps it there. */
export const FOR_YOU_FALLBACK_LIMIT = 20
export const TITLE_RESULT_LIMIT = 6

/** The watchlist is shown through the same results section as a search. */
export const WATCHLIST_RESPONSE = {
  query: 'Watchlist',
  kind: 'watchlist',
  intent: { explanation: 'Movies you saved to watch later. Tap the bookmark again to remove one.' },
}

export function withSavedMovies(response, watchlist) {
  return { ...response, results: watchlist.map((movie) => ({ movie, score: null, why: '' })) }
}

/**
 * Splits a response into the featured top pick, the cards in the grid and the
 * number still hidden behind "Show more". Only vibe searches feature and page.
 */
export function getResultsLayout({ results, responseMode, isWatchlist, visibleLimit }) {
  const ranked = responseMode === 'vibe' && !isWatchlist
  const showFeature = ranked && results.length > 1
  const featured = showFeature ? 1 : 0
  const visibleResults = ranked ? results.slice(featured, visibleLimit) : results
  const remaining = results.length - visibleResults.length - featured
  return { showFeature, visibleResults, remaining, shownCount: visibleResults.length + featured }
}

export function getResultsTitle(total, responseMode) {
  if (responseMode === 'title') {
    if (total === 0) return 'No matching title found'
    return `${total} title ${total === 1 ? 'match' : 'matches'}`
  }
  return total > 0 ? `${total} movies ranked for your vibe` : 'No strong matches yet'
}

export function getResultsStatus({ total, shownCount, responseMode }) {
  if (responseMode !== 'vibe' || total <= INITIAL_VIBE_RESULTS) return ''
  return `Showing ${shownCount} of ${total} ranked movies`
}

export function getResultsEmptyCopy({ isWatchlist, responseMode, intent }) {
  if (isWatchlist) {
    return {
      heading: 'Your watchlist is empty',
      description: 'Tap the bookmark on any movie to save it here for later.',
      action: 'Find something to watch',
    }
  }
  return getEmptyResultsCopy(responseMode, intent)
}

/** The size of the next "Show more" step, given how many are still hidden. */
export function getNextRevealCount(remaining) {
  return Math.min(remaining, VIBE_RESULTS_STEP)
}
