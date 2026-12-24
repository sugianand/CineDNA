import { useEffect, useRef, useState } from 'react'
import { Film } from 'lucide-react'
import './poster-card.css'

const MAX_TILT_DEG = 6
const SAMPLE_WIDTH = 16
const SAMPLE_HEIGHT = 24
const LAST_DEAL_SLOT = 11

const glowByUrl = new Map()
// Result sets whose cards have already been dealt onto the screen.
const dealtBatches = new WeakSet()

// How to ask for a poster, in order. The first two use CORS so its colour can be
// read. The second has its own cache entry: a copy cached by a plain <img> (the
// trending row, say) may lack the CORS header. The last just shows the picture.
function posterAttempts(url) {
  return [
    { src: url, cors: true },
    { src: `${url}${url.includes('?') ? '&' : '?'}cors=1`, cors: true },
    { src: url, cors: false },
  ]
}

// Turns an average colour into light: same hue, lifted so dark posters still glow.
function toLight(red, green, blue) {
  const [r, g, b] = [red, green, blue].map((channel) => channel / 255)
  const max = Math.max(r, g, b)
  const min = Math.min(r, g, b)
  const chroma = max - min
  let hue = 0
  if (chroma > 0) {
    if (max === r) hue = ((g - b) / chroma + 6) % 6
    else if (max === g) hue = (b - r) / chroma + 2
    else hue = (r - g) / chroma + 4
  }
  const saturation = chroma === 0 ? 0 : chroma / (1 - Math.abs(max + min - 1))
  // Grey posters stay neutral; coloured ones are pushed far enough to read on plum.
  const boosted = saturation < 0.08 ? saturation : Math.min(0.85, Math.max(0.55, saturation * 1.6))
  return `hsl(${Math.round(hue * 60)} ${Math.round(boosted * 100)}% 58%)`
}

function samplePoster(image) {
  try {
    const canvas = document.createElement('canvas')
    canvas.width = SAMPLE_WIDTH
    canvas.height = SAMPLE_HEIGHT
    const context = canvas.getContext('2d', { willReadFrequently: true })
    context.drawImage(image, 0, 0, SAMPLE_WIDTH, SAMPLE_HEIGHT)
    const { data } = context.getImageData(0, 0, SAMPLE_WIDTH, SAMPLE_HEIGHT)
    const total = [0, 0, 0]
    for (let i = 0; i < data.length; i += 4) {
      total[0] += data[i]
      total[1] += data[i + 1]
      total[2] += data[i + 2]
    }
    const pixels = data.length / 4
    return toLight(...total.map((sum) => sum / pixels))
  } catch {
    return null
  }
}

function PosterImage({ movie, onGlow }) {
  const [attempt, setAttempt] = useState(0)
  const request = movie.poster_url ? posterAttempts(movie.poster_url)[attempt] : null

  if (!request) {
    const initials = movie.title
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((word) => word[0])
      .join('')
      .toUpperCase()

    return (
      <div className="movie-poster">
        <div className="poster-fallback" aria-label={`No poster available for ${movie.title}`}>
          <Film size={30} />
          <strong>{initials || 'CD'}</strong>
          <span>CineDNA</span>
        </div>
      </div>
    )
  }

  function handleLoad(event) {
    if (!request.cors) return
    if (!glowByUrl.has(movie.poster_url)) {
      glowByUrl.set(movie.poster_url, samplePoster(event.currentTarget))
    }
    onGlow(glowByUrl.get(movie.poster_url))
  }

  return (
    <div className="movie-poster">
      <img
        key={attempt}
        crossOrigin={request.cors ? 'anonymous' : undefined}
        src={request.src}
        alt={`${movie.title} poster`}
        loading="lazy"
        onLoad={handleLoad}
        onError={() => setAttempt(attempt + 1)}
      />
    </div>
  )
}

// Leans the poster toward the pointer. Writes CSS variables straight to the
// element, at most once a frame, so pointer movement never re-renders React.
function useTilt() {
  const frame = useRef(0)
  const pointer = useRef(null)

  useEffect(() => () => cancelAnimationFrame(frame.current), [])

  function onPointerMove(event) {
    if (event.pointerType === 'touch') return
    if (!window.matchMedia('(pointer: fine) and (prefers-reduced-motion: no-preference)').matches) return
    const stage = event.currentTarget
    pointer.current = { x: event.clientX, y: event.clientY }
    if (frame.current) return
    frame.current = requestAnimationFrame(() => {
      frame.current = 0
      const box = stage.getBoundingClientRect()
      const x = Math.min(1, Math.max(0, (pointer.current.x - box.left) / box.width))
      const y = Math.min(1, Math.max(0, (pointer.current.y - box.top) / box.height))
      stage.style.setProperty('--tilt-x', `${((0.5 - y) * 2 * MAX_TILT_DEG).toFixed(2)}deg`)
      stage.style.setProperty('--tilt-y', `${((x - 0.5) * 2 * MAX_TILT_DEG).toFixed(2)}deg`)
      stage.style.setProperty('--glare-x', `${(x * 100).toFixed(1)}%`)
      stage.style.setProperty('--glare-y', `${(y * 100).toFixed(1)}%`)
      stage.dataset.tilting = 'true'
    })
  }

  function onPointerLeave(event) {
    cancelAnimationFrame(frame.current)
    frame.current = 0
    const stage = event.currentTarget
    delete stage.dataset.tilting
    stage.style.removeProperty('--tilt-x')
    stage.style.removeProperty('--tilt-y')
    // The glare stays where it was while it fades out.
  }

  return { onPointerMove, onPointerLeave }
}

/**
 * One search result as a lit one-sheet.
 * `batch` identifies the result set: its cards are dealt in once. Pass null for no entrance.
 */
export default function PosterCard({
  movie, score, why, matchLabel, rank, index, batch, href, onOpen, actions,
}) {
  const [glow, setGlow] = useState(() => glowByUrl.get(movie.poster_url) ?? null)
  const [dealt] = useState(() => batch != null && !dealtBatches.has(batch))
  const tilt = useTilt()

  useEffect(() => {
    if (batch != null) dealtBatches.add(batch)
  }, [batch])

  return (
    <article
      className={`movie-card poster-card${dealt ? ' is-dealt' : ''}`}
      style={{ '--deal-index': Math.min(index, LAST_DEAL_SLOT), ...(glow && { '--glow': glow }) }}
      onClick={onOpen}
    >
      <div className="poster-stage" {...tilt}>
        <div className="poster-glow" aria-hidden="true" />
        <div className="poster-sheet">
          <PosterImage key={movie.poster_url} movie={movie} onGlow={setGlow} />
          {why && <div className="poster-why" aria-hidden="true"><p>{why}</p></div>}
          <div className="poster-glare" aria-hidden="true" />
          {score != null && rank <= 3 && (
            <div className="poster-rank">
              <span className="poster-rank-label">Ranked </span>{rank}
            </div>
          )}
          {score != null && (
            <div className="poster-ticket">
              <strong>{score}%</strong>
              <span>{matchLabel}</span>
            </div>
          )}
        </div>
      </div>

      <div className="movie-card-body">
        <div className="movie-card-heading">
          <div>
            <h2>
              <a
                href={href}
                className="movie-title-link"
                onClick={(event) => {
                  event.stopPropagation()
                  if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
                  event.preventDefault()
                  onOpen()
                }}
              >
                {movie.title}
              </a>
            </h2>
            <div className="meta">{[movie.year || 'Year unknown', movie.country, movie.genres.join(' / ')].filter(Boolean).join(' · ')}</div>
          </div>
          <div className="card-actions">{actions}</div>
        </div>

        {why && <p className="why">{why}</p>}
      </div>
    </article>
  )
}
