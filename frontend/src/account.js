// Optional sign-in and library sync. Nothing here runs unless the backend
// says auth is configured.
import { librariesEqual, libraryFromRow, libraryToRow, mergeLibraries } from './librarySync.js'

const TABLE = 'libraries'

export async function loadAuthConfig(api) {
  try {
    const res = await fetch(`${api}/api/config`)
    if (!res.ok) return null
    const { auth } = await res.json()
    return auth?.supabase_url && auth?.supabase_anon_key ? auth : null
  } catch {
    return null
  }
}

let clientPromise = null

export function getSupabase(config) {
  // Imported on demand so the library is only downloaded when auth is on.
  clientPromise ??= import('@supabase/supabase-js')
    .then(({ createClient }) => createClient(config.supabase_url, config.supabase_anon_key, {
      auth: { persistSession: true, detectSessionInUrl: true },
    }))
    .catch((error) => {
      clientPromise = null
      throw error
    })
  return clientPromise
}

export async function fetchLibraryRow(client, userId) {
  const { data, error } = await client.from(TABLE).select('*').eq('user_id', userId).maybeSingle()
  if (error) throw error
  return data ?? null
}

export async function saveLibraryRow(client, userId, library) {
  const { error } = await client.from(TABLE).upsert(
    { user_id: userId, ...libraryToRow(library), updated_at: new Date().toISOString() },
    { onConflict: 'user_id' },
  )
  if (error) throw error
}

/**
 * Keeps one signed-in user's row in step with this device. Each sync() first
 * merges the server row into the local library (until that has worked once, so
 * an unread row is never overwritten), then saves only if the two differ.
 * Calls run one at a time, so an older save cannot land after a newer one.
 */
export function createLibrarySync({ client, userId, getLibrary, applyLibrary, onStatus }) {
  let remote = null // what the server holds, once we have read it
  let stopped = false
  let queue = Promise.resolve()

  async function pass() {
    if (!remote) {
      onStatus('syncing')
      const fetched = libraryFromRow(await fetchLibraryRow(client, userId))
      if (stopped) return
      // Read the local library after the fetch, to keep changes made meanwhile.
      applyLibrary(mergeLibraries(getLibrary(), fetched))
      remote = fetched
    }
    const local = getLibrary()
    if (!librariesEqual(local, remote)) {
      onStatus('syncing')
      await saveLibraryRow(client, userId, local)
      remote = local
    }
  }

  return {
    sync() {
      queue = queue.then(async () => {
        if (stopped) return
        try {
          await pass()
          if (!stopped) onStatus('synced')
        } catch {
          if (!stopped) onStatus('error')
        }
      })
      return queue
    },
    stop() {
      stopped = true
    },
  }
}
