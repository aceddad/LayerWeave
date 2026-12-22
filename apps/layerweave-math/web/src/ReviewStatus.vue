<script setup lang="ts">
import { ref } from 'vue'
import TracePaths, { type Trace } from './TracePaths.vue'
import { manualReviewNames, request, type Space } from './model'
export type Facets = {
  source_status: string
  dependency_status: string
  replay_status: string
  manual_status: string
  review_token: string
  missing_dependencies: number[]
  restored: boolean
  restored_upstream: number[]
  paths: Trace[]
  reasons: string[]
  review_history: { decision: string; note: string; recorded_at: string }[]
  relation_changes: { added: [number, string][]; removed: [number, string][] }
}
const props = defineProps<{ item: Facets & { item_id: number }; space: Space }>()
const emit = defineEmits<{ inspect: [id: number]; jump: [id: number]; saved: []; saving: [busy: boolean] }>()
const labels: Record<string, string> = {
  match: '匹配',
  changed: '已变化',
  passed: '有通过记录',
  failed: '重放失败',
  stale: '已过期',
  incomplete: '依据不足',
  missing: '未登记',
  ...manualReviewNames,
}
const explain: Record<string, string> = {
  archive_mismatch: '源码与归档指纹不符',
  content_changed: '正文与原始内容不同',
  archive_replaced: '归档指纹已更换',
  context_changed: '核验上下文已变动',
  relations_changed: '依赖关系已变化',
  missing_baseline: '缺少原始基线',
  missing_dependencies: '部分上游缺少核验依据',
  source_sha256: '源码与重放记录不同',
  dependency_sha256: '依赖与重放记录不同',
  upstream_changed: '上游已变化',
  restored: '原始内容已恢复',
  replay_failed: '上次重放失败',
  toolchain: '工具链不符',
  report_sha256: '报告指纹不符',
}
const decision = ref('confirmed'),
  note = ref(''),
  busy = ref(false),
  error = ref('')
async function submit() {
  busy.value = true
  emit('saving', true)
  error.value = ''
  try {
    await request(props.space, 'set_review', {
      item_id: props.item.item_id,
      expected_review_token: props.item.review_token,
      decision: decision.value,
      note: note.value,
    })
    emit('saved')
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
    emit('saving', false)
  }
}
</script>
<template>
  <div class="facets">
    <div
      v-for="(s, k) in {
        源码或归档: item.source_status,
        依赖: item.dependency_status,
        'Lean 重放': item.replay_status,
        人工复核: item.manual_status,
      }"
    >
      <span>{{ k }}</span><b :data-result="s">{{
        s === 'none' ? (k === '依赖' ? '无依赖' : '未处理') : labels[s] || s
      }}</b>
    </div>
  </div>
  <p class="explainer" v-if="item.reasons.length">
    {{
      item.reasons
        .filter((k) => k !== 'snapshot')
        .map((k) => explain[k] || k)
        .join(' · ')
    }}
  </p>
  <p class="explainer" v-if="item.restored_upstream.length">
    已恢复的上游 {{ item.restored_upstream.map((i) => '#' + i).join('、') }}
  </p>
  <p class="explainer" v-if="item.replay_status === 'missing'">
    当前没有登记重放报告。源码匹配或人工确认均不能证明 Lean 已通过。
  </p>
  <p class="explainer" v-else-if="item.replay_status === 'stale'">
    要更新记录，请在对应工程重新重放，并为当前快照登记新报告。
  </p>
  <div class="links" v-if="item.missing_dependencies.length">
    缺少依据
    <button v-for="id in item.missing_dependencies" @click="emit('inspect', id)">#{{ id }}</button>
  </div>
  <div v-for="(refs, k) in item.relation_changes">
    <div class="links" v-for="pair in refs">
      {{ k === 'added' ? '新增' : '撤下' }} {{ pair[1] }}
      <button @click="emit('inspect', pair[0])">#{{ pair[0] }}</button>
    </div>
  </div>
  <TracePaths :paths="item.paths" @jump="emit('jump', $event)" />
  <details>
    <summary>登记人工决定 · {{ item.review_history.length }} 条记录</summary>
    <form @submit.prevent="submit">
      <label
        >复核决定<select v-model="decision">
          <option value="confirmed">已确认</option>
          <option value="waived">豁免</option>
          <option value="pending">重新待办</option>
        </select></label
      >
      <label>复核说明<input v-model="note" required placeholder="记录依据或豁免原因" /></label>
      <button class="secondary" :disabled="busy || !note.trim()">登记决定</button>
    </form>
    <p class="explainer">只对当前版本有效，不会改写 Lean 重放状态。</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-for="r in item.review_history" class="log">
      {{ labels[r.decision] }} · {{ new Date(r.recorded_at).toLocaleString() }}<br />{{ r.note }}
    </p>
  </details>
</template>
<style scoped>
.facets {
  margin: 14px 0;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(115px, 1fr));
  gap: 8px;
}
.facets div {
  display: grid;
  gap: 5px;
  padding: 11px 13px;
  background: #f6f7f9;
  border-radius: 8px;
}
.facets span,
.explainer,
.links {
  font-size: 13px;
  color: var(--gray);
}
.facets b {
  font-weight: 580;
}
[data-result='match'],
[data-result='passed'],
[data-result='confirmed'] {
  color: #206851;
}
[data-result='stale'],
[data-result='changed'],
[data-result='failed'],
[data-result='pending'],
[data-result='incomplete'] {
  color: #a4451d;
}
.explainer {
  margin: 9px 0;
  line-height: 1.7;
}
form,
.links {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 14px;
  align-items: end;
}
.links button {
  color: var(--blue);
}
label {
  display: grid;
  gap: 5px;
}
label:nth-child(2) {
  flex: 1;
  min-width: 170px;
}
input,
select {
  padding: 8px;
  border-radius: 6px;
  border: 1px solid #dedee1;
  font-size: 14px;
  background: white;
}
details {
  margin-top: 10px;
}
summary {
  cursor: pointer;
  color: var(--blue);
}
.log {
  border-left: 2px solid var(--line);
  padding-left: 12px;
  margin-top: 14px;
}
</style>
