import assert from 'node:assert/strict'
import test from 'node:test'

import { parseRecentSearches, updateRecentSearches } from '../src/searchHistory.js'
import { MAX_SEARCH_QUERY_LENGTH } from '../src/searchRouting.js'

test('parseRecentSearches safely rejects malformed storage', () => {
  assert.deepEqual(parseRecentSearches('{broken'), [])
  assert.deepEqual(parseRecentSearches('{"query":"Dune"}'), [])
  assert.deepEqual(parseRecentSearches(JSON.stringify([
    { query: 'Like Broken', mode: 'vibe', referenceMovie: { title: 'Broken' } },
  ])), [])
})

test('parseRecentSearches rejects reference DNA dimensions outside the scoring scale', () => {
  const referenceMovie = {
    title: 'Corrupt Movie',
    year: 2026,
    country: 'USA',
    genres: ['Drama'],
    themes: ['family'],
    dimensions: { action: 101 },
    summary: 'A malformed persisted reference movie.',
  }

  assert.deepEqual(parseRecentSearches(JSON.stringify([
    { query: 'Like Corrupt Movie', mode: 'vibe', referenceMovie },
  ])), [])
})

test('parseRecentSearches rejects reference movies without DNA dimensions', () => {
  const referenceMovie = {
    title: 'Empty Profile',
    year: 2026,
    country: 'USA',
    genres: ['Drama'],
    themes: ['family'],
    dimensions: {},
    summary: 'A persisted profile without usable Movie DNA.',
  }

  assert.deepEqual(parseRecentSearches(JSON.stringify([
    { query: 'Like Empty Profile', mode: 'vibe', referenceMovie },
  ])), [])
})

test('parseRecentSearches rejects unsupported reference DNA dimensions', () => {
  const referenceMovie = {
    title: 'Corrupt Movie',
    year: 2026,
    country: 'USA',
    genres: ['Drama'],
    themes: ['family'],
    dimensions: { darkness: 80, atmosphere: 95 },
    summary: 'A persisted profile with unsupported Movie DNA.',
  }

  assert.deepEqual(parseRecentSearches(JSON.stringify([
    { query: 'Like Corrupt Movie', mode: 'vibe', referenceMovie },
  ])), [])
})

test('parseRecentSearches rejects malformed reference movie field types', () => {
  const referenceMovie = {
    title: 'Corrupt Movie',
    year: 2026,
    country: 'USA',
    genres: ['Drama'],
    themes: ['family'],
    dimensions: { action: 42 },
    summary: 'A malformed persisted reference movie.',
    source: 'tmdb',
    source_id: '123',
    original_title: null,
    poster_url: null,
  }
  const malformedFields = [
    { genres: ['Drama', 42] },
    { themes: ['family', null] },
    { source: null },
    { source_id: 123 },
    { original_title: 123 },
    { poster_url: {} },
  ]

  for (const malformedField of malformedFields) {
    assert.deepEqual(parseRecentSearches(JSON.stringify([
      {
        query: 'Like Corrupt Movie',
        mode: 'vibe',
        referenceMovie: { ...referenceMovie, ...malformedField },
      },
    ])), [])
  }
})

test('parseRecentSearches rejects incomplete reference movie profiles', () => {
  const referenceMovie = {
    title: 'Corrupt Movie',
    year: 2026,
    country: 'USA',
    genres: ['Drama'],
    themes: ['family'],
    dimensions: { action: 42 },
    summary: 'A malformed persisted reference movie.',
  }
  const incompleteFields = [
    { title: '  ' },
    { country: '\t' },
    { genres: ['Drama', '\n'] },
    { themes: ['family', ' '] },
  ]

  for (const incompleteField of incompleteFields) {
    assert.deepEqual(parseRecentSearches(JSON.stringify([
      {
        query: 'Like Corrupt Movie',
        mode: 'vibe',
        referenceMovie: { ...referenceMovie, ...incompleteField },
      },
    ])), [])
  }
})

test('similarity searches with sparse TMDB metadata are saved and restored', () => {
  const referenceMovie = {
    title: 'Sparse Film',
    year: 2024,
    country: 'International',
    genres: [],
    themes: [],
    dimensions: { mystery: 70 },
    summary: '',
    source: 'tmdb',
    source_id: '12345',
  }
  const entry = { query: 'Like Sparse Film', mode: 'vibe', referenceMovie }

  assert.deepEqual(updateRecentSearches([], entry.query, entry.mode, referenceMovie), [entry])
  assert.deepEqual(parseRecentSearches(JSON.stringify([entry])), [entry])
})

test('parseRecentSearches rejects negative reference movie years', () => {
  const referenceMovie = {
    title: 'Corrupt Movie',
    year: -1,
    country: 'USA',
    genres: ['Drama'],
    themes: ['family'],
    dimensions: { action: 42 },
    summary: 'A malformed persisted reference movie.',
  }

  assert.deepEqual(parseRecentSearches(JSON.stringify([
    { query: 'Like Corrupt Movie', mode: 'vibe', referenceMovie },
  ])), [])
})

test('parseRecentSearches discards queries that exceed the API limit', () => {
  const overlongQuery = 'x'.repeat(MAX_SEARCH_QUERY_LENGTH + 1)

  assert.deepEqual(parseRecentSearches(JSON.stringify([
    { query: overlongQuery, mode: 'title' },
    overlongQuery,
  ])), [])
})

test('parseRecentSearches preserves modes and migrates legacy entries', () => {
  const stored = JSON.stringify([
    { query: '  Dune  ', mode: 'title' },
    { query: 'dark   mystery', mode: 'vibe' },
    'Up',
    'Indian thriller',
    { query: 'Invalid', mode: 'other' },
    null,
    { query: 'Sixth entry', mode: 'vibe' },
  ])

  assert.deepEqual(parseRecentSearches(stored), [
    { query: 'Dune', mode: 'title' },
    { query: 'dark mystery', mode: 'vibe' },
    { query: 'Up', mode: 'title' },
    { query: 'Indian thriller', mode: 'vibe' },
    { query: 'Sixth entry', mode: 'vibe' },
  ])
})

test('updateRecentSearches promotes a query with its latest mode', () => {
  const current = [
    { query: 'Dune', mode: 'title' },
    { query: 'Dark mystery', mode: 'vibe' },
  ]

  assert.deepEqual(updateRecentSearches(current, '  dune ', 'vibe'), [
    { query: 'dune', mode: 'vibe' },
    { query: 'Dark mystery', mode: 'vibe' },
  ])
})

test('updateRecentSearches retains only five entries', () => {
  const current = ['one', 'two', 'three', 'four', 'five'].map((query) => ({ query, mode: 'vibe' }))
  const updated = updateRecentSearches(current, 'six', 'vibe')

  assert.deepEqual(updated.map(({ query }) => query), ['six', 'one', 'two', 'three', 'four'])
})

test('similarity searches preserve reference DNA when stored and replayed', () => {
  const referenceMovie = {
    title: 'Remote Space Story',
    year: 2026,
    country: 'International',
    genres: ['Science Fiction'],
    themes: ['space', 'family'],
    dimensions: { pacing: 72, world_building: 94 },
    summary: 'An expanded-catalog test movie.',
    source: 'tmdb',
    source_id: '987654',
  }
  const updated = updateRecentSearches(
    [],
    'Like Remote Space Story, but show me a different movie with similar DNA',
    'vibe',
    referenceMovie,
  )

  assert.deepEqual(parseRecentSearches(JSON.stringify(updated)), updated)
  assert.deepEqual(updated[0].referenceMovie, referenceMovie)
})

test('recent similarity searches distinguish remakes that share a title', () => {
  const original = {
    title: 'Suspiria',
    year: 1977,
    country: 'Italy',
    genres: ['Horror'],
    themes: ['witchcraft'],
    dimensions: { darkness: 95 },
    summary: 'The original film.',
    source: 'tmdb',
    source_id: '11906',
  }
  const remake = { ...original, year: 2018, source_id: '361292' }
  const query = 'Like Suspiria, but show me a different movie with similar DNA'
  const first = updateRecentSearches([], query, 'vibe', original)
  const both = updateRecentSearches(first, query, 'vibe', remake)
  const replayed = updateRecentSearches(both, query, 'vibe', original)

  assert.deepEqual(both.map(({ referenceMovie }) => referenceMovie.year), [2018, 1977])
  assert.deepEqual(replayed.map(({ referenceMovie }) => referenceMovie.year), [1977, 2018])
  assert.deepEqual(parseRecentSearches(JSON.stringify(replayed)), replayed)
})

test('restored history keeps the newest duplicate and fills available slots', () => {
  const stored = [
    { query: ' Dune ', mode: 'title' },
    'dune',
    { query: 'DUNE', mode: 'vibe' },
    'Arrival',
    'Interstellar',
    'The Matrix',
    'Coco',
    'Barbie',
  ]

  const restored = parseRecentSearches(JSON.stringify(stored))
  assert.deepEqual(restored.map(({ query }) => query), [
    'Dune', 'Arrival', 'Interstellar', 'The Matrix', 'Coco',
  ])
  assert.equal(restored[0].mode, 'title')
})
