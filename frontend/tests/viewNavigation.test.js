import assert from 'node:assert/strict'
import test from 'node:test'

import {
  canStepBackFromProfile,
  needsScrollToResults,
  profileHistoryState,
} from '../src/viewNavigation.js'

test('results below the fold or scrolled past are brought into view', () => {
  assert.equal(needsScrollToResults(932, 740), true)
  assert.equal(needsScrollToResults(-320, 740), true)
})

test('results already near the top of the screen are left alone', () => {
  assert.equal(needsScrollToResults(0, 740), false)
  assert.equal(needsScrollToResults(113, 768), false)
})

test('only movies opened inside the app step back when closed', () => {
  assert.equal(canStepBackFromProfile(profileHistoryState()), true)
  assert.equal(canStepBackFromProfile(null), false)
  assert.equal(canStepBackFromProfile({}), false)
  assert.equal(canStepBackFromProfile('other'), false)
})
