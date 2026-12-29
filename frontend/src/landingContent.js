/* The words on the landing page below the first screen. */
import { getSearchHref } from './searchLinks.js'

export const STEPS = [
  {
    title: 'Say what you want',
    text: 'Describe a mood, or name a movie you loved.',
  },
  {
    title: 'CineDNA reads what you mean',
    text: 'It scores films on traits like pace, darkness and humor.',
  },
  {
    title: 'Pick something to watch',
    text: 'You get ranked picks with a match score and a one-line reason. Each has its trailer, cast and where to stream it.',
  },
]

export const EXAMPLE_SEARCHES = [
  'cozy rainy-day movie',
  'mind-bending sci-fi like Arrival',
  'funny movie for date night',
  'sad movie about growing up',
  'heist movie with a twist',
]

/** The address that makes the app open already running this search. */
export function getExampleHref(currentHref, query) {
  return getSearchHref(currentHref, { query, mode: 'vibe' })
}
