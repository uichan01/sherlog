import contractJson from '../../../docs/api/API_CONTRACT.json' with { type: 'json' }
import type { BackendOperations } from '../shared/api-types.ts'

type Schema = { [key: string]: any }
const contract = contractJson as unknown as { paths: Record<string, Record<string, Schema>>; components: { schemas: Record<string, Schema> } }
const operations = new Map<string, { path: string; method: string; definition: Schema }>()
for (const [path, methods] of Object.entries(contract.paths)) for (const [method, definition] of Object.entries(methods)) {
  if (definition['x-implementation'] === 'implemented') operations.set(definition.operationId, { path: '/api' + path, method: method.toUpperCase(), definition })
}

// 웹 미리보기(web-backend.ts)도 이 파일을 쓰므로 Node 전용 Buffer 대신 TextEncoder를 쓴다.
const utf8Length = (text: string) => new TextEncoder().encode(text).length

function object(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) &&
    [Object.prototype, null].includes(Object.getPrototypeOf(value))
}

function canonical(value: unknown): string {
  if (Array.isArray(value)) return '[' + value.map(canonical).join(',') + ']'
  if (object(value)) return '{' + Object.keys(value).sort().map(key => JSON.stringify(key) + ':' + canonical(value[key])).join(',') + '}'
  return JSON.stringify(value)
}

// The contract subset is checked on generation/build; the server still validates domain semantics.
export function validate(schema: Schema, value: unknown, depth = 0): boolean {
  if (depth > 64) return false
  const check = (part: Schema, input = value) => validate(part, input, depth + 1)
  if (schema.$ref) return check(contract.components.schemas[schema.$ref.split('/').at(-1)])
  if ('const' in schema && value !== schema.const) return false
  if (schema.enum && !schema.enum.includes(value)) return false
  if (schema.anyOf && !schema.anyOf.some((part: Schema) => check(part))) return false
  if (schema.allOf && !schema.allOf.every((part: Schema) => check(part))) return false
  if (schema.not && check(schema.not)) return false
  if (schema.if && !check(check(schema.if) ? (schema.then || {}) : (schema.else || {}))) return false
  if (schema.type === 'null') return value === null
  if (schema.type === 'boolean') return typeof value === 'boolean'
  if (schema.type === 'string') {
    return typeof value === 'string' && (schema.minLength === undefined || [...value].length >= schema.minLength) &&
      (schema.maxLength === undefined || [...value].length <= schema.maxLength) && (!schema.pattern || new RegExp(schema.pattern).test(value))
  }
  if (schema.type === 'number' || schema.type === 'integer') {
    return typeof value === 'number' && Number.isFinite(value) && (schema.type !== 'integer' || Number.isInteger(value)) &&
      (schema.minimum === undefined || value >= schema.minimum) && (schema.maximum === undefined || value <= schema.maximum) &&
      (schema.exclusiveMinimum === undefined || value > schema.exclusiveMinimum) && (schema.exclusiveMaximum === undefined || value < schema.exclusiveMaximum)
  }
  if (schema.type === 'array') return Array.isArray(value) &&
    (schema.minItems === undefined || value.length >= schema.minItems) && (schema.maxItems === undefined || value.length <= schema.maxItems) &&
    (!schema.uniqueItems || new Set(value.map(canonical)).size === value.length) &&
    value.every(item => check(schema.items || {}, item))
  if (schema.type === 'object' || schema.properties || schema.required) {
    if (!object(value)) return false
    if (schema.required?.some((key: string) => !Object.hasOwn(value, key))) return false
    for (const [key, item] of Object.entries(value)) {
      const part = schema.properties?.[key]
      if (part ? !check(part, item) : schema.additionalProperties === false) return false
      if (!part && typeof schema.additionalProperties === 'object' && !check(schema.additionalProperties, item)) return false
    }
  }
  return true
}

export interface InputIssue { field: string; reason: string }
export class OperationInputError extends Error {
  details: InputIssue[]
  constructor(details: InputIssue[]) { super('INVALID_INPUT'); this.details = details }
}

// Only contract property names and array indices are public. Never echo input values or unknown keys.
export function inputIssues(schema: Schema, value: unknown, path = '', depth = 0): InputIssue[] {
  const issue = (reason: string, field = path || 'body') => [{ field, reason }]
  if (depth > 64) return issue('입력 구조가 너무 깊습니다.')
  if (validate(schema, value, depth)) return []
  if (schema.$ref) return inputIssues(contract.components.schemas[schema.$ref.split('/').at(-1)], value, path, depth + 1)
  const child = (part: Schema, item: unknown, key = path) => inputIssues(part, item, key, depth + 1)
  if (schema.allOf) return schema.allOf.flatMap((part: Schema) => child(part, value)).slice(0, 8)
  if (schema.anyOf || schema.not || schema.if) return issue('허용된 입력 형식을 확인해 주세요.')
  if (schema.type === 'object' || schema.properties || schema.required) {
    if (!object(value)) return issue('객체 형식으로 입력해 주세요.')
    const fields = Object.entries(schema.properties || {})
    const errors = fields.flatMap(([key, part]) => {
      const field = path ? `${path}.${key}` : key
      if (!Object.hasOwn(value, key)) return schema.required?.includes(key) ? issue('필수 항목을 입력해 주세요.', field) : []
      return child(part as Schema, value[key], field)
    })
    if (!errors.length) return issue('허용되지 않은 항목이나 입력 형식을 확인해 주세요.')
    return errors.slice(0, 8)
  }
  if (schema.type === 'array') {
    if (!Array.isArray(value)) return issue('배열 형식으로 입력해 주세요.')
    const errors: InputIssue[] = []
    for (let index = 0; index < value.length && errors.length < 8; index++) errors.push(...child(schema.items || {}, value[index], `${path}[${index}]`))
    return errors.length ? errors.slice(0, 8) : issue('항목 개수와 중복 여부를 확인해 주세요.')
  }
  return issue(schema.enum || 'const' in schema ? '허용된 값을 선택해 주세요.' : schema.type === 'string' ? '문자열 형식과 길이를 확인해 주세요.' : '값의 형식과 범위를 확인해 주세요.')
}

export function prepareOperation(operationId: string, input: unknown) {
  const operation = operations.get(operationId)
  if (!operation || !object(input)) throw new Error('INVALID_OPERATION')
  if (utf8Length(JSON.stringify(input)) > 4 * 1024 * 1024) throw new Error('INVALID_INPUT')
  const expected: Schema = { type: 'object', additionalProperties: false, properties: {}, required: [] }
  for (const location of ['path', 'query']) {
    const parameters = (operation.definition.parameters || []).filter((p: Schema) => p.in === location)
    if (!parameters.length) continue
    expected.properties[location] = { type: 'object', additionalProperties: false,
      properties: Object.fromEntries(parameters.map((p: Schema) => [p.name, p.schema])), required: parameters.filter((p: Schema) => p.required).map((p: Schema) => p.name) }
    if (parameters.some((p: Schema) => p.required)) expected.required.push(location)
  }
  for (const parameter of operation.definition.parameters || []) if (parameter.in === 'header') {
    if (parameter.name !== 'If-Match') throw new Error('INVALID_OPERATION')
    expected.properties.if_match = parameter.schema
    if (parameter.required) expected.required.push('if_match')
  }
  if (operation.definition.requestBody) {
    expected.properties.body = operation.definition.requestBody.content['application/json'].schema
    if (operation.definition.requestBody.required) expected.required.push('body')
  }
  if (!validate(expected, input)) throw new OperationInputError(inputIssues(expected, input))
  if (typeof input.if_match === 'string' && /[\r\n]/.test(input.if_match)) throw new OperationInputError([{field:'if_match',reason:'편집 토큰을 다시 조회해 주세요.'}])
  let path = operation.path
  for (const [name, value] of Object.entries((input.path || {}) as object)) path = path.replace('{' + name + '}', encodeURIComponent(String(value)))
  const query = new URLSearchParams()
  for (const [name, value] of Object.entries((input.query || {}) as object)) query.set(name, String(value))
  const encodedQuery = query.toString()
  if (encodedQuery) path += '?' + encodedQuery
  const body = input.body === undefined ? undefined : JSON.stringify(input.body)
  if (body && utf8Length(body) > 4 * 1024 * 1024) throw new Error('INVALID_INPUT')
  return { path, method: operation.method, body, ifMatch: input.if_match as string | undefined,
    responses: operation.definition.responses }
}

export function validResponse(schema: Schema, body: unknown): boolean { return validate(schema, body) }
export type OperationId = keyof BackendOperations
