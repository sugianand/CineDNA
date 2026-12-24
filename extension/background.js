import { selectionQuery, similarQuery } from './lib/format.js'
import { setPendingQuery } from './lib/storage.js'

const MENU_ID = 'cinedna-similar'

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create(
      { id: MENU_ID, title: 'Find movies like “%s” on CineDNA', contexts: ['selection'] },
      () => {
        if (chrome.runtime.lastError) console.error('Context menu:', chrome.runtime.lastError.message)
      },
    )
  })
})

/**
 * Open the side panel on a tab and hand it a search. Chrome only allows opening
 * the panel during a user gesture, so nothing here may be awaited before open().
 */
function openWithQuery(tab, query) {
  const target = tab?.id >= 0 ? { tabId: tab.id } : { windowId: tab?.windowId }
  const opened = chrome.sidePanel.open(target)
  const stored = setPendingQuery(query, { windowId: tab?.windowId })
  return Promise.all([opened, stored])
}

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId !== MENU_ID) return
  const query = selectionQuery(info.selectionText)
  if (!query) return
  openWithQuery(tab, query).catch((error) => console.error('CineDNA:', error.message))
})

// Content scripts: {type: 'cinedna:similar', title, year?} -> {ok, error?}
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message?.type !== 'cinedna:similar' || sender.id !== chrome.runtime.id) return false
  const query = similarQuery(message.title, message.year)
  if (!query) {
    sendResponse({ ok: false, error: 'A movie title is required.' })
    return false
  }
  if (!sender.tab) {
    sendResponse({ ok: false, error: 'This message must come from a tab.' })
    return false
  }
  openWithQuery(sender.tab, query).then(
    () => sendResponse({ ok: true }),
    (error) => {
      console.warn('CineDNA:', error.message)
      sendResponse({ ok: false, error: "Couldn't open the side panel. Try again." })
    },
  )
  return true // keep the channel open for the async reply
})
