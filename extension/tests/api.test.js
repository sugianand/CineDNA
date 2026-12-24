import test from 'node:test'
import assert from 'node:assert/strict'
import { ApiError, fetchTrending, searchMovies } from '../lib/api.js'
import { PENDING_TTL_MS, isPendingFor } from '../lib/storage.js'

const respond = (body, status = 200) => async () => new Response(JSON.stringify(body), { status })

test('searchMovies posts a vibe search and slims the results', async (t) => {
  let sent
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    sent = { url, body: JSON.parse(init.body) }
    return new Response(JSON.stringify({ results: [
      { movie: { title: 'A', summary: 'long', poster_url: 'https://evil.example/x.jpg' }, score: 90, why: 'w' },
      { movie: {} },
    ] }))
  })
  const results = await searchMovies('https://x.test', 'cozy')
  assert.equal(sent.url, 'https://x.test/api/search')
  assert.deepEqual(sent.body, { query: 'cozy', mode: 'vibe', limit: 12 })
  assert.equal(results.length, 1)
  assert.equal(results[0].movie.poster_url, null)
  assert.equal('summary' in results[0].movie, false)
})

test('failures become readable messages', async (t) => {
  const fetchMock = t.mock.method(globalThis, 'fetch', respond({}, 500))
  await assert.rejects(searchMovies('https://x.test', 'cozy'), /server had a problem/)
  fetchMock.mock.mockImplementation(async () => { throw new TypeError('Failed to fetch') })
  await assert.rejects(searchMovies('https://x.test', 'cozy'), ApiError)
  fetchMock.mock.mockImplementation(respond({ nope: true }))
  await assert.rejects(searchMovies('https://x.test', 'cozy'), /unexpected answer/)
})

test('slow requests time out, cancelled ones stay cancellations', async (t) => {
  t.mock.method(globalThis, 'fetch', (url, { signal }) => new Promise((resolve, reject) => {
    const keepAlive = setTimeout(resolve, 5000)
    const fail = () => { clearTimeout(keepAlive); reject(signal.reason) }
    if (signal.aborted) fail()
    else signal.addEventListener('abort', fail)
  }))
  const hold = setTimeout(() => {}, 100)
  await assert.rejects(searchMovies('https://x.test', 'cozy', { timeoutMs: 20 }), /too long/)
  clearTimeout(hold)
  const controller = new AbortController()
  const pending = fetchTrending('https://x.test', { signal: controller.signal })
  controller.abort()
  await assert.rejects(pending, { name: 'AbortError' })
})

test('pending searches are per window and expire', () => {
  const pending = { query: 'q', windowId: 1, at: 1000 }
  assert.equal(isPendingFor(pending, 1, 2000), true)
  assert.equal(isPendingFor(pending, 2, 2000), false)
  assert.equal(isPendingFor(pending, 1, 1001 + PENDING_TTL_MS), false)
  assert.equal(isPendingFor(undefined, 1), false)
})
