/** Gateway errors the free host returns while it wakes up or redeploys. */
const RETRYABLE_STATUS = new Set([502, 503, 504])

/** Waits between attempts: roughly the time the host needs to come back. */
export const RETRY_DELAYS_MS = [2000, 5000, 10000]

function wait(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('Aborted', 'AbortError'))
      return
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort)
      resolve()
    }, ms)
    function onAbort() {
      clearTimeout(timer)
      reject(new DOMException('Aborted', 'AbortError'))
    }
    signal?.addEventListener('abort', onAbort, { once: true })
  })
}

/**
 * fetch() that tries again when the server is briefly unreachable: a dropped
 * connection or a gateway error. Other failures, and the last attempt's
 * outcome, are returned or thrown as fetch would. onRetry(attempt) runs
 * before each extra attempt.
 */
export async function fetchWithRetry(
  url,
  options = {},
  { delays = RETRY_DELAYS_MS, onRetry = () => {}, fetchImpl = fetch } = {},
) {
  for (let attempt = 0; ; attempt += 1) {
    const last = attempt >= delays.length
    try {
      const res = await fetchImpl(url, options)
      if (last || !RETRYABLE_STATUS.has(res.status)) return res
    } catch (error) {
      if (error?.name === 'AbortError' || last) throw error
    }
    onRetry(attempt + 1)
    await wait(delays[attempt], options.signal)
  }
}
