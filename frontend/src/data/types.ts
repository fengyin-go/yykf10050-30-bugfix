/** 工作台的记录、分页结果与操作回执。 */

export type EntryValue = string | number | boolean | null | Record<string, unknown> | unknown[]

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: EntryValue
}

export type SignatureCredential = {
  凭据编号: string
  版本: number
  复核id: number
  复核编号: string
  意见方: string
  风险等级: string
  原评估结果?: string
  复核意见: string
  最终结论: string
  证据材料: string
  签字人: string
  签字时间: string
  状态: '有效' | '已撤回' | string
  来源动作?: string
  备注?: string
  撤回时间?: string | null
  撤回原因?: string | null
}

export type CheckRecord = {
  时间: string
  轮次?: number
  动作?: string
  类型?: string
  结果: string
  说明?: string
  备注?: string
  凭据编号?: string
}

export type Adoption = {
  意见方: string
  复核id: number
  复核编号: string
  凭据编号: string
  版本?: number
  采用时等级: string
  采用时意见: string
  采用时结论?: string
  采用时证据?: string
  签字人?: string
  签字时间?: string
  采用时间?: string
  采用人?: string
  核对状态: string
  最近核对时间?: string
  核对记录: CheckRecord[]
}

export type IssuedCredentialRef = {
  意见方: string
  复核id: number
  复核编号: string
  凭据编号: string
  凭据版本?: number
  当时等级: string
  当时意见: string
  当时结论?: string
  当时证据?: string
  签字人?: string
  签字时间?: string
  凭据状态: string
  最近核对时间?: string
  核对记录: CheckRecord[]
}

export type IssueSnapshot = {
  签发编号: string
  版本: number
  签发时间: string
  签发人: string
  报告编号: string
  合同编号: string
  风险汇总: string
  建议措施: string
  采用凭据: IssuedCredentialRef[]
  核对结论: string
  备注?: string
}

export type CredentialCheckItem = {
  意见方: string
  复核id: number
  复核编号: string
  采用凭据: string
  采用时等级: string
  核对状态: string
  reopen_round: number
  ok: boolean
  state: string
  reason: string
  实际凭据: SignatureCredential | null
  当前有效凭据: string | null
}

export type ReviewCredentialHistory = {
  ok: boolean
  module: string
  review_id: number
  复核编号: string
  意见方: string
  status: string
  current_credential: string | null
  credentials: SignatureCredential[]
  delivery_log: CheckRecord[]
  corrections: Array<Record<string, unknown>>
  workflow_log: CheckRecord[]
}

export type ReportCredentialCheck = {
  ok: boolean
  module: string
  report_id: number
  报告编号: string
  status: string
  reopen_round: number
  all_passed: boolean
  checks: CredentialCheckItem[]
  issuances: IssueSnapshot[]
  workflow_log: CheckRecord[]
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
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
