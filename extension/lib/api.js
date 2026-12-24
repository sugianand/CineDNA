import { buildInfoUrl, parseDetails, parseProviders } from './details.js'
import { posterThumb } from './format.js'

export const TIMEOUT_MS = 60000
export const RESULT_LIMIT = 12

/** An error whose message is safe and useful to show to the user. */
export class ApiError extends Error {}

async function request(url, { signal, timeoutMs = TIMEOUT_MS, ...init } = {}) {
  const timeout = AbortSignal.timeout(timeoutMs)
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout
  try {
    const response = await fetch(url, { ...init, signal: combined })
    if (!response.ok) throw new ApiError(statusMessage(response.status))
    return await response.json()
  } catch (error) {
    // The caller cancelled (for example, a newer search started): let it ignore this.
    if (signal?.aborted) throw error
    if (error instanceof ApiError) throw error
    if (timeout.aborted) throw new ApiError('The server took too long to answer. Please try again.')
    if (error instanceof SyntaxError) throw new ApiError('The server sent an unreadable answer. Please try again.')
    throw new ApiError("Couldn't reach CineDNA. Check your connection and try again.")
  }
}

export function statusMessage(status) {
  if (status === 429) return 'Too many searches just now. Wait a moment and try again.'
  if (status === 422) return "CineDNA couldn't read that search. Try rewording it."
  if (status >= 500) return 'The CineDNA server had a problem. Please try again.'
  return `The search failed (error ${status}).`
}

const isMovie = (movie) => typeof movie?.title === 'string' && movie.title.trim() !== ''

/** Keep only the fields the extension shows (also keeps session storage small). */
function slimMovie({ title, year, genres, poster_url, source, source_id }) {
  return { title, year, genres, poster_url: posterThumb(poster_url), source, source_id }
}

export async function searchMovies(base, query, options = {}) {
  const data = await request(`${base}/api/search`, {
    ...options,
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, mode: 'vibe', limit: RESULT_LIMIT }),
  })
  if (!Array.isArray(data?.results)) throw new ApiError('The server sent an unexpected answer. Please try again.')
  return data.results
    .filter((result) => isMovie(result?.movie))
    .map(({ movie, score, why }) => ({ movie: slimMovie(movie), score, why }))
}

export async function fetchTrending(base, options = {}) {
  const data = await request(`${base}/api/trending?limit=8`, options)
  return Array.isArray(data) ? data.filter(isMovie).map((movie) => ({ movie: slimMovie(movie) })) : []
}

async function fetchInfo(base, endpoint, parse, movie, options) {
  const info = parse(await request(buildInfoUrl(base, endpoint, movie), options))
  if (!info) throw new ApiError('The server sent an unexpected answer. Please try again.')
  return info
}

export const fetchProviders = (base, movie, options) => fetchInfo(base, 'providers', parseProviders, movie, options)
export const fetchDetails = (base, movie, options) => fetchInfo(base, 'details', parseDetails, movie, options)
