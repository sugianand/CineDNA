import { MAX_SEARCH_QUERY_LENGTH } from './searchRouting.js'

const VALID_SEARCH_MODES = new Set(['vibe', 'title'])
const MOVIE_DNA_DIMENSIONS = new Set([
  'emotional_intensity',
  'narrative_complexity',
  'visual_spectacle',
  'pacing',
  'mystery',
  'romance',
  'darkness',
  'humor',
  'plot_twists',
  'action',
  'character_depth',
  'world_building',
  'dialogue_density',
  'rewatchability',
])
const MAX_RECENT_SEARCHES = 5

function isStringArray(value) {
  return Array.isArray(value) && value.every((item) => typeof item === 'string')
}

function isNonBlankString(value) {
  return typeof value === 'string' && value.trim().length > 0
}

function isOptionalString(movie, key, nullable = true) {
  if (!(key in movie)) return true
  if (nullable && movie[key] === null) return true
  return typeof movie[key] === 'string'
}

function isValidReferenceMovie(movie) {
  return Boolean(
    movie
    && typeof movie === 'object'
    && isNonBlankString(movie.title)
    && Number.isInteger(movie.year)
    && movie.year >= 0
    && isNonBlankString(movie.country)
    && isStringArray(movie.genres)
    && movie.genres.length > 0
    && movie.genres.every(isNonBlankString)
    && isStringArray(movie.themes)
    && movie.themes.every(isNonBlankString)
    && movie.dimensions
    && typeof movie.dimensions === 'object'
    && !Array.isArray(movie.dimensions)
    && Object.keys(movie.dimensions).length > 0
    && Object.keys(movie.dimensions).every((name) => MOVIE_DNA_DIMENSIONS.has(name))
    && Object.values(movie.dimensions).every(
      (value) => Number.isInteger(value) && value >= 0 && value <= 100,
    )
    && isNonBlankString(movie.summary)
    && isOptionalString(movie, 'source', false)
    && isOptionalString(movie, 'source_id')
    && isOptionalString(movie, 'original_title')
    && isOptionalString(movie, 'poster_url')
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
