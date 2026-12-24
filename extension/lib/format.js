/** Pure helpers: no DOM, no chrome.* APIs, so they can be tested under Node. */

export const DEFAULT_API = 'https://cinedna-hpji.onrender.com'
export const MIN_QUERY = 3
export const MAX_QUERY = 500
const MAX_SELECTION = 200

/** A clean API origin (plus optional path), or null when the value is not allowed. */
export function normalizeApiBase(value) {
  let url
  try {
    url = new URL(String(value || '').trim())
  } catch {
    return null
  }
  const local = url.protocol === 'http:' && url.hostname === 'localhost'
  if (url.protocol !== 'https:' && !local) return null
  if (url.username || url.password || url.search || url.hash) return null
  return `${url.origin}${url.pathname}`.replace(/\/+$/, '')
}

/** The match pattern to request with chrome.permissions for an API base. */
export function originPattern(base) {
  const { protocol, hostname } = new URL(base)
  return `${protocol}//${hostname}/*`
}

export function cleanQuery(text) {
  return String(text ?? '').replace(/\s+/g, ' ').trim().slice(0, MAX_QUERY)
}

/** Truncate without splitting an emoji or other surrogate pair. */
function truncate(text, length) {
  return Array.from(text).slice(0, length).join('').trim()
}

/** Search for text the user selected on a page; null when there is nothing to search. */
export function selectionQuery(selection) {
  const text = truncate(cleanQuery(selection), MAX_SELECTION)
  return text ? `movies like ${text}` : null
}

export function isValidYear(year) {
  return Number.isInteger(year) && year >= 1870 && year <= 2100
}

/** Search for a title sent by a content script; null when there is no title. */
export function similarQuery(title, year) {
  if (typeof title !== 'string') return null
  const name = truncate(cleanQuery(title), MAX_SELECTION)
  if (!name) return null
  return `movies like ${name}${isValidYear(year) ? ` (${year})` : ''}`
}

/** Link to a movie page, in the format of the web app's src/movieLinks.js. */
export function buildMovieUrl(site, movie) {
  const params = new URLSearchParams({ movie: movie.title })
  const sourceId = String(movie.source_id || '')
  if (movie.source === 'tmdb' && /^\d{1,12}$/.test(sourceId) && /[1-9]/.test(sourceId)) {
    params.set('source', 'tmdb')
    params.set('source_id', sourceId)
  } else if (isValidYear(movie.year)) {
    params.set('year', String(movie.year))
  }
  return `${site}/?${params}`
}

export function buildSearchUrl(site, query) {
  return `${site}/?${new URLSearchParams({ q: query, mode: 'vibe' })}`
}

/** A small TMDB thumbnail, or null for anything that is not a TMDB image. */
export function posterThumb(posterUrl) {
  let url
  try {
    url = new URL(posterUrl)
  } catch {
    return null
  }
  if (url.origin !== 'https://image.tmdb.org') return null
  url.pathname = url.pathname.replace(/^\/t\/p\/(w\d+|original)\//, '/t/p/w154/')
  return url.href
}

export function matchPercent(score) {
  if (typeof score !== 'number' || !Number.isFinite(score)) return null
  return Math.round(Math.min(100, Math.max(0, score)))
}

export function metaLine(movie) {
  const genres = Array.isArray(movie.genres) ? movie.genres.slice(0, 3).join(', ') : ''
  return [movie.year, genres].filter(Boolean).join(' · ')
}

export function initials(title) {
  const letters = String(title || '')
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => Array.from(word)[0])
    .join('')
    .toUpperCase()
  return letters || 'CD'
}
