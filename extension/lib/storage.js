import { DEFAULT_API, normalizeApiBase } from './format.js'

/** A pending search older than this was never picked up and is dropped. */
export const PENDING_TTL_MS = 30000

export async function getApiBase() {
  const { apiBase } = await chrome.storage.sync.get('apiBase')
  return normalizeApiBase(apiBase) || DEFAULT_API
}

export async function setApiBase(base) {
  if (base === DEFAULT_API) await chrome.storage.sync.remove('apiBase')
  else await chrome.storage.sync.set({ apiBase: base })
}

/** The last search: {base, query, results|null}. Cleared when the browser closes. */
export async function getLastSearch() {
  const { lastSearch } = await chrome.storage.session.get('lastSearch')
  return lastSearch || null
}

export function saveLastSearch(lastSearch) {
  return chrome.storage.session.set({ lastSearch })
}

/** Ask the side panel of one window to run (or, with restore, show) a search. */
export const pendingQueryKey = (windowId) => `pendingQuery:${windowId}`

export async function setPendingQuery(query, { windowId, restore = false } = {}) {
  if (!Number.isInteger(windowId) || windowId < 0) return
  const pendingQuery = { query, windowId, restore, at: Date.now() }
  await chrome.storage.session.set({ [pendingQueryKey(windowId)]: pendingQuery })
}

export function isPendingFor(pending, windowId, now = Date.now()) {
  if (!pending || typeof pending.query !== 'string') return false
  if (now - pending.at > PENDING_TTL_MS) return false
  return pending.windowId === windowId
}

/** Read and remove the pending search meant for this window, if there is one. */
export async function takePendingQuery(windowId) {
  if (!Number.isInteger(windowId) || windowId < 0) return null
  const key = pendingQueryKey(windowId)
  const { [key]: pendingQuery } = await chrome.storage.session.get(key)
  if (!isPendingFor(pendingQuery, windowId)) return null
  await chrome.storage.session.remove(key)
  return pendingQuery
}
