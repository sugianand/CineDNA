import { useState } from 'react'
import { Film } from 'lucide-react'
import { getPosterInitials } from './posterHelpers.js'

export default function MoviePoster({ movie, large = false }) {
  const [failed, setFailed] = useState(false)
  const canShowPoster = Boolean(movie.poster_url) && !failed

  return (
    <div className={`movie-poster${large ? ' movie-poster-large' : ''}`}>
      {canShowPoster ? (
        <img
          src={movie.poster_url}
          alt={`${movie.title} poster`}
          loading="lazy"
          onError={() => setFailed(true)}
        />
      ) : (
        <div className="poster-fallback" aria-label={`No poster available for ${movie.title}`}>
          <Film size={large ? 42 : 30} />
          <strong>{getPosterInitials(movie.title)}</strong>
          <span>CineDNA</span>
        </div>
      )}
    </div>
  )
}
