// Keep deletion notices across menu unmounts, scoped to the actual backend connection.
type Deletions = { ids: Set<string>; listeners: Set<(id: string) => void> }
const connections = new WeakMap<object, Deletions>()
function state(api: object) {
  let value = connections.get(api)
  if (!value) { value = { ids: new Set(), listeners: new Set() }; connections.set(api, value) }
  return value
}
export function analysisDeleted(api: object, id: string) {
  const value = state(api)
  if (value.ids.has(id)) return
  value.ids.add(id)
  for (const listener of value.listeners) listener(id)
}
export function watchDeletedAnalyses(api: object, listener: (id: string) => void) {
  const value = state(api)
  value.listeners.add(listener)
  for (const id of value.ids) listener(id)
  return () => { value.listeners.delete(listener) }
}
export function withoutDeletedAnalyses<T extends { job_id: string }>(api: object, rows: T[]): T[] {
  const ids = state(api).ids
  return rows.filter(row => !ids.has(row.job_id))
}
