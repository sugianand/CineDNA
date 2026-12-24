// Lets `node --test extension/tests` (a folder argument) run every test file on Node 22.
import { readdirSync } from 'node:fs'

for (const name of readdirSync(new URL('.', import.meta.url))) {
  if (name.endsWith('.test.js')) await import(`./${name}`)
}
