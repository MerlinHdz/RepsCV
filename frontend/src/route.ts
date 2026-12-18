export type RouteName = 'dashboard' | 'workout' | 'history' | 'leaderboard' | 'profile' | 'groups' | 'result'
export type Route = { name: RouteName; sessionId?: number; groupId?: number }

export function parseRoute(hash: string): Route {
  const path = hash.replace(/^#?\/?/, '').replace(/\/+$/, '')
  if (path === 'workout' || path === 'history' || path === 'leaderboard' || path === 'profile') {
    return { name: path }
  }
  if (path === 'groups') return { name: 'groups' }
  const group = /^groups\/(\d+)$/.exec(path)
  if (group && Number.isSafeInteger(Number(group[1])) && Number(group[1]) > 0) {
    return { name: 'groups', groupId: Number(group[1]) }
  }
  const result = /^result\/(\d+)$/.exec(path)
  if (result && Number(result[1]) > 0) return { name: 'result', sessionId: Number(result[1]) }
  return { name: 'dashboard' }
}

export function routeHash(route: Route): string {
  if (route.name === 'groups' && route.groupId) return `#/groups/${route.groupId}`
  return route.name === 'result' ? `#/result/${route.sessionId}` : `#/${route.name}`
}
