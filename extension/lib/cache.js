/** Keep answers in memory and in chrome.storage.session. Failures are never kept. */
export function createCache(storage) {
  const memory = new Map()
  return function cached(key, load) {
    if (!memory.has(key)) {
      const storageKey = `cache:${key}`
      const value = (async () => {
        try {
          const stored = (await storage.get(storageKey))[storageKey]
          if (stored) return stored
        } catch {
          // An unreadable cache only costs a request.
        }
        const fresh = await load()
        // A server without a TMDB token answers "unavailable": ask again next time.
        if (fresh.available !== false) Promise.resolve(storage.set({ [storageKey]: fresh })).catch(() => {})
        return fresh
      })()
      memory.set(key, value)
      value.then(
        (result) => { if (result.available === false) memory.delete(key) },
        () => memory.delete(key),
      )
    }
    return memory.get(key)
  }
}
