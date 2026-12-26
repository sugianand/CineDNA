import { createSearchApp } from './lib/search-app.js'
import { getLastSearch, pendingQueryKey, takePendingQuery } from './lib/storage.js'

const app = createSearchApp()
document.getElementById('open-options').addEventListener('click', () => chrome.runtime.openOptionsPage())

const { id: windowId } = await chrome.windows.getCurrent()

/** Run the search sent by the context menu, a content script or the popup. */
async function pickUpPending() {
  const pending = await takePendingQuery(windowId)
  if (!pending) return false
  if (pending.restore) {
    // The popup already has these results: reuse them instead of searching again.
    const last = await getLastSearch()
    if (last?.query === pending.query && last.results && await app.restore()) return true
  }
  app.run(pending.query)
  return true
}

// Listen before the first read so a query written in between is not missed.
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === 'session' && changes[pendingQueryKey(windowId)]?.newValue) pickUpPending()
})

if (!(await pickUpPending())) await app.start()
