import assert from 'node:assert/strict'
import test, { beforeEach } from 'node:test'

import { isStoredMovie, storedMovieList } from '../src/storedMovies.js'
import { clearTaste, loadTaste, rateMovie, ratingFor } from '../src/taste.js'
import { isSaved, loadWatchlist, toggleSaved } from '../src/watchlist.js'

const WATCHLIST_KEY = 'cinedna-watchlist-v1'
const TASTE_KEY = 'cinedna-taste-v1'

function movie(overrides = {}) {
  return {
    title: 'Dune',
    year: 2021,
    country: 'USA',
    genres: ['Science Fiction'],
    themes: ['desert'],
    dimensions: { world_building: 95 },
    summary: 'A noble family takes over a desert planet.',
    source: 'tmdb',
    source_id: '438631',
    original_title: null,
    poster_url: null,
    ...overrides,
  }
}

beforeEach(() => {
  const data = new Map()
  globalThis.window = {
    localStorage: {
      getItem: (key) => data.get(key) ?? null,
      setItem: (key, value) => data.set(key, String(value)),
    },
  }
})

test('stored movies keep real TMDB records that lack genres, themes or a plot', () => {
  assert.equal(isStoredMovie(movie()), true)
  assert.equal(isStoredMovie(movie({ genres: [], themes: [], summary: '', year: 0 })), true)
})

test('stored movies drop entries that would crash a card or be rejected by the API', () => {
  const damaged = [
    null,
    'Dune',
    [],
    { title: 'Dune' },
    movie({ title: '  ' }),
    movie({ year: '2021' }),
    movie({ genres: null }),
    movie({ themes: undefined }),
    movie({ dimensions: { world_building: 101 } }),
    movie({ dimensions: { unknown_trait: 50 } }),
    movie({ source: null }),
    movie({ poster_url: 5 }),
  ]
  damaged.forEach((entry) => assert.equal(isStoredMovie(entry), false, JSON.stringify(entry)))
  assert.deepEqual(storedMovieList([...damaged, movie()]), [movie()])
  assert.deepEqual(storedMovieList({ 0: movie() }), [])
})

test('watchlist saves, reloads and removes a movie', () => {
  const saved = toggleSaved(loadWatchlist(), movie())
  assert.equal(isSaved(saved, movie()), true)
  assert.deepEqual(loadWatchlist(), [movie()])
  assert.deepEqual(toggleSaved(saved, movie()), [])
  assert.deepEqual(loadWatchlist(), [])
})

test('watchlist tells same-title remakes apart', () => {
  const saved = toggleSaved([], movie())
  assert.equal(isSaved(saved, movie({ year: 1984, source_id: '841' })), false)
})

test('watchlist and ratings survive damaged storage', () => {
  window.localStorage.setItem(WATCHLIST_KEY, JSON.stringify([null, movie()]))
  window.localStorage.setItem(TASTE_KEY, JSON.stringify({ liked: [null, movie()], disliked: 'x' }))
  assert.deepEqual(loadWatchlist(), [movie()])
  assert.deepEqual(loadTaste(), { liked: [movie()], disliked: [] })

  window.localStorage.setItem(WATCHLIST_KEY, '{broken')
  window.localStorage.setItem(TASTE_KEY, 'null')
  assert.deepEqual(loadWatchlist(), [])
  assert.deepEqual(loadTaste(), { liked: [], disliked: [] })
})

test('ratings switch sides, toggle off and clear', () => {
  let taste = rateMovie(loadTaste(), movie(), 'up')
  assert.equal(ratingFor(taste, movie()), 'up')
  taste = rateMovie(taste, movie(), 'down')
  assert.equal(ratingFor(taste, movie()), 'down')
  assert.deepEqual(loadTaste(), { liked: [], disliked: [movie()] })
  taste = rateMovie(taste, movie(), 'down')
  assert.equal(ratingFor(taste, movie()), null)
  assert.deepEqual(clearTaste(), { liked: [], disliked: [] })
})
