import test from 'node:test'
import assert from 'node:assert/strict'
import { createDeck, GAP, isNear, parsePool, recycle, reelLayout, shuffle, trendingPosters } from '../src/posterReel.js'

const url = (name, size = 'w185') => `https://image.tmdb.org/t/p/${size}/${name}.jpg`

// A repeatable stand-in for Math.random.
function seeded(seed) {
  let state = seed
  return () => {
    state = (state * 16807) % 2147483647
    return state / 2147483647
  }
}

test('the pool is used only when ready, and only with TMDB posters', () => {
  const items = [{ poster_url: url('a') }, { poster_url: 'https://evil.example/b.jpg' }, {}, null]
  assert.deepEqual(parsePool({ ready: true, items }), [url('a')])
  assert.deepEqual(parsePool({ ready: false, items }), [])
  assert.deepEqual(parsePool({ ready: true }), [])
  assert.deepEqual(parsePool(null), [])
})

test('trending posters stand in at the small size', () => {
  const movies = [{ poster_url: url('a', 'w500') }, { poster_url: url('b', 'w342') }, { poster_url: null }]
  assert.deepEqual(trendingPosters(movies), [url('a'), url('b')])
  assert.deepEqual(trendingPosters({ detail: 'error' }), [])
})

test('shuffle is a Fisher–Yates permutation that leaves its input alone', () => {
  const list = [1, 2, 3, 4]
  assert.deepEqual(shuffle(list, () => 0), [2, 3, 4, 1])
  assert.deepEqual(shuffle(list, () => 0.999), [1, 2, 3, 4])
  assert.deepEqual(list, [1, 2, 3, 4])
  const big = Array.from({ length: 1000 }, (_, i) => i)
  const mixed = shuffle(big, seeded(7))
  assert.notDeepEqual(mixed, big)
  assert.deepEqual([...mixed].sort((a, b) => a - b), big)
  assert.notDeepEqual(shuffle(big, seeded(8)), mixed)
})

test('the deck deals every poster once before repeating', () => {
  const deck = createDeck(['a', 'b', 'c', 'a'], seeded(3))
  const first = [deck.next(), deck.next(), deck.next()]
  assert.deepEqual([...first].sort(), ['a', 'b', 'c'])
  assert.deepEqual([deck.next(), deck.next(), deck.next()], first)
})

test('a discarded poster is skipped without skipping its neighbour', () => {
  const deck = createDeck(['a', 'b', 'c'], () => 0.999)
  assert.equal(deck.next(), 'a')
  deck.discard('a')
  deck.discard('missing')
  assert.deepEqual([deck.next(), deck.next(), deck.next()], ['b', 'c', 'b'])
  deck.discard('b')
  deck.discard('c')
  assert.equal(deck.next(), null)
  assert.equal(deck.size, 0)
})

test('layouts fill the box with small posters on any screen', () => {
  for (const [width, height] of [[1440, 900], [768, 1024], [390, 844], [844, 390], [2560, 1440]]) {
    const { rows, tileWidth, tileHeight, pitch, perRow } = reelLayout(width, height)
    assert.ok(rows * tileHeight + (rows - 1) * GAP >= height, `${width}x${height} is covered`)
    assert.ok(tileWidth >= 80 && tileWidth <= 150, `${width}x${height} posters are ${tileWidth}px`)
    assert.ok(perRow * pitch >= 2 * width)
  }
  assert.equal(reelLayout(1440, 900).rows, 4)
  assert.equal(reelLayout(844, 390).rows, 2)
})

test('a tile that leaves the screen goes to the back of its row with a new poster', () => {
  const geometry = { tileWidth: 100, pitch: 108 }
  const tiles = [0, 1, 2].map((slot) => ({ at: slot * 108, poster: `p${slot}` }))
  let dealt = 2
  const deal = () => `p${++dealt}`

  assert.deepEqual(recycle(tiles, 100, geometry, deal), [])
  assert.deepEqual(recycle(tiles, 101, geometry, deal), [tiles[0]])
  assert.deepEqual(tiles[0], { at: 324, poster: 'p3' })
  assert.equal(recycle(tiles, 101, geometry, deal).length, 0)
})

test('only tiles on or near the screen are worth downloading', () => {
  assert.equal(isNear({ at: 600 }, 0, { pitch: 108 }, 390), true)
  assert.equal(isNear({ at: 610 }, 0, { pitch: 108 }, 390), false)
  assert.equal(isNear({ at: 610 }, 10, { pitch: 108 }, 390), true)
})

test('high-density screens get sharper posters', async () => {
  const { parsePool, reelPosterSize, trendingPosters } = await import('../src/posterReel.js')
  assert.equal(reelPosterSize(1), 'w185')
  assert.equal(reelPosterSize(2), 'w342')
  const pool = { ready: true, items: [{ poster_url: 'https://image.tmdb.org/t/p/w185/a.jpg' }] }
  assert.deepEqual(parsePool(pool, 'w342'), ['https://image.tmdb.org/t/p/w342/a.jpg'])
  assert.deepEqual(parsePool(pool), ['https://image.tmdb.org/t/p/w185/a.jpg'])
  assert.deepEqual(trendingPosters([{ poster_url: 'https://image.tmdb.org/t/p/w500/b.jpg' }], 'w342'),
    ['https://image.tmdb.org/t/p/w342/b.jpg'])
})
