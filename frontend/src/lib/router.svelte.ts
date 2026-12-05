// Hash routing: `#/saves`, `#/settings`, `#/snapshots/<id>`, `#/sessions/<id>`... (the app is a single page served
// by the local API). The optional second segment is the route's parameter.
export const routes = ['campaign', 'saves', 'snapshots', 'sessions', 'compare', 'settings', 'setup'] as const
export type Route = (typeof routes)[number]

type Location = { route: Route; param: string | null }

function parse(): Location {
  const m = location.hash.match(/^#\/([\w-]+)(?:\/([^/?#]+))?/)
  const route = routes.find((r) => r === m?.[1]) ?? 'campaign'
  return { route, param: m?.[2] ? decodeURIComponent(m[2]) : null }
}

let current = $state<Location>(parse())
window.addEventListener('hashchange', () => {
  current = parse()
})

export const router = {
  get route(): Route {
    return current.route
  },
  get param(): string | null {
    return current.param
  },
}

export function href(route: Route, param?: string): string {
  return param ? `#/${route}/${encodeURIComponent(param)}` : `#/${route}`
}

export function go(route: Route, param?: string): void {
  location.hash = href(route, param)
}
