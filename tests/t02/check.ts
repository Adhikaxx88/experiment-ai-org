import { valid } from '../../contracts/v1/validate.ts'
import records from './records.json' with { type: 'json' }
import invalid from './invalid.json' with { type: 'json' }

type Name = keyof typeof records
function check(ok: boolean, name: string) {
  if (!ok) throw new Error('Contract parity failed for ' + name)
}
for (const name of Object.keys(records) as Name[]) {
  const value = records[name]
  check(valid(name, value), name)
  for (const field of Object.keys(value)) {
    const copy: Record<string, unknown> = { ...value }
    delete copy[field]
    check(!valid(name, copy), name)
  }
  for (const patch of [{ schema_version: '2.0' }, { oracle: 'private' }, { answer_key: 'private' }]) {
    check(!valid(name, { ...value, ...patch }), name)
  }
}
for (const [name, patch] of invalid as [Name, object][]) {
  check(!valid(name, { ...records[name], ...patch }), name)
}
console.log('TypeScript: all five records and rejection cases passed')
