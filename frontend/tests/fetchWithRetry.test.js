import { test } from 'node:test'
import assert from 'node:assert/strict'
import { fetchWithRetry } from '../src/fetchWithRetry.js'

const ok = { status: 200, ok: true }
const gateway = { status: 502, ok: false }
const notFound = { status: 404, ok: false }
const noDelay = [0, 0, 0]

function fakeFetch(outcomes) {
  const calls = []
  const impl = async (url) => {
    calls.push(url)
    const next = outcomes.shift()
    if (next instanceof Error) throw next
    return next
  }
  return { impl, calls }
}

test('returns the first good response', async () => {
  const { impl, calls } = fakeFetch([ok])
  assert.equal(await fetchWithRetry('/x', {}, { delays: noDelay, fetchImpl: impl }), ok)
  assert.equal(calls.length, 1)
})

test('retries gateway errors and dropped connections', async () => {
  const retries = []
  const { impl, calls } = fakeFetch([gateway, new TypeError('Failed to fetch'), ok])
  const res = await fetchWithRetry('/x', {}, {
    delays: noDelay, fetchImpl: impl, onRetry: (n) => retries.push(n),
  })
  assert.equal(res, ok)
  assert.equal(calls.length, 3)
  assert.deepEqual(retries, [1, 2])
})

test('does not retry other errors', async () => {
  const { impl, calls } = fakeFetch([notFound, ok])
  assert.equal(await fetchWithRetry('/x', {}, { delays: noDelay, fetchImpl: impl }), notFound)
  assert.equal(calls.length, 1)
})

test('gives up after the last delay', async () => {
  const { impl, calls } = fakeFetch([gateway, gateway, gateway, gateway, ok])
  assert.equal(await fetchWithRetry('/x', {}, { delays: noDelay, fetchImpl: impl }), gateway)
  assert.equal(calls.length, 4)
  const failing = fakeFetch([new TypeError('a'), new TypeError('b')])
  await assert.rejects(
    fetchWithRetry('/x', {}, { delays: [0], fetchImpl: failing.impl }), /b/,
  )
})

test('stops waiting when aborted', async () => {
  const controller = new AbortController()
  const { impl } = fakeFetch([gateway, ok])
  const pending = fetchWithRetry('/x', { signal: controller.signal }, {
    delays: [60_000], fetchImpl: impl,
  })
  setTimeout(() => controller.abort(), 5)
  await assert.rejects(pending, { name: 'AbortError' })
})
