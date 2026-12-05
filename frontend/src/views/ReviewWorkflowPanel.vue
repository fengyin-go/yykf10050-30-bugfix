<template>
  <section class="workflow-panel rw-panel" data-testid="review-workflow-panel">
    <header class="panel-head">
      <div>
        <h3>复核签字凭据工作台</h3>
        <p>
          复核确认会冻结一份不可变签字凭据（意见、当时等级、证据、签字人、时间）。
          已签意见的普通提交/重送不会退回待确认；合法撤回只把旧凭据标记为「已撤回」并保留回查；
          补充新证据后重签生成新版本，旧签字与报告采用依据均可追溯。
        </p>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="review-panel-error">{{ errorMessage }}</p>

    <article v-for="row in rows" :key="`rw-${row.id}`" class="wf-card" :data-testid="`review-card-${row.id}`">
      <div class="wf-card-head">
        <div class="wf-title">
          <span class="wf-code">{{ text(row['复核编号']) || `复核#${row.id}` }}</span>
          <span v-if="text(row['意见方'])" class="party-tag" :data-testid="`review-party-${row.id}`">{{ text(row['意见方']) }}</span>
          <span v-if="text(row['风险等级'])" class="grade-tag" :class="gradeClass(text(row['风险等级']))">{{ text(row['风险等级']) }}</span>
          <span class="status-badge" :class="statusClass(text(row.status))" :data-testid="`review-status-${row.id}`">{{ text(row.status) }}</span>
        </div>
        <div class="wf-actions">
          <button class="btn small primary" type="button" :data-testid="`review-sign-${row.id}`"
            @click="quickAction(row, '复核确认')">复核确认签字</button>
          <button class="btn small" type="button" :data-testid="`review-correct-toggle-${row.id}`"
            @click="toggleCorrect(row)">补充证据并重签</button>
          <button class="btn small ghost" type="button" :data-testid="`review-credentials-toggle-${row.id}`"
            @click="toggleHistory(row)">
            {{ expanded[row.id] ? '收起凭据回查' : '凭据/签字回查' }}
          </button>
        </div>
      </div>

      <dl class="wf-fields">
        <div><dt>复核意见</dt><dd>{{ text(row['复核意见']) || '—' }}</dd></div>
        <div><dt>最终结论</dt><dd>{{ text(row['最终结论']) || '—' }}</dd></div>
        <div><dt>证据材料</dt><dd>{{ text(row['证据材料']) || '—' }}</dd></div>
        <div><dt>负责人/签字人</dt><dd>{{ text(row['负责人']) || '—' }}</dd></div>
        <div><dt>当前凭据</dt><dd class="mono">{{ text(row['current_credential']) || '—（尚未签字）' }}</dd></div>
      </dl>

      <form v-if="correctingId === row.id" class="correct-form" data-testid="review-correct-form" @submit.prevent="submitCorrect(row)">
        <label><span>新证据材料</span>
          <textarea v-model="correctForm['证据材料']" rows="2" :data-testid="`correct-evidence-${row.id}`"
            placeholder="补充的新证据，如违约函往来、付款流水等"></textarea>
        </label>
        <label><span>更正后的复核意见</span>
          <textarea v-model="correctForm['复核意见']" rows="2" :data-testid="`correct-opinion-${row.id}`"></textarea>
        </label>
        <div class="correct-row">
          <label><span>更正后风险等级（当时等级）</span>
            <select v-model="correctForm['风险等级']" :data-testid="`correct-grade-${row.id}`">
              <option value="高风险">高风险</option>
              <option value="中风险">中风险</option>
              <option value="低风险">低风险</option>
            </select>
          </label>
          <label><span>最终结论</span>
            <input v-model="correctForm['最终结论']" :data-testid="`correct-conclusion-${row.id}`" />
          </label>
          <label class="grow"><span>更正说明</span>
            <input v-model="correctRemark" :data-testid="`correct-remark-${row.id}`" placeholder="撤回后补充证据的说明（可选）" />
          </label>
        </div>
        <div class="page-actions">
          <button class="btn" type="button" @click="correctingId = null">取消</button>
          <button class="btn primary" type="submit" :disabled="busyId === row.id"
            :data-testid="`correct-submit-${row.id}`">
            {{ busyId === row.id ? '提交中…' : '登记更正并置为待签' }}
          </button>
        </div>
      </form>

      <p v-if="messages[row.id]" class="inline-message" :class="messageOk[row.id] ? 'ok' : 'err'"
        :data-testid="`review-message-${row.id}`">{{ messages[row.id] }}</p>

      <div v-if="expanded[row.id]" class="credential-history" :data-testid="`review-history-${row.id}`">
        <div v-if="loadingId === row.id" class="muted">正在读取签字凭据…</div>
        <template v-else-if="history[row.id]">
          <h4>签字凭据版本（{{ history[row.id].credentials.length }}）</h4>
          <div v-for="sig in history[row.id].credentials" :key="sig['凭据编号']"
            class="credential-card" :class="{ withdrawn: sig['状态'] === '已撤回' }"
            :data-testid="`credential-${row.id}-${sig['版本']}`">
            <div class="cred-head">
              <span class="mono strong">{{ sig['凭据编号'] }}</span>
              <span class="status-badge" :class="sig['状态'] === '有效' ? 'ok' : 'withdrawn'">{{ sig['状态'] }}</span>
              <span class="grade-tag" :class="gradeClass(sig['风险等级'])">{{ sig['风险等级'] || '未标等级' }}</span>
              <span class="muted">V{{ sig['版本'] }} · {{ sig['签字时间'] }} · 签字人 {{ sig['签字人'] }}</span>
            </div>
            <dl class="wf-fields compact">
              <div><dt>当时意见</dt><dd>{{ sig['复核意见'] || '—' }}</dd></div>
              <div><dt>当时结论</dt><dd>{{ sig['最终结论'] || '—' }}</dd></div>
              <div><dt>当时证据</dt><dd>{{ sig['证据材料'] || '—' }}</dd></div>
            </dl>
            <p v-if="sig['状态'] === '已撤回'" class="withdraw-note">
              撤回时间：{{ sig['撤回时间'] || '—' }}；撤回原因：{{ sig['撤回原因'] || '—' }}。
              旧签字作为历史凭据保留，报告先前采用依据仍可回查。
            </p>
          </div>
          <p v-if="!history[row.id].credentials.length" class="muted">暂无签字凭据，执行「复核确认签字」后生成。</p>

          <h4>普通提交 / 重送 / 更正轨迹</h4>
          <ul class="log-list">
            <li v-for="(log, idx) in history[row.id].delivery_log" :key="`dl-${idx}`">
              <span class="log-time">{{ log['时间'] }}</span>
              <span class="log-action">{{ log['动作'] }}</span>
              <span class="log-outcome" :class="outcomeClass(log['结果'])">{{ log['结果'] }}</span>
              <span class="log-detail">{{ log['说明'] }}</span>
            </li>
            <li v-for="(log, idx) in history[row.id].workflow_log" :key="`wl-${idx}`">
              <span class="log-time">{{ log['时间'] }}</span>
              <span class="log-action">{{ log['动作'] }}</span>
              <span class="log-outcome">{{ log['结果'] }}</span>
              <span class="log-detail">{{ log['说明'] }}</span>
            </li>
            <li v-for="(corr, idx) in history[row.id].corrections" :key="`co-${idx}`" class="correction-log">
              <span class="log-time">{{ String(corr['时间'] ?? '') }}</span>
              <span class="log-action">补充证据（第 {{ String(corr['轮次'] ?? '') }} 轮）</span>
              <span class="log-detail">{{ String(corr['说明'] ?? '') }}；新等级：{{ String(corr['新等级'] ?? '—') }}</span>
            </li>
          </ul>
        </template>
      </div>
    </article>
  </section>
</template>

<script setup lang="ts">
import { ref } from 'vue'

import {
  correctReview,
  getReviewCredentials,
  runAction,
} from '@/api/backend-service'
import type { EntryRow, ReviewCredentialHistory } from '@/data/types'

const props = defineProps<{ rows: EntryRow[] }>()
const emit = defineEmits<{ (e: 'changed'): void }>()

const expanded = ref<Record<number, boolean>>({})
const history = ref<Record<number, ReviewCredentialHistory>>({})
const loadingId = ref<number | null>(null)
const busyId = ref<number | null>(null)
const correctingId = ref<number | null>(null)
const correctForm = ref<Record<string, string>>({})
const correctRemark = ref('')
const messages = ref<Record<number, string>>({})
const messageOk = ref<Record<number, boolean>>({})
const errorMessage = ref('')

function text(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'string') return value
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  return ''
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

function outcomeClass(outcome?: string): string {
  if (!outcome) return ''
  if (outcome.includes('忽略') || outcome.includes('阻止') || outcome.includes('未通过')) return 'bad'
  if (outcome.includes('保持') || outcome.includes('通过') || outcome.includes('生成')) return 'good'
  return ''
}

function setMessage(id: number, ok: boolean, message: string) {
  messages.value[id] = message
  messageOk.value[id] = ok
}

async function toggleHistory(row: EntryRow) {
  const id = Number(row.id)
  expanded.value[id] = !expanded.value[id]
  if (expanded.value[id] && !history.value[id]) await loadHistory(id)
}

async function loadHistory(id: number) {
  loadingId.value = id
  try {
    history.value[id] = await getReviewCredentials(id)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '凭据回查失败'
  } finally {
    loadingId.value = null
  }
}

function toggleCorrect(row: EntryRow) {
  const id = Number(row.id)
  if (correctingId.value === id) {
    correctingId.value = null
    return
  }
  correctingId.value = id
  correctRemark.value = ''
  correctForm.value = {
    证据材料: text(row['证据材料']),
    复核意见: text(row['复核意见']),
    风险等级: text(row['风险等级']) || '中风险',
    最终结论: text(row['最终结论']),
  }
}

async function submitCorrect(row: EntryRow) {
  const id = Number(row.id)
  busyId.value = id
  errorMessage.value = ''
  try {
    const result = await correctReview(id, { ...correctForm.value }, correctRemark.value || undefined)
    setMessage(id, result.ok, result.message)
    if (!result.ok) throw new Error(result.message)
    correctingId.value = null
    await loadHistory(id)
    emit('changed')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '更正登记失败'
  } finally {
    busyId.value = null
  }
}

async function quickAction(row: EntryRow, action: string) {
  const id = Number(row.id)
  busyId.value = id
  errorMessage.value = ''
  try {
    const result = await runAction('review', id, action)
    setMessage(id, result.ok, result.message)
    if (!result.ok) throw new Error(result.message)
    if (expanded.value[id]) await loadHistory(id)
    emit('changed')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  } finally {
    busyId.value = null
  }
}

// 供模板类型检查使用：props 在脚本中已声明。
void props
</script>

<style scoped>
.workflow-panel { margin: 18px 0 8px; }
.panel-head h3 { margin: 0 0 6px; font-size: 18px; color: #173c32; }
.panel-head p { margin: 0 0 12px; color: #50665e; font-size: 13px; line-height: 1.7; max-width: 980px; }
.wf-card { background: #fff; border: 1px solid #cfdbd5; border-radius: 10px; padding: 14px 16px; margin-bottom: 12px; }
.wf-card-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.wf-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.wf-code { font-weight: 700; color: #173c32; font-size: 14px; }
.wf-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.btn.small { min-height: 32px; padding: 4px 10px; font-size: 12px; }
.party-tag { background: #e6ede7; color: #344e40; border-radius: 999px; padding: 2px 10px; font-size: 12px; font-weight: 700; }
.grade-tag { border-radius: 999px; padding: 2px 10px; font-size: 12px; font-weight: 700; }
.grade-high { background: #fde2e0; color: #b42318; }
.grade-mid { background: #fef3c7; color: #92600a; }
.grade-low { background: #dcfce7; color: #166534; }
.status-badge { border-radius: 999px; padding: 2px 10px; font-size: 12px; font-weight: 700; background: #e5e7eb; color: #374151; }
.status-badge.ok { background: #dcfce7; color: #166534; }
.status-badge.withdrawn { background: #fde2e0; color: #b42318; }
.status-badge.pending { background: #fef3c7; color: #92600a; }
.status-badge.draft { background: #e0e7ff; color: #3730a3; }
.wf-fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 6px 18px; margin: 12px 0 0; }
.wf-fields dt { font-size: 12px; color: #50665e; }
.wf-fields dd { margin: 2px 0 0; font-size: 13px; color: #192e27; line-height: 1.6; word-break: break-word; }
.wf-fields.compact { grid-template-columns: 1fr; margin: 6px 0 0; }
.mono { font-family: 'IBM Plex Mono', monospace; font-size: 12px; }
.strong { font-weight: 700; }
.muted { color: #64748b; font-size: 12px; }
.correct-form { margin-top: 12px; padding: 12px; background: #f6f8f4; border: 1px dashed #9eafa4; border-radius: 8px; display: grid; gap: 10px; }
.correct-form label span { display: block; font-size: 12px; color: #50665e; margin-bottom: 4px; }
.correct-form textarea, .correct-form input, .correct-form select { width: 100%; box-sizing: border-box; border: 1px solid #9eafa4; border-radius: 6px; padding: 8px; font: inherit; }
.correct-row { display: flex; gap: 12px; flex-wrap: wrap; }
.correct-row label { flex: 1 1 160px; }
.correct-row label.grow { flex: 2 1 240px; }
.inline-message { margin: 10px 0 0; font-size: 13px; padding: 8px 10px; border-radius: 6px; }
.inline-message.ok { background: #eef7ee; color: #166534; }
.inline-message.err { background: #fdeceb; color: #b42318; }
.credential-history { margin-top: 14px; border-top: 1px solid #cfdbd5; padding-top: 10px; }
.credential-history h4 { font-size: 13px; margin: 12px 0 8px; color: #344e40; }
.credential-card { border: 1px solid #cfdbd5; border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; background: #fbfdfa; }
.credential-card.withdrawn { border-style: dashed; border-color: #e0a39e; background: #fdf6f5; }
.cred-head { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.withdraw-note { margin: 8px 0 0; font-size: 12px; color: #b42318; line-height: 1.6; }
.log-list { list-style: none; margin: 0; padding: 0; }
.log-list li { display: grid; grid-template-columns: 140px 110px 90px 1fr; gap: 8px; font-size: 12px; padding: 5px 0; border-bottom: 1px solid #eef2ee; align-items: baseline; }
.log-time { color: #64748b; font-family: monospace; }
.log-action { font-weight: 700; color: #344e40; }
.log-outcome { border-radius: 4px; padding: 0 6px; justify-self: start; background: #eef2ee; color: #50665e; }
.log-outcome.good { background: #dcfce7; color: #166534; }
.log-outcome.bad { background: #fde2e0; color: #b42318; }
.log-detail { color: #192e27; line-height: 1.6; }
.correction-log .log-action { color: #92600a; }
.error-text { color: #b42318; font-size: 13px; }
@media (max-width: 720px) {
  .log-list li { grid-template-columns: 1fr; gap: 2px; }
}
</style>
