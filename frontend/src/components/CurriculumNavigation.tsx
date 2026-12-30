import { useEffect, useId, useState } from 'react'
import { findNavigationNode } from '../services/curriculumNavigation'
import type { CurriculumNavigationGroup, CurriculumNavigationNode, NavigationSelection } from '../services/curriculumNavigation'

interface Selection extends NavigationSelection {
  groupKey: string
}

function NavigationNode({
  node, groupKey, selected, onSelect, disabled, initialOpen = false,
}: {
  node: CurriculumNavigationNode
  groupKey: string
  selected?: Selection
  onSelect: (selection: Selection) => void
  disabled: boolean
  initialOpen?: boolean
}) {
  const id = useId()
  const containsSelection = Boolean(selected && selected.groupKey === groupKey && findNavigationNode(node, selected))
  const [expanded, setExpanded] = useState(initialOpen || containsSelection)
  useEffect(() => { if (containsSelection) setExpanded(true) }, [containsSelection, selected?.id, selected?.kind])
  const active = selected?.groupKey === groupKey && selected.kind === node.kind && selected.id === node.id
  const metric = node.metric
  const status = metric.total ? `${metric.reached}/${metric.total}`
    : metric.unavailable ? '—' : metric.related ? 'Related' : '—'
  const description = [
    node.title,
    metric.total ? `${metric.reached} of ${metric.total} direct objective goals reached` : 'No available direct objective goals',
    metric.unavailable ? 'Some progress unavailable' : '',
    metric.related ? 'Related-only evidence excluded from direct totals' : '',
    metric.unsupported ? 'Some objectives not yet supported' : '',
    node.target ?? '',
  ].filter(Boolean).join('. ')
  return (
    <li className={`curriculum-nav-node curriculum-nav-${node.kind}`}>
      <div className={`curriculum-nav-row${active ? ' is-current' : ''}`}>
        {node.children.length ? (
          <button className="curriculum-nav-disclosure" type="button" aria-label={`${expanded ? 'Collapse' : 'Expand'} ${node.title}`}
            aria-expanded={expanded} aria-controls={id} onClick={() => setExpanded((value) => !value)}>
            <span aria-hidden="true">{expanded ? '⌄' : '›'}</span>
          </button>
        ) : <span className="curriculum-nav-leaf" aria-hidden="true">•</span>}
        <button className="curriculum-nav-link" type="button" aria-current={active ? 'page' : undefined}
          title={description} aria-label={description} disabled={disabled}
          onClick={() => { if (node.children.length) setExpanded(true); onSelect({ groupKey, kind: node.kind, id: node.id }) }}>
          <span>{node.title}</span>
          <span className={`curriculum-nav-count${metric.total > 0 && metric.reached === metric.total ? ' is-reached' : ''}`}>{status}</span>
        </button>
      </div>
      {node.kind === 'curriculum' && metric.total > 0 && (
        <progress className="curriculum-nav-progress" value={metric.reached} max={metric.total}
          aria-label={`${node.title}: available direct objective goals reached`} />
      )}
      {(node.target || node.detail || metric.unavailable > 0 || (!metric.total && metric.unsupported > 0)) && (
        <div className="curriculum-nav-meta">
          {node.target && <span className="curriculum-nav-target">{node.target}</span>}
          {node.detail && <span>{node.detail}</span>}
          {metric.unavailable > 0 && !node.detail && <span>Progress incomplete</span>}
          {!metric.total && metric.unsupported > 0 && !node.detail && <span>Not yet supported</span>}
        </div>
      )}
      {node.children.length > 0 && (
        <ul id={id} className="curriculum-nav-children" hidden={!expanded}>
          {node.children.map((child) => <NavigationNode key={`${child.kind}:${child.id}`} node={child}
            groupKey={groupKey} selected={selected} onSelect={onSelect} disabled={disabled} />)}
        </ul>
      )}
    </li>
  )
}

function CurriculumTree({
  groups, selected, onSelect, teacher, focused,
}: {
  groups: CurriculumNavigationGroup[]
  selected?: Selection
  onSelect: (selection: Selection) => void
  teacher: boolean
  focused: boolean
}) {
  const [browseExpanded, setBrowseExpanded] = useState(true)
  const [focusedExpanded, setFocusedExpanded] = useState(false)
  const expanded = focused ? focusedExpanded : browseExpanded
  useEffect(() => { if (!focused) setFocusedExpanded(false) }, [focused])
  const id = useId()
  return (
    <section className="sidebar-curriculum" aria-label="Curriculum navigation">
      <button type="button" className="sidebar-section-toggle" aria-expanded={expanded} aria-controls={id}
        onClick={() => focused ? setFocusedExpanded((value) => !value) : setBrowseExpanded((value) => !value)}>
        <span>Curricula</span><span aria-hidden="true">{expanded ? '⌄' : '›'}</span>
      </button>
      <div id={id} hidden={!expanded}>
        <p className="curriculum-nav-legend">{teacher ? 'Available learner–objective goals reached' : 'Direct objective goals reached'}</p>
        {focused && <p className="curriculum-nav-legend">Exit the current activity to switch content.</p>}
        {!groups.length && <p className="curriculum-nav-legend">No published curricula in this workspace.</p>}
        <ul className="curriculum-nav-list">
          {groups.map((group, index) => (
            <li key={group.key} className="curriculum-nav-group">
              <span className="curriculum-nav-context">{group.context}</span>
              <ul className="curriculum-nav-list">
                <NavigationNode node={group.root} groupKey={group.key} selected={selected} onSelect={onSelect}
                  disabled={focused} initialOpen={index === 0} />
              </ul>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}

export function CurriculumNavigation(props: {
  groups: CurriculumNavigationGroup[]
  selected?: Selection
  onSelect: (selection: Selection) => void
  teacher?: boolean
  focused?: boolean
}) {
  // Collapse the group in a focused activity without losing branch expansion.
  return <CurriculumTree {...props}
    teacher={props.teacher ?? false} focused={props.focused ?? false} />
}
