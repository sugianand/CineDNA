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

function isStringArray(value) {
  return Array.isArray(value) && value.every((item) => typeof item === 'string')
}

function isOptionalString(movie, key, nullable = true) {
  if (!(key in movie)) return true
  if (nullable && movie[key] === null) return true
  return typeof movie[key] === 'string'
}

/**
 * True when a movie read back from browser storage still has the shape the
 * app renders and the API's MovieDNA model accepts. Blank genres or summaries
 * are fine: TMDB has real movies without them.
 */
export function isStoredMovie(movie) {
  return Boolean(
    movie
    && typeof movie === 'object'
    && typeof movie.title === 'string'
    && movie.title.trim()
    && Number.isInteger(movie.year)
    && movie.year >= 0
    && typeof movie.country === 'string'
    && isStringArray(movie.genres)
    && isStringArray(movie.themes)
    && movie.dimensions
    && typeof movie.dimensions === 'object'
    && !Array.isArray(movie.dimensions)
    && Object.keys(movie.dimensions).every((name) => MOVIE_DNA_DIMENSIONS.has(name))
    && Object.values(movie.dimensions).every(
      (value) => Number.isInteger(value) && value >= 0 && value <= 100,
    )
    && typeof movie.summary === 'string'
    && isOptionalString(movie, 'source', false)
    && isOptionalString(movie, 'source_id')
    && isOptionalString(movie, 'original_title')
    && isOptionalString(movie, 'poster_url')
  )
}

/** Keep the usable movies from a stored list, dropping damaged entries. */
export function storedMovieList(value) {
  return Array.isArray(value) ? value.filter(isStoredMovie) : []
}
