import { useEffect, useRef, useState } from 'react'
import { createLibrarySync, getSupabase, loadAuthConfig } from '../account.js'
import { API } from '../api.js'
import { storeTaste } from '../taste.js'
import { storeWatchlist } from '../watchlist.js'

const SAVE_DELAY_MS = 800
const SIGN_OUT_SAVE_LIMIT_MS = 3000

// Optional accounts. `client` stays null unless the backend has auth set up.
export function useAccountSync(watchlist, setWatchlist, taste, setTaste) {
  const [client, setClient] = useState(null)
  const [user, setUser] = useState(null)
  const [syncStatus, setSyncStatus] = useState('syncing')
  const library = useRef(null)
  const librarySync = useRef(null)
  const userId = user?.id ?? null

  useEffect(() => {
    let active = true
    let subscription

    async function connect() {
      const config = await loadAuthConfig(API)
      if (!config || !active) return
      const supabase = await getSupabase(config)
      if (!active) return
      subscription = supabase.auth.onAuthStateChange((_event, session) => {
        if (active) setUser(session?.user ?? null)
      }).data.subscription
      setClient(supabase)
      const { data } = await supabase.auth.getSession()
      if (active) setUser(data.session?.user ?? null)
    }

    // If accounts cannot load, the app carries on without them.
    connect().catch(() => {})
    return () => {
      active = false
      subscription?.unsubscribe()
    }
  }, [])

  // Declared before the sync effects, so they always read the latest lists.
  useEffect(() => {
    library.current = { watchlist, liked: taste.liked, disliked: taste.disliked }
  }, [watchlist, taste])

  useEffect(() => {
    if (!client || !userId) return undefined
    setSyncStatus('syncing')
    const sync = createLibrarySync({
      client,
      userId,
      getLibrary: () => library.current,
      applyLibrary: (merged) => {
        const saved = storeWatchlist(merged.watchlist)
        const rated = storeTaste({ liked: merged.liked, disliked: merged.disliked })
        library.current = { watchlist: saved, liked: rated.liked, disliked: rated.disliked }
        setWatchlist(saved)
        setTaste(rated)
      },
      onStatus: setSyncStatus,
    })
    librarySync.current = sync
    sync.sync()
    return () => {
      sync.stop()
      librarySync.current = null
    }
  }, [client, userId, setWatchlist, setTaste])

  useEffect(() => {
    if (!librarySync.current) return undefined
    const timer = setTimeout(() => librarySync.current?.sync(), SAVE_DELAY_MS)
    return () => clearTimeout(timer)
  }, [watchlist, taste])

  async function onSignOut() {
    // Send any change still waiting to be saved, without hanging when offline.
    await Promise.race([
      librarySync.current?.sync(),
      new Promise((resolve) => setTimeout(resolve, SIGN_OUT_SAVE_LIMIT_MS)),
    ])
    // Only this device; the watchlist and ratings stay here.
    await client.auth.signOut({ scope: 'local' })
  }

  return { client, user, syncStatus, onSignOut }
}
