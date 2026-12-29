import { useEffect, useState } from 'react'
import { API } from './api.js'
import PosterReel from './PosterReel.jsx'
import { parsePool, trendingPosters } from './posterReel.js'

/** The landing page's poster wall, dimmed, behind the app's home search. */
export default function HomeBackdrop() {
  const [posters, setPosters] = useState([])

  useEffect(() => {
    const controller = new AbortController()
    const get = (path) => fetch(`${API}${path}`, { signal: controller.signal })
      .then((res) => (res.ok ? res.json() : null))
      .catch(() => null)

    async function load() {
      // It is heavily dimmed, so the smallest rendition is enough.
      let wall = parsePool(await get('/api/poster-pool'))
      if (!wall.length) wall = trendingPosters(await get('/api/trending?limit=20'))
      if (!controller.signal.aborted) setPosters(wall)
    }
    load()
    return () => controller.abort()
  }, [])

  return (
    <div className="stage-backdrop" aria-hidden="true">
      <PosterReel posters={posters} />
    </div>
  )
}
