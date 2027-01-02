/** Data for "You might also like": the request, what to show and a memory cache. */

export const SIMILAR_LIMIT = 20
const CACHE_MAX_AGE_MS = 5 * 60 * 1000

const cache = new Map()

function tmdbId(movie) {
  return movie.source === 'tmdb' && movie.source_id ? String(movie.source_id) : null
}

export function getSimilarKey(movie) {
  return JSON.stringify([tmdbId(movie), movie.title, movie.year ?? null])
}

export function getSimilarUrl(api, movie) {
  const params = new URLSearchParams({ title: movie.title, limit: String(SIMILAR_LIMIT) })
  if (movie.year) params.set('year', String(movie.year))
  if (tmdbId(movie)) params.set('source_id', tmdbId(movie))
  return `${api}/api/similar?${params}`
}

function isMovie(item) {
  return Boolean(item) && typeof item.title === 'string' && item.title.trim() !== ''
    // The movie page reads all of these.
    && Array.isArray(item.genres) && Array.isArray(item.themes)
    && item.dimensions !== null && typeof item.dimensions === 'object'
}

const identity = (movie) => (tmdbId(movie)
  ? `tmdb:${tmdbId(movie)}`
  : `${movie.title.toLowerCase()}:${movie.year ?? ''}`)

/** Usable, unrepeated movies, leaving out the one whose page this is. */
export function parseSimilarResponse(payload, current) {
  if (!Array.isArray(payload)) return null
  const seen = new Set([identity(current)])
  return payload.filter((item) => {
    if (!isMovie(item) || seen.has(identity(item))) return false
    seen.add(identity(item))
    return true
  }).slice(0, SIMILAR_LIMIT)
}

export function getCachedSimilar(movie) {
  const key = getSimilarKey(movie)
  const entry = cache.get(key)
  if (!entry) return null
  if (Date.now() >= entry.expiresAt) {
    cache.delete(key)
    return null
  }
  return entry.movies
}

/** Resolves to the list for a movie. An empty list may be temporary. */
export async function fetchSimilar(api, movie, { signal, fetchImpl = fetch } = {}) {
  const cached = getCachedSimilar(movie)
  if (cached) return cached
  const res = await fetchImpl(getSimilarUrl(api, movie), { signal })
  if (!res.ok) throw new Error('Similar movies request failed')
  const movies = parseSimilarResponse(await res.json(), movie)
  if (!movies) throw new Error('Invalid similar movies response')
  if (movies.length > 0) {
    cache.set(getSimilarKey(movie), { movies, expiresAt: Date.now() + CACHE_MAX_AGE_MS })
  }
  return movies
}
