import type { AssignedCheck } from './assessment'
import type { PracticeTarget } from '../components/PracticePanel'

export function assignedCheckPlan(check: AssignedCheck, revision: number) {
  const targets: PracticeTarget[] = check.closed_at || !check.current_revision ||
    check.curriculum_revision !== revision ? [] : check.targets
      .filter((target) => target.outcome === 'unassessed')
      .map((target) => ({
        objectiveId: target.objective_id,
        objectiveTitle: target.objective_title,
        skillId: target.skill_id,
        skillCode: target.skill_code,
        alignment: target.alignment === 'direct' ? 'Direct' : 'Partial',
      }))
  return { targets, unsupportedObjectives: 0 }
}
