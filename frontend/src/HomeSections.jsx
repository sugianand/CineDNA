import { ArrowRight } from 'lucide-react'

// The programme board. `bill` is printed where a cinema would list showtimes.
const PROGRAMME = [
  {
    title: 'Mind-bending',
    bill: ['Twists', 'Mystery', 'Cerebral'],
    query: 'A mind-bending mystery with huge plot twists and complex ideas',
  },
  {
    title: 'Indian thrillers',
    bill: ['Dark', 'Tense', 'Unpredictable'],
    query: 'A dark Indian thriller with mystery, crime, and huge plot twists',
  },
  {
    title: 'Big-screen sci-fi',
    bill: ['Epic', 'Action', 'World building'],
    query: 'Epic science fiction with huge visuals, action, and strong world building',
  },
  {
    title: 'Emotional',
    bill: ['Character first', 'Drama', 'Hits hard'],
    query: 'An emotional character-driven drama with deep relationships',
  },
  {
    title: 'Actually funny',
    bill: ['Lighter', 'Faster', 'Rewatchable'],
    query: 'A funny fast-paced comedy with high rewatchability',
  },
]

const REELS = [
  {
    reel: 'Reel one',
    title: 'Describe a vibe',
    text: 'Use normal language, a movie title, a mood, or a mix of all three.',
  },
  {
    reel: 'Reel two',
    title: 'Decode the DNA',
    text: 'CineDNA maps your request to traits like mystery, pacing, darkness, humor, and spectacle.',
  },
  {
    reel: 'Reel three',
    title: 'Find your match',
    text: 'Explore ranked movies, inspect their DNA, then branch into more movies like them.',
  },
]

// Each hole sits 72 degrees on from the last, around the hub at 48,48.
const REEL_HOLES = [[48, 22], [72.7, 40], [63.3, 69], [32.7, 69], [23.3, 40]]

function FilmReel() {
  return (
    <svg className="film-reel" viewBox="0 0 96 96" aria-hidden="true" focusable="false">
      <circle className="film-reel-flange" cx="48" cy="48" r="45" />
      {REEL_HOLES.map(([x, y]) => <circle className="film-reel-hole" key={`${x}-${y}`} cx={x} cy={y} r="12" />)}
      <circle className="film-reel-hub" cx="48" cy="48" r="8" />
    </svg>
  )
}

/** Home page below the trending strip: the mood programme and how it works. */
export default function HomeSections({ onPick }) {
  return (
    <>
      <section className="programme" id="discover" aria-labelledby="programme-title">
        <div className="programme-head">
          <h2 id="programme-title">Coming attractions</h2>
          <p>Not sure what to type? Pick a feature and CineDNA will do the rest.</p>
        </div>
        <ul className="programme-board">
          {PROGRAMME.map(({ title, bill, query }) => (
            <li key={title}>
              <button type="button" onClick={() => onPick(query)}>
                <span className="programme-title">{title}</span>
                <span className="programme-bill">
                  {bill.map((item) => <span key={item}>{item}</span>)}
                </span>
                <ArrowRight className="programme-go" size={22} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="reels" id="how-it-works" aria-labelledby="reels-title">
        <h2 id="reels-title">How it works</h2>
        <ol>
          {REELS.map(({ reel, title, text }) => (
            <li key={reel}>
              <FilmReel />
              <div>
                <span className="reel-number">{reel}</span>
                <h3>{title}</h3>
                <p>{text}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>
    </>
  )
}
