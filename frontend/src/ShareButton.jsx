import { useEffect, useRef, useState } from 'react'
import { Share2 } from 'lucide-react'
import { shareLink } from './shareLinks.js'
import './share-button.css'

const STATUS_TEXT = { copied: 'Link copied', failed: 'Could not copy. Use the address bar.' }
const STATUS_MS = 3000

/** `label` is the spoken name, so it has to contain the visible word "Share". */
export default function ShareButton({ title, url, label, className }) {
  const [status, setStatus] = useState('')
  const timer = useRef(null)
  const mounted = useRef(false)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      clearTimeout(timer.current)
    }
  }, [])

  async function share() {
    clearTimeout(timer.current)
    // Emptied first, so copying twice is announced twice.
    setStatus('')
    const result = await shareLink({ title, url })
    if (!mounted.current || !STATUS_TEXT[result]) return
    setStatus(STATUS_TEXT[result])
    clearTimeout(timer.current)
    timer.current = setTimeout(() => setStatus(''), STATUS_MS)
  }

  return (
    <div className="share">
      <button type="button" className={className} aria-label={label} onClick={share}>
        <Share2 size={16} aria-hidden="true" />
        Share
      </button>
      {/* Always present: a live region added with its text is often missed. */}
      <span className="share-status" aria-live="polite">{status}</span>
    </div>
  )
}
