<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { Plus, ArrowUpRight, ChevronRight, GitBranch, Camera, RefreshCw } from 'lucide-vue-next'
import TracePaths, { type Trace } from './TracePaths.vue'
import {
  request,
  type Space,
  type Verification,
  verificationNames,
  manualReviewNames,
  type ManualReview,
} from './model'

type Point = { id: number; name: string; clock: string; cursor: number; object_count: number }
const changes = {
  added: '新增',
  changed: '直接变化',
  restored: '已恢复',
  impacted: '受影响',
  removed: '移除',
}
const fields: Record<string, string> = {
  source: '正文',
  kind: '类型',
  context: '核验环境',
  archive: '归档依据',
  refs: '依赖关系',
  receipt: '重放报告',
  review: '人工复核',
  notes: '批注',
  name: '名称',
  scope: '所在层',
  tags: '标签',
  stable_id: '稳定编号',
  namespace: '来源',
  restored: '期内改动后恢复',
  added: '新增',
  removed: '移除',
}
type Change = keyof typeof changes
type Row = {
  id: number
  name: string
  stable_id?: string
  namespace?: string
  change: Change
  before: Verification | null
  after: Verification | null
  before_review: ManualReview | null
  after_review: ManualReview | null
  fields: string[]
  paths: Trace[]
  relations?: { added: [number, string][]; removed: [number, string][] }
}
function stillStale(row: Row) {
  return row.change === 'restored' && row.after === 'stale'
}
function changeDescription(row: Row) {
  if (stillStale(row)) return '恢复至期初，仍需复核。其他核验依据可能仍有变化，请查看当前核验记录。'
  if (row.fields.length) return row.fields.map((f) => fields[f] || f).join('、')
  if (row.before_review !== row.after_review && row.before === row.after) {
    return row.after_review === 'pending'
      ? '上游依据变化，原人工决定需要重新复核。'
      : '复核依据恢复，原人工决定重新生效。'
  }
  return row.change === 'restored' ? '上游依据已恢复。' : '上游依据发生变化。'
}
type Report = {
  since: Point
  until: Point
  items: Row[]
  roots: { id: number; name: string; count: number; ids: number[] }[]
  counts: Record<Change, number>
  total: number
  next_offset: number | null
}
const p = defineProps<{ space: Space; layerId?: number; reviewRevision: number }>()
const emit = defineEmits<{ jump: [id: number]; inspect: [id: number] }>()
const snapshots = ref<Point[]>([]),
  since = ref<number>(),
  until = ref<number>(),
  report = ref<Report>()
const save = ref(false),
  busy = ref(false),
  label = ref(''),
  error = ref(''),
  cursor = ref(0)
const root = ref<number>(),
  expanded = ref<number>(),
  filter = ref<Change>()
const selectedRoot = computed(() => report.value?.roots.find((r) => r.id === root.value))
const rows = computed(
  () =>
    report.value?.items.filter(
      (r) =>
        (!filter.value || r.change === filter.value) &&
        (!selectedRoot.value || selectedRoot.value.ids.includes(r.id)),
    ) || [],
)
const params = new URLSearchParams(location.search)
let token = 0
const date = (s: string) => new Date(s).toLocaleString('zh-CN', { hour12: false })
async function reload(afterReview = false) {
  const id = ++token
  error.value = ''
  busy.value = true
  try {
    const response = await request<{ snapshots: Point[]; cursor: number }>(p.space, 'list_research_snapshots')
    if (token !== id) return
    snapshots.value = response.snapshots
    cursor.value = response.cursor
    // A saved pair is immutable. Only advance the cursor for the next save.
    if (afterReview && until.value != null && report.value) return
    const known = (n?: number) => snapshots.value.some((s) => s.id === n)
    if (!known(since.value)) since.value = snapshots.value[0]?.id
    if (!known(until.value) || (until.value && since.value && since.value >= until.value))
      until.value = undefined
    if (!since.value) {
      report.value = undefined
      return
    }
    const args = { since_id: since.value, until_id: until.value, layer_id: p.layerId, limit: 500 }
    const r = await request<Report>(p.space, 'research_diff', args)
    if (token !== id) return
    while (r.next_offset != null) {
      const page = await request<Report>(p.space, 'research_diff', { ...args, offset: r.next_offset })
      if (token !== id) return
      if (page.until.cursor !== r.until.cursor) throw Error('工作簿已更新，请刷新比较。')
      r.items.push(...page.items)
      r.next_offset = page.next_offset
    }
    if (!until.value) cursor.value = r.until.cursor
    if (!afterReview || !r.roots.some((entry) => entry.id === root.value)) root.value = undefined
    if (!afterReview || (filter.value && !r.counts[filter.value])) filter.value = undefined
    if (!afterReview || !r.items.some((entry) => entry.id === expanded.value)) {
      expanded.value = r.items.find((v) => v.paths.some((path) => path.nodes.length > 1))?.id
    }
    report.value = r
  } catch (e) {
    if (id === token) {
      error.value = (e as Error).message
      report.value = undefined
    }
  } finally {
    if (id === token) busy.value = false
  }
}
async function capture() {
  if (!label.value.trim() || busy.value) return
  busy.value = true
  try {
    const result = await request<Point>(p.space, 'save_research_snapshot', {
      name: label.value.trim(),
      expected_cursor: cursor.value,
    })
    label.value = ''
    save.value = false
    const prev = snapshots.value[0]?.id
    since.value = prev || result.id
    until.value = prev ? result.id : undefined
    await reload()
  } catch (e) {
    busy.value = false
    error.value = (e as Error).message
  }
}
onMounted(() => {
  since.value = Number(params.get('since')) || undefined
  until.value = Number(params.get('until')) || undefined
  reload()
})
watch(
  () => p.layerId,
  () => reload(),
)
watch(
  () => p.reviewRevision,
  () => reload(true),
)
function chooseType(k: Change) {
  root.value = undefined
  filter.value = filter.value === k ? undefined : k
}
function chooseRoot(id?: number) {
  root.value = id
  filter.value = undefined
  expanded.value = rows.value.find((r) => r.id !== id && r.paths.some((t) => t.nodes.length > 1))?.id
}
</script>
<template>
  <div class="period">
    <div class="comp">
      <label
        >起始快照<select v-model="since" :disabled="!snapshots.length || busy" @change="reload()">
          <option v-for="s in snapshots" :key="s.id" :value="s.id">#{{ s.id }} · {{ s.name }}</option>
        </select></label
      >
      <span>→</span>
      <label
        >比较到<select v-model="until" :disabled="!snapshots.length || busy" @change="reload()">
          <option :value="undefined">当前工作簿</option>
          <option v-for="s in snapshots.filter((x) => x.id > (since || 0))" :key="s.id" :value="s.id">
            #{{ s.id }} · {{ s.name }}
          </option>
        </select></label
      >
      <button class="icon" aria-label="刷新比较" title="刷新比较" @click="reload()" :disabled="busy">
        <RefreshCw :size="16" />
      </button>
      <button class="primary" @click="save = !save" :aria-expanded="save"><Plus :size="16" />保存快照</button>
    </div>
    <form v-if="save" @submit.prevent="capture">
      <label
        >全库快照名称<input
          v-model="label"
          type="text"
          required
          placeholder="例如 第 1 周 · 重放前"
          maxlength="128"
      /></label>
      <button type="button" class="secondary" @click="save = false">取消</button
      ><button class="primary" :disabled="!label.trim() || busy">确认保存</button>
    </form>
    <p role="alert" v-if="error">{{ error }}</p>
    <p v-if="busy" class="empty">正在读取变化…</p>
    <div v-else-if="!snapshots.length" class="onboarding">
      <Camera :size="28" />
      <h2>从第一份快照开始</h2>
      <p>先保存工作簿的当前状态。下次编辑或同步后，就能看到哪些对象变了、影响了谁。</p>
    </div>
    <template v-else-if="report">
      <p class="time">
        {{ date(report.since.clock) }} 至 {{ date(report.until.clock) }} ·
        {{ p.layerId ? '本层及子层' : '整个工作簿' }} · {{ report.total }} 个对象
      </p>
      <div class="stats">
        <button v-for="(text, k) in changes" :key="k" :aria-pressed="filter === k" @click="chooseType(k)">
          <strong>{{ report.counts[k] }}</strong>{{ text }}
        </button>
      </div>
      <p class="restored-hint" v-if="report.items.some(stillStale)">
        已恢复表示回到期初状态。其中仍需复核的对象 {{ report.items.filter(stillStale).length }} 项。
      </p>
      <div v-if="report.roots.length" class="sources">
        <GitBranch :size="15" /><strong>变化源</strong
        ><select
          aria-label="按变化源筛选"
          :value="root || 0"
          @change="chooseRoot(Number(($event.target as HTMLSelectElement).value) || undefined)"
        >
          <option value="0">全部 · {{ report.roots.length }} 个</option>
          <option v-for="r in report.roots" :value="r.id">
            #{{ r.id }} {{ r.name }} · 涉及 {{ r.count }} 个对象
          </option>
        </select>
        <span v-if="selectedRoot">涉及 {{ selectedRoot.count }} 个对象</span>
      </div>
      <p v-if="!rows.length" class="empty">
        {{ report.total ? '该条件下没有变化' : '两个时间点之间没有变化' }}
      </p>
      <div v-else class="scroll-table" tabindex="0" role="region" aria-label="对象差异与影响路径">
        <table>
          <thead>
            <tr>
              <th scope="col">对象与稳定编号</th>
              <th scope="col">变化</th>
              <th scope="col">核验状态</th>
              <th scope="col">人工复核</th>
              <th scope="col">原文</th>
            </tr>
          </thead>
          <tbody v-for="row in rows" :key="row.id">
            <tr :class="{ picked: expanded === row.id }">
              <th scope="row">
                <button
                  class="expand"
                  :aria-expanded="expanded === row.id"
                  :aria-label="'展开差异 #' + row.id"
                  @click="expanded = expanded === row.id ? undefined : row.id"
                >
                  <ChevronRight :size="15" /><span
                    >{{ row.name }}<small>#{{ row.id }} {{ row.stable_id || '' }}</small></span
                  >
                </button>
              </th>
              <td data-label="变化">
                <span
                  class="tag"
                  :class="{
                    mint: row.change === 'restored' && !stillStale(row),
                    apricot: row.change === 'changed' || stillStale(row),
                    'blue-tag': row.change === 'impacted',
                  }"
                  >{{ stillStale(row) ? '恢复至期初，仍需复核' : changes[row.change] }}</span
                >
              </td>
              <td data-label="核验状态">
                <template v-if="row.before !== row.after"
                  >{{ row.before ? verificationNames[row.before] : '—' }} →
                </template>
                {{ row.after ? verificationNames[row.after] : '—' }}
              </td>
              <td data-label="人工复核">
                <span class="review-transition">
                  <template v-if="row.before_review !== row.after_review"
                    >{{ row.before_review ? manualReviewNames[row.before_review] : '—' }} →
                  </template>
                  <span
                    :class="{
                      pending: row.after_review === 'pending' && row.before_review !== row.after_review,
                    }"
                    >{{ row.after_review ? manualReviewNames[row.after_review] : '—' }}</span
                  >
                </span>
              </td>
              <td data-label="原文">
                <button
                  v-if="row.after"
                  class="icon"
                  :aria-label="'跳转 #' + row.id"
                  @click="emit('jump', row.id)"
                >
                  <ArrowUpRight :size="16" />
                </button>
              </td>
            </tr>
            <tr v-if="expanded === row.id">
              <td class="detail" colspan="5">
                <div class="detail-head">
                  <span>{{ changeDescription(row) }}</span>
                  <button v-if="row.after" @click="emit('inspect', row.id)">查看当前核验记录</button>
                </div>
                <template v-if="row.relations"
                  ><div v-for="(items, key) in row.relations">
                    <span v-for="entry in items"
                      >{{ key === 'added' ? '新增' : '撤下' }} {{ entry[1] }} → #{{ entry[0] }}　</span
                    >
                  </div></template
                >
                <TracePaths :paths="row.paths" :root @jump="emit('jump', $event)" />
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </div>
</template>
<style scoped>
.period {
  container-type: inline-size;
  padding: 16px 22px 22px;
}
.comp,
form,
.sources,
.detail-head {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
}
.comp,
form {
  align-items: end;
}
.comp > span {
  margin-bottom: 9px;
  color: #747984;
}
select,
input {
  padding: 8px 10px;
  border: 1px solid #dadcdf;
  border-radius: 7px;
  background: white;
  color: var(--ink);
  max-width: 100%;
  width: 100%;
}
label {
  flex: 1;
  min-width: 0;
  display: grid;
  gap: 5px;
  font-size: 13px;
  color: var(--gray);
}
form {
  background: #fbf7f4;
  border-radius: 10px;
  padding: 12px;
  margin: 12px 0;
}
.restored-hint {
  margin-top: 10px;
  color: #924113;
  font-size: 13px;
}
.time {
  color: var(--muted);
  font-size: 12px;
  margin: 14px 0;
}
.stats {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  background: #f6f7f8;
  border-radius: 10px;
  overflow: clip;
}
.stats button {
  padding: 12px 2px;
  flex-direction: column;
  color: var(--gray);
  font-size: 13px;
  gap: 3px;
}
.stats strong {
  font-size: 21px;
  color: var(--ink);
  font-weight: 600;
}
.stats button[aria-pressed='true'],
.stats button:hover {
  background: var(--tint);
  color: var(--orange);
}
.sources {
  margin: 14px 0;
  font-size: 13px;
  color: var(--gray);
}
.sources select {
  width: auto;
  max-width: 69%;
}
.scroll-table {
  overflow: auto;
  max-height: 45dvh;
  margin-top: 8px;
  border: 1px solid var(--line);
  border-radius: 10px;
}
table {
  border-collapse: separate;
  border-spacing: 0;
  inline-size: 100%;
  font-size: 13px;
  text-align: left;
}
thead th {
  position: sticky;
  top: 0;
  background: #f7f8fa;
  color: #606776;
  z-index: 1;
}
td,
th {
  padding: 10px;
  border-bottom: 1px solid var(--line);
  font-weight: 500;
}
tbody th {
  width: 35%;
}
.review-transition {
  white-space: nowrap;
}
.pending {
  color: #a5401d;
  font-weight: 650;
}
td[data-label='原文'] {
  width: 55px;
}
.expand {
  font-size: 14px;
  justify-content: start;
  text-align: start;
  max-width: 100%;
}
.expand span {
  overflow-wrap: anywhere;
}
.expand[aria-expanded='true'] svg {
  transform: rotate(90deg);
  color: var(--accent);
}
small {
  display: block;
  color: #747984;
  font: 11px/1.7 var(--mono);
  max-width: min(265px, 30cqi);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.detail {
  padding: 12px 15px 0;
}
.detail-head {
  justify-content: space-between;
  font-size: 13px;
}
.detail-head button,
.expand:hover {
  color: var(--orange);
}
.picked {
  background: #fff9f5;
}
.onboarding {
  max-width: 420px;
  display: grid;
  gap: 12px;
  text-align: center;
  justify-items: center;
  padding: 55px 0;
  margin: auto;
  color: var(--muted);
}
.onboarding svg {
  color: var(--orange);
}
.onboarding h2 {
  color: var(--ink);
}
@container (max-width:730px) {
  .comp > span {
    display: none;
  }
  .comp label,
  form label {
    flex-basis: 44%;
  }
  .comp .primary {
    flex: 1;
  }
  form label {
    flex-basis: 100%;
  }
  table,
  tbody,
  tr,
  th,
  td {
    display: block;
  }
  thead {
    display: none;
  }
  tbody th {
    width: 100%;
    position: sticky;
    top: 0;
    background: #f7f8fa;
  }
  small {
    max-width: 100%;
    white-space: normal;
  }
  td[data-label] {
    width: 100%;
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-block: 5px;
  }
  td[data-label]::before {
    content: attr(data-label);
    color: var(--gray);
  }
  .stats button {
    font-size: 11px;
  }
  .sources select {
    max-width: 100%;
  }
  .scroll-table {
    max-height: none;
    overflow: visible;
  }
  tbody th {
    top: 65px;
  }
  .comp label {
    font-size: 12px;
  }
}
</style>
