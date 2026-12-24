import { validateSearchQuery } from './searchRouting.js'

/**
 * The search named by ?q= and ?mode=, or null when there is none worth running.
 * Anything but mode=title is a vibe search.
 */
export function parseSearchLink(search) {
  const params = new URLSearchParams(search)
  const mode = params.get('mode') === 'title' ? 'title' : 'vibe'
  const { query, error } = validateSearchQuery(params.get('q'), mode)
  return error ? null : { query, mode }
}

/** The address of a search's results, with any open movie left behind. */
export function getSearchHref(currentHref, { query, mode }) {
  const url = new URL(currentHref, 'http://localhost')
  for (const name of ['movie', 'source', 'source_id', 'year']) url.searchParams.delete(name)
  url.searchParams.set('q', query)
  url.searchParams.set('mode', mode)
  return `${url.pathname}${url.search}`
}

/** The same address once its search results are no longer on screen. */
export function getSearchExitHref(currentHref) {
  const url = new URL(currentHref, 'http://localhost')
  url.searchParams.delete('q')
  url.searchParams.delete('mode')
  return `${url.pathname}${url.search}${url.hash}`
}
