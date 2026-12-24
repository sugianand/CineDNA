import { MAX_SEARCH_QUERY_LENGTH } from './searchRouting.js'
import { isStoredMovie } from './storedMovies.js'

const VALID_SEARCH_MODES = new Set(['vibe', 'title'])
const MAX_RECENT_SEARCHES = 5

function isNonBlankString(value) {
  return typeof value === 'string' && value.trim().length > 0
}

// A reference movie drives a search, so it also needs real content to match on.
function isValidReferenceMovie(movie) {
  return Boolean(
    isStoredMovie(movie)
    && isNonBlankString(movie.country)
    && movie.genres.length > 0
    && movie.genres.every(isNonBlankString)
    && movie.themes.every(isNonBlankString)
    && Object.keys(movie.dimensions).length > 0
    && isNonBlankString(movie.summary)
  )
}

function normalizeSearch(entry) {
  if (typeof entry === 'string') {
    const query = entry.trim().replace(/\s+/g, ' ')
    if (!query || query.length > MAX_SEARCH_QUERY_LENGTH) return null

    // Legacy entries did not record their mode. Searches shorter than three
    // characters could only have succeeded as title searches.
    return { query, mode: query.length < 3 ? 'title' : 'vibe' }
  }

  if (!entry || typeof entry.query !== 'string' || !VALID_SEARCH_MODES.has(entry.mode)) {
    return null
  }

  const query = entry.query.trim().replace(/\s+/g, ' ')
  if (!query || query.length > MAX_SEARCH_QUERY_LENGTH) return null

  if ('referenceMovie' in entry) {
    if (!isValidReferenceMovie(entry.referenceMovie)) return null
    return { query, mode: entry.mode, referenceMovie: entry.referenceMovie }
  }

  return { query, mode: entry.mode }
}

export function getRecentSearchKey({ query, referenceMovie }) {
  const normalizedQuery = query.toLowerCase()
  if (!referenceMovie) return JSON.stringify([normalizedQuery])

  const { source, source_id: sourceId, year } = referenceMovie
  return JSON.stringify(sourceId
    ? [normalizedQuery, source, sourceId]
    : [normalizedQuery, source, year])
}

export function parseRecentSearches(serialized) {
  try {
    const entries = JSON.parse(serialized || '[]')
    if (!Array.isArray(entries)) return []

    const recent = new Map()
    for (const entry of entries) {
      const search = normalizeSearch(entry)
      if (!search) continue

      const key = getRecentSearchKey(search)
      if (!recent.has(key)) recent.set(key, search)
      if (recent.size === MAX_RECENT_SEARCHES) break
    }
    return [...recent.values()]
  } catch {
    return []
  }
}

export function updateRecentSearches(current, query, mode, referenceMovie = null) {
  const nextSearch = normalizeSearch({
    query,
    mode,
    ...(referenceMovie ? { referenceMovie } : {}),
  })
  if (!nextSearch) return current

  const nextKey = getRecentSearchKey(nextSearch)
  return [
    nextSearch,
    ...current.filter((entry) => getRecentSearchKey(entry) !== nextKey),
  ].slice(0, MAX_RECENT_SEARCHES)
}

const RECENT_SEARCHES_KEY = 'cinedna:recent-searches'

export function loadRecentSearches() {
  try {
    return parseRecentSearches(localStorage.getItem(RECENT_SEARCHES_KEY))
  } catch {
    return []
  }
}

export function storeRecentSearches(searches) {
  try {
    localStorage.setItem(RECENT_SEARCHES_KEY, JSON.stringify(searches))
  } catch {
    // Search still works when browser storage is unavailable.
  }
}
