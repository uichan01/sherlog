import { useLayoutEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type ReactNode } from 'react'
import type { ApiBaselineCell } from '../../../../shared/api-types.ts'
import { columnGroup, heatCellSize, heatmapBackground, labelEvery, rowLabelWidth, shortStepLabel } from './heatmapPresentation.ts'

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

const BAND = 20, HEAD = BAND * 2, MAX_HEIGHT = 560

// -494: 칸은 색만 칠하고 수치는 hover 말풍선과 오른쪽 상세에서 본다. 늘 화면에 맞춘다(모든 열이 가로로 들어옴).
// 열 머리는 두 줄: 위는 묶음(공정·Step·센서 이름), 아래는 칸마다 번호라 이름이 옆 칸 것처럼 보이지 않는다.
// 행이 많아 세로로 스크롤해도 머리 줄과 공정 ID 열은 고정된다. 칸은 화살표 키로 옮긴다(탭 순서에는 고른 칸 하나만)
export function HeatmapGrid({ rows, columns, cellAt, describe, selected, onSelect, before, after }: Props) {
  const root = useRef<HTMLDivElement>(null), scroll = useRef<HTMLDivElement>(null), tip = useRef<HTMLDivElement>(null)
  const [box, setBox] = useState({ width: 0, height: MAX_HEIGHT })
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

  const label = rowLabelWidth(rows.map(x => x.label))
  const size = heatCellSize({ width: box.width, height: box.height - HEAD, rows: rows.length, columns: columns.length, label })
  const rowStep = labelEvery(size.height, 12)
  const columnStep = labelEvery(size.width + 1, Math.max(0, ...columns.map(x => shortStepLabel(x).length)) * 7 + 4)
  const groups: { start: number; span: number; label: string }[] = []
  columns.forEach((x, c) => {
    const name = columnGroup(x), last = groups.at(-1)
    if (last && last.label === name) last.span += 1
    else groups.push({ start: c, span: 1, label: name })
  })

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
  // 말풍선은 칸마다 상태를 두지 않고 직접 고친다: 공정 200개 × 열 수십 개가 마우스를 움직일 때마다 다시 그려지지 않게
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
    {(before || after) && <div className="heat-map-toolbar">{before}{after}</div>}
    <div ref={scroll} className="heat-map-scroll" style={{ maxHeight: box.height + 2 }} onMouseOver={showTip} onMouseLeave={hideTip} onScroll={hideTip}>
      <div className="heat-map-grid" onKeyDown={move}
        style={{ gridTemplateColumns: `${label}px repeat(${columns.length}, ${size.width}px)`, gridTemplateRows: `${BAND}px ${BAND}px repeat(${rows.length}, ${size.height}px)` }}>
        <div className="heat-map-corner" style={{ gridArea: '1 / 1 / 3 / 2' }}>공정 ID</div>
        {groups.map(g => <div key={`g${g.start}`} className="heat-map-group" title={g.label} style={{ gridRow: 1, gridColumn: `${g.start + 2} / span ${g.span}` }}>{g.label}</div>)}
        {columns.map((x, c) => <div key={`${x.key}#${x.occurrence}`} className="heat-map-col" title={x.label} style={{ gridRow: 2, gridColumn: c + 2 }}
          data-current={!!selected && c === column}>{c % columnStep === 0 || (!!selected && c === column) ? shortStepLabel(x) : ''}</div>)}
        {rows.map((x, r) => [
          <div key={x.id} className="heat-map-row mono-2" title={x.label} data-current={r === row && !!selected}>{r % rowStep === 0 || (selected && r === row) ? x.label : ''}</div>,
          ...columns.map((y, c) => {
            const cell = cellAt(r, c), key = `${x.id}|${y.key}#${y.occurrence}`
            // 빗금 칸도 초점을 받아야 화살표 이동이 그 앞에서 끊기지 않는다(AI 리뷰 2회차)
            if (!cell) return <span key={key} className="heat-map-empty" data-r={r} data-c={c} role="img" tabIndex={r === row && c === column ? 0 : -1} aria-label={`${x.label} · ${y.label} · 관측 항목 없음`}/>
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
