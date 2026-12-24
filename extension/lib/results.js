/** Result list rendering. API data only ever reaches the DOM through textContent and URL-checked attributes. */
import { buildMovieUrl, initials, matchPercent, metaLine, posterThumb } from './format.js'

/** The movie behind each rendered list item, for loading its details. */
export const movies = new WeakMap()

export function element(tag, className, text) {
  const node = document.createElement(tag)
  if (className) node.className = className
  if (text != null) node.textContent = text
  return node
}

function poster(movie) {
  const frame = element('span', 'poster')
  frame.setAttribute('aria-hidden', 'true')
  const fallback = element('span', 'poster-fallback', initials(movie.title))
  const src = posterThumb(movie.poster_url)
  if (!src) {
    frame.append(fallback)
    return frame
  }
  const image = element('img')
  image.alt = ''
  image.width = 56
  image.height = 84
  image.loading = 'lazy'
  image.addEventListener('error', () => image.replaceWith(fallback), { once: true })
  image.src = src
  frame.append(image)
  return frame
}

let panelCount = 0

export function resultItem(site, { movie, score, why }) {
  const link = element('a', 'result-title', movie.title)
  link.href = buildMovieUrl(site, movie)
  link.target = '_blank'
  link.rel = 'noreferrer'

  const text = element('div', 'result-text')
  text.append(link)
  const meta = metaLine(movie)
  if (meta) text.append(element('span', 'result-meta', meta))
  if (why) text.append(element('span', 'result-why', why))

  // The button's hit area is stretched over the whole card (see ui.css).
  panelCount += 1
  const toggle = element('button', 'result-toggle', 'Details')
  toggle.type = 'button'
  toggle.id = `result-toggle-${panelCount}`
  toggle.setAttribute('aria-expanded', 'false')
  toggle.setAttribute('aria-controls', `result-panel-${panelCount}`)
  toggle.append(element('span', 'visually-hidden', ` for ${movie.title}`))
  text.append(toggle)

  const card = element('div', 'result')
  card.append(poster(movie), text)

  const percent = matchPercent(score)
  if (percent != null) {
    const stub = element('span', 'stub')
    stub.append(element('strong', '', `${percent}%`), element('span', '', 'match'))
    card.append(stub)
  }

  const panel = element('div', 'result-panel')
  panel.id = `result-panel-${panelCount}`
  panel.tabIndex = -1
  panel.hidden = true
  panel.setAttribute('role', 'region')
  panel.setAttribute('aria-labelledby', toggle.id)

  const item = element('li', 'result-item')
  item.append(card, panel)
  movies.set(item, { base: site, movie })
  return item
}

export function renderResults(list, site, results) {
  list.replaceChildren(...results.map((result) => resultItem(site, result)))
}
