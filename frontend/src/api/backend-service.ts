import { fetchJson, request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  EntryRow,
  PageResult,
  OverviewResult,
  ReportCredentialCheck,
  ReviewCredentialHistory,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  extra: { remark?: string; values?: Record<string, unknown> } = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, remark: extra.remark ?? null, values: extra.values ?? {} }),
  })
  return await response.json()
}

async function postWorkflow<T>(path: string, body: Record<string, unknown> = {}): Promise<ActionResult & { entry?: EntryRow | null }> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  return await response.json()
}

/** 回查某条人工复核的全部签字凭据、撤回与重送记录。 */
export async function getReviewCredentials(id: number): Promise<ReviewCredentialHistory> {
  return await fetchJson<ReviewCredentialHistory>(`/api/review/${id}/credentials`)
}

/** 为已撤回（或需更正）的复核补充新证据/更正意见，重新打开待签。 */
export function correctReview(
  id: number,
  values: Record<string, string>,
  remark?: string,
): Promise<ActionResult> {
  return postWorkflow(`/api/review/${id}/correct`, { values, remark: remark ?? null })
}

/** 只读核对报告采用的凭据与复核实际签字。 */
export async function getReportCredentialCheck(id: number): Promise<ReportCredentialCheck> {
  return await fetchJson<ReportCredentialCheck>(`/api/report/${id}/credential-check`)
}

/** 报告采用（或续办更新）一份复核签字凭据；三种定位方式任选。 */
export function adoptReportCredential(
  id: number,
  payload: { review_id?: number; 复核编号?: string; 凭据编号?: string; 意见方?: string; remark?: string },
): Promise<ActionResult> {
  return postWorkflow(`/api/report/${id}/adopt`, payload as Record<string, unknown>)
}

/** 全量核对报告采用凭据并留痕（续办核对）。 */
export function verifyReportCredentials(id: number): Promise<ActionResult> {
  return postWorkflow(`/api/report/${id}/verify`)
}

/** 重开复核后，对报告上的单个采用项重新核对。 */
export function recheckReportCredential(
  id: number,
  payload: { review_id?: number; 意见方?: string; remark?: string },
): Promise<ActionResult> {
  return postWorkflow(`/api/report/${id}/recheck`, payload as Record<string, unknown>)
}

/** 整份报告草稿重开复核。 */
export function reopenReportReview(id: number, remark?: string): Promise<ActionResult> {
  return postWorkflow(`/api/report/${id}/reopen`, { remark: remark ?? null })
}

/** 按采用凭据核对后签发报告。 */
export function issueReport(id: number, remark?: string): Promise<ActionResult> {
  return postWorkflow(`/api/report/${id}/issue`, { remark: remark ?? null })
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
