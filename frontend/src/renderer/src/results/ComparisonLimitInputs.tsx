import { useState } from 'react'
import { comparisonBandLabels, type ComparisonLimits } from './comparisonBands.ts'
import './comparison-limit-inputs.css'

export function ComparisonLimitInputs({ limits, onChange, ordered = false }: {
  limits: ComparisonLimits
  onChange: (key: keyof ComparisonLimits, value: number) => void
  ordered?: boolean
}) {
  const [draft, setDraft] = useState<{ key: keyof ComparisonLimits; text: string; invalid: boolean } | null>(null)
  return <div className="backend-patch-limits">{(['orange', 'red'] as const).map(key => {
    const editing = ordered && draft?.key === key ? draft : null
    return <label key={key}>
      {comparisonBandLabels[key]}
      <input type="number" min={0} step={1} value={editing?.text ?? limits[key]}
        aria-label={`${comparisonBandLabels[key]} 경계 %`} aria-invalid={editing?.invalid || undefined}
        onBlur={ordered ? () => setDraft(null) : undefined}
        onChange={e => {
          const { value: text, valueAsNumber: value } = e.currentTarget
          const valid = Number.isFinite(value) && value >= 0 &&
            (!ordered || (key === 'orange' ? value <= limits.red : value >= limits.orange))
          if (ordered) setDraft({ key, text, invalid: text !== '' && !valid })
          if (valid) onChange(key, value)
        }}/>
      %
    </label>
  })}</div>
}
