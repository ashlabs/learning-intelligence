import type { ClassLearner, SchoolClass, SchoolStaff } from './api'

export interface SchoolDirectory {
  classes: SchoolClass[] | null
  teachers: SchoolStaff[] | null
  learners: ClassLearner[] | null
}

function unique<T>(items: T[], getId: (item: T) => string): T[] | null {
  const ids = new Set<string>()
  for (const item of items) {
    const id = getId(item)
    if (!id || ids.has(id)) return null
    ids.add(id)
  }
  return items
}

// Fail closed on an inconsistent class list or ambiguous resource identifiers.
// A failed request is represented by null and never counted as an empty roster.
export function schoolDirectory(schoolId: string, classes: SchoolClass[] | null,
  staff: SchoolStaff[] | null, learners: ClassLearner[] | null): SchoolDirectory {
  const teachers = staff?.filter((member) => member.role === 'teacher') ?? null
  return {
    classes: classes && classes.every((item) => item.school_id === schoolId)
      ? unique(classes, (item) => item.class_id) : null,
    teachers: teachers && unique(teachers, (item) => item.account_id)
      ? unique(teachers, (item) => item.membership_id) : null,
    learners: learners ? unique(learners, (item) => item.learner_id) : null,
  }
}

export function schoolSummary(directory: SchoolDirectory) {
  return {
    activeClasses: directory.classes?.filter((item) => item.is_active).length ?? null,
    teachers: directory.teachers?.length ?? null,
    learners: directory.learners?.length ?? null,
  }
}

export function selectableClass(classes: SchoolClass[] | null, schoolId: string, classId: string | null) {
  return classes?.find((item) => item.class_id === classId && item.school_id === schoolId && item.is_active) ?? null
}

export function filterSchoolLearners(learners: ClassLearner[], query: string) {
  const search = query.trim().toLocaleLowerCase()
  return learners.filter((learner) => !search || learner.display_name.toLocaleLowerCase().includes(search) ||
    learner.learner_id.toLocaleLowerCase().includes(search))
    .sort((a, b) => a.display_name.localeCompare(b.display_name))
}

export function availableSchoolLearners(learners: ClassLearner[], roster: ClassLearner[]) {
  const enrolled = new Set(roster.map((item) => item.learner_id))
  return filterSchoolLearners(learners.filter((item) => !enrolled.has(item.learner_id)), '')
}

export function isAccountId(value: string) {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value.trim())
}
