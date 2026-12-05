<template>
  <section class="workflow-panel rp-panel" data-testid="report-workflow-panel">
    <header class="panel-head">
      <div>
        <h3>审核报告 · 复核凭据核对与签发工作台</h3>
        <p>
          每份报告把每条意见绑定到具体的复核签字凭据（含当时等级与意见快照）。签发时回查实际签字：
          凭据须有效且与采用内容一致，已撤回意见一律不得采用；受撤回影响的草稿可保留未受影响意见的核对结果续办，
          也可整份重开（乙也须在同一报告重新核对）。签发成功生成不可变版本，历史报告的采用依据可随时回查。
        </p>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="report-panel-error">{{ errorMessage }}</p>

    <article v-for="row in rows" :key="`rp-${row.id}`" class="wf-card" :data-testid="`report-card-${row.id}`">
      <div class="wf-card-head">
        <div class="wf-title">
          <span class="wf-code">{{ text(row['报告编号']) || `报告#${row.id}` }}</span>
          <span class="muted">{{ text(row['合同编号']) }}</span>
          <span class="status-badge" :class="statusClass(text(row.status))" :data-testid="`report-status-${row.id}`">{{ text(row.status) }}</span>
          <span v-if="Number(row['reopen_round'] || 0) > 0" class="round-tag"
            :data-testid="`report-round-${row.id}`">重开第 {{ Number(row['reopen_round']) }} 轮</span>
          <span v-if="issuesOf(row).length" class="issue-tag">已签发 {{ issuesOf(row).length }} 个版本</span>
        </div>
        <div class="wf-actions">
          <button class="btn small" type="button" :data-testid="`report-verify-${row.id}`"
            :disabled="busyId === row.id" @click="verify(row)">核对凭据</button>
          <button class="btn small" type="button" :data-testid="`report-reopen-${row.id}`"
            :disabled="busyId === row.id" @click="reopen(row)">整份重开复核</button>
          <button class="btn small primary" type="button" :data-testid="`report-issue-${row.id}`"
            :disabled="busyId === row.id" @click="issue(row)">签发报告（核对凭据）</button>
          <button class="btn small ghost" type="button" :data-testid="`report-history-toggle-${row.id}`"
            @click="toggleHistory(row)">
            {{ expanded[row.id] ? '收起签发版本' : '签发版本回查' }}
          </button>
        </div>
      </div>

      <p class="report-summary">风险汇总：{{ text(row['风险汇总']) || '—' }}｜建议措施：{{ text(row['建议措施']) || '—' }}</p>

      <div class="adopt-bar">
        <label class="adopt-select">
          <span>采用复核凭据（按实际签字）</span>
          <select v-model.number="adoptReviewId[row.id]" :data-testid="`report-adopt-select-${row.id}`">
            <option v-for="rv in reviewOptions" :key="rv.id" :value="Number(rv.id)">
              {{ rv['复核编号'] }}｜{{ text(rv['意见方']) || '未分方' }}｜{{ text(rv['风险等级']) || '无等级' }}｜{{ text(rv.status) }}
            </option>
          </select>
        </label>
        <button class="btn small" type="button" :data-testid="`report-adopt-${row.id}`"
          :disabled="busyId === row.id || !adoptReviewId[row.id]" @click="adopt(row)">
          采用 / 续办更新凭据
        </button>
        <span class="muted">同一意见重复采用会把绑定更新到该复核当前有效签字，并保留全部核对轨迹。</span>
      </div>

      <div class="adoption-list">
        <div v-if="!adoptionsOf(row).length" class="muted empty-adopt" data-testid="`report-no-adoption-${row.id}`">
          尚未采用任何复核凭据；请先在上方选择人工复核意见并采用其签字凭据。
        </div>
        <div v-for="adoptItem in adoptionsOf(row)" :key="`adopt-${row.id}-${adoptItem['复核id']}-${adoptItem['凭据编号']}`"
          class="adoption-card" :class="adoptionClass(adoptItem['核对状态'])"
          :data-testid="`adoption-${row.id}-${adoptItem['意见方'] || adoptItem['复核id']}`">
          <div class="adopt-head">
            <span class="party-tag">{{ adoptItem['意见方'] || '未分方' }}</span>
            <span class="mono strong">{{ adoptItem['凭据编号'] }}</span>
            <span class="grade-tag" :class="gradeClass(adoptItem['采用时等级'])">{{ adoptItem['采用时等级'] || '等级缺失' }}</span>
            <span class="check-badge" :class="checkBadgeClass(adoptItem['核对状态'])"
              :data-testid="`adoption-check-${row.id}-${adoptItem['意见方']}`">{{ adoptItem['核对状态'] }}</span>
            <button class="link small-link" type="button"
              :data-testid="`report-recheck-${row.id}-${adoptItem['意见方']}`"
              @click="recheck(row, adoptItem['意见方'])">重新核对该项</button>
          </div>
          <div class="adopt-meta muted">
            复核 {{ adoptItem['复核编号'] }}（#{{ adoptItem['复核id'] }}）｜签字人 {{ adoptItem['签字人'] || '—' }}｜
            签字时间 {{ adoptItem['签字时间'] || '—' }}｜最近核对 {{ adoptItem['最近核对时间'] || '—' }}
          </div>
          <p class="adopt-opinion">采用意见：{{ adoptItem['采用时意见'] || '—' }}</p>
          <details v-if="adoptItem['核对记录'] && adoptItem['核对记录'].length" class="check-records">
            <summary>核对轨迹（{{ adoptItem['核对记录'].length }}）</summary>
            <ul class="log-list compact">
              <li v-for="(rec, idx) in adoptItem['核对记录']" :key="`rec-${idx}`">
                <span class="log-time">{{ rec['时间'] }}</span>
                <span class="log-action">{{ rec['类型'] || '核对' }}<template v-if="rec['轮次']"> · 第{{ rec['轮次'] }}轮</template></span>
                <span class="log-outcome" :class="rec['结果'] === '通过' ? 'good' : rec['结果'] === '未通过' ? 'bad' : ''">{{ rec['结果'] }}</span>
                <span class="log-detail">{{ rec['说明'] }}</span>
              </li>
            </ul>
          </details>
        </div>
      </div>

      <p v-if="messages[row.id]" class="inline-message" :class="messageOk[row.id] ? 'ok' : 'err'"
        :data-testid="`report-message-${row.id}`">{{ messages[row.id] }}</p>

      <div v-if="expanded[row.id]" class="issue-history" :data-testid="`report-issues-${row.id}`">
        <h4>已签发版本（不可变采用依据）</h4>
        <div v-if="!issuesOf(row).length" class="muted">尚无签发版本；核对通过后点击「签发报告」生成。</div>
        <div v-for="issue in issuesOf(row)" :key="issue['签发编号']" class="issue-card"
          :data-testid="`issue-${row.id}-${issue['版本']}`">
          <div class="cred-head">
            <span class="mono strong">{{ issue['签发编号'] }}</span>
            <span class="status-badge ok">已签发 V{{ issue['版本'] }}</span>
            <span class="muted">{{ issue['签发时间'] }} · 签发人 {{ issue['签发人'] }}</span>
          </div>
          <p class="issue-conclusion">{{ issue['核对结论'] }}</p>
          <div v-for="ref in issue['采用凭据']" :key="ref['凭据编号']" class="issue-ref"
            :data-testid="`issue-ref-${row.id}-${ref['意见方']}`">
            <div class="adopt-head">
              <span class="party-tag">{{ ref['意见方'] || '未分方' }}</span>
              <span class="mono">{{ ref['凭据编号'] }}</span>
              <span class="grade-tag" :class="gradeClass(ref['当时等级'])">当时等级：{{ ref['当时等级'] || '—' }}</span>
              <span class="check-badge" :class="ref['凭据状态'] === '有效' ? 'pass' : 'withdrawn'">
                凭据{{ ref['凭据状态'] }}
              </span>
            </div>
            <p class="adopt-opinion">当时意见：{{ ref['当时意见'] || '—' }}</p>
            <p v-if="ref['当时证据']" class="adopt-evidence">当时证据：{{ ref['当时证据'] }}</p>
            <p class="adopt-meta muted">签字 {{ ref['签字人'] }} @ {{ ref['签字时间'] }}｜
              最近核对 {{ ref['最近核对时间'] || '—' }}｜核对记录 {{ ref['核对记录']?.length || 0 }} 条</p>
          </div>
        </div>
      </div>
    </article>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'

import {
  adoptReportCredential,
  issueReport,
  listEntries,
  recheckReportCredential,
  reopenReportReview,
  verifyReportCredentials,
} from '@/api/backend-service'
import type { Adoption, EntryRow, IssueSnapshot } from '@/data/types'

const props = defineProps<{ rows: EntryRow[] }>()
const emit = defineEmits<{ (e: 'changed'): void }>()

const reviewOptions = ref<EntryRow[]>([])
const adoptReviewId = ref<Record<number, number>>({})
const expanded = ref<Record<number, boolean>>({})
const busyId = ref<number | null>(null)
const messages = ref<Record<number, string>>({})
const messageOk = ref<Record<number, boolean>>({})
const errorMessage = ref('')

function ensureAdoptDefaults() {
  const firstId = reviewOptions.value.length ? Number(reviewOptions.value[0].id) : 0
  for (const row of props.rows) {
    const id = Number(row.id)
    if (!adoptReviewId.value[id] && firstId) adoptReviewId.value[id] = firstId
  }
}

onMounted(async () => {
  try {
    const page = await listEntries('review')
    reviewOptions.value = page.items
    ensureAdoptDefaults()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复核意见列表读取失败'
  }
})

watch(() => props.rows, ensureAdoptDefaults, { deep: false })

function text(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'string') return value
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  return ''
}

function asList<T>(value: EntryRow[number] | undefined): T[] {
  return Array.isArray(value) ? (value as T[]) : []
}

function adoptionsOf(row: EntryRow): Adoption[] {
  return asList<Adoption>(row['adoptions'])
}

function issuesOf(row: EntryRow): IssueSnapshot[] {
  return asList<IssueSnapshot>(row['issuances'])
}

function statusClass(status: string): string {
  if (status === '已确认') return 'ok'
  if (status === '已撤回') return 'withdrawn'
  if (status === '待确认') return 'pending'
  return 'draft'
}

function gradeClass(grade: string): string {
  if (grade.includes('高')) return 'grade-high'
  if (grade.includes('中')) return 'grade-mid'
  if (grade.includes('低')) return 'grade-low'
  return ''
}

function adoptionClass(checkStatus: string): string {
  if (checkStatus === '已核对') return 'is-ok'
  if (checkStatus.includes('撤回') || checkStatus.includes('未通过')) return 'is-bad'
  if (checkStatus === '需重新核对') return 'is-reopen'
  return ''
}

function checkBadgeClass(checkStatus: string): string {
  if (checkStatus === '已核对') return 'pass'
  if (checkStatus.includes('撤回') || checkStatus.includes('未通过')) return 'withdrawn'
  if (checkStatus === '需重新核对') return 'reopen'
  return 'pending'
}

function setMessage(id: number, ok: boolean, message: string) {
  messages.value[id] = message
  messageOk.value[id] = ok
}

function toggleHistory(row: EntryRow) {
  expanded.value[Number(row.id)] = !expanded.value[Number(row.id)]
}

async function run(id: number, task: () => Promise<{ ok: boolean; message: string }>, okText?: string) {
  busyId.value = id
  errorMessage.value = ''
  try {
    const result = await task()
    setMessage(id, result.ok, result.message || okText || '操作完成')
    if (!result.ok) return
    emit('changed')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '工作台操作失败'
  } finally {
    busyId.value = null
  }
}

function adopt(row: EntryRow) {
  const id = Number(row.id)
  const reviewId = adoptReviewId.value[id]
  if (!reviewId) {
    setMessage(id, false, '请先选择一条人工复核意见')
    return
  }
  void run(id, () => adoptReportCredential(id, { review_id: reviewId }))
}

function verify(row: EntryRow) {
  const id = Number(row.id)
  void run(id, () => verifyReportCredentials(id))
}

function recheck(row: EntryRow, party: string) {
  const id = Number(row.id)
  void run(id, () => recheckReportCredential(id, { 意见方: party }))
}

function reopen(row: EntryRow) {
  const id = Number(row.id)
  void run(id, () => reopenReportReview(id, '经办人在报告工作台发起整份草稿重开复核'))
}

function issue(row: EntryRow) {
  const id = Number(row.id)
  void run(id, () => issueReport(id, '报告工作台按采用凭据核对签发'))
}
</script>

<style scoped>
.workflow-panel { margin: 18px 0 8px; }
.panel-head h3 { margin: 0 0 6px; font-size: 18px; color: #173c32; }
.panel-head p { margin: 0 0 12px; color: #50665e; font-size: 13px; line-height: 1.7; max-width: 1060px; }
.wf-card { background: #fff; border: 1px solid #cfdbd5; border-radius: 10px; padding: 14px 16px; margin-bottom: 14px; }
.wf-card-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.wf-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.wf-code { font-weight: 700; color: #173c32; font-size: 14px; }
.wf-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.btn.small { min-height: 32px; padding: 4px 10px; font-size: 12px; }
.btn.small.primary { background: #175849; border-color: #175849; }
.btn.small.primary:hover { background: #1d6f5c; }
.link.small-link { border: none; background: none; color: #175849; cursor: pointer; font-size: 12px; padding: 0; text-decoration: underline; }
.party-tag { background: #dce9cc; color: #163e32; border-radius: 999px; padding: 2px 10px; font-size: 12px; font-weight: 700; }
.grade-tag { border-radius: 999px; padding: 2px 10px; font-size: 12px; font-weight: 700; }
.grade-high { background: #fde2e0; color: #b42318; }
.grade-mid { background: #fef3c7; color: #92600a; }
.grade-low { background: #dcfce7; color: #166534; }
.status-badge { border-radius: 999px; padding: 2px 10px; font-size: 12px; font-weight: 700; background: #e5e7eb; color: #374151; }
.status-badge.ok { background: #dcfce7; color: #166534; }
.status-badge.withdrawn { background: #fde2e0; color: #b42318; }
.status-badge.pending { background: #fef3c7; color: #92600a; }
.status-badge.draft { background: #e0e7ff; color: #3730a3; }
.round-tag, .issue-tag { border-radius: 999px; padding: 2px 10px; font-size: 12px; background: #e7eefc; color: #1d4ed8; font-weight: 700; }
.issue-tag { background: #e6ede7; color: #344e40; }
.report-summary { font-size: 13px; color: #344e40; margin: 10px 0; line-height: 1.7; }
.adopt-bar { display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap; padding: 10px 12px; background: #f6f8f4; border: 1px solid #e2e8e0; border-radius: 8px; margin-bottom: 12px; }
.adopt-select { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: #50665e; flex: 1 1 320px; }
.adopt-select select { border: 1px solid #9eafa4; border-radius: 6px; padding: 7px 8px; font: inherit; background: #fff; }
.adoption-list { display: grid; gap: 10px; }
.empty-adopt { padding: 10px; border: 1px dashed #9eafa4; border-radius: 8px; }
.adoption-card { border: 1px solid #cfdbd5; border-radius: 8px; padding: 10px 12px; background: #fbfdfa; }
.adoption-card.is-ok { border-left: 4px solid #22c55e; }
.adoption-card.is-bad { border-left: 4px solid #ef4444; background: #fdf6f5; }
.adoption-card.is-reopen { border-left: 4px solid #f59e0b; background: #fffaf0; }
.adopt-head { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.mono { font-family: 'IBM Plex Mono', monospace; font-size: 12px; }
.strong { font-weight: 700; }
.muted { color: #64748b; font-size: 12px; }
.check-badge { border-radius: 999px; padding: 2px 10px; font-size: 12px; font-weight: 700; background: #e5e7eb; color: #374151; }
.check-badge.pass { background: #dcfce7; color: #166534; }
.check-badge.withdrawn { background: #fde2e0; color: #b42318; }
.check-badge.reopen { background: #fef3c7; color: #92600a; }
.check-badge.pending { background: #e0e7ff; color: #3730a3; }
.adopt-meta { margin-top: 6px; line-height: 1.6; }
.adopt-opinion { margin: 6px 0 0; font-size: 13px; color: #192e27; line-height: 1.7; }
.adopt-evidence { margin: 4px 0 0; font-size: 12px; color: #50665e; line-height: 1.6; }
.check-records { margin-top: 8px; font-size: 12px; }
.check-records summary { cursor: pointer; color: #175849; font-weight: 700; }
.log-list { list-style: none; margin: 8px 0 0; padding: 0; }
.log-list.compact li { display: grid; grid-template-columns: 140px 130px 80px 1fr; gap: 8px; padding: 4px 0; border-bottom: 1px solid #eef2ee; align-items: baseline; }
.log-time { color: #64748b; font-family: monospace; }
.log-action { font-weight: 700; color: #344e40; }
.log-outcome { border-radius: 4px; padding: 0 6px; justify-self: start; background: #eef2ee; color: #50665e; }
.log-outcome.good { background: #dcfce7; color: #166534; }
.log-outcome.bad { background: #fde2e0; color: #b42318; }
.log-detail { color: #192e27; line-height: 1.6; }
.inline-message { margin: 12px 0 0; font-size: 13px; padding: 8px 10px; border-radius: 6px; white-space: pre-wrap; }
.inline-message.ok { background: #eef7ee; color: #166534; }
.inline-message.err { background: #fdeceb; color: #b42318; }
.issue-history { margin-top: 14px; border-top: 1px solid #cfdbd5; padding-top: 10px; }
.issue-history h4 { font-size: 13px; margin: 12px 0 8px; color: #344e40; }
.issue-card { border: 1px solid #cfdbd5; border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; background: #fbfdfa; }
.cred-head { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.issue-conclusion { font-size: 12px; color: #166534; margin: 8px 0; }
.issue-ref { border-top: 1px dashed #cfdbd5; padding: 8px 0; }
.error-text { color: #b42318; font-size: 13px; }
@media (max-width: 720px) {
  .log-list.compact li { grid-template-columns: 1fr; gap: 2px; }
}
</style>
