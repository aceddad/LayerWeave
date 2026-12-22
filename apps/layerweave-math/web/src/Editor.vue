<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { X } from 'lucide-vue-next'
import {
  request,
  stripTags,
  type Edit,
  type Page,
  type Layer,
  type Entry,
  type Space,
  type SearchResult,
} from './model'
import MathText from './MathText.vue'
const p = defineProps<{ spec: Edit; layers: Layer[]; page?: Page; space: Space }>()
const emit = defineEmits<{ close: []; saved: [entry: Entry] }>()
const { mode, entry: e, target } = p.spec
const titles = { object: '对象', layer: '层', note: '批注', link: '关联' }
const name = ref(e?.name || ''),
  text = ref(e?.text ?? e?.description ?? ''),
  kind = ref(e?.kind || 'text')
const destination = ref(
  e?.parent_id ?? e?.layer_id ?? p.spec.parent ?? (mode === 'layer' ? 0 : p.page?.layer.id),
)
const from = ref(target?.id || p.page?.layer.id),
  to = ref<number>(),
  relation = ref('依赖')
const start = ref<number | ''>(e?.anchor?.line_start ?? p.spec.line ?? ''),
  end = ref<number | ''>(e?.anchor?.line_end ?? '')
const position = ref<number | ''>(e?.position ?? ''),
  tags = ref((e?.original_tags ?? e?.tags)?.join('，') || '')
const reanchor = ref(false),
  busy = ref(false),
  msg = ref(''),
  dialog = ref<HTMLDialogElement>()
const term = ref(''),
  matches = ref<Entry[]>([]),
  title = computed(() => (e ? '编辑' : '新建') + titles[mode])
const queryLayers = computed(() => p.layers.filter((l) => l.name.includes(term.value)))
const targets = computed(() => (p.page ? [p.page.layer, ...p.page.objects] : []))
const chosen = computed(() =>
  target?.id === from.value ? target : targets.value.find((x) => x.id === from.value),
)
watch(from, () => {
  start.value = ''
  end.value = ''
})
watch(
  term,
  async (v, _, onCleanup) => {
    if (mode !== 'link') return
    let cancel = false
    onCleanup(() => (cancel = true))
    to.value = undefined
    try {
      const result = await request<SearchResult>(p.space, 'search', { query: v, limit: 60 })
      if (!cancel) matches.value = result.items.filter((o) => o.kind !== 'annotation')
    } catch (err) {
      msg.value = (err as Error).message
    }
  },
  { immediate: true },
)
onMounted(() => dialog.value?.showModal())
async function save() {
  if (busy.value) return
  busy.value = true
  msg.value = ''
  try {
    let args: Record<string, unknown> = {}
    let op = e
      ? 'edit_item'
      : { object: 'add_object', note: 'annotate', link: 'link', layer: 'create_layer' }[mode]
    if (e) args = { item_id: e.id, expected_version: e.version }
    if (mode === 'layer') {
      Object.assign(args, { name: name.value, description: text.value })
      if (e) args.destination_id = destination.value
      else if (destination.value) args.parent_id = destination.value
    } else if (mode === 'object') {
      Object.assign(args, {
        name: name.value,
        text: text.value,
        tags: stripTags(tags.value),
        kind: kind.value,
        [e ? 'destination_id' : 'layer_id']: destination.value,
      })
      if (position.value !== '') args.position = position.value
    } else if (mode === 'note') {
      Object.assign(args, { text: text.value, tags: stripTags(tags.value) })
      if (!e) args.target_id = from.value
      if (
        start.value !== '' &&
        (!e || start.value !== e.anchor?.line_start || end.value !== e.anchor?.line_end || reanchor.value)
      ) {
        args.line_start = start.value
        args.line_end = end.value || start.value
      }
    } else args = { source_id: from.value, target_id: to.value, relation: relation.value }
    const saved = await request<Entry>(p.space, op, args)
    emit('saved', saved)
  } catch (err) {
    msg.value = (err as Error).message
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <dialog
    ref="dialog"
    @close="emit('close')"
    aria-labelledby="edit-title"
    class="editor"
    @cancel="busy && $event.preventDefault()"
  >
    <form @submit.prevent="save">
      <div class="modal-head">
        <h1 id="edit-title">{{ title }}</h1>
        <button type="button" class="icon" aria-label="关闭" @click="dialog?.close()">
          <X :size="18" />
        </button>
      </div>
      <div class="form-body">
        <template v-if="mode === 'layer' || mode === 'object'">
          <label>名称<input autofocus required v-model="name" placeholder="输入名称" /></label>
          <div class="row">
            <label
              >{{ mode === 'layer' ? '父层' : '所在层'
              }}<select v-model="destination" required>
                <option v-if="mode === 'layer'" :value="0">工作簿根目录</option>
                <option v-for="l in layers.filter((l) => l.id !== e?.id)" :value="l.id">
                  {{ l.name }} · #{{ l.id }}
                </option>
              </select></label
            >
            <label v-if="mode === 'object'"
              >序号<input type="number" min="1" placeholder="末尾" v-model="position"
            /></label>
          </div>
          <template v-if="mode === 'object'">
            <div class="row pick">
              <button
                type="button"
                v-for="(label, key) in { text: '文字', latex: '公式', lean: 'Lean 4' }"
                :aria-pressed="kind === key"
                @click="kind = String(key)"
              >
                {{ label }}
              </button>
              <input aria-label="自定义对象类型" required v-model="kind" placeholder="其他类型" />
            </div>
          </template>
        </template>
        <template v-if="mode === 'link' || mode === 'note'">
          <label
            >{{ mode === 'link' ? '来源' : '批注位置'
            }}<select v-if="!e" v-model="from">
              <option v-for="o in targets" :value="o.id">{{ o.name }}</option></select
            ><span v-else>{{ chosen?.name }}</span></label
          >
          <div v-if="mode === 'note' && chosen?.entity === 'object'" class="row">
            <label
              >起始行<input
                type="number"
                min="1"
                :required="!!e?.anchor || !!end"
                v-model="start"
                placeholder="整个对象"
            /></label>
            <label>结束行<input type="number" min="1" v-model="end" placeholder="同起始行" /></label>
          </div>
          <label v-if="e?.stale" class="update-anchor"
            ><input type="checkbox" v-model="reanchor" />将原摘录更新为当前行的内容</label
          >
          <div v-if="mode === 'note' && start" class="excerpt">
            {{
              chosen?.text
                ?.split(/\r?\n/)
                .slice(start - 1, end || start)
                .join('\n')
            }}
          </div>
        </template>
        <template v-if="mode === 'link'">
          <label>关系<input required v-model="relation" placeholder="例如 依赖、推广" /></label>
          <label>查找目标<input type="search" v-model="term" placeholder="搜索标题或正文" /></label>
          <label
            >指向<select v-model="to" required>
              <option disabled :value="undefined">选择层或对象</option>
              <optgroup label="层">
                <option v-for="l in queryLayers" :value="l.id">{{ l.name }} · #{{ l.id }}</option>
              </optgroup>
              <optgroup label="对象">
                <option v-for="o in matches" :value="o.id">
                  {{ layers.find((l) => l.id === o.layer_id)?.name }} / {{ o.name }} · #{{ o.id }}
                </option>
              </optgroup>
            </select></label
          >
        </template>
        <template v-else>
          <label
            >{{ mode === 'layer' ? '说明' : mode === 'note' ? '批注内容' : '正文' }}
            <textarea
              :autofocus="mode === 'note'"
              v-model="text"
              :required="mode !== 'layer'"
              :rows="mode === 'object' ? 8 : 4"
              :class="{ mono: kind === 'lean' || kind === 'latex' }"
              :placeholder="
                mode === 'layer'
                  ? '可选'
                  : kind === 'lean'
                    ? '输入 Lean 4 代码'
                    : kind === 'latex'
                      ? '直接输入 LaTeX，无需 $'
                      : '可用 $…$ 插入行内公式'
              "
            ></textarea>
          </label>
          <div v-if="kind === 'latex' && text" class="formula"><MathText :text display /></div>
          <label v-if="mode !== 'layer'">标签<input v-model="tags" placeholder="用逗号或空格分隔" /></label>
        </template>
        <span v-if="msg" role="alert">{{ msg }}</span>
      </div>
      <footer>
        <button class="secondary" type="button" @click="dialog?.close()">取消</button
        ><button class="primary" :disabled="busy">保存</button>
      </footer>
    </form>
  </dialog>
</template>
