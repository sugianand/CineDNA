import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { LogIn, LogOut, Mail, X } from 'lucide-react'
import {
  focusFirstDialogControl,
  handleDialogKeyDown,
  restoreDialogFocus,
} from './dialogFocus.js'

const SYNC_TEXT = {
  synced: 'Synced',
  syncing: 'Syncing…',
  error: "Couldn't sync. We'll retry.",
}

export default function AccountMenu({ client, user, syncStatus, onSignOut }) {
  return user
    ? <SignedIn user={user} syncStatus={syncStatus} onSignOut={onSignOut} />
    : <SignedOut client={client} />
}

function SignedOut({ client }) {
  const [open, setOpen] = useState(false)
  const trigger = useRef(null)

  return (
    <div className="account">
      <button
        ref={trigger}
        type="button"
        className="account-sign-in"
        aria-label="Sign in"
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
      >
        <LogIn size={16} aria-hidden="true" /> <span>Sign in</span>
      </button>
      {open && createPortal(
        <SignInDialog
          client={client}
          onClose={() => {
            setOpen(false)
            requestAnimationFrame(() => restoreDialogFocus(trigger.current))
          }}
        />,
        document.body,
      )}
    </div>
  )
}

/**
 * Whether Google sign-in is switched on for this Supabase project. Read from
 * the project's public auth settings, so the button only shows once Google
 * is configured. Hidden while unknown or if the check fails.
 */
function useGoogleEnabled(client) {
  const [enabled, setEnabled] = useState(false)
  useEffect(() => {
    const url = String(client?.supabaseUrl || '')
    const key = String(client?.supabaseKey || '')
    if (!url || !key) return undefined
    const controller = new AbortController()
    fetch(`${url.replace(/\/$/, '')}/auth/v1/settings`, { headers: { apikey: key }, signal: controller.signal })
      .then((res) => (res.ok ? res.json() : null))
      .then((settings) => setEnabled(settings?.external?.google === true))
      .catch(() => {})
    return () => controller.abort()
  }, [client])
  return enabled
}

function SignInDialog({ client, onClose }) {
  const googleEnabled = useGoogleEnabled(client)
  const [email, setEmail] = useState('')
  const [sending, setSending] = useState(false)
  const [sent, setSent] = useState(false)
  const [error, setError] = useState('')
  const panel = useRef(null)

  useEffect(() => {
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    focusFirstDialogControl(panel.current)
    return () => {
      document.body.style.overflow = previousOverflow
    }
  }, [])

  async function continueWithGoogle() {
    setError('')
    try {
      const { error: authError } = await client.auth.signInWithOAuth({
        provider: 'google',
        options: { redirectTo: window.location.origin },
      })
      if (authError) throw authError
    } catch {
      setError("We couldn't open Google sign-in. Try again in a moment.")
    }
  }

  async function emailLink(event) {
    event.preventDefault()
    if (sending) return
    setSending(true)
    setSent(false)
    setError('')
    try {
      const { error: authError } = await client.auth.signInWithOtp({
        email: email.trim(),
        options: { emailRedirectTo: window.location.origin },
      })
      if (authError) throw authError
      setSent(true)
    } catch (authError) {
      setError(authError?.status === 429
        ? 'Too many tries. Wait a minute, then try again.'
        : "We couldn't send the link. Check the address and try again.")
    } finally {
      setSending(false)
    }
  }

  return (
    <div
      className="account-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <section
        ref={panel}
        className="account-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="account-dialog-title"
        aria-describedby="account-dialog-note"
        tabIndex={-1}
        onKeyDown={(event) => handleDialogKeyDown(event, event.currentTarget, onClose)}
      >
        <button type="button" className="account-close" aria-label="Close sign in" onClick={onClose}>
          <X size={18} aria-hidden="true" />
        </button>
        <h2 id="account-dialog-title">Sign in</h2>
        <p id="account-dialog-note">Optional. Sign in to keep your watchlist and ratings on every device.</p>

        {googleEnabled && (
          <button type="button" className="account-primary" onClick={continueWithGoogle}>
            <LogIn size={17} aria-hidden="true" /> Continue with Google
          </button>
        )}

        <form onSubmit={emailLink}>
          <label htmlFor="account-email">Email address</label>
          <input
            id="account-email"
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(event) => { setEmail(event.target.value); setSent(false) }}
          />
          {/* aria-disabled keeps focus on the button, so Escape still works. */}
          <button type="submit" className="account-secondary" aria-disabled={sending}>
            <Mail size={17} aria-hidden="true" /> {sending ? 'Sending…' : 'Email me a sign-in link'}
          </button>
        </form>

        <p className="account-message" role="status">{sent ? 'Check your email for a sign-in link.' : ''}</p>
        {error && <p className="account-message account-error" role="alert">{error}</p>}
      </section>
    </div>
  )
}

function SignedIn({ user, syncStatus, onSignOut }) {
  const [open, setOpen] = useState(false)
  const trigger = useRef(null)
  const container = useRef(null)
  const email = user.email || 'Signed in'

  useEffect(() => {
    if (!open) return undefined
    function closeOutside(event) {
      if (!container.current?.contains(event.target)) setOpen(false)
    }
    function closeOnEscape(event) {
      if (event.key !== 'Escape') return
      setOpen(false)
      trigger.current?.focus()
    }
    document.addEventListener('pointerdown', closeOutside)
    document.addEventListener('focusin', closeOutside)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('pointerdown', closeOutside)
      document.removeEventListener('focusin', closeOutside)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [open])

  return (
    <div className="account" ref={container}>
      <button
        ref={trigger}
        type="button"
        className="account-avatar"
        aria-label={`Account: ${email}`}
        aria-expanded={open}
        aria-controls="account-menu"
        onClick={() => setOpen((current) => !current)}
      >
        {email.charAt(0).toUpperCase()}
      </button>
      {open && (
        <div id="account-menu" className="account-menu">
          <p className="account-email">{email}</p>
          <p className={`account-sync${syncStatus === 'error' ? ' account-error' : ''}`} role="status">
            {SYNC_TEXT[syncStatus]}
          </p>
          <button type="button" onClick={onSignOut}>
            <LogOut size={16} aria-hidden="true" /> Sign out
          </button>
        </div>
      )}
    </div>
  )
}
