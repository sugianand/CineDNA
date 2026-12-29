import test from 'node:test'
import assert from 'node:assert/strict'
import {
  getNextRevealCount,
  getResultsEmptyCopy,
  getResultsLayout,
  getResultsStatus,
  getResultsTitle,
  INITIAL_VIBE_RESULTS,
  MAX_VIBE_RESULTS,
  VIBE_RESULTS_STEP,
  withSavedMovies,
} from '../src/resultsView.js'

const results = Array.from({ length: 20 }, (_, id) => ({ id }))
const layout = (overrides) => getResultsLayout({
  results, responseMode: 'vibe', isWatchlist: false, visibleLimit: 12, ...overrides,
})

test('a vibe search features the top pick and hides results past the limit', () => {
  const { showFeature, visibleResults, remaining, shownCount } = layout()
  assert.equal(showFeature, true)
  assert.deepEqual(visibleResults, results.slice(1, 12))
  assert.equal(shownCount, 12)
  assert.equal(remaining, 8)
})

test('a single vibe result is a card, not a feature', () => {
  const view = layout({ results: results.slice(0, 1) })
  assert.equal(view.showFeature, false)
  assert.equal(view.visibleResults.length, 1)
  assert.equal(view.remaining, 0)
})

test('title searches and the watchlist show every result', () => {
  for (const overrides of [{ responseMode: 'title' }, { isWatchlist: true }]) {
    const view = layout(overrides)
    assert.equal(view.showFeature, false)
    assert.equal(view.visibleResults.length, 20)
    assert.equal(view.remaining, 0)
  }
})

test('headings and status describe the result count', () => {
  assert.equal(getResultsTitle(0, 'title'), 'No matching title found')
  assert.equal(getResultsTitle(1, 'title'), '1 title match')
  assert.equal(getResultsTitle(2, 'title'), '2 title matches')
  assert.equal(getResultsTitle(0, 'vibe'), 'No strong matches yet')
  assert.equal(getResultsTitle(3, 'vibe'), '3 movies ranked for your vibe')
  assert.equal(getResultsStatus({ total: 20, shownCount: 12, responseMode: 'vibe' }), 'Showing 12 of 20 ranked movies')
  assert.equal(getResultsStatus({ total: 12, shownCount: 12, responseMode: 'vibe' }), '')
  assert.equal(getResultsStatus({ total: 20, shownCount: 20, responseMode: 'title' }), '')
})

test('the watchlist has its own empty state and unscored entries', () => {
  assert.equal(getResultsEmptyCopy({ isWatchlist: true, responseMode: 'vibe' }).heading, 'Your watchlist is empty')
  assert.equal(getResultsEmptyCopy({ isWatchlist: false, responseMode: 'title', intent: {} }).action, 'Describe a vibe')
  const movie = { title: 'Dune' }
  assert.deepEqual(withSavedMovies({ kind: 'watchlist' }, [movie]).results, [{ movie, score: null, why: '' }])
})

test('"Show more" walks a full vibe search a step at a time', () => {
  assert.ok(MAX_VIBE_RESULTS >= 50)
  const many = Array.from({ length: 57 }, (_, id) => ({ id }))
  const seen = []
  let visibleLimit = INITIAL_VIBE_RESULTS
  let view = layout({ results: many, visibleLimit })
  while (view.remaining > 0) {
    seen.push(getNextRevealCount(view.remaining))
    visibleLimit += VIBE_RESULTS_STEP
    view = layout({ results: many, visibleLimit })
  }
  assert.deepEqual(seen, [24, 21])
  assert.equal(view.shownCount, 57)
})
