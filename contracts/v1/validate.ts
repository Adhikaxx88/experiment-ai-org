import schema from './contracts.schema.json' with { type: 'json' }
import type { Case, Run, Task, ActionRequest, Decision } from './generated.ts'

type Public = { Case: Case, Run: Run, Task: Task, ActionRequest: ActionRequest, Decision: Decision }
type Rule = { $ref: string }
  | { type: 'object', properties: Record<string, Rule> }
  | { type: 'array', items: Rule, minItems: number, maxItems: number }
  | { type: 'integer', minimum: number, maximum: number }
  | { type: 'string', enum: string[] }
  | { type: 'string', pattern: string }
  | { type: 'string', minLength: number, maxLength: number }

const defs = schema.$defs as Record<string, Rule>

function matches(rule: Rule, value: unknown): boolean {
  if ('$ref' in rule) return matches(defs[rule.$ref.slice('#/$defs/'.length)], value)
  switch (rule.type) {
    case 'object':
      return value !== null && typeof value === 'object' && !Array.isArray(value)
        && Object.keys(value).length === Object.keys(rule.properties).length
        && Object.entries(rule.properties).every(([key, field]) =>
          Object.hasOwn(value, key) && matches(field, (value as Record<string, unknown>)[key]))
    case 'array':
      return Array.isArray(value) && value.length >= rule.minItems && value.length <= rule.maxItems
        && value.every(item => matches(rule.items, item))
    case 'integer':
      return typeof value === 'number' && Number.isSafeInteger(value)
        && value >= rule.minimum && value <= rule.maximum
    case 'string':
      if (typeof value !== 'string') return false
      if ('enum' in rule) return rule.enum.includes(value)
      if ('pattern' in rule) return new RegExp(rule.pattern).test(value)
      return [...value].length >= rule.minLength && [...value].length <= rule.maxLength
  }
}

export function valid<K extends keyof Public>(name: K, value: unknown): value is Public[K] {
  return Object.hasOwn(defs, name) && matches(defs[name], value)
}
