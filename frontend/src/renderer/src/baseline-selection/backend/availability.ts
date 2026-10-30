// FE availability boundary, not an HTTP response or a fabricated empty catalog.
// Replace this provider when the planned baseline APIs and recipe scope exist.
export interface BackendBaselineAvailability {
  state: 'not-connected'
}
export const backendBaselineAvailability: BackendBaselineAvailability = Object.freeze({state:'not-connected'})
