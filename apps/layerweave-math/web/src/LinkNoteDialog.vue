<script setup lang="ts">
import { onMounted, ref, computed, nextTick } from 'vue'
import { ArrowDown, Link2, X, ArrowUpRight, Check } from 'lucide-vue-next'
import { request, type RefEdge, type Space } from './model'

type End = { id: number; title: string }
type Detail = {
  source: End
  target: End
  relation: string
  usage: string
  citation: string
  revision: number
}
const p = defineProps<{ space: Space; edge: RefEdge }>()
const emit = defineEmits<{ close: []; saved: []; open: [id: number] }>()
const modal = ref<HTMLDialogElement>()
const field = ref<HTMLTextAreaElement>()
const data = ref<Detail>()
const usage = ref(''),
  citation = ref(''),
  error = ref(''),
  busy = ref(false)
const dirty = computed(
  () => data.value && (data.value.usage !== usage.value || data.value.citation !== citation.value),
)
async function load() {
  error.value = ''
  busy.value = true
  try {
    const result = await request<Detail>(p.space, 'read_link_note', { link_id: p.edge.link_id })
    if (
      result.source.id !== p.edge.source ||
      result.target.id !== p.edge.target ||
      result.relation !== p.edge.relation
    )
      throw Error('引用关系已变化，请刷新后重新打开。')
    data.value = result
    usage.value = result.usage
    citation.value = result.citation
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
  await nextTick()
  field.value?.focus()
}
async function save() {
  if (!data.value || busy.value || !dirty.value) return
  busy.value = true
  error.value = ''
  try {
    await request(p.space, 'save_link_note', {
      link_id: p.edge.link_id,
      expected_revision: data.value.revision,
      usage: usage.value,
      citation: citation.value,
    })
    emit('saved')
    modal.value?.close()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
function close(id?: number) {
  if (busy.value && data.value) return
  if (dirty.value && !window.confirm('放弃还未保存的关系说明？')) return
  modal.value?.close()
  if (id) emit('open', id)
}
onMounted(() => {
  modal.value?.showModal()
  void load()
})
</script>
<template>
  <Teleport to="body">
    <dialog
      ref="modal"
      class="link-note"
      aria-labelledby="link-title"
      @cancel.prevent="close()"
      @close="emit('close')"
    >
      <form @submit.prevent="save">
        <header class="modal-head">
          <Link2 class="orange" :size="19" />
          <h1 id="link-title">关系说明</h1>
          <small>关系 #{{ edge.link_id }}</small>
          <button type="button" aria-label="关闭关系说明" class="icon" @click="close()">
            <X :size="18" />
          </button>
        </header>
        <div class="form-body">
          <template v-if="data">
            <div class="pair">
              <button
                type="button"
                @click="close(data.source.id)"
                :aria-label="'打开引用者 ' + data.source.title"
              >
                <small>#{{ data.source.id }}</small
                >{{ data.source.title }}<ArrowUpRight :size="15" />
              </button>
              <div class="relation">
                <ArrowDown :size="18" :style="{ color: edge.color }" />{{ data.relation }}
              </div>
              <button
                type="button"
                @click="close(data.target.id)"
                :aria-label="'打开被引用者 ' + data.target.title"
              >
                <small>#{{ data.target.id }}</small
                >{{ data.target.title }}<ArrowUpRight :size="15" />
              </button>
            </div>
            <label
              >用在何处<textarea
                ref="field"
                aria-label="用在何处"
                rows="4"
                maxlength="8000"
                v-model="usage"
                :disabled="busy"
                placeholder="例如，仅在第 4 节推导严格上界时使用。"
              />
            </label>
            <label
              >出处（可选）<textarea
                rows="2"
                aria-label="出处"
                maxlength="2000"
                v-model="citation"
                :disabled="busy"
                placeholder="章节、文件与行号，或 Lean 声明名"
              />
            </label>
            <p>保存说明不改变证明依赖或核验状态。</p>
          </template>
          <p v-else-if="busy" role="status">正在读取关系…</p>
          <div v-if="error" role="alert">
            {{ error }}
            <button type="button" @click="load" :disabled="busy">
              重新读取{{ dirty ? '并放弃修改' : '' }}
            </button>
          </div>
        </div>
        <footer>
          <button type="button" class="secondary" @click="close()">取消</button
          ><button class="primary" :disabled="busy || !dirty"><Check :size="16" />保存说明</button>
        </footer>
      </form>
    </dialog>
  </Teleport>
</template>
<style scoped>
.link-note {
  width: min(540px, 94vw);
}
.pair {
  display: grid;
  gap: 6px;
  background: #f7f7f5;
  border: 1px solid var(--line);
  padding: 14px;
  border-radius: 10px;
  overflow-wrap: anywhere;
  grid-template-columns: minmax(0, 1fr);
}
.pair button {
  justify-content: flex-start;
  text-align: left;
  font-size: 15px;
  font-weight: 600;
  gap: 12px;
}
.pair button:hover,
[role='alert'] button {
  color: var(--orange);
}
.pair button svg:last-child {
  margin-left: auto;
  color: var(--muted);
}
small,
p,
.relation {
  font-size: 12px;
  color: var(--gray);
  font-weight: 400;
}
.pair small {
  font: 12px var(--mono);
  min-width: 40px;
  flex: none;
}
.relation {
  display: flex;
  gap: 22px;
  align-items: center;
  padding-left: 12px;
}
[role='alert'] {
  color: #ab3d21;
}
</style>
