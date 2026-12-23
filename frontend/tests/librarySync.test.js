import assert from 'node:assert/strict'
import test from 'node:test'

import {
  emptyLibrary, librariesEqual, libraryFromRow, libraryToRow, mergeLibraries,
} from '../src/librarySync.js'

function movie(id, overrides = {}) {
  return {
    title: `Movie ${id}`,
    year: 2021,
    country: 'USA',
    genres: ['Drama'],
    themes: [],
    dimensions: { pacing: 50 },
    summary: '',
    source: 'tmdb',
    source_id: String(id),
    ...overrides,
  }
}

const library = (parts) => ({ ...emptyLibrary(), ...parts })
const many = (count, start = 0) => Array.from({ length: count }, (_, i) => movie(start + i))

test('watchlists union with local first, deduped by movie key', () => {
  const local = library({ watchlist: [movie(1), movie(2)] })
  const remote = library({ watchlist: [movie(3), movie(2, { summary: 'remote' }), movie(4), movie(4)] })
  assert.deepEqual(
    mergeLibraries(local, remote).watchlist,
    [movie(1), movie(2), movie(3), movie(4)],
  )
})

test('local ratings win conflicts and remote-only ratings are added', () => {
  const local = library({ liked: [movie(1)], disliked: [movie(2)] })
  const remote = library({ liked: [movie(2), movie(3)], disliked: [movie(1), movie(4)] })
  const merged = mergeLibraries(local, remote)
  assert.deepEqual(merged.liked, [movie(1), movie(3)])
  assert.deepEqual(merged.disliked, [movie(2), movie(4)])
})

test('a movie is never both liked and disliked', () => {
  const both = library({ liked: [movie(1)], disliked: [movie(1)] })
  for (const merged of [mergeLibraries(both, null), mergeLibraries(null, both)]) {
    assert.deepEqual(merged.liked, [movie(1)])
    assert.deepEqual(merged.disliked, [])
  }
})

test('lists are capped, keeping local entries', () => {
  const row = { watchlist: many(201), liked: many(61), disliked: many(61, 100) }
  for (const result of [libraryFromRow(row), libraryToRow(row), mergeLibraries(row, null)]) {
    assert.equal(result.watchlist.length, 200)
    assert.equal(result.liked.length, 60)
    assert.equal(result.disliked.length, 60)
  }
  const merged = mergeLibraries(library({ watchlist: many(150) }), library({ watchlist: many(100, 500) }))
  assert.equal(merged.watchlist.length, 200)
  assert.deepEqual(merged.watchlist.slice(0, 150), many(150))
})

test('a local rating past the merged cap still blocks the opposite remote rating', () => {
  const local = library({ liked: many(60) })
  const remote = library({ liked: [movie(100)], disliked: [movie(59)] })
  const merged = mergeLibraries(local, remote)
  assert.deepEqual(merged.liked, many(60))
  assert.deepEqual(merged.disliked, [])
})

test('malformed rows give an empty library', () => {
  const rows = [
    null, undefined, 'junk', 7, [], {},
    { watchlist: 'junk', liked: null, disliked: { 0: movie(1) } },
    { watchlist: [null, 'x', {}], liked: [{ title: 'No year' }], disliked: [5] },
  ]
  for (const row of rows) {
    assert.deepEqual(libraryFromRow(row), emptyLibrary())
    assert.deepEqual(libraryToRow(row), emptyLibrary())
    assert.deepEqual(mergeLibraries(row, row), emptyLibrary())
  }
})

test('inputs are not mutated', () => {
  const local = library({ watchlist: [movie(1)], liked: [movie(2), null] })
  const remote = library({ watchlist: [movie(3)], disliked: [movie(2), movie(4)] })
  const before = structuredClone({ local, remote })
  mergeLibraries(local, remote)
  libraryToRow(local)
  assert.deepEqual({ local, remote }, before)
})

test('librariesEqual compares movie keys and order in all three lists', () => {
  const a = library({ watchlist: [movie(1), movie(2)], liked: [movie(3)] })
  assert.equal(librariesEqual(a, structuredClone(a)), true)
  assert.equal(librariesEqual(a, { ...a, watchlist: [movie(1, { summary: 'new' }), movie(2)] }), true)
  assert.equal(librariesEqual(a, { ...a, watchlist: [movie(2), movie(1)] }), false)
  assert.equal(librariesEqual(a, { ...a, liked: [] }), false)
  assert.equal(librariesEqual(a, { ...a, disliked: [movie(4)] }), false)
})
