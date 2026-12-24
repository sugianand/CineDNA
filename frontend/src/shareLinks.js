import { getMovieProfileHref } from './movieLinks.js'
import { getSearchHref } from './searchLinks.js'

// Built from the bare page address, so nothing else in the current one is shared.
function pageAddress(currentHref) {
  const url = new URL(currentHref, 'http://localhost')
  return `${url.origin}${url.pathname}`
}

export function getMovieShareUrl(currentHref, movie) {
  return `${pageAddress(currentHref)}${getMovieProfileHref(movie)}`
}

export function getSearchShareUrl(currentHref, search) {
  const page = pageAddress(currentHref)
  return `${new URL(page).origin}${getSearchHref(page, search)}`
}

/**
 * Hands a link to the system share sheet, or copies it where there is none.
 * Resolves to 'shared', 'cancelled', 'copied' or 'failed'.
 */
export async function shareLink({ title, url }, browser = globalThis.navigator) {
  if (browser?.share) {
    try {
      await browser.share({ title, url })
      return 'shared'
    } catch (error) {
      // Closing the sheet is a choice; anything else still deserves the link.
      if (error?.name === 'AbortError') return 'cancelled'
    }
  }
  try {
    await browser.clipboard.writeText(url)
    return 'copied'
  } catch {
    return 'failed'
  }
}
