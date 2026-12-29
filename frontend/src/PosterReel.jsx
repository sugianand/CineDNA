import { useEffect, useRef } from 'react'
import { createDeck, GAP, isNear, recycle, reelLayout } from './posterReel.js'

// Pixels per second. Neighbouring rows drift opposite ways, so no two need the same pace.
const SPEEDS = [22, 28, 18, 25]
// After this many failures in a row the image host is unreachable, so stop asking.
const MAX_FAILURES = 24

const savesData = () => {
  const connection = navigator.connection
  return Boolean(connection?.saveData || /2g$/.test(connection?.effectiveType ?? ''))
}

/**
 * Fills `host` with rows of posters and drifts them. The tiles are plain DOM, moved and
 * refilled by one animation frame loop, so React never re-renders for it.
 */
function startReel(host, posters) {
  const deck = createDeck(posters)
  const still = window.matchMedia('(prefers-reduced-motion: reduce)')
  let rows = []
  let layout
  let width = 0
  let height = 0
  let frame = 0
  let last = 0
  let onScreen = true
  let failures = 0

  // Downloads a tile's poster once it is close enough to be seen.
  function load(tile) {
    const { img, poster } = tile
    if (!poster || img.getAttribute('src') === poster) return
    img.onload = () => {
      failures = 0
      img.classList.add('is-loaded')
    }
    img.onerror = () => {
      failures += 1
      deck.discard(poster)
      empty(tile)
      tile.poster = failures < MAX_FAILURES ? deck.next() : null
      load(tile)
    }
    img.src = poster
  }

  function empty({ img }) {
    img.onload = null
    img.onerror = null
    img.classList.remove('is-loaded')
    img.removeAttribute('src')
  }

  function place(tile, row) {
    const x = row.direction > 0 ? tile.at : width - layout.tileWidth - tile.at
    tile.img.style.transform = `translateX(${x}px)`
  }

  function build() {
    width = host.clientWidth
    height = host.clientHeight
    layout = reelLayout(width, height)
    host.textContent = ''
    rows = Array.from({ length: layout.rows }, (_, index) => {
      const element = document.createElement('div')
      element.className = 'poster-reel-row'
      element.style.height = `${layout.tileHeight}px`
      element.style.marginBottom = `${GAP}px`
      const row = { element, direction: index % 2 ? -1 : 1, speed: SPEEDS[index % SPEEDS.length], travelled: 0 }
      // Rows start part of a poster apart, so they don't line up like a grid.
      const phase = ((index * 0.37) % 1) * layout.pitch
      row.tiles = Array.from({ length: layout.perRow }, (_, slot) => {
        const img = document.createElement('img')
        img.alt = ''
        img.decoding = 'async'
        img.draggable = false
        img.fetchPriority = 'low'
        img.width = layout.tileWidth
        img.height = layout.tileHeight
        const tile = { img, at: slot * layout.pitch - phase, poster: deck.next() }
        place(tile, row)
        element.append(img)
        return tile
      })
      host.append(element)
      return row
    })
    for (const row of rows) {
      for (const tile of row.tiles) if (isNear(tile, row.travelled, layout, width)) load(tile)
    }
  }

  function tick(now) {
    // A long gap (a busy main thread) slows the reel for a moment instead of jumping it.
    const seconds = Math.min(now - last, 50) / 1000
    last = now
    for (const row of rows) {
      row.travelled += row.speed * seconds
      row.element.style.transform = `translate3d(${-row.direction * row.travelled}px, 0, 0)`
      for (const tile of recycle(row.tiles, row.travelled, layout, deck.next)) {
        empty(tile)
        place(tile, row)
      }
      for (const tile of row.tiles) if (isNear(tile, row.travelled, layout, width)) load(tile)
    }
    frame = window.requestAnimationFrame(tick)
  }

  /** Runs the loop only while the reel can be seen and motion is welcome. */
  function update() {
    const run = onScreen && !document.hidden && !still.matches && !savesData()
    if (run && !frame) {
      last = performance.now()
      frame = window.requestAnimationFrame(tick)
    } else if (!run && frame) {
      window.cancelAnimationFrame(frame)
      frame = 0
    }
  }

  build()
  update()

  const seen = new IntersectionObserver(([entry]) => {
    onScreen = entry.isIntersecting
    update()
  })
  seen.observe(host)
  // Phone browsers change height as their toolbars slide; that is not worth a rebuild.
  const sized = new ResizeObserver(() => {
    if (host.clientWidth !== width || Math.abs(host.clientHeight - height) > 120) build()
  })
  sized.observe(host)
  document.addEventListener('visibilitychange', update)
  still.addEventListener('change', update)

  return () => {
    window.cancelAnimationFrame(frame)
    seen.disconnect()
    sized.disconnect()
    document.removeEventListener('visibilitychange', update)
    still.removeEventListener('change', update)
    for (const row of rows) row.tiles.forEach(empty)
    host.textContent = ''
  }
}

/** A decorative wall of posters, shuffled on every visit. */
export default function PosterReel({ posters }) {
  const host = useRef(null)
  useEffect(() => (posters.length ? startReel(host.current, posters) : undefined), [posters])
  return <div className="poster-reel" ref={host} aria-hidden="true" />
}
