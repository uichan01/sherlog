const { expect } = require('@playwright/test')

async function selectOption(control, value) {
  const wanted = Array.isArray(value) ? value[0] : value
  const text = typeof wanted === 'object' && wanted !== null ? String(wanted.value ?? wanted.label ?? '') : String(wanted ?? '')
  await control.evaluate(async (trigger, selected) => {
    if (trigger instanceof HTMLElement) trigger.click()
    for (let attempt = 0; attempt < 20; attempt += 1) {
      const option = [...document.querySelectorAll('[data-slot="select-item"]')].find(node => node.getAttribute('data-value') === selected)
      if (option instanceof HTMLElement) { option.click(); return }
      await new Promise(resolve => requestAnimationFrame(resolve))
    }
    throw new Error(`SHERLOG select option not found: ${selected}`)
  }, text)
  await expect(control).toHaveAttribute('data-value', text)
  return [text]
}

async function expectSelectValue(control, value) {
  await expect(control).toHaveAttribute('data-value', String(value ?? ''))
}

async function expectSelectOptions(control, count) {
  await expect(control).toHaveAttribute('data-option-count', String(count))
}

module.exports = { expectSelectOptions, expectSelectValue, selectOption }
