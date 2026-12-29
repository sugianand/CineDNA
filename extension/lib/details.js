/** Pure helpers for result details: no DOM, no chrome.* APIs, so they can be tested under Node. */
import { isValidYear } from './format.js'

export const REGION = 'US'
export const REGION_LABEL = 'United States'
const CAST_SHOWN = 3
const KINDS = [['stream', 'Stream'], ['free', 'Free'], ['rent', 'Rent'], ['buy', 'Buy']]
const TRAILER_KEY = /^[A-Za-z0-9_-]{6,20}$/
const WATCH_HOSTS = new Set(['themoviedb.org', 'www.themoviedb.org', 'justwatch.com', 'www.justwatch.com'])

const text = (value) => (typeof value === 'string' ? value.trim() : '')
const list = (value) => (Array.isArray(value) ? value : [])

/** URL of /api/details or /api/providers for one movie. */
export function buildInfoUrl(base, endpoint, movie) {
  const params = new URLSearchParams({ title: String(movie.title).slice(0, 200) })
  if (isValidYear(movie.year)) params.set('year', String(movie.year))
  const sourceId = String(movie.source_id || '')
  if (movie.source === 'tmdb' && /^\d{1,12}$/.test(sourceId) && /[1-9]/.test(sourceId)) {
    params.set('source_id', sourceId)
  }
  return `${base}/api/${endpoint}?${params}`
}

function httpsUrl(value) {
  let url
  try {
    url = new URL(value)
  } catch {
    return null
  }
  return url.protocol === 'https:' && !url.username && !url.password && !url.port ? url : null
}

/** A provider logo, only from TMDB's image host. */
export function safeLogoUrl(value) {
  const url = httpsUrl(value)
  return url?.hostname === 'image.tmdb.org' ? url.href : null
}

/** A streaming service's own page for a title: any well-formed https URL from our API. */
export function safeProviderUrl(value) {
  let url
  try {
    url = new URL(value)
  } catch {
    return null
  }
  return url.protocol === 'https:' && !url.username && !url.password ? url.href : null
}

/** The "where to watch" page: TMDB's (powered by JustWatch) or JustWatch itself. */
export function safeWatchLink(value) {
  const url = httpsUrl(value)
  return url && WATCH_HOSTS.has(url.hostname) ? url.href : null
}

export function trailerUrl(key) {
  return typeof key === 'string' && TRAILER_KEY.test(key) ? `https://www.youtube.com/watch?v=${key}` : null
}

/** Providers as [{kind, label, providers: [{name, logo, url}]}], without empty groups. */
export function groupProviders(providers) {
  const valid = list(providers).filter((provider) => text(provider?.name))
  return KINDS.map(([kind, label]) => {
    const byName = new Map()
    for (const provider of valid) {
      if (provider.kind !== kind) continue
      const name = text(provider.name)
      if (!byName.has(name)) {
        byName.set(name, { name, logo: safeLogoUrl(provider.logo_url), url: safeProviderUrl(provider.url) })
      }
    }
    return { kind, label, providers: [...byName.values()] }
  }).filter((group) => group.providers.length)
}

/** What the panel shows from an /api/providers answer; null when the answer is malformed. */
export function parseProviders(data) {
  if (!Array.isArray(data?.providers)) return null
  return {
    available: data.available !== false,
    link: safeWatchLink(data.link),
    groups: groupProviders(data.providers),
  }
}

export function runtimeLabel(minutes) {
  if (!Number.isInteger(minutes) || minutes <= 0) return ''
  const hours = Math.floor(minutes / 60)
  return [hours ? `${hours}h` : '', minutes % 60 ? `${minutes % 60}m` : ''].filter(Boolean).join(' ')
}

/** What the panel shows from an /api/details answer; null when the answer is malformed. */
export function parseDetails(data) {
  if (!data || typeof data !== 'object') return null
  if (data.available === false) return { found: false, available: false }
  if (typeof data.found !== 'boolean') return null
  if (!data.found) return { found: false }
  const rating = typeof data.rating === 'number' && data.rating > 0 && data.rating <= 10
    ? `★ ${data.rating.toFixed(1)}/10`
    : ''
  return {
    found: true,
    facts: [runtimeLabel(data.runtime), rating, text(data.certification)].filter(Boolean).join(' · '),
    directors: list(data.directors).map(text).filter(Boolean),
    cast: list(data.cast)
      .filter((person) => text(person?.name))
      .slice(0, CAST_SHOWN)
      .map((person) => ({ name: text(person.name), character: text(person.character) })),
    overview: text(data.overview),
    trailer: trailerUrl(data.trailer_youtube_key),
  }
}
