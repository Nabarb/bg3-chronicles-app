// Typed API client: `schema.d.ts` is generated from the OpenAPI schema (`npm run gen:api`).
import createClient, { type Middleware } from 'openapi-fetch'
import type { components, paths } from './schema'

export type Schemas = components['schemas']
export type JobView = Schemas['JobView']

let token = ''

export function setToken(value: string): void {
  token = value
}

export function authHeaders(): Record<string, string> {
  return { Authorization: `Bearer ${token}` }
}

/** An API failure as a code with parameters; the views translate it (`error_<code>`). */
export class ApiError extends Error {
  code: string
  params: Record<string, unknown>
  status: number

  constructor(code: string, params: Record<string, unknown> = {}, status = 0) {
    super(code)
    this.code = code
    this.params = params
    this.status = status
  }
}

type ErrorEnvelope = { error?: { code?: string; params?: Record<string, unknown> } }

export function errorFrom(body: unknown, status: number): ApiError {
  const e = (body as ErrorEnvelope | undefined)?.error
  return new ApiError(e?.code ?? 'http_error', e?.params ?? { status }, status)
}

export async function errorFromResponse(res: Response): Promise<ApiError> {
  let body: unknown
  try {
    body = await res.json()
  } catch {
    body = undefined
  }
  return errorFrom(body, res.status)
}

const auth: Middleware = {
  onRequest({ request }) {
    request.headers.set('Authorization', `Bearer ${token}`)
    return request
  },
}

export const api = createClient<paths>({ baseUrl: location.origin })
api.use(auth)

type Result<T> = { data?: T; error?: unknown; response: Response }

/** Await an `api.GET/POST/...` call: its data, or an `ApiError` thrown. */
export async function call<T>(request: Promise<Result<T>>): Promise<T> {
  let r: Result<T>
  try {
    r = await request
  } catch {
    throw new ApiError('network')
  }
  if (!r.response.ok) throw errorFrom(r.error, r.response.status)
  return r.data as T
}
