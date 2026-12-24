const SMALL_SCREEN_MAX_RATIO = 1.5
const MAX_RATIO = 2

/** Canvas resolution for the intro. Phones draw fewer pixels to stay smooth. */
export function introPixelRatio(deviceRatio, smallScreen) {
  return Math.min(deviceRatio || 1, smallScreen ? SMALL_SCREEN_MAX_RATIO : MAX_RATIO)
}
