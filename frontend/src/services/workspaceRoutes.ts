import type { AccountPersona } from './api'
import type { NavigationSelection } from './curriculumNavigation'

// URLs identify requested scope only. They never grant access.
const uid = '[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}'
export const isRouteId = (value: string | null | undefined): value is string =>
  typeof value === 'string' && new RegExp('^' + uid + '$').test(value)
const node = '(?:/(?:units|topics|objectives)/' + uid + ')?'
const curriculum = '/curricula/' + uid + node
const authoring = '/curricula(?:/new|/' + uid + '/edit(?:/(?:sources|outline|dependencies|alignment|publish|details|structure|prerequisites|mappings))?)?'
const questions = '/questions(?:/' + uid + ')?'
const student = '/learners/' + uid + '(?:' + curriculum + ')?'
const parent = '/learners/' + uid + '(?:/contexts/' + uid + '|' + curriculum + ')?'
const teacher = '/classes(?:/' + uid + '(?:/(?:overview|checks|assignments|learners))?)?'
const admin = '/classes(?:/' + uid + '(?:/(?:learners|enrollment|teachers|curricula|progress|checks))?)?|/learners|/teachers|/parents(?:/' + uid + ')?'

export interface WorkspaceRoute {
  role: AccountPersona['role']
  schoolId: string | null
  parts: string[]
  base: string
}

export function parseWorkspacePath(pathname: string): WorkspaceRoute | null {
  const matched = /^\/(learn|parent|teach|admin)(?:\/|$)/.exec(pathname)
  if (!matched) return null
  const prefix = matched[1]
  const role = ({ learn: 'student', parent: 'parent', teach: 'teacher', admin: 'administrator' } as const)[prefix as 'learn' | 'parent' | 'teach' | 'admin']
  const staff = role === 'teacher' || role === 'administrator'
  const segments = pathname.slice(prefix.length + 1).split('/').filter(Boolean)
  const schoolId = staff ? segments.shift() ?? null : null
  if (staff && !isRouteId(schoolId)) return null
  const base = '/' + prefix + (schoolId ? '/' + schoolId : '')
  const tail = segments.length ? '/' + segments.join('/') : ''
  // Do not accept ambiguous, double-slash, encoded or unknown routes.
  if (pathname !== base + tail && pathname !== base + tail + '/') return null
  const pattern = role === 'student' ? student : role === 'parent' ? parent : role === 'teacher' ? teacher : admin
  if (tail && !new RegExp('^(?:' + pattern + '|' + questions + (staff ? '|' + authoring : '') + ')$').test(tail)) return null
  return { role, schoolId, parts: segments, base }
}

export function personaPath(persona: AccountPersona) {
  const prefix = { student: 'learn', parent: 'parent', teacher: 'teach', administrator: 'admin' }[persona.role]
  return '/' + prefix + (persona.school_id ? '/' + persona.school_id : '')
}

export function authorizedPersona(route: WorkspaceRoute, personas: AccountPersona[]) {
  return personas.find((persona) => persona.role === route.role && persona.school_id === route.schoolId)
}

export function selectionParts(selection?: NavigationSelection | null): string[] {
  return selection && selection.kind !== 'curriculum' ? [selection.kind + 's', selection.id] : []
}

export function routeSelection(parts: string[]): NavigationSelection | undefined {
  const kind = { units: 'unit', topics: 'topic', objectives: 'objective' }[parts[0]] as NavigationSelection['kind'] | undefined
  return kind && isRouteId(parts[1]) ? { kind, id: parts[1] } : undefined
}

export type ActivityRoute =
  | { kind: 'diagnostic' | 'history' }
  | { kind: 'assigned-check'; checkId: string }
  | { kind: 'study'; objectiveId: string; skillId?: string }
  | { kind: 'practice'; objectiveId: string; skillId: string; alignment: 'Direct' | 'Partial'; assessment?: 'unit' | 'topic' }

export function activitySearch(activity: ActivityRoute | null): string {
  if (!activity) return ''
  const p = new URLSearchParams({ activity: activity.kind })
  if ('objectiveId' in activity) p.set('objective', activity.objectiveId)
  if ('skillId' in activity && activity.skillId) p.set('skill', activity.skillId)
  if ('alignment' in activity) p.set('alignment', activity.alignment)
  if ('checkId' in activity) p.set('check', activity.checkId)
  if ('assessment' in activity && activity.assessment) p.set('assessment', activity.assessment)
  return '?' + p.toString()
}

export function readActivity(search: string): ActivityRoute | null {
  const p = new URLSearchParams(search)
  const kind = p.get('activity')
  const objectiveId = p.get('objective'), skillId = p.get('skill'), checkId = p.get('check'), alignment = p.get('alignment')
  const assessment = p.get('assessment')
  if (kind === 'diagnostic' || kind === 'history') return { kind }
  if (kind === 'assigned-check' && isRouteId(checkId)) return { kind, checkId }
  if (kind === 'study' && isRouteId(objectiveId) && (skillId === null || isRouteId(skillId))) return { kind, objectiveId, skillId: skillId ?? undefined }
  if (kind === 'practice' && isRouteId(objectiveId) && isRouteId(skillId) && (alignment === 'Direct' || alignment === 'Partial') &&
    (assessment === null || assessment === 'unit' || assessment === 'topic')) return { kind, objectiveId, skillId, alignment, assessment: assessment ?? undefined }
  return null
}

export function classSelectionSearch(group: string, selection?: NavigationSelection | null) {
  const params = new URLSearchParams({ curriculum: group })
  if (selection && selection.kind !== 'curriculum') {
    params.set('node', selection.kind)
    params.set('id', selection.id)
  }
  return '?' + params.toString()
}

export function readClassSelection(search: string) {
  const p = new URLSearchParams(search)
  const group = p.get('curriculum')
  const kind = p.get('node'), id = p.get('id')
  return {
    group: group && new RegExp('^' + uid + ':[0-9]+$').test(group) ? group : null,
    selection: (kind === 'unit' || kind === 'topic' || kind === 'objective') && isRouteId(id) ? { kind, id } as NavigationSelection : null,
  }
}

// Auth uses the registered root callback. Allow only same-origin application
// paths as return destinations and discard OAuth fragments and query tokens.
export function safeReturnPath(pathname: string, search: string) {
  const route = parseWorkspacePath(pathname)
  if (!route) return null
  if (route.role === 'student' && route.parts[2] === 'curricula') {
    return pathname + activitySearch(readActivity(search))
  }
  if ((route.role === 'teacher' || route.role === 'administrator') && route.parts[0] === 'classes' && route.parts[1]) {
    const { group, selection } = readClassSelection(search)
    return pathname + (group ? classSelectionSearch(group, selection) : '')
  }
  return pathname
}
