/** Up to two initials, shown when a movie has no usable poster. */
export function getPosterInitials(title) {
  const initials = title
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => word[0])
    .join('')
    .toUpperCase()
  return initials || 'CD'
}

/** Borrow the poster from the loaded details when the movie itself has none. */
export function withFallbackPoster(movie, details) {
  if (movie.poster_url || !details?.poster_url) return movie
  return { ...movie, poster_url: details.poster_url }
}
