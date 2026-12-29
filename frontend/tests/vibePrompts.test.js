import assert from 'node:assert/strict'
import test from 'node:test'

import { MAX_SEARCH_QUERY_LENGTH } from '../src/searchRouting.js'
import {
  pickPageSuggestions, pickPrompts, readLastShown, rememberShown, VIBE_PROMPTS,
} from '../src/vibePrompts.js'

/** A repeatable random source, so failures can be replayed. */
function seeded(seed) {
  let state = seed
  return () => {
    state = (state * 16807) % 2147483647
    return (state - 1) / 2147483646
  }
}

const memoryStorage = () => {
  const data = new Map()
  return () => ({ getItem: (key) => data.get(key) ?? null, setItem: (key, value) => data.set(key, value) })
}

test('the pool is large, unique and searchable', () => {
  assert.ok(VIBE_PROMPTS.length >= 60)
  assert.equal(new Set(VIBE_PROMPTS).size, VIBE_PROMPTS.length)
  for (const prompt of VIBE_PROMPTS) {
    assert.ok(prompt.length >= 3 && prompt.length <= MAX_SEARCH_QUERY_LENGTH)
  }
})

test('picks follow the random source and never repeat within a pick', () => {
  const pool = ['a', 'b', 'c', 'd']
  assert.deepEqual(pickPrompts(pool, 2, () => 0), ['a', 'b'])
  assert.deepEqual(pickPrompts(pool, 2, () => 0.999999), ['d', 'a'])
  assert.deepEqual(pickPrompts(pool, 9, () => 0), pool)
  assert.deepEqual(pool, ['a', 'b', 'c', 'd'])
})

test('avoided prompts are skipped unless too few are left', () => {
  assert.deepEqual(pickPrompts(['a', 'b', 'c'], 2, () => 0, ['a']), ['b', 'c'])
  assert.equal(pickPrompts(['a', 'b', 'c'], 2, () => 0, ['a', 'b']).length, 2)
})

test('the prefill, chips and placeholders are all different', () => {
  for (let seed = 1; seed <= 50; seed += 1) {
    const { query, examples, placeholders } = pickPageSuggestions(seeded(seed))
    assert.equal(examples.length, 3)
    const all = [query, ...examples, ...placeholders]
    assert.equal(new Set(all).size, all.length)
  }
})

test('the next load shows a different prefill and chips', () => {
  const storage = memoryStorage()
  // Even a random source stuck on one value cannot repeat the last load.
  const first = pickPageSuggestions(() => 0, readLastShown(storage))
  rememberShown(first, storage)
  const second = pickPageSuggestions(() => 0, readLastShown(storage))
  const before = new Set([first.query, ...first.examples])
  assert.equal([second.query, ...second.examples].some((prompt) => before.has(prompt)), false)
})

test('blocked or corrupt storage is ignored', () => {
  const blocked = () => { throw new Error('denied') }
  assert.deepEqual(readLastShown(blocked), [])
  assert.doesNotThrow(() => rememberShown({ query: 'a', examples: [] }, blocked))
  assert.deepEqual(readLastShown(() => ({ getItem: () => '{nope' })), [])
})
