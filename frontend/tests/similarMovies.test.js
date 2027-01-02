import assert from 'node:assert/strict'
import test from 'node:test'

import {
  fetchSimilar, getCachedSimilar, getSimilarUrl, parseSimilarResponse,
} from '../src/similarMovies.js'

const movie = (title, extra = {}) => ({ title, year: 2001, genres: [], themes: [], dimensions: {}, ...extra })

test('the request names the movie, and its id only when it is from TMDB', () => {
  assert.equal(
    getSimilarUrl('', movie('Heat & Dust', { source: 'tmdb', source_id: '42' })),
    '/api/similar?title=Heat+%26+Dust&limit=20&year=2001&source_id=42',
  )
  assert.equal(
    getSimilarUrl('https://x.test', movie('A', { year: 0, source: 'cinedna', source_id: '7' })),
    'https://x.test/api/similar?title=A&limit=20',
  )
})

test('unusable entries, repeats and the open movie are left out', () => {
  const list = parseSimilarResponse(
    [movie('Open'), movie('B'), movie('b'), null, { title: 'No details' }, movie('C')],
    movie('Open'),
  )
  assert.deepEqual(list.map((item) => item.title), ['B', 'C'])
  assert.equal(parseSimilarResponse({ nope: true }, movie('Open')), null)
})

test('good answers are cached per movie and failures are retried', async () => {
  const open = movie('Cached once')
  let calls = 0
  const failing = async () => { calls += 1; return { ok: false } }
  await assert.rejects(fetchSimilar('', open, { fetchImpl: failing }))
  assert.equal(getCachedSimilar(open), null)

  const working = async () => { calls += 1; return { ok: true, json: async () => [movie('B')] } }
  const first = await fetchSimilar('', open, { fetchImpl: working })
  assert.equal(await fetchSimilar('', open, { fetchImpl: working }), first)
  assert.equal(calls, 2)
})

test('reopening a movie retries an empty response', async () => {
  const open = movie('Empty until TMDB recovers')
  const responses = [[], [movie('Recovered recommendation')]]
  const fetchImpl = async () => ({ ok: true, json: async () => responses.shift() })

  assert.deepEqual(await fetchSimilar('', open, { fetchImpl }), [])
  assert.equal(getCachedSimilar(open), null)
  assert.deepEqual(await fetchSimilar('', open, { fetchImpl }), [movie('Recovered recommendation')])
})

test('a nonempty recommendation list is refreshed after the cache expires', async (t) => {
  const open = movie('Cached until expiry')
  let now = 0
  t.mock.method(Date, 'now', () => now)
  const responses = [[movie('First recommendation')], [movie('Refreshed recommendation')]]
  const fetchImpl = async () => ({ ok: true, json: async () => responses.shift() })

  const first = await fetchSimilar('', open, { fetchImpl })
  now = 60_000
  assert.equal(await fetchSimilar('', open, { fetchImpl }), first)
  now = 5 * 60_000
  assert.equal(getCachedSimilar(open), null)
  assert.deepEqual(await fetchSimilar('', open, { fetchImpl }), [movie('Refreshed recommendation')])
})
