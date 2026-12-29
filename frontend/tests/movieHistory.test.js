import assert from 'node:assert/strict'
import test from 'node:test'

import { getCloseSteps, getStoredMovie, movieHistoryState } from '../src/movieHistory.js'
import { getMovieProfileHref } from '../src/movieLinks.js'

const selected = { movie: { title: 'Heat', year: 1995, genres: [] }, score: 90, why: 'x' }

test('each suggestion stacks one more entry, and closing steps over them all', () => {
  const first = movieHistoryState({ cinednaSearch: { referenceMovie: null } }, '?q=heist', selected)
  assert.equal(getCloseSteps(first), 1)
  assert.deepEqual(first.cinednaSearch, { referenceMovie: null })
  const second = movieHistoryState(first, '?q=heist&movie=Heat&year=1995', selected)
  assert.equal(getCloseSteps(second), 2)
})

test('a chain that began at a shared link closes without stepping back into it', () => {
  const second = movieHistoryState(null, '?movie=Heat&year=1995', selected)
  const third = movieHistoryState(second, '?movie=Ronin', selected)
  assert.equal(getCloseSteps(second), 0)
  assert.equal(getCloseSteps(third), 0)
  assert.equal(getCloseSteps(null), 0)
})

test('the stored movie is used only for the URL that names it', () => {
  const state = movieHistoryState(null, '', selected)
  assert.equal(getStoredMovie(state, getMovieProfileHref(selected.movie, '?q=a')), selected)
  assert.equal(getStoredMovie(state, '?movie=Ronin'), null)
  assert.equal(getStoredMovie(null, '?movie=Heat&year=1995'), null)
})
