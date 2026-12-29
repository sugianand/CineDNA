// The pure parts of the landing page's poster reel: data, shuffle, sizing and recycling.

const TMDB_IMAGES = 'https://image.tmdb.org/'

// Posters show at roughly 110-150 CSS pixels wide: w185 is enough on ordinary
// screens, and high-density ones get w342 so the art stays sharp.
export function reelPosterSize(pixelRatio = 1) {
  return pixelRatio > 1.25 ? 'w342' : 'w185'
}

const sizedPoster = (url, size) => url.replace(/\/t\/p\/w(?:185|342|500)\//, `/t/p/${size}/`)

const hasPoster = (item) => typeof item?.poster_url === 'string' && item.poster_url.startsWith(TMDB_IMAGES)

/** Posters from /api/poster-pool; empty when the pool isn't usable yet. */
export function parsePool(data, size = 'w185') {
  if (!data?.ready || !Array.isArray(data.items)) return []
  return data.items.filter(hasPoster).map((item) => sizedPoster(item.poster_url, size))
}

/** Posters from /api/trending, the stand-in while there is no pool. */
export function trendingPosters(movies, size = 'w185') {
  return (Array.isArray(movies) ? movies : []).filter(hasPoster).map((m) => sizedPoster(m.poster_url, size))
}

/** A Fisher–Yates shuffled copy. */
export function shuffle(list, random = Math.random) {
  const copy = [...list]
  for (let i = copy.length - 1; i > 0; i -= 1) {
    const j = Math.floor(random() * (i + 1))
    ;[copy[i], copy[j]] = [copy[j], copy[i]]
  }
  return copy
}

/** Deals a shuffled pool one poster at a time: every one is seen before any repeats. */
export function createDeck(posters, random = Math.random) {
  const cards = shuffle([...new Set(posters)], random)
  let position = 0
  return {
    next() {
      if (!cards.length) return null
      if (position >= cards.length) position = 0
      return cards[position++]
    },
    /** Drops a poster that failed to load, so it isn't dealt again. */
    discard(card) {
      const index = cards.indexOf(card)
      if (index < 0) return
      cards.splice(index, 1)
      if (index < position) position -= 1
    },
    get size() { return cards.length },
  }
}

export const GAP = 8

/** How many rows fill a box this size, how big their posters are, and how many each row holds. */
export function reelLayout(width, height) {
  const maxWidth = width < 700 ? 130 : 150
  const rowsAt = (posterWidth) => (height + GAP) / (posterWidth * 1.5 + GAP)
  // At least four rows on desktop and three elsewhere, more on tall screens so posters stay small,
  // fewer on short ones so they don't shrink to stamps.
  const wanted = Math.max(width >= 1100 ? 4 : 3, Math.ceil(rowsAt(maxWidth)))
  const rows = Math.max(2, Math.min(wanted, Math.floor(rowsAt(90))))
  const tileHeight = Math.ceil((height - GAP * (rows - 1)) / rows)
  const tileWidth = Math.round((tileHeight * 2) / 3)
  const pitch = tileWidth + GAP
  // Twice the screen, and never so few that a recycled poster lands in view.
  const perRow = Math.max(Math.ceil((2 * width) / pitch), Math.ceil(width / pitch) + 4)
  return { rows, tileWidth, tileHeight, pitch, perRow }
}

/**
 * Sends each tile that has left the screen to the back of its row with the next poster.
 * A tile's `at` is its distance along the row's direction of travel; `travelled` is how far
 * the row has drifted. Returns the tiles that changed.
 */
export function recycle(tiles, travelled, { tileWidth, pitch }, deal) {
  const moved = []
  for (const tile of tiles) {
    if (tile.at - travelled + tileWidth >= 0) continue
    tile.at += tiles.length * pitch
    tile.poster = deal()
    moved.push(tile)
  }
  return moved
}

/** Whether a tile is on screen or about to be, and so worth downloading. */
export function isNear(tile, travelled, { pitch }, width) {
  return tile.at - travelled < width + 2 * pitch
}
