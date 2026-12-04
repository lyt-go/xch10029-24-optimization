<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="isInspect && row['签结状态'] === '已签结'"
              class="link"
              type="button"
              :data-testid="`attachments-${row.id}`"
              @click="showInspectionEvidence(row)"
            >
              附件列表
            </button>
            <button
              v-if="isHandover"
              class="link"
              type="button"
              :data-testid="`evidence-${row.id}`"
              @click="showHandoverEvidence(String(row['移交单号'] ?? ''))"
            >
              现场取证移交单
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <section v-if="evidenceTitle" class="evidence-panel" data-testid="evidence-panel">
      <header class="evidence-head">
        <h3>{{ evidenceTitle }}</h3>
        <button class="btn ghost" type="button" @click="closeEvidence">收起</button>
      </header>
      <p v-if="evidenceNote" class="evidence-note">{{ evidenceNote }}</p>
      <div class="table-scroll"><table class="data-table">
        <thead>
          <tr>
            <th>片段编号</th><th>架次编号</th><th>覆盖区</th><th>文件清单</th>
            <th>采集时间</th><th>移交单号</th><th>附件引用</th><th>采用状态</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in evidenceItems" :key="String(item['附件引用'] ?? item['片段编号'])">
            <td>{{ item['片段编号'] }}</td>
            <td>{{ item['架次编号'] }}</td>
            <td>{{ item['覆盖区'] }}</td>
            <td>{{ item['文件清单'] }}</td>
            <td>{{ item['采集时间'] }}</td>
            <td>{{ item['移交单号'] }}</td>
            <td>{{ item['附件引用'] }}</td>
            <td>{{ item['采用状态'] }}</td>
          </tr>
          <tr v-if="!evidenceItems.length">
            <td colspan="8" class="empty-state">暂无附件</td>
          </tr>
        </tbody>
      </table></div>
      <p v-if="evidenceMissing.length" class="evidence-note error-text">
        缺片待核：{{ evidenceMissing.map((item) => `${item['片段编号']}（${item['说明']}）`).join('；') }}
      </p>
    </section>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="showAction" class="modal-backdrop" data-testid="action-modal">
      <form class="modal" @submit.prevent="submitAction">
        <h3>{{ pendingAction }} · {{ pendingRow?.id }}</h3>
        <p v-if="actionHint" class="evidence-note">{{ actionHint }}</p>
        <label v-for="field in actionFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <select v-if="field === '现场结论' || field === '资格结论'" v-model="actionValues[field]">
            <option v-for="option in fieldOptions(field)" :key="option" :value="option">{{ option }}</option>
          </select>
          <input v-else v-model="actionValues[field]" :data-testid="`action-input-${field}`" :placeholder="fieldPlaceholder(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showAction = false">取消</button>
          <button class="btn primary" data-testid="submit-action" type="submit" :disabled="acting">
            {{ acting ? '提交中…' : '确认' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  loadHandoverEvidence,
  loadInspectionEvidence,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow, EvidenceOutcome } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const isInspect = meta.key === 'site_inspect'
const isHandover = meta.key === 'handover_slip'
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const showAction = ref(false)
const acting = ref(false)
const pendingAction = ref('')
const pendingRow = ref<EntryRow | null>(null)
const actionValues = ref<Record<string, string>>({})
const actionHint = ref('')
const evidenceTitle = ref('')
const evidenceNote = ref('')
const evidenceItems = ref<Record<string, unknown>[]>([])
const evidenceMissing = ref<Record<string, unknown>[]>([])

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

// 与后端 evidence_rules 的覆盖区代号码一致：A区/B区，C、D 预留。
const AREA_CODES = ['A', 'B', 'C', 'D']

function areaOf(text: string): string {
  return AREA_CODES.find((code) => text.includes(`${code}区`)) ?? ''
}

const ACTION_FIELDS: Record<string, Record<string, string[]>> = {
  site_inspect: {
    '现场签认': ['移交单号', '片段编号', '待签号', '现场结论', '处理报告'],
  },
  drone_survey: {
    '处理数据': ['移交单号', '片段编号', '处理报告'],
    '片段核准': ['移交单号', '片段编号', '资格结论', '处理报告'],
    '登记补采': ['移交单号', '片段编号', '补采片段编号', '文件清单', '采集时间'],
    '核准补采': ['移交单号', '片段编号', '补采片段编号', '质量结论'],
  },
  flight_segment: {
    '核对片段': ['核对人'],
    '调低资格': ['核对人', '处理报告'],
    '退回补核': ['核对人'],
  },
  handover_slip: {
    '签收移交': ['接收人'],
    '补充图件': ['片段编号', '补图片段编号', '文件清单'],
  },
}
const ACTION_HINTS: Record<string, string> = {
  '现场签认': '用现场取证移交单对本点当前班次签结：只认已补核的有效区段，未核画面留补核。',
  '片段核准': '按覆盖区核准片段资格；坏帧区段调低资格，同架次其他区段不受影响。',
  '处理数据': '按移交单逐段核准可用片段；未核或资格受限的片段不能核准。',
  '登记补采': '为损坏区段登记补采件；补采件核准前不计入采用。',
  '核准补采': '核准补采件后，原损坏区段记为已补采，补采画面只对后续办理生效。',
  '补充图件': '补图只对后续办理生效，不改写已签结班次的采用结果和原附件快照。',
}

const actionFields = computed(() => ACTION_FIELDS[meta.key]?.[pendingAction.value] ?? [])

function fieldOptions(field: string): string[] {
  return field === '现场结论'
    ? ['情况稳定', '情况恶化', '需应急']
    : ['有效', '已调低', '待核']
}

const PLACEHOLDERS: Record<string, string> = {
  '移交单号': 'FL-610 / FL-611',
  '片段编号': 'DR-229-A / B1 / B2 / B3',
  '待签号': 'TQ-20261204-01',
  '处理报告': '处理报告只作参考，服务端按实际采用结果写回',
  '补采片段编号': 'DR-229-B1-R1',
  '补图片段编号': 'DR-229-B3-R1',
  '文件清单': 'DJI_00xx.JPG',
  '采集时间': '2026-12-04 09:05 - 09:18',
  '核对人': '无人机席/现场核对人',
  '接收人': '现场接收人',
  '质量结论': '补采画面已核，覆盖损坏区段',
}

function fieldPlaceholder(field: string): string {
  return PLACEHOLDERS[field] ?? ''
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  const fields = ACTION_FIELDS[meta.key]?.[action]
  if (fields?.length) {
    pendingAction.value = action
    pendingRow.value = row
    actionValues.value = Object.fromEntries(fields.map((field) => [field, '']))
    if (action === '现场签认' || action === '处理数据' || action === '片段核准') {
      prefillEvidence(row)
    }
    actionHint.value = ACTION_HINTS[action] ?? ''
    showAction.value = true
    return
  }
  await sendAction(action, row, {})
}

/** 用当前行里已有的移交单/片段/待签号预填，避免现场重复录入。 */
function prefillEvidence(row: EntryRow) {
  const slipNo = String(row['关联移交单'] ?? row['移交单'] ?? '')
  const segmentNo = String(row['采用片段'] ?? row['片段编号'] ?? '')
  const checkArea = areaOf(String(row['检查项目'] ?? ''))
  const values = actionValues.value
  if (!values['移交单号'] && slipNo) values['移交单号'] = slipNo
  if (!values['片段编号'] && segmentNo) values['片段编号'] = segmentNo
  if (!values['待签号'] && row['待签号']) values['待签号'] = String(row['待签号'])
  void suggestSegment(checkArea)
}

/** 按覆盖区给出候选片段，只作提示，最终由服务端校验同架次同覆盖区。 */
async function suggestSegment(area: string) {
  const values = actionValues.value
  if (values['片段编号'] || !values['移交单号']) return
  try {
    const slipNo = values['移交单号']
    const slipRow = rows.value.find((row) => String(row['移交单号'] ?? '') === slipNo)
    const slipArea = areaOf(String(slipRow?.['覆盖区'] ?? '')) || area
    if (!slipArea) return
    const payload = await loadHandoverEvidence(slipNo)
    const candidates = ((payload.attachments as Record<string, unknown>[]) ?? [])
      .filter((item) => areaOf(String(item['覆盖区'] ?? '')) === slipArea)
      .map((item) => String(item['片段编号'] ?? ''))
    if (candidates.length === 1) values['片段编号'] = candidates[0]
    else if (candidates.length > 1) {
      actionHint.value = `${actionHint.value} 可选片段：${candidates.join('、')}`
    }
  } catch {
    // 提示失败不影响手工录入
  }
}

async function submitAction() {
  if (!pendingRow.value) return
  acting.value = true
  try {
    await sendAction(pendingAction.value, pendingRow.value, actionValues.value)
    showAction.value = false
  } finally {
    acting.value = false
  }
}

function outcomeText(detail: Record<string, unknown> | null | undefined): string {
  const outcome = (detail ?? {}) as EvidenceOutcome
  if (outcome['本班结论已由他人签结']) {
    return `（本班已由${outcome['实际签结人'] ?? '他人'}用${outcome['实际采用片段'] ?? '—'}签结，` +
      `采集时间 ${outcome['实际采集时间'] ?? '—'}）`
  }
  if (outcome['处理报告结论']) return `（${outcome['处理报告结论']}）`
  return ''
}

async function sendAction(action: string, row: EntryRow, values: Record<string, string>) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action, values)
    if (!result.ok) throw new Error(result.message + outcomeText(result.detail))
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function showInspectionEvidence(row: EntryRow) {
  errorMessage.value = ''
  try {
    const payload = await loadInspectionEvidence(Number(row.id))
    evidenceTitle.value = `现场检查#${row.id} 附件列表`
    evidenceItems.value = (payload.items as Record<string, unknown>[]) ?? []
    evidenceMissing.value = []
    evidenceNote.value = `实际采用片段 ${row['采用片段'] ?? '—'}，采集时间 ${row['采用采集时间'] ?? '—'}`
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '附件读取失败'
  }
}

async function showHandoverEvidence(slipNo: string) {
  errorMessage.value = ''
  try {
    const payload = await loadHandoverEvidence(slipNo)
    const slip = (payload.slip as Record<string, unknown>) ?? {}
    evidenceTitle.value = `现场取证移交单 ${slipNo}`
    evidenceItems.value = (payload.attachments as Record<string, unknown>[]) ?? []
    evidenceMissing.value = (payload.missing as Record<string, unknown>[]) ?? []
    evidenceNote.value = `状态 ${slip['状态'] ?? slip['status'] ?? '—'}，待签号 ${slip['待签号'] ?? '—'}（${slip['待签号状态'] ?? '—'}），签结结果 ${slip['签结结果'] || '未签结'}`
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '移交单读取失败'
  }
}

function closeEvidence() {
  evidenceTitle.value = ''
  evidenceNote.value = ''
  evidenceItems.value = []
  evidenceMissing.value = []
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
