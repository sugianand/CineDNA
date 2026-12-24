/** The search screen shared by the popup and the side panel. */
import { fetchTrending, searchMovies } from './api.js'
import { createDisclosures } from './disclosure.js'
import { MIN_QUERY, buildSearchUrl, cleanQuery } from './format.js'
import { renderResults } from './results.js'
import { getApiBase, getLastSearch, saveLastSearch } from './storage.js'

const HINT_AFTER_MS = 8000

export function createSearchApp({ doc = document, singleOpen = false } = {}) {
  const $ = (id) => doc.getElementById(id)
  const form = $('search-form')
  const input = $('query')
  const status = $('status')
  const hint = $('hint')
  const loader = $('loader')
  const retry = $('retry')
  const heading = $('results-heading')
  const list = $('results')
  const seeAll = $('see-all')
  createDisclosures(list, { singleOpen })

  // Only the newest search (or trending request) may touch the screen.
  let current = null
  let hintTimer = null

  function begin() {
    current?.abort()
    clearTimeout(hintTimer)
    current = new AbortController()
    return current
  }

  function setBusy(busy) {
    loader.hidden = !busy
    list.setAttribute('aria-busy', String(busy))
  }

  function clear() {
    list.replaceChildren()
    heading.hidden = true
    seeAll.hidden = true
    retry.hidden = true
    hint.textContent = ''
    status.textContent = ''
    status.classList.remove('error')
  }

  function show(base, query, results) {
    setBusy(false)
    clear()
    status.textContent = results.length
      ? `${results.length} ${results.length === 1 ? 'movie' : 'movies'} for “${query}”`
      : 'No movies found. Try describing it another way.'
    renderResults(list, base, results)
    seeAll.href = buildSearchUrl(base, query)
    seeAll.hidden = false
  }

  async function run(rawQuery) {
    const query = cleanQuery(rawQuery)
    input.value = query
    const controller = begin()
    setBusy(false)
    clear()
    if (query.length < MIN_QUERY) {
      status.textContent = `Type at least ${MIN_QUERY} characters.`
      status.classList.add('error')
      input.focus()
      return
    }
    setBusy(true)
    status.textContent = 'Finding movies…'
    hintTimer = setTimeout(() => {
      hint.textContent = 'Waking up the server… this can take up to a minute.'
    }, HINT_AFTER_MS)

    try {
      const base = await getApiBase()
      if (controller !== current) return
      await saveLastSearch({ base, query, results: null })
      const results = await searchMovies(base, query, { signal: controller.signal })
      if (controller !== current) return
      show(base, query, results)
      await saveLastSearch({ base, query, results })
    } catch (error) {
      if (controller !== current) return
      console.warn('CineDNA search failed:', error.message)
      setBusy(false)
      hint.textContent = ''
      status.textContent = error.message
      status.classList.add('error')
      retry.hidden = false
    } finally {
      if (controller === current) clearTimeout(hintTimer)
    }
  }

  async function showTrending() {
    const controller = begin()
    try {
      const base = await getApiBase()
      const movies = await fetchTrending(base, { signal: controller.signal })
      if (controller !== current || !movies.length) return
      heading.hidden = false
      renderResults(list, base, movies)
    } catch {
      // Trending is a nicety; the search box works without it.
    }
  }

  /** Show the remembered search, if any. Returns whether results were shown. */
  async function restore() {
    const controller = begin()
    const [base, last] = await Promise.all([getApiBase(), getLastSearch()])
    if (controller !== current) return false
    if (last?.query) input.value = last.query
    if (last?.base !== base || !Array.isArray(last.results)) return false
    show(base, last.query, last.results)
    return true
  }

  form.addEventListener('submit', (event) => {
    event.preventDefault()
    run(input.value)
  })
  retry.addEventListener('click', () => run(input.value))
  $('examples').addEventListener('click', (event) => {
    const chip = event.target.closest('button')
    if (chip) run(chip.textContent)
  })

  return {
    run,
    restore,
    showTrending,
    /** Restore the last search, or show trending when there is nothing to restore. */
    async start() {
      if (!(await restore()) && !input.value) await showTrending()
    },
  }
}
