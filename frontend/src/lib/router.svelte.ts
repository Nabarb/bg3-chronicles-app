// Hash routing: `#/saves`, `#/settings`, `#/snapshots/<id>`, `#/sessions/<id>`... (the app is a single page served
// by the local API). The optional second segment is the route's parameter, the third a view inside
// it (`#/sessions/<id>/transcript`), the fourth an item of that view (`#/sessions/<id>/transcript/L0123`).
export const routes = ['library', 'campaign', 'saves', 'snapshots', 'sessions', 'compare', 'settings', 'logger', 'setup'] as const
export type Route = (typeof routes)[number]

type Location = { route: Route; param: string | null; sub: string | null; item: string | null }

function parse(): Location {
  const m = location.hash.match(/^#\/([\w-]+)(?:\/([^/?#]+))?(?:\/([\w-]+))?(?:\/([\w-]+))?/)
  const route = routes.find((r) => r === m?.[1]) ?? 'campaign'
  return { route, param: m?.[2] ? decodeURIComponent(m[2]) : null, sub: m?.[3] ?? null, item: m?.[4] ?? null }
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
  get sub(): string | null {
    return current.sub
  },
  get item(): string | null {
    return current.item
  },
}

export function href(route: Route, param?: string, sub?: string, item?: string): string {
  const base = param ? `#/${route}/${encodeURIComponent(param)}` : `#/${route}`
  if (!param || !sub) return base
  return item ? `${base}/${sub}/${item}` : `${base}/${sub}`
}

export function go(route: Route, param?: string): void {
  location.hash = href(route, param)
}
