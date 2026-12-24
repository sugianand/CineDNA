import assert from 'node:assert/strict'
import test from 'node:test'

import { introPixelRatio } from '../src/introSettings.js'

test('the intro canvas caps its pixel ratio, lower on small screens', () => {
  assert.equal(introPixelRatio(3, false), 2)
  assert.equal(introPixelRatio(3, true), 1.5)
  assert.equal(introPixelRatio(1, true), 1)
  assert.equal(introPixelRatio(undefined, false), 1)
})
