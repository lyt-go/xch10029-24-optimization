/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
  detail?: Record<string, unknown> | null
}

/** 现场取证回执里的实际结果字段（服务端写回，前端只展示不推断）。 */
export type EvidenceOutcome = {
  实际签结人?: string
  实际采用片段?: string
  实际采集时间?: string
  签结班次?: string
  本班结论已由他人签结?: boolean
  处理报告结论?: string
}

/** 现场取证相关的行内扩展字段（不是所有模块都有）。 */
export type EvidenceFields = {
  移交单号?: string
  片段编号?: string
  待签号?: string
  现场结论?: string
}

export type EvidenceBoard = {
  segments: number
  adopted: number
  valid: number
  pending_review: number
  restricted: number
  open_slips: number
  pending_segments: { 片段编号: string; 架次编号: string; 覆盖区: string; status: string; 资格状态: string }[]
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
  evidence?: EvidenceBoard
}
