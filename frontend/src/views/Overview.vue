<template>
  <section class="page">
    <header class="page-head">
      <div>
        <h2>运营概览</h2>
        <p class="page-desc">汇总各业务模块的关键指标，先看总量再看异常。</p>
      </div>
    </header>
    <p v-if="state === 'error'" role="alert">概览暂时无法读取。 <button class="btn" @click="reload">重试</button></p>
    <p v-else-if="state === 'loading'" role="status">正在读取概览…</p>
    <div v-if="state === 'ready'" class="stat-row">
      <article v-for="card in cards" :key="card.label" class="stat-card">
        <span class="stat-label">{{ card.label }}</span>
        <strong class="stat-value">{{ card.value }}</strong>
      </article>
    </div>
    <section v-if="state === 'ready' && evidence" class="evidence-panel" data-testid="evidence-board">
      <header class="evidence-head"><h3>现场取证移交</h3></header>
      <div class="stat-row">
        <article class="stat-card"><span class="stat-label">影像片段</span><strong class="stat-value">{{ evidence.segments }}</strong></article>
        <article class="stat-card"><span class="stat-label">已采用</span><strong class="stat-value">{{ evidence.adopted }}</strong></article>
        <article class="stat-card"><span class="stat-label">有效区段</span><strong class="stat-value">{{ evidence.valid }}</strong></article>
        <article class="stat-card"><span class="stat-label">未核待补核</span><strong class="stat-value">{{ evidence.pending_review }}</strong></article>
        <article class="stat-card"><span class="stat-label">资格已调低</span><strong class="stat-value">{{ evidence.restricted }}</strong></article>
        <article class="stat-card"><span class="stat-label">待签移交单</span><strong class="stat-value">{{ evidence.open_slips }}</strong></article>
      </div>
      <p class="evidence-note">
        未采用片段：{{ evidence.pending_segments.map((item) => `${item.片段编号}（${item.status}）`).join('；') || '无' }}
      </p>
    </section>
    <div v-if="state === 'ready'" class="table-scroll"><table class="data-table">
      <thead>
        <tr><th>业务模块</th><th>记录总数</th><th>待处理</th><th>异常量</th></tr>
      </thead>
      <tbody>
        <tr v-for="row in moduleRows" :key="row.name">
          <td>{{ row.name }}</td>
          <td>{{ row.created }}</td>
          <td>{{ row.pending }}</td>
          <td>{{ row.abnormal }}</td>
        </tr>
      </tbody>
    </table></div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { fetchJson } from '@/api/client'

type Overview = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
  evidence?: {
    segments: number
    adopted: number
    valid: number
    pending_review: number
    restricted: number
    open_slips: number
    pending_segments: { 片段编号: string; 架次编号: string; 覆盖区: string; status: string; 资格状态: string }[]
  }
}

const cards = ref<Overview['cards']>([])
const moduleRows = ref<Overview['modules']>([])
const evidence = ref<Overview['evidence']>()

const state = ref<'loading' | 'ready' | 'error'>('loading')
async function reload() {
  state.value = 'loading'
  try {
    const payload = await fetchJson<Overview>('/api/overview')
    cards.value = payload.cards
    moduleRows.value = payload.modules
    evidence.value = payload.evidence
    state.value = 'ready'
  } catch {
    state.value = 'error'
  }
}
onMounted(reload)
</script>
