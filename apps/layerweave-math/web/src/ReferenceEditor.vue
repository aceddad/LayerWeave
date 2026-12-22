<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, watch, computed } from 'vue'
import { X, Copy, RotateCcw, Check, ArrowRight, CodeXml } from 'lucide-vue-next'
import { copy, request, type Page, type RefDiagram, type Space } from './model'
import ReferenceMap from './ReferenceMap.vue'
const p = defineProps<{ page: Page; space: Space }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const dialog = ref<HTMLDialogElement>(),
  holder = ref<HTMLDivElement>()
const source = ref(p.page.references.source)
const plan = ref(p.page.references),
  revision = plan.value.revision
const error = ref(plan.value.problem || ''),
  waiting = ref(false),
  saving = ref(false),
  copied = ref(false),
  auto = ref(!plan.value.custom)
const room = ref({ w: 480, h: 480 })
const scale = computed(() =>
  Math.max(
    0.02,
    Math.min(1, (room.value.w - 30) / plan.value.width, (room.value.h - 30) / plan.value.height),
  ),
)
let token = 0,
  timer: number,
  observer: ResizeObserver | undefined
const example = [
  'flowchart TD',
  'A[主定理]',
  'B[分解引理]',
  'C[归纳假设]',
  'D[辅助估计]',
  'E[基础定义]',
  '',
  'A -->|依赖| C',
  'A -->|引用| D',
  'B -->|引用| D',
  'C -->|使用| E',
  'D -->|依据| E',
].join('\n')
function preview(text: string) {
  const id = ++token
  window.clearTimeout(timer)
  waiting.value = true
  error.value = ''
  timer = window.setTimeout(async () => {
    try {
      const response = await request<RefDiagram>(p.space, 'reference_diagram', {
        layer_id: p.page.layer.id,
        source: text,
      })
      if (id !== token) return
      if (response.problem) {
        error.value = response.problem
        return
      }
      plan.value = response
    } catch (e) {
      if (id === token) error.value = (e as Error).message
    } finally {
      if (id === token) waiting.value = false
    }
  }, 180)
}
watch(
  source,
  (v) => {
    auto.value = !v.trim()
    preview(v)
  },
  { flush: 'sync' },
)
async function save() {
  if (waiting.value || error.value || saving.value) return
  saving.value = true
  try {
    await request(p.space, 'save_reference_diagram', {
      layer_id: p.page.layer.id,
      source: auto.value ? '' : source.value,
      expected_revision: revision,
    })
    emit('saved')
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    saving.value = false
  }
}
async function copySource() {
  try {
    await copy(plan.value.source)
    copied.value = true
    setTimeout(() => (copied.value = false), 1600)
  } catch {
    error.value = '无法使用剪贴板，请在左侧选中文字复制。'
  }
}
onMounted(() => {
  dialog.value?.showModal()
  observer = new ResizeObserver(([event]) => {
    room.value = { w: event.contentRect.width, h: event.contentRect.height }
  })
  observer.observe(holder.value!)
})
onBeforeUnmount(() => {
  observer?.disconnect()
  window.clearTimeout(timer)
  token++
})
</script>
<template>
  <dialog
    class="ref-editor"
    @pointerdown.stop
    @wheel.stop
    @keydown.stop
    ref="dialog"
    aria-labelledby="reference-editor-title"
    @close="emit('close')"
    @cancel="saving && $event.preventDefault()"
  >
    <div class="modal-head">
      <CodeXml :size="20" class="orange" />
      <h1 id="reference-editor-title">编排引用图</h1>
      <button class="icon" aria-label="关闭编排" :disabled="saving" @click="dialog?.close()">
        <X :size="18" />
      </button>
    </div>
    <div class="split">
      <section>
        <div class="edit-head">
          <b>关系简写</b><button type="button" @click="source = example">填入示例</button
          ><button
            class="icon"
            title="复制语句"
            aria-label="复制语句"
            :disabled="waiting || !!error"
            @click="copySource"
          >
            <component :is="copied ? Check : Copy" :size="15" />
          </button>
        </div>
        <textarea
          style="font-variant-ligatures: none"
          spellcheck="false"
          v-model="source"
          aria-label="引用图语句"
          :disabled="saving"
          placeholder="留空并保存，恢复自动引用图"
        ></textarea>
        <div class="help">
          <code>A[结论] -->|引用| B[引理]</code><br />从 A 指向 B。默认从上向下排，写
          <code>flowchart LR</code> 可横排。使用 <code>n6</code> 关联本层可见的 #6，字母别名仅在图内使用。
        </div>
      </section>
      <section class="output">
        <div class="edit-head">
          <b>{{ auto ? '自动引用' : '自定义预览' }}</b><span>{{
            waiting ? '正在排版…' : plan.nodes.length + ' 个节点 · ' + plan.edges.length + ' 条箭头'
          }}</span>
        </div>
        <div class="diagram-preview" ref="holder">
          <div :style="{ width: plan.width * scale + 'px', height: plan.height * scale + 'px' }">
            <ReferenceMap
              :page
              :diagram="plan"
              preview
              :style="{ transform: 'scale(' + scale + ')', transformOrigin: '0 0' }"
            />
          </div>
        </div>
      </section>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <footer>
      <button class="back" :disabled="saving" @click="source = ''"><RotateCcw :size="15" />恢复自动</button>
      <span>自定义图只改变展示，实际引用仍由工作簿管理。</span>
      <button class="secondary" :disabled="saving" @click="dialog?.close()">取消</button>
      <button class="primary" :disabled="!!error || saving || waiting" @click="save">
        {{ auto ? '使用自动图' : '保存编排' }}<ArrowRight :size="15" />
      </button>
    </footer>
  </dialog>
</template>
<style scoped>
.ref-editor {
  width: min(1100px, 95vw);
  font-size: 14px;
}
.split {
  display: grid;
  grid-template-columns: minmax(300px, 37%) minmax(0, 1fr);
  min-height: 0;
  height: clamp(350px, 62dvh, 680px);
}
section {
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
section:first-child {
  border-right: 1px solid var(--line);
}
.edit-head {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 18px;
  height: 52px;
  flex: none;
  color: var(--gray);
  font-size: 13px;
  border-bottom: 1px solid var(--line);
}
.edit-head b {
  margin-right: auto;
  color: var(--ink);
}
.edit-head button:hover,
.back:hover {
  color: var(--orange);
}
textarea {
  display: block;
  resize: none;
  flex: 1;
  font: 13px/1.9 var(--mono);
  border: 0;
  padding: 14px 18px;
  min-height: 100px;
  white-space: pre;
  outline-offset: -2px;
}
.help {
  padding: 13px 18px;
  background: #fafafa;
  line-height: 1.75;
  color: var(--gray);
  font-size: 13px;
  border-top: 1px solid var(--line);
}
.help code {
  color: #965130;
}
.diagram-preview {
  background-color: #f7f7f5;
  background-image: radial-gradient(#d5d5d0 1px, transparent 1.2px);
  background-size: 20px 20px;
  display: grid;
  place-items: center;
  flex: 1;
  min-height: 0;
  overflow: auto;
}
footer {
  display: flex;
  flex-wrap: wrap;
}
footer span {
  font-size: 12px;
  color: var(--muted);
  margin-right: auto;
}
[role='alert'] {
  padding: 8px 20px;
  background: #fff4e8;
}
@media (max-width: 720px) {
  .split {
    grid-template-columns: 1fr;
    grid-template-rows: 300px 290px;
    height: auto;
  }
  .help {
    font-size: 12px;
  }
  .edit-head {
    height: 43px;
  }
  .back {
    margin-right: auto;
  }
  footer span {
    order: -1;
    width: 100%;
  }
  footer {
    padding: 12px;
  }
}
</style>
