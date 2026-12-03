// Imported first by main.ts. The window opens at `/#<token>`: keep the token for this session
// only and take it out of the address at once, before the router reads the hash.
import { setToken } from './api/client'

const STORAGE = 'bg3c.token'
const hash = location.hash.slice(1)
if (hash && !hash.startsWith('/')) {
  sessionStorage.setItem(STORAGE, hash)
  history.replaceState(null, '', `${location.pathname}${location.search}#/campaign`)
}
setToken(sessionStorage.getItem(STORAGE) ?? '')
