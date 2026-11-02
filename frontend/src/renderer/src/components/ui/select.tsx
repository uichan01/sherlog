// Adapted from Radix UI Select. The wrapper keeps the native select-style API
// used by existing SHERLOG screens while rendering a fully styled popup.
"use client"

import * as React from "react"
import { CheckIcon, ChevronDownIcon, ChevronUpIcon } from "lucide-react"
import { Select as SelectPrimitive } from "radix-ui"

import { cn } from "../../lib/utils"

const EMPTY_VALUE = "__sherlog_empty_value__"

type SherlogSelectProps = {
  children?: React.ReactNode
  value?: string | number
  defaultValue?: string | number
  onChange?: React.ChangeEventHandler<HTMLSelectElement>
  disabled?: boolean
  id?: string
  name?: string
  required?: boolean
  className?: string
  title?: string
  tabIndex?: number
  autoFocus?: boolean
  "aria-label"?: string
  "aria-labelledby"?: string
  "aria-describedby"?: string
  "aria-invalid"?: boolean | "true" | "false" | "grammar" | "spelling"
}

type SelectOption = {
  key: React.Key
  value: string
  label: React.ReactNode
  disabled: boolean
}

function optionValue(value: unknown, label: React.ReactNode): string {
  if (value !== undefined && value !== null) return String(value)
  if (typeof label === "string" || typeof label === "number") return String(label)
  return ""
}

function optionsFrom(children: React.ReactNode): SelectOption[] {
  return React.Children.toArray(children).flatMap((child, index) => {
    if (!React.isValidElement<React.OptionHTMLAttributes<HTMLOptionElement>>(child) || child.type !== "option") return []
    return [{
      key: child.key ?? index,
      value: optionValue(child.props.value, child.props.children),
      label: child.props.children,
      disabled: Boolean(child.props.disabled),
    }]
  })
}

function encoded(value: string | number | undefined): string | undefined {
  if (value === undefined) return undefined
  return String(value) || EMPTY_VALUE
}

const SherlogSelect = React.forwardRef<HTMLButtonElement, SherlogSelectProps>(function SherlogSelect({
  children,
  value,
  defaultValue,
  onChange,
  disabled,
  id,
  name,
  required,
  className,
  title,
  tabIndex,
  autoFocus,
  "aria-label": ariaLabel,
  "aria-labelledby": ariaLabelledby,
  "aria-describedby": ariaDescribedby,
  "aria-invalid": ariaInvalid,
}, ref) {
  const options = optionsFrom(children)
  const currentValue = value === undefined ? defaultValue : value
  const currentOption = options.find(option => option.value === String(currentValue ?? ""))
  const handleValueChange = (next: string) => {
    const decoded = next === EMPTY_VALUE ? "" : next
    onChange?.({ target: { value: decoded }, currentTarget: { value: decoded } } as unknown as React.ChangeEvent<HTMLSelectElement>)
  }

  return <SelectPrimitive.Root
    value={encoded(value)}
    defaultValue={encoded(defaultValue)}
    disabled={disabled}
    name={name}
    required={required}
    onValueChange={handleValueChange}
  >
    <SelectPrimitive.Trigger
      ref={ref}
      id={id}
      data-slot="select-trigger"
      data-value={String(currentValue ?? "")}
      data-option-count={options.length}
      data-selected-label={typeof currentOption?.label === "string" || typeof currentOption?.label === "number" ? String(currentOption.label) : ""}
      className={cn("sherlog-select-trigger", className)}
      title={title}
      tabIndex={tabIndex}
      autoFocus={autoFocus}
      aria-label={ariaLabel}
      aria-labelledby={ariaLabelledby}
      aria-describedby={ariaDescribedby}
      aria-invalid={ariaInvalid}
    >
      <SelectPrimitive.Value />
      <SelectPrimitive.Icon asChild><ChevronDownIcon aria-hidden="true" /></SelectPrimitive.Icon>
    </SelectPrimitive.Trigger>
    <SelectPrimitive.Portal>
      <SelectPrimitive.Content
        data-slot="select-content"
        className="sherlog-select-content"
        position="popper"
        sideOffset={4}
        collisionPadding={8}
      >
        <SelectPrimitive.ScrollUpButton data-slot="select-scroll-up" className="sherlog-select-scroll"><ChevronUpIcon aria-hidden="true" /></SelectPrimitive.ScrollUpButton>
        <SelectPrimitive.Viewport data-slot="select-viewport" className="sherlog-select-viewport">
          {options.map(option => <SelectPrimitive.Item
            key={option.key}
            data-slot="select-item"
            className="sherlog-select-item"
            value={option.value || EMPTY_VALUE}
            data-value={option.value}
            disabled={option.disabled}
          >
            <SelectPrimitive.ItemText>{option.label}</SelectPrimitive.ItemText>
            <SelectPrimitive.ItemIndicator data-slot="select-item-indicator" className="sherlog-select-indicator"><CheckIcon aria-hidden="true" /></SelectPrimitive.ItemIndicator>
          </SelectPrimitive.Item>)}
        </SelectPrimitive.Viewport>
        <SelectPrimitive.ScrollDownButton data-slot="select-scroll-down" className="sherlog-select-scroll"><ChevronDownIcon aria-hidden="true" /></SelectPrimitive.ScrollDownButton>
      </SelectPrimitive.Content>
    </SelectPrimitive.Portal>
  </SelectPrimitive.Root>
})

export { SherlogSelect }
export type { SherlogSelectProps }
