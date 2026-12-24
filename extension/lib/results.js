/** Result list rendering. API data only ever reaches the DOM through textContent and URL-checked attributes. */
import { buildMovieUrl, initials, matchPercent, metaLine, posterThumb } from './format.js'

function element(tag, className, text) {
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

export function resultItem(site, { movie, score, why }) {
  const link = element('a', 'result')
  link.href = buildMovieUrl(site, movie)
  link.target = '_blank'
  link.rel = 'noreferrer'

  const text = element('span', 'result-text')
  text.append(element('span', 'result-title', movie.title))
  const meta = metaLine(movie)
  if (meta) text.append(element('span', 'result-meta', meta))
  if (why) {
    const reason = element('span', 'result-why', why)
    reason.title = why
    text.append(reason)
  }
  link.append(poster(movie), text)

  const percent = matchPercent(score)
  if (percent != null) {
    const stub = element('span', 'stub')
    stub.append(element('strong', '', `${percent}%`), element('span', '', 'match'))
    link.append(stub)
  }

  const item = element('li')
  item.append(link)
  return item
}

export function renderResults(list, site, results) {
  list.replaceChildren(...results.map((result) => resultItem(site, result)))
}
