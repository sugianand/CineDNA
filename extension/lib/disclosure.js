/** Expandable result details: where to stream, plus runtime, cast and trailer. */
import { fetchDetails, fetchProviders } from './api.js'
import { createCache, isCacheableInfo } from './cache.js'
import { REGION_LABEL, buildInfoUrl } from './details.js'
import { element, movies } from './results.js'

const toggleOf = (item) => item.querySelector('.result-toggle')
const panelOf = (item) => item.querySelector('.result-panel')
const isOpen = (item) => toggleOf(item).getAttribute('aria-expanded') === 'true'

function externalLink(className, href) {
  const link = element('a', className)
  link.href = href
  link.target = '_blank'
  link.rel = 'noopener noreferrer'
  return link
}

function loading(message) {
  const line = element('p', 'panel-note panel-loading')
  const dots = element('span', 'loader')
  dots.setAttribute('aria-hidden', 'true')
  dots.append(element('i'), element('i'), element('i'))
  line.append(dots, element('span', '', message))
  return line
}

const note = (message) => element('p', 'panel-note', message)

function chip({ name, logo }, href) {
  const node = href ? externalLink('provider', href) : element('span', 'provider')
  if (logo) {
    const image = element('img')
    image.alt = ''
    image.width = 20
    image.height = 20
    image.referrerPolicy = 'no-referrer'
    image.addEventListener('error', () => image.remove(), { once: true })
    image.src = logo
    node.append(image)
  }
  node.append(element('span', '', name))
  return node
}

/** The credit JustWatch and TMDB ask for, linked to TMDB's watch page. */
function attribution(href) {
  const line = note('Availability data from ')
  const source = href ? externalLink('', href) : element('span')
  source.textContent = 'JustWatch via TMDB'
  line.append(source, '.')
  return line
}

function providerNodes({ available, link, groups }) {
  if (!available) return [note("Streaming info isn't available from this server.")]
  if (!groups.length) return [note('Not available to stream, rent or buy right now.')]
  const rows = groups.map(({ label, providers }) => {
    const row = element('div', 'watch-row')
    const chips = element('ul', 'providers')
    chips.setAttribute('aria-label', label)
    for (const provider of providers) {
      const entry = element('li')
      // The service's own page first; TMDB's list only when there is no direct URL.
      entry.append(chip(provider, provider.url ?? link))
      chips.append(entry)
    }
    row.append(element('span', 'watch-kind', label), chips)
    return row
  })
  return [...rows, attribution(link)]
}

function detailNodes(details) {
  if (!details.found) return []
  const nodes = []
  if (details.facts) nodes.push(element('p', 'facts', details.facts))
  if (details.directors.length) nodes.push(element('p', '', `Directed by ${details.directors.join(', ')}`))
  if (details.cast.length) {
    const names = details.cast.map(({ name, character }) => (character ? `${name} (${character})` : name))
    nodes.push(element('p', '', `Starring ${names.join(', ')}`))
  }
  if (details.overview) nodes.push(element('p', 'overview', details.overview))
  if (details.trailer) {
    const link = externalLink('trailer', details.trailer)
    link.textContent = 'Watch trailer'
    nodes.push(link)
  }
  return nodes
}

/**
 * Wire up toggling and arrow-key movement on a result list.
 * With singleOpen, expanding one result collapses the others.
 */
export function createDisclosures(list, { singleOpen = false } = {}) {
  const cached = createCache(chrome.storage.session)

  async function fill(section, { base, movie }, endpoint, fetcher, render, failure) {
    const url = buildInfoUrl(base, endpoint, movie)
    try {
      const result = await cached(url, () => fetcher(base, movie))
      section.replaceChildren(...render(result))
      return isCacheableInfo(result)
    } catch (error) {
      console.warn(`CineDNA ${endpoint} failed:`, error.message)
      section.replaceChildren(...(failure ? [note(failure)] : []))
      return false
    }
  }

  /** Scroll so that as much of the expanded result as possible is in view. */
  function reveal(item) {
    const scroller = item.closest('main')
    const tooTall = scroller && item.offsetHeight > scroller.clientHeight
    item.scrollIntoView({ block: tooTall ? 'start' : 'nearest' })
  }

  async function load(item) {
    const panel = panelOf(item)
    // Loaded or loading already; after a failure, expanding again retries.
    if (panel.dataset.state === 'ready' || panel.dataset.state === 'loading') return
    panel.dataset.state = 'loading'
    panel.setAttribute('aria-busy', 'true')

    const info = element('div', 'panel-details')
    info.append(loading('Loading details…'))
    const watch = element('div', 'panel-watch')
    watch.append(loading('Checking streaming services…'))
    const section = element('div')
    section.append(element('p', 'watch-heading', `Streaming info: ${REGION_LABEL}`), watch)
    panel.replaceChildren(section, info)

    const target = movies.get(item)
    const results = await Promise.all([
      fill(watch, target, 'providers', fetchProviders, providerNodes, "Couldn't load streaming info."),
      fill(info, target, 'details', fetchDetails, detailNodes, "Couldn't load movie details."),
    ])
    panel.dataset.state = results.every(Boolean) ? 'ready' : 'failed'
    panel.removeAttribute('aria-busy')
    if (item.isConnected && isOpen(item) && item.contains(document.activeElement)) reveal(item)
  }

  function setOpen(item, open) {
    toggleOf(item).setAttribute('aria-expanded', String(open))
    item.classList.toggle('open', open)
    panelOf(item).hidden = !open
  }

  function toggle(item) {
    const open = !isOpen(item)
    if (open && singleOpen) {
      for (const other of list.children) if (other !== item && isOpen(other)) setOpen(other, false)
    }
    setOpen(item, open)
    if (!open) return
    load(item)
    reveal(item)
  }

  list.addEventListener('click', (event) => {
    const button = event.target.closest('.result-toggle')
    if (button) toggle(button.closest('.result-item'))
  })

  list.addEventListener('keydown', (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
    const item = event.target.closest('.result-item')
    if (!item) return
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      const next = event.key === 'ArrowDown' ? item.nextElementSibling : item.previousElementSibling
      if (!next) return
      event.preventDefault()
      toggleOf(next).focus()
    } else if (event.key === 'Escape') {
      // In the popup only one can be open, so Escape closes it wherever the focus is in the list.
      const open = isOpen(item) ? item : singleOpen && list.querySelector('.result-item.open')
      if (!open) return
      // Without this, Escape would also close the popup.
      event.preventDefault()
      setOpen(open, false)
      toggleOf(open).focus()
    }
  })
}
