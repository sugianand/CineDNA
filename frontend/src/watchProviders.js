const PROVIDER_KINDS = new Set(['stream', 'free', 'rent', 'buy'])

function isRecord(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

/** A streaming service's own page for a title: any well-formed https URL. */
function safeProviderUrl(value) {
  if (typeof value !== 'string') return null
  try {
    const url = new URL(value.trim())
    return url.protocol === 'https:' && !url.username && !url.password ? url.href : null
  } catch {
    return null
  }
}

function safeTmdbWatchLink(value) {
  if (typeof value !== 'string') return null
  try {
    const url = new URL(value.trim())
    if (
      url.protocol !== 'https:'
      || !['themoviedb.org', 'www.themoviedb.org'].includes(url.hostname)
      || url.username
      || url.password
      || url.port
    ) return null
    return url.href
  } catch {
    return null
  }
}

/** Validate the small response shape rendered by WhereToWatch. */
export function parseWatchProviderResponse(payload) {
  if (!isRecord(payload)) return null
  if (payload.available === false) {
    return { available: false, link: null, providers: [] }
  }
  if (!Array.isArray(payload.providers)) return null

  const providers = []
  const seen = new Set()
  for (const item of payload.providers) {
    if (!isRecord(item) || typeof item.name !== 'string' || !PROVIDER_KINDS.has(item.kind)) continue
    const name = item.name.trim()
    const identity = name.toLocaleLowerCase('en-US')
    if (!name || name.length > 100 || seen.has(identity)) continue
    seen.add(identity)
    providers.push({
      name,
      kind: item.kind,
      logo_url: typeof item.logo_url === 'string' && item.logo_url.startsWith('https://image.tmdb.org/')
        ? item.logo_url
        : null,
      url: safeProviderUrl(item.url),
    })
  }

  return {
    available: true,
    link: safeTmdbWatchLink(payload.link),
    providers,
  }
}
