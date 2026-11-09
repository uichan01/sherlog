import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type ReactNode } from 'react'
import type { ApiBaselineCell } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { Minus, Plus, RotateCcw } from 'lucide-react'
import { HEAT_ZOOMS, heatCellSize, heatmapBackground, labelEvery, rowLabelWidth, shortStepLabel, zoomName } from './heatmapPresentation.ts'

export type HeatRow = { id: string; label: string }
export type HeatColumn = { key: string; occurrence: number; label: string }
type Props = {
  rows: HeatRow[]
  columns: HeatColumn[]
  cellAt: (row: number, column: number) => ApiBaselineCell | undefined
  describe: (cell: ApiBaselineCell, column: number) => string
  selected: [number, number] | null
  onSelect: (row: number, column: number) => void
  before?: ReactNode  // 맵 바로 위 줄: 항목 고르기(앞), 색 범례(뒤). 범례는 맵과 떨어지지 않게 같은 줄에 둔다
  after?: ReactNode
}

const HEAD = 28, MAX_HEIGHT = 560

// -494: 칸은 색만 칠하고 수치는 hover 말풍선과 오른쪽 상세에서 본다. 처음엔 화면에 맞추고 확대·축소한다.
// 확대해 스크롤해도 머리 줄과 공정 ID 열은 고정된다. 칸은 화살표 키로 옮긴다(탭 순서에는 고른 칸 하나만)
export function HeatmapGrid({ rows, columns, cellAt, describe, selected, onSelect, before, after }: Props) {
  const root = useRef<HTMLDivElement>(null), scroll = useRef<HTMLDivElement>(null), tip = useRef<HTMLDivElement>(null)
  const [box, setBox] = useState({ width: 0, height: MAX_HEIGHT })
  const [zoom, setZoom] = useState(0)
  useLayoutEffect(() => {
    // 스크롤 상자는 내용 폭을 따르므로 바깥 칸(열 폭이 정해진 쪽)을 잰다. 테두리 2px는 뺀다
    const element = root.current
    if (!element) return
    const measure = () => setBox({ width: element.clientWidth - 2, height: Math.min(MAX_HEIGHT, Math.round(window.innerHeight * 0.62)) - 2 })
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    window.addEventListener('resize', measure)
    return () => { observer.disconnect(); window.removeEventListener('resize', measure) }
  }, [])
  const [row, column] = selected ?? [0, 0]
  const cellButton = (r: number, c: number) => scroll.current?.querySelector<HTMLElement>(`[data-r="${r}"][data-c="${c}"]`)
  useEffect(() => { if (selected) cellButton(row, column)?.scrollIntoView({ block: 'nearest', inline: 'nearest' }) }, [zoom])

  const label = rowLabelWidth(rows.map(x => x.label))
  const size = heatCellSize({ width: box.width, height: box.height - HEAD, rows: rows.length, columns: columns.length, label, zoom: HEAT_ZOOMS[zoom] })
  // 열 이름은 가장 긴 짧은 이름(temp12 등)이 들어갈 만큼 칸을 건너 쓴다. 칸보다 긴 이름이 잘려 'emp'처럼 보이지 않게
  const rowStep = labelEvery(size.height, 12), columnStep = labelEvery(size.width + 1, Math.max(0, ...columns.map(x => shortStepLabel(x).length)) * 7 + 6)

  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    const target = (event.target as HTMLElement).closest<HTMLElement>('[data-r]')
    if (!target) return
    let r = Number(target.dataset.r), c = Number(target.dataset.c)
    if (event.key === 'ArrowLeft') c -= 1
    else if (event.key === 'ArrowRight') c += 1
    else if (event.key === 'ArrowUp') r -= 1
    else if (event.key === 'ArrowDown') r += 1
    else if (event.key === 'Home') c = 0
    else if (event.key === 'End') c = columns.length - 1
    else return
    event.preventDefault()
    r = Math.min(rows.length - 1, Math.max(0, r))
    c = Math.min(columns.length - 1, Math.max(0, c))
    onSelect(r, c)
    requestAnimationFrame(() => cellButton(r, c)?.focus())
  }
  // 말풍선은 칸마다 상태를 두지 않고 직접 고친다: 공정 200개 × Step 수십 개가 마우스를 움직일 때마다 다시 그려지지 않게
  const showTip = (event: MouseEvent<HTMLDivElement>) => {
    const element = tip.current, target = (event.target as HTMLElement).closest<HTMLElement>('[data-r]')
    if (!element) return
    if (!target) { element.hidden = true; return }
    const r = Number(target.dataset.r), c = Number(target.dataset.c), cell = cellAt(r, c), rect = target.getBoundingClientRect()
    element.children[0].textContent = cell ? describe(cell, c) : '관측 항목 없음'
    element.children[1].textContent = columns[c].label
    element.children[2].textContent = rows[r].label
    const below = rect.top < 96
    element.classList.toggle('is-below', below)
    element.style.left = `${rect.left + rect.width / 2}px`
    element.style.top = `${below ? rect.bottom : rect.top}px`
    element.hidden = false
  }
  const hideTip = () => { if (tip.current) tip.current.hidden = true }

  return <div className="heat-map" ref={root}>
    <div className="heat-map-toolbar">
      {before}
      <div className="heat-map-zoom-group" role="group" aria-label="히트맵 확대·축소">
        <Button variant="outline" size="icon" aria-label="축소" title="축소" disabled={zoom === 0} onClick={() => setZoom(z => z - 1)}><Minus size={16}/></Button>
        <span className="heat-map-zoom" aria-live="polite" aria-label={`배율 ${zoomName(zoom)}`}>{zoomName(zoom)}</span>
        <Button variant="outline" size="icon" aria-label="확대" title="확대" disabled={zoom === HEAT_ZOOMS.length - 1} onClick={() => setZoom(z => z + 1)}><Plus size={16}/></Button>
        <Button variant="outline" size="icon" aria-label="화면에 맞춤(100%)" title="화면에 맞춤(100%)" disabled={zoom === 0} onClick={() => setZoom(0)}><RotateCcw size={16}/></Button>
      </div>
      {after}
    </div>
    <div ref={scroll} className="heat-map-scroll" style={{ maxHeight: box.height + 2 }} onMouseOver={showTip} onMouseLeave={hideTip} onScroll={hideTip}>
      <div className="heat-map-grid" onKeyDown={move}
        style={{ gridTemplateColumns: `${label}px repeat(${columns.length}, ${size.width}px)`, gridTemplateRows: `${HEAD}px repeat(${rows.length}, ${size.height}px)` }}>
        <div className="heat-map-corner" style={{ gridArea: '1 / 1' }}>공정 ID</div>
        {/* 이름을 쓰는 머리 칸은 건너뛴 칸까지 걸친다(좁은 칸에 갇혀 잘리지 않게). 고른 열은 머리 칸에 굵게 표시 */}
        {columns.map((x, c) => c % columnStep ? null : <div key={`${x.key}#${x.occurrence}`} className="heat-map-col" title={columns.slice(c, c + columnStep).map(y => y.label).join(', ')}
          style={{ gridRow: 1, gridColumn: `${c + 2} / span ${Math.min(columnStep, columns.length - c)}` }}
          data-current={!!selected && column >= c && column < c + columnStep}>{shortStepLabel(x)}</div>)}
        {rows.map((x, r) => [
          <div key={x.id} className="heat-map-row mono-2" title={x.label} data-current={r === row && !!selected}>{r % rowStep === 0 || (selected && r === row) ? x.label : ''}</div>,
          ...columns.map((y, c) => {
            const cell = cellAt(r, c), key = `${x.id}|${y.key}#${y.occurrence}`
            if (!cell) return <span key={key} className="heat-map-empty" data-r={r} data-c={c} role="img" aria-label={`${x.label} · ${y.label} · 관측 항목 없음`}/>
            const on = !!selected && r === row && c === column
            return <button key={key} type="button" className={`actual-api-cell ${cell.sigma === null ? 'is-unavailable' : ''}`} style={{ background: heatmapBackground(cell.sigma) }}
              data-r={r} data-c={c} tabIndex={r === row && c === column ? 0 : -1} aria-pressed={on} aria-label={`${x.label} · ${y.label} · ${describe(cell, c)}`}
              onClick={() => onSelect(r, c)}/>
          }),
        ])}
      </div>
    </div>
    <div ref={tip} className="heat-map-tip" role="tooltip" hidden><strong/><span/><span className="mono-2"/></div>
  </div>
}
