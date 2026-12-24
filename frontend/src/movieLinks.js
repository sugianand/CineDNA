function isValidTmdbSourceId(value) {
  const sourceId = String(value || '')
  return /^\d{1,12}$/.test(sourceId) && /[1-9]/.test(sourceId)
}

function isValidReleaseYear(value) {
  return Number.isInteger(value) && value >= 1870 && value <= 2100
}

export function getMovieProfileHref(movie, currentSearch = '') {
  const params = new URLSearchParams(currentSearch)
  params.set('movie', movie.title)
  params.delete('source')
  params.delete('source_id')
  params.delete('year')
  if (movie.source === 'tmdb' && isValidTmdbSourceId(movie.source_id)) {
    params.set('source', 'tmdb')
    params.set('source_id', String(movie.source_id))
  } else if (isValidReleaseYear(movie.year)) {
    params.set('year', String(movie.year))
  }
  return `?${params.toString()}`
}

export function getMovieProfileExitHref(currentHref) {
  const url = new URL(currentHref, 'http://localhost')
  url.searchParams.delete('movie')
  url.searchParams.delete('source')
  url.searchParams.delete('source_id')
  url.searchParams.delete('year')
  return `${url.pathname}${url.search}${url.hash}`
}

export function getAppHomeHref(currentHref) {
  const url = new URL(currentHref, 'http://localhost')
  url.searchParams.delete('q')
  url.searchParams.delete('mode')
  url.searchParams.delete('movie')
  url.searchParams.delete('source')
  url.searchParams.delete('source_id')
  url.searchParams.delete('year')
  return `${url.pathname}${url.search}`
}

export function parseMovieProfileLink(search) {
  const params = new URLSearchParams(search)
  const title = params.get('movie')
  if (!title || !title.trim() || title.length > 200) return null
  const sourceParam = params.get('source')
  if (sourceParam !== null && sourceParam !== 'cinedna' && sourceParam !== 'tmdb') {
    return null
  }
  const source = sourceParam || 'cinedna'
  const sourceId = params.get('source_id')
  if (source === 'tmdb' && !isValidTmdbSourceId(sourceId)) return null
  const yearParam = params.get('year')
  const year = yearParam === null || source === 'tmdb' ? null : Number(yearParam)
  if (yearParam !== null && source !== 'tmdb' && !isValidReleaseYear(year)) return null
  return {
    title: title.trim(),
    source,
    sourceId: source === 'tmdb' ? sourceId : null,
    year,
  }
}

/** Query string for loading the movie named by a parsed profile link. */
export function getMovieLookupQuery({ title, source, sourceId, year }) {
  const params = new URLSearchParams({ title, source })
  if (sourceId) params.set('source_id', sourceId)
  if (year) params.set('year', String(year))
  return params.toString()
}
