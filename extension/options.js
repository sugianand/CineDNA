import { DEFAULT_API, normalizeApiBase, originPattern } from './lib/format.js'
import { getApiBase, setApiBase } from './lib/storage.js'

const input = document.getElementById('api-base')
const message = document.getElementById('message')

function say(text, isError = false) {
  message.textContent = text
  message.classList.toggle('error', isError)
}

async function save(base) {
  await setApiBase(base)
  input.value = base
  say('Saved.')
}

document.getElementById('settings-form').addEventListener('submit', async (event) => {
  event.preventDefault()
  const base = normalizeApiBase(input.value)
  if (!base) return say('Enter an https:// address, or an http://localhost one.', true)
  try {
    // Must be the first await: Chrome only shows the permission prompt during the click.
    const granted = await chrome.permissions.request({ origins: [originPattern(base)] })
    if (!granted) return say('Permission was declined, so the address was not changed.', true)
    await save(base)
  } catch (error) {
    say(`Could not save: ${error.message}`, true)
  }
})

document.getElementById('reset').addEventListener('click', () => save(DEFAULT_API))

input.value = await getApiBase()
