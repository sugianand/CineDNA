const PROFILE_ENTRY = 'cinednaProfile'

/**
 * Results start below the search form, often past the bottom of the screen.
 * True when the section's top is off screen or too low to show a result.
 */
export function needsScrollToResults(top, viewportHeight) {
  return top < 0 || top > viewportHeight * 0.4
}

/** History state for a movie opened inside the app, rather than from a link. */
export function profileHistoryState() {
  return { [PROFILE_ENTRY]: true }
}

/**
 * True when closing the open movie should step back over its history entry.
 * A movie opened from a shared link has no app page behind it to return to.
 */
export function canStepBackFromProfile(historyState) {
  return Boolean(historyState && historyState[PROFILE_ENTRY] === true)
}
