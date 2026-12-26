// The API can report a temporary upstream failure as a missing details record.
export const isCacheableInfo = (result) => Boolean(result && result.available !== false && result.found !== false)

/** Keep successful answers in memory and in chrome.storage.session. */
export function createCache(storage) {
  const memory = new Map()
  return function cached(key, load) {
    if (!memory.has(key)) {
      const storageKey = `cache:${key}`
      const value = (async () => {
        try {
          const stored = (await storage.get(storageKey))[storageKey]
          if (isCacheableInfo(stored)) return stored
        } catch {
          // An unreadable cache only costs a request.
        }
        const fresh = await load()
        if (isCacheableInfo(fresh)) Promise.resolve(storage.set({ [storageKey]: fresh })).catch(() => {})
        return fresh
      })()
      memory.set(key, value)
      value.then(
        (result) => { if (!isCacheableInfo(result)) memory.delete(key) },
        () => memory.delete(key),
      )
    }
    return memory.get(key)
  }
}
