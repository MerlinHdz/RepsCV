import assert from 'node:assert/strict'
import test from 'node:test'
import { parseRoute, routeHash } from './route.ts'

test('known screens and result links round trip through the hash router', () => {
  for (const name of ['dashboard', 'workout', 'history', 'leaderboard', 'groups', 'profile']) {
    assert.deepEqual(parseRoute(routeHash({ name })), { name })
  }
  assert.deepEqual(parseRoute('/history'), { name: 'history' })
  assert.deepEqual(parseRoute('/leaderboard'), { name: 'leaderboard' })
  assert.deepEqual(parseRoute('#/result/42'), { name: 'result', sessionId: 42 })
  assert.deepEqual(parseRoute('#/result/nope'), { name: 'dashboard' })
  assert.deepEqual(parseRoute('#/unknown'), { name: 'dashboard' })
})

test('group detail routes work as links and hashes and reject invalid IDs', () => {
  const route = { name: 'groups', groupId: 7 }
  assert.deepEqual(parseRoute('/groups/7/'), route)
  assert.deepEqual(parseRoute(routeHash(route)), route)
  for (const id of ['0', '-1', '1/extra', '9007199254740993']) {
    assert.deepEqual(parseRoute('#/groups/' + id), { name: 'dashboard' })
  }
})
