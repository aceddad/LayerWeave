<script setup lang="ts">
import { ref, onMounted, watch, computed } from 'vue'
import ChangesPanel from './ChangesPanel.vue'
import ReviewStatus, { type Facets } from './ReviewStatus.vue'
import { ArrowLeft, ArrowUpRight, X, Files, GitFork, MessageSquare } from 'lucide-vue-next'
import { request, verificationNames, type Verification, type Space, type Entry } from './model'
type Summary = {
  layer_count: number
  object_count: number
  internal_links: number
  open_notes: number
  by_kind: Record<string, number>
  by_relation: Record<string, number>
  cross_scope: Record<string, number>
  state_ids: Partial<Record<Verification, number[]>>
  evidence_targets: Record<string, number[]>
  names: Record<string, string>
  manual_states: Record<string, number>
}
type Receipt = {
  record_id: number
  recorded_at: string
  toolchain: string
  report_ref: string
  report_sha256: string
  source_sha256: string
  dependency_sha256: string
  result: Verification
}
type Status = Facets & {
  item_id: number
  name: string
  status: Verification
  source_sha256: string
  dependency_sha256: string
  downstream: number[]
  dependencies: number[]
  history: Receipt[]
  reasons: string[]
}
const props = defineProps<{ space: Space; layer?: Entry; target: number }>()
const emit = defineEmits<{ close: []; jump: [id: number] }>()
const comparing = ref(new URLSearchParams(location.search).get('compare') === '1')
const reviewRevision = ref(0)
const reviewBusy = ref(false)
const dialog = ref<HTMLDialogElement>(),
  summary = ref<Summary>(),
  item = ref<Status>()
const selected = ref(props.target),
  scope = ref('all'),
  error = ref(''),
  filter = ref<Verification>()
const ids = computed(() => {
  const groups = summary.value?.state_ids ?? {}
  return filter.value ? groups[filter.value] || [] : Object.values(groups).flat()
})
const groups = computed(() =>
  Object.entries(verificationNames).map(([k, label]) => ({
    k: k as Verification,
    label,
    ids: summary.value?.state_ids[k as Verification] || [],
  })),
)
const status = (id: number) => groups.value.find((g) => g.ids.includes(id))
let token = 0
async function load() {
  const current = ++token
  error.value = ''
  item.value = undefined
  if (dialog.value) dialog.value.scrollTop = 0
  if (!selected.value && comparing.value) return
  try {
    if (selected.value) {
      const res = await request<Status>(props.space, 'verification_status', { item_id: selected.value })
      if (current === token) item.value = res
    } else {
      const res = await request<Summary>(
        props.space,
        'research_report',
        scope.value === 'layer' ? { layer_id: props.layer?.id } : {},
      )
      if (current === token) summary.value = res
    }
  } catch (e) {
    if (current === token) error.value = (e as Error).message
  }
}
function reviewSaved() {
  reviewRevision.value++
  void load()
}
watch([selected, scope, comparing], load)
onMounted(() => {
  dialog.value?.showModal()
  load()
})
</script>
<template>
  <dialog
    ref="dialog"
    @close="emit('close')"
    class="report"
    :class="{ wide: comparing && !selected }"
    aria-labelledby="report-label"
  >
    <div class="modal-head">
      <button
        class="icon"
        v-if="selected"
        aria-label="返回研究统计"
        :disabled="reviewBusy"
        @click="selected = 0"
      >
        <ArrowLeft :size="18" />
      </button>
      <h1 id="report-label">{{ selected ? '核验记录' : comparing ? '周期差异' : '研究统计' }}</h1>
      <select v-if="layer && !selected" aria-label="统计范围" v-model="scope" @change="filter = undefined">
        <option value="all">整个工作簿</option>
        <option value="layer">当前层和子层</option>
      </select>
      <button class="icon" aria-label="关闭" @click="dialog?.close()"><X :size="18" /></button>
    </div>
    <div class="tabs report-tabs" v-if="!selected">
      <button @click="comparing = false" :aria-pressed="!comparing">核验概览</button>
      <button @click="comparing = true" :aria-pressed="comparing">周期差异</button>
    </div>
    <ChangesPanel
      v-if="comparing"
      v-show="!selected"
      :space
      :review-revision="reviewRevision"
      :layer-id="scope === 'layer' ? layer?.id : undefined"
      @jump="emit('jump', $event)"
      @inspect="selected = $event"
    />
    <p class="empty" v-if="error" role="alert">{{ error }}</p>
    <div class="body" v-else-if="!selected && !comparing && summary">
      <div class="totals">
        <span><Files :size="16" />{{ summary.object_count }} 个对象</span
        ><span><GitFork :size="16" />{{ summary.internal_links }} 条内部关系</span
        ><span><MessageSquare :size="16" />{{ summary.open_notes }} 条未解决批注</span>
      </div>
      <div class="facts">
        <span v-for="(n, k) in summary.by_kind">{{ k }} · {{ n }}</span
        ><span v-for="(n, k) in summary.by_relation">{{ k }} · {{ n }}</span
        ><span v-for="(n, k) in summary.cross_scope">跨范围 {{ k }} · {{ n }}</span>
      </div>
      <h2>核验状态</h2>
      <p
        class="sub"
        v-if="
          summary.manual_states.pending || summary.manual_states.confirmed || summary.manual_states.waived
        "
      >
        人工复核 · 待处理 {{ summary.manual_states.pending || 0 }}　已确认
        {{ summary.manual_states.confirmed || 0 }}　已豁免 {{ summary.manual_states.waived || 0 }}
      </p>
      <div class="filters">
        <button :aria-pressed="!filter" @click="filter = undefined">全部</button>
        <button
          v-for="g in groups"
          :key="g.k"
          v-show="g.ids.length"
          :aria-pressed="filter === g.k"
          @click="filter = g.k"
        >
          {{ g.label }} {{ g.ids.length }}
        </button>
      </div>
      <p class="sub">按对象计数，关系按编号去重。快照匹配只说明源码指纹一致。</p>
      <div v-for="i in ids" class="report-row" :key="i">
        <button @click="selected = i">
          <span class="mono">#{{ i }}</span
          ><span class="ellipsis">{{ summary.names[i] }}</span>
          <span class="review-pill" :data-state="status(i)?.k">{{ status(i)?.label }}</span>
        </button>
        <button class="icon" :aria-label="'跳转 #' + i" @click="emit('jump', i)">
          <ArrowUpRight :size="16" />
        </button>
      </div>
    </div>
    <div class="body" v-else-if="selected && item && item.item_id === selected">
      <button class="name" @click="emit('jump', item.item_id)">
        #{{ item.item_id }} {{ item.name }}<ArrowUpRight :size="17" />
      </button>
      <div class="review-pill" :data-state="item.status">{{ verificationNames[item.status] }}</div>
      <ReviewStatus
        :key="item.item_id"
        :item
        :space
        @jump="emit('jump', $event)"
        @inspect="selected = $event"
        @saving="reviewBusy = $event"
        @saved="reviewSaved"
      />
      <details>
        <summary>当前版本摘要</summary>
        <p>源码</p>
        <code>{{ item.source_sha256 }}</code>
        <p>依赖</p>
        <code>{{ item.dependency_sha256 }}</code>
      </details>
      <template v-for="(values, title) in { 直接依据: item.dependencies, 受影响的下游: item.downstream }">
        <div class="ids" v-if="values.length">
          {{ title }} · {{ values.length }}<button v-for="v in values" @click="selected = v">#{{ v }}</button>
        </div>
      </template>
      <h2>历史重放</h2>
      <p class="sub" v-if="!item.history.length">还没有登记外部重放报告。</p>
      <article v-for="r in item.history" :key="r.record_id">
        <strong>{{ r.result === 'passed' ? '通过' : '失败' }} · {{ r.toolchain }}</strong>
        <p>{{ new Date(r.recorded_at).toLocaleString() }}</p>
        <p>{{ r.report_ref }}</p>
        <details>
          <summary>报告与版本摘要</summary>
          <p>报告</p>
          <code>{{ r.report_sha256 }}</code>
          <p>源码</p>
          <code>{{ r.source_sha256 }}</code>
          <p>依赖</p>
          <code>{{ r.dependency_sha256 }}</code>
        </details>
      </article>
    </div>
    <p v-else-if="selected || !comparing" class="empty">读取中…</p>
  </dialog>
</template>
<style scoped>
.report.wide {
  width: min(920px, 96vw);
}
.report-tabs button[aria-pressed] {
  min-height: 42px;
}
.report {
  width: min(660px, 94vw);
  font-size: 14px;
}
.modal-head {
  position: sticky;
  top: 0;
  background: white;
  z-index: 1;
}
.body {
  padding: 18px 22px 26px;
  overflow-wrap: anywhere;
}
select {
  background: var(--soft);
  border: none;
  border-radius: 7px;
  padding: 7px;
}
h2 {
  font-size: 15px;
  margin-block: 22px 10px;
}
.totals,
.totals span,
.facts,
.filters,
.ids,
.report-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.totals {
  gap: 16px;
  font-weight: 550;
}
.totals span {
  gap: 6px;
}
.totals svg {
  color: var(--orange);
}
.facts {
  color: var(--gray);
  font-size: 13px;
  margin-top: 12px;
}
.sub {
  color: var(--muted);
  font-size: 13px;
  line-height: 1.7;
  margin-block: 10px;
}
.filters {
  gap: 5px;
}
.filters button,
.ids button {
  font-size: 13px;
  padding: 5px 8px;
  border-radius: 5px;
  background: var(--soft);
}
.filters button[aria-pressed='true'],
.filters button:hover,
.ids button:hover {
  background: var(--tint);
  color: var(--orange);
}
.report-row {
  gap: 5px;
  border-top: 1px solid var(--line);
  flex-wrap: nowrap;
}
.report-row > button:first-child {
  padding-block: 12px;
  flex: 1;
  text-align: left;
  gap: 10px;
  justify-content: flex-start;
}
.report-row button:hover,
.name:hover {
  color: var(--orange);
}
.report-row .mono {
  color: var(--muted);
  font-size: 12px;
}
.report-row .review-pill {
  margin-left: auto;
  flex: none;
}
.name {
  display: flex;
  text-align: left;
  justify-content: flex-start;
  font-weight: 600;
  font-size: 17px;
  margin-bottom: 13px;
}
details,
.ids {
  margin-top: 15px;
}
summary {
  cursor: pointer;
  color: var(--blue);
}
details p,
article p {
  margin: 9px 0 2px;
  color: var(--gray);
}
code {
  font-size: 12px;
}
article {
  background: var(--soft);
  padding: 16px;
  border-radius: 10px;
  margin-top: 10px;
}
</style>
