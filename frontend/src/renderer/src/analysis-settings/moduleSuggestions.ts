import { dateValue } from './pathTemplate.ts'

export function folderSuggestions(path: string): { name: string; date: string } {
  const parts = path.replaceAll('/', '\\').split('\\').filter(Boolean)
  const names = [...new Set(parts.filter(part => /^(?:PM|Module)[-_ ]?\d+$/i.test(part)))]
  const dates = [...new Set(parts.filter(part => /^\d{8}$/.test(part)).map(part => `${part.slice(0,4)}-${part.slice(4,6)}-${part.slice(6)}`).filter(date => dateValue(date)))]
  return { name: names.length === 1 ? names[0] : '', date: dates.length === 1 ? dates[0] : '' }
}
