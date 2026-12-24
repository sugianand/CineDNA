import { cleanQuery, MIN_QUERY } from './lib/format.js'
import { createSearchApp } from './lib/search-app.js'
import { setPendingQuery } from './lib/storage.js'

const app = createSearchApp({ singleOpen: true })

// Looked up ahead of time: sidePanel.open must run inside the click, with no await before it.
let windowId = null
chrome.windows.getCurrent().then((win) => { windowId = win.id })

document.getElementById('open-panel').addEventListener('click', () => {
  if (windowId == null) return
  const query = cleanQuery(document.getElementById('query').value)
  const opened = chrome.sidePanel.open({ windowId })
  const handoff = query.length >= MIN_QUERY
    ? setPendingQuery(query, { windowId, restore: true })
    : Promise.resolve()
  Promise.all([opened, handoff]).then(() => window.close(), (error) => console.error(error))
})
document.getElementById('open-options').addEventListener('click', () => chrome.runtime.openOptionsPage())

app.start()
