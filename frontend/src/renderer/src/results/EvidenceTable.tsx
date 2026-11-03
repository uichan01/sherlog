import { SelectableTableRow } from '../components/ui/selectable-table-row'
import type { ResultEvent } from './types.ts'

export function Evidence({ events, onEvent }: { events: ResultEvent[]; onEvent?: (id: string) => void }) {
  return <div className="result-table-scroll"><table className="sl-table result-evidence"><thead><tr><th>파일:행</th><th>시각</th><th>출처</th><th>레벨</th><th>메시지</th></tr></thead><tbody>{events.map(event => <SelectableTableRow key={event.id} disabled={!onEvent} className={`is-${event.level.toLowerCase()}`} onSelect={() => onEvent?.(event.id)}><td>{onEvent ? <button className="result-link" onClick={() => onEvent(event.id)}>{event.file}:{event.line}</button> : `${event.file}:${event.line}`}</td><td>{event.time.split(' ').at(-1) || event.time}</td><td>{event.kind}</td><td>{event.level}</td><td>{event.message}</td></SelectableTableRow>)}</tbody></table>{!events.length && <p className="caption">표시할 합성 근거가 없어요.</p>}</div>
}
