/** Ideas for the "Describe a vibe" box, and the helpers that vary them per page load. */

export const VIBE_PROMPTS = [
  'A slow-burn Malayalam thriller like Drishyam',
  'Feel-good Telugu family drama for Sunday',
  'Mind-bending sci-fi like Arrival',
  'Comfort movie for a rainy night',
  'Like Interstellar, but darker and less complicated',
  'A Tamil gangster saga with the weight of Nayakan',
  'Kannada folk thriller with the fire of Kantara',
  'A breezy Malayalam friendship story like Bangalore Days',
  'Big Telugu action spectacle like RRR',
  'A tense Tamil one-night chase like Kaithi',
  'Quiet Tamil romance that aches like 96',
  'A smart Telugu comedy about friends out of their depth',
  'Malayalam survival drama that keeps me on edge',
  'A Kannada crime story with swagger like KGF',
  'Small-town Malayalam humour like Maheshinte Prathikaaram',
  'A Tamil courtroom drama that makes me angry and hopeful',
  'An epic Indian fantasy with huge battles like Baahubali',
  'A twisty Indian mystery with dark humor',
  'A Hindi road trip that makes me want to call my friends',
  'An underdog sports story that earns its tears',
  'A college comedy that feels like 3 Idiots',
  'A Tamil horror comedy the whole family can laugh at',
  'Telugu time-travel puzzle with a big heart',
  'A Malayalam mystery where everyone has a secret',
  'A heist that is clever rather than loud',
  'A courtroom puzzle like 12 Angry Men',
  'A detective story with the rain-soaked dread of Se7en',
  'A space adventure with real science like The Martian',
  'Dreamlike sci-fi that messes with memory like Inception',
  'A lonely, neon-lit future like Blade Runner 2049',
  'A warm animated film adults can cry at',
  'A cosy whodunit like Knives Out',
  'A sharp satire about money and class like Parasite',
  'Psychological thriller with an ending I will argue about',
  'A romance that talks all night like Before Sunrise',
  'Feel-good food movie like Chef',
  'A gentle coming-of-age story set over one summer',
  'A war film that is more human than heroic',
  'Slow, eerie horror with no cheap jump scares',
  'A relentless action movie like Mad Max: Fury Road',
  'A spy thriller that trusts me to keep up',
  'A musical drama with obsession like Whiplash',
  'A biopic that plays like a thriller',
  'An offbeat comedy with deadpan charm like The Grand Budapest Hotel',
  'A survival story alone against nature',
  'A time-loop story that is funny and a little sad',
  'A family saga with the pull of The Godfather',
  'Something hopeful after a long, bad week',
  'A date-night movie that is funny without being silly',
  'Edge-of-the-seat thriller under two hours',
  'A 90s-style adventure to watch with cousins',
  'A moody mystery with the small-town chill of Dark',
  'A binge-worthy crime saga in the spirit of Breaking Bad',
  'Nostalgic sci-fi adventure with Stranger Things energy',
  'A survival game with stakes like Squid Game',
  'An office mystery as strange as Severance',
  'A political thriller where nobody is clean',
  'A tender story about fathers and daughters',
  'A wild, colourful entertainer for a festival evening',
  'A folklore fantasy that feels old and strange like Tumbbad',
]

export const EXAMPLE_COUNT = 3
export const PLACEHOLDER_COUNT = 8

const STORAGE_KEY = 'cinedna-last-vibes'

/** `count` different items in random order, preferring ones not in `avoid`. */
export function pickPrompts(pool, count, random = Math.random, avoid = []) {
  const unique = [...new Set(pool)]
  const skip = new Set(avoid)
  const fresh = unique.filter((prompt) => !skip.has(prompt))
  const choices = fresh.length >= count ? fresh : unique
  const size = Math.min(count, choices.length)
  for (let i = 0; i < size; i += 1) {
    const j = i + Math.floor(random() * (choices.length - i))
    ;[choices[i], choices[j]] = [choices[j], choices[i]]
  }
  return choices.slice(0, size)
}

/**
 * One page load's worth of ideas, with no prompt used twice: the prefilled
 * search, the example chips and the rotating placeholders.
 */
export function pickPageSuggestions(random = Math.random, lastShown = [], pool = VIBE_PROMPTS) {
  const picked = pickPrompts(pool, 1 + EXAMPLE_COUNT + PLACEHOLDER_COUNT, random, lastShown)
  return {
    query: picked[0],
    examples: picked.slice(1, 1 + EXAMPLE_COUNT),
    placeholders: picked.slice(1 + EXAMPLE_COUNT),
  }
}

/** What the last page load showed up front, so this one can show something else. */
export function readLastShown(getStorage = () => window.localStorage) {
  try {
    const value = JSON.parse(getStorage().getItem(STORAGE_KEY))
    return Array.isArray(value) ? value.filter((item) => typeof item === 'string') : []
  } catch {
    return []
  }
}

export function rememberShown({ query, examples }, getStorage = () => window.localStorage) {
  try {
    getStorage().setItem(STORAGE_KEY, JSON.stringify([query, ...examples]))
  } catch {
    // Storage is blocked or full; the next load is still random.
  }
}
