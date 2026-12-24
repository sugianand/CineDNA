const TITLE_PROVIDERS = new Set([
  'cinedna-title-catalog',
  'tmdb-catalog+heuristic-dna',
])

export const MAX_SEARCH_QUERY_LENGTH = 500
const MAX_INTENT_HIGHLIGHTS = 8
const SEARCH_MODES = ['vibe', 'title']

function titleCase(value) {
  return value
    .split('_')
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ')
}

function stringValues(values) {
  return Array.isArray(values)
    ? values
      .filter((value) => typeof value === 'string' && value.trim())
      .map((value) => value.trim())
    : []
}

export function validateSearchQuery(query, displayMode) {
  const normalized = typeof query === 'string'
    ? query.trim().replace(/\s+/g, ' ')
    : ''
  const minimumLength = displayMode === 'vibe' ? 3 : 1

  if (normalized.length < minimumLength) {
    return {
      query: normalized,
      error: displayMode === 'vibe'
        ? 'Describe your movie vibe in at least 3 characters.'
        : 'Enter a movie title to search.',
    }
  }

  if (normalized.length > MAX_SEARCH_QUERY_LENGTH) {
    return {
      query: normalized,
      error: `Keep your search to ${MAX_SEARCH_QUERY_LENGTH} characters or fewer.`,
    }
  }

  return { query: normalized, error: '' }
}

export function getApiSearchMode(displayMode, referenceMovie = null) {
  if (referenceMovie) return 'vibe'
  return displayMode
}

export function getResponseMode(displayMode, provider) {
  return TITLE_PROVIDERS.has(provider) ? 'title' : displayMode
}

export function getSearchModeFromTabKey(currentMode, key) {
  const currentIndex = SEARCH_MODES.indexOf(currentMode)
  if (currentIndex < 0) return null

  if (key === 'Home') return SEARCH_MODES[0]
  if (key === 'End') return SEARCH_MODES[SEARCH_MODES.length - 1]
  if (key !== 'ArrowLeft' && key !== 'ArrowRight') return null

  const direction = key === 'ArrowRight' ? 1 : -1
  return SEARCH_MODES[
    (currentIndex + direction + SEARCH_MODES.length) % SEARCH_MODES.length
  ]
}

export function getIntentHighlights(intent = {}) {
  const highlights = []
  const seen = new Set()
  const add = (label, kind = 'filter') => {
    const key = `${kind}-${label}`
    if (highlights.length < MAX_INTENT_HIGHLIGHTS && !seen.has(key)) {
      seen.add(key)
      highlights.push({ label, kind })
    }
  }

  if (intent.min_year != null && intent.max_year != null) {
    add(intent.min_year === intent.max_year
      ? `Released ${intent.min_year}`
      : `Released ${intent.min_year}\u2013${intent.max_year}`)
  } else if (intent.min_year != null) {
    add(`Released since ${intent.min_year}`)
  } else if (intent.max_year != null) {
    add(`Released through ${intent.max_year}`)
  }

  stringValues(intent.preferred_countries)
    .forEach((country) => add(`From ${country}`))
  stringValues(intent.excluded_countries)
    .forEach((country) => add(`Not from ${country}`, 'exclude'))

  const includedThemeLabels = [
    ...new Set(stringValues(intent.include_themes).map(titleCase)),
  ]
  const excludedThemeLabels = [
    ...new Set(
      stringValues(intent.exclude_themes)
        .map((theme) => `No ${titleCase(theme)}`),
    ),
  ]
  const targetDimensions = Object.entries(intent.target_dimensions ?? {})
    .filter(([, score]) => Number.isFinite(score))
    .sort(([nameA, scoreA], [nameB, scoreB]) => (
      Math.abs(scoreB - 50) - Math.abs(scoreA - 50)
      || nameA.localeCompare(nameB)
    ))

  const availableSlots = Math.max(
    0,
    MAX_INTENT_HIGHLIGHTS - highlights.length,
  )
  const targetSlots = targetDimensions.length && availableSlots ? 1 : 0
  const exclusionSlots = Math.min(
    excludedThemeLabels.length,
    availableSlots - targetSlots,
  )
  const includedThemeSlots = Math.max(
    0,
    availableSlots - targetSlots - exclusionSlots,
  )

  includedThemeLabels
    .slice(0, includedThemeSlots)
    .forEach((label) => add(label))
  excludedThemeLabels
    .slice(0, exclusionSlots)
    .forEach((label) => add(label, 'exclude'))
  targetDimensions
    .forEach(([name, score]) => add(`${titleCase(name)} ${Math.round(score)}`, 'target'))

  return highlights
}

function formatValues(values) {
  return values.join(', ')
}

function getStrictConstraints(intent) {
  const constraints = []

  if (intent.preferred_countries?.length) {
    constraints.push(`country (${formatValues(intent.preferred_countries)})`)
  }
  if (intent.excluded_countries?.length) {
    constraints.push(`excluded countries (${formatValues(intent.excluded_countries)})`)
  }
  if (intent.excluded_titles?.length) {
    constraints.push(`excluded movies (${formatValues(intent.excluded_titles)})`)
  }

  if (intent.min_year != null && intent.max_year != null) {
    constraints.push(intent.min_year === intent.max_year
      ? `release year (${intent.min_year})`
      : `release years (${intent.min_year}\u2013${intent.max_year})`)
  } else if (intent.min_year != null) {
    constraints.push(`release year (${intent.min_year} or later)`)
  } else if (intent.max_year != null) {
    constraints.push(`release year (${intent.max_year} or earlier)`)
  }

  if (intent.exclude_themes?.length) {
    constraints.push(`excluded genres or themes (${formatValues(intent.exclude_themes)})`)
  }

  return constraints
}

export function getEmptyResultsCopy(responseMode, intent = {}) {
  if (responseMode === 'title') {
    return {
      heading: 'We could not find that movie title.',
      description: 'Check the spelling, try an alternate title, or switch to vibe discovery.',
      action: 'Describe a vibe',
    }
  }

  const constraints = getStrictConstraints(intent)

  return {
    heading: constraints.length
      ? 'No movies matched every filter.'
      : 'No strong matches yet.',
    description: constraints.length
      ? `CineDNA kept these filters strict: ${constraints.join('; ')}. Edit one constraint to widen the results.`
      : 'Try adding a mood, genre, country, or a movie you already love.',
    action: 'Edit this search',
  }
}

export const DEFAULT_VIBE_QUERY = 'Like Interstellar, but darker and less complicated'

export function getExampleSearches(mode, expandedCatalog) {
  if (mode === 'title') {
    return expandedCatalog
      ? ['Baahubali', 'RRR', 'Interstellar']
      : ['Interstellar', 'Dune', '3 Idiots']
  }
  return [
    DEFAULT_VIBE_QUERY,
    'A twisty Indian mystery with dark humor',
    'Fast sci-fi with huge visuals and strong world building',
  ]
}
