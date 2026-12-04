// Hash routing: `#/saves`, `#/settings`... (the app is a single page served by the local API).
export const routes = ['campaign', 'saves', 'snapshots', 'compare', 'settings', 'setup'] as const
export type Route = (typeof routes)[number]

function parse(): Route {
  const name = location.hash.match(/^#\/([\w-]+)/)?.[1]
  return routes.find((r) => r === name) ?? 'campaign'
}

let current = $state<Route>(parse())
window.addEventListener('hashchange', () => {
  current = parse()
})

export const router = {
  get route(): Route {
    return current
  },
}

export function href(route: Route): string {
  return `#/${route}`
}

export function go(route: Route): void {
  location.hash = href(route)
}
