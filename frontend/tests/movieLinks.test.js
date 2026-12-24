import assert from 'node:assert/strict'
import test from 'node:test'
import {
  getAppHomeHref,
  getMovieLookupQuery,
  getMovieProfileExitHref,
  getMovieProfileHref,
  parseMovieProfileLink,
} from '../src/movieLinks.js'

test('local movie links survive reloading and unicode titles', () => {
  const href = getMovieProfileHref({title: 'பொன்னியின் செல்வன்', year: 2022, source: 'cinedna'})
  assert.deepEqual(parseMovieProfileLink(href), {
    title: 'பொன்னியின் செல்வன்', source: 'cinedna', sourceId: null, year: 2022,
  })
})

test('legacy local movie links without a year remain compatible', () => {
  assert.deepEqual(parseMovieProfileLink('?movie=Interstellar'), {
    title: 'Interstellar', source: 'cinedna', sourceId: null, year: null,
  })
})

test('external movie links retain a stable TMDB identity', () => {
  const href = getMovieProfileHref(
    {title: 'Baahubali: The Beginning', source: 'tmdb', source_id: '256040'},
    '?q=action',
  )
  assert.equal(new URLSearchParams(href).get('q'), 'action')
  assert.deepEqual(parseMovieProfileLink(href), {
    title: 'Baahubali: The Beginning', source: 'tmdb', sourceId: '256040', year: null,
  })
})

test('malformed movie links do not allow unbounded identifiers', () => {
  assert.equal(parseMovieProfileLink('?movie='), null)
  assert.equal(parseMovieProfileLink('?q=test'), null)
  assert.equal(parseMovieProfileLink('?movie=Dune&source=bogus'), null)
  assert.equal(parseMovieProfileLink('?movie=Dune&source='), null)
  assert.equal(parseMovieProfileLink('?movie=Test&source=tmdb'), null)
  assert.equal(parseMovieProfileLink('?movie=Test&source=tmdb&source_id=../bad'), null)
  assert.equal(parseMovieProfileLink('?movie=Test&source=tmdb&source_id=0'), null)
  assert.equal(parseMovieProfileLink('?movie=Test&year=not-a-year'), null)
  assert.equal(parseMovieProfileLink('?movie=Test&year=1869'), null)
  assert.equal(parseMovieProfileLink('?movie=Test&year=2101'), null)
  assert.equal(
    parseMovieProfileLink('?movie=Test&source=tmdb&source_id=1234567890123'),
    null,
  )
})

test('leaving a movie profile clears only profile parameters', () => {
  const href = getMovieProfileExitHref(
    'https://cinedna.example/discover?campaign=shared&movie=Dune&source=tmdb&source_id=693134&year=2021#results',
  )

  assert.equal(href, '/discover?campaign=shared#results')
})

test('home links clear profile state and page fragments', () => {
  const href = getAppHomeHref(
    'https://cinedna.example/discover?campaign=shared&movie=Dune&source=tmdb&source_id=693134&year=2021#results',
  )

  assert.equal(href, '/discover?campaign=shared')
})

test('a parsed profile link becomes the movie lookup query', () => {
  const tmdb = parseMovieProfileLink('?movie=Dune&source=tmdb&source_id=438631')
  assert.equal(getMovieLookupQuery(tmdb), 'title=Dune&source=tmdb&source_id=438631')
  const local = parseMovieProfileLink('?movie=Dune&year=2021')
  assert.equal(getMovieLookupQuery(local), 'title=Dune&source=cinedna&year=2021')
})
