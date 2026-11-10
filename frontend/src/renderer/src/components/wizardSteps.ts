// -385: which wizard steps the step bar may open. A step stays open while the work it needs is kept,
// not only while the user stands on a later step — going back to ① must not lock ②~④.
// If ① is being edited to another module or date (not yet confirmed with 다음), later steps would
// still run the old selection, so they stay locked until 다음 confirms the new one.
type Selection = { moduleId: string; date: string }
export function visitableSteps(input: { logs: Selection | null; logDraft: Selection | null; profileReady: boolean; comparisonReady: boolean }): [true, boolean, boolean, boolean] {
  const { logs, logDraft } = input
  const kept = Boolean(logs) && (!logDraft || (logDraft.moduleId === logs!.moduleId && logDraft.date === logs!.date))
  return [true, kept, kept && input.profileReady, kept && input.profileReady && input.comparisonReady]
}
