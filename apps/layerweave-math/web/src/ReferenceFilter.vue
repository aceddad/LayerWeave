<script setup lang="ts">
import { computed, ref, onMounted } from 'vue'
import { SlidersHorizontal, X, Check, RotateCcw } from 'lucide-vue-next'
import { request, type RefDiagram, type RefQuery, type Direction, type Space, viewDirections } from './model'
const p = defineProps<{
  space: Space
  layer: number
  diagram: RefDiagram
  selected?: number
  base: RefDiagram
}>()
const emit = defineEmits<{ apply: [params: RefQuery]; close: [] }>()
const modal = ref<HTMLDialogElement>()
const focus = computed(() => p.diagram.nodes.find((n) => n.id === (p.selected || p.diagram.neighborhood)))
const mode = ref<Direction | 'all'>(p.diagram.neighborhood ? p.diagram.direction : 'all')
const depth = ref(p.diagram.depth)
const extra = ref<string[]>([])
const names = computed(() =>
  Array.from(
    new Set([
      ...p.base.available_relations,
      ...p.diagram.available_relations,
      ...(p.diagram.relations || []),
      ...extra.value,
    ]),
  ),
)
const chosen = ref<string[] | null>(p.diagram.relations?.slice() ?? null)
const error = ref('')
function toggle(name: string) {
  const result = new Set(chosen.value ?? names.value)
  if (result.has(name)) result.delete(name)
  else result.add(name)
  chosen.value = result.size === names.value.length ? null : Array.from(result)
}
function reset() {
  chosen.value = null
  mode.value = 'all'
  depth.value = 1
}
function apply() {
  const local = mode.value !== 'all' && focus.value
  emit('apply', {
    neighborhood: local ? focus.value?.id : undefined,
    direction: mode.value === 'all' ? 'both' : mode.value,
    depth: local ? depth.value : 1,
    relations: chosen.value ?? undefined,
  })
  modal.value?.close()
}
onMounted(async () => {
  modal.value?.showModal()
  if (!focus.value || p.diagram.custom) return
  try {
    const other = await request<Pick<RefDiagram, 'available_relations'>>(p.space, 'reference_diagram', {
      layer_id: p.layer,
      neighborhood: focus.value.id,
      depth: 3,
      compact: true,
      max_nodes: 1,
    })
    extra.value = other.available_relations
  } catch (e) {
    error.value = (e as Error).message
  }
})
</script>
<template>
  <Teleport to="body">
    <dialog ref="modal" class="query-dialog" aria-labelledby="query-title" @close="emit('close')">
      <form @submit.prevent="apply">
        <header class="modal-head">
          <SlidersHorizontal :size="18" class="orange" />
          <h1 id="query-title">筛选与展开</h1>
          <button class="icon" type="button" aria-label="关闭筛选" @click="modal?.close()">
            <X :size="18" />
          </button>
        </header>
        <div class="options">
          <fieldset>
            <legend>关系类型</legend>
            <div class="shortcuts">
              <button type="button" @click="chosen = null" :aria-pressed="!chosen">全部</button
              ><button type="button" @click="chosen = []">清空</button>
            </div>
            <div class="checks">
              <label v-for="name in names" :key="name"
                ><input
                  type="checkbox"
                  :checked="!chosen || chosen.includes(name)"
                  @change="toggle(name)"
                />{{ name }}</label
              >
            </div>
            <p v-if="!names.length">当前没有可筛选的关系</p>
            <p role="alert" v-if="error">{{ error }}</p>
          </fieldset>
          <fieldset>
            <legend>展开范围</legend>
            <p v-if="focus" class="focus-name">
              {{ focus.id > 0 ? '#' + focus.id : focus.symbol }} · {{ focus.title }}
            </p>
            <p v-else>先选中一张卡片，即可从它出发追踪引用。</p>
            <div v-if="focus" class="modes">
              <button type="button" :aria-pressed="mode === 'all'" @click="mode = 'all'">全图</button>
              <button
                v-for="(text, key) in viewDirections"
                :key="key"
                type="button"
                :aria-pressed="mode === key"
                @click="mode = key"
              >
                {{ text }}
              </button>
            </div>
          </fieldset>
          <fieldset v-if="focus && mode !== 'all'">
            <legend>展开层数</legend>
            <div class="modes steps">
              <button v-for="n in 3" :key="n" type="button" :aria-pressed="depth === n" @click="depth = n">
                {{ n }} 层
              </button>
            </div>
            <p>仅沿选中的关系展开，可以跨层。双向追踪会分别顺着和逆着箭头查找。</p>
          </fieldset>
        </div>
        <footer>
          <button type="button" class="reset" @click="reset"><RotateCcw :size="15" />重置</button>
          <button type="button" class="secondary" @click="modal?.close()">取消</button>
          <button class="primary" :disabled="chosen?.length === 0"><Check :size="16" />应用筛选</button>
        </footer>
      </form>
    </dialog>
  </Teleport>
</template>
<style scoped>
.query-dialog {
  width: min(520px, 95vw);
  font-size: 14px;
}
.options {
  padding: 20px 22px;
  display: grid;
  gap: 20px;
}
fieldset {
  position: relative;
  padding: 0;
  margin: 0;
  border: none;
  min-width: 0;
}
legend {
  padding: 0;
  margin-bottom: 10px;
  font-weight: 600;
}
.shortcuts {
  position: absolute;
  right: 0;
  top: -31px;
  display: flex;
  gap: 12px;
  font-size: 13px;
  color: var(--gray);
}
.shortcuts button:hover,
.shortcuts button[aria-pressed='true'],
.reset:hover {
  color: var(--orange);
}
.checks {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  column-gap: 10px;
  row-gap: 2px;
  max-height: 28dvh;
  overflow: auto;
}
label {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 6px 0;
  cursor: pointer;
  overflow-wrap: anywhere;
}
input {
  accent-color: var(--orange);
  width: 16px;
  height: 16px;
  margin: 0;
  flex: none;
}
p {
  color: var(--gray);
  font-size: 13px;
  overflow-wrap: anywhere;
}
p.focus-name {
  margin-bottom: 10px;
  color: var(--blue);
}
.modes {
  display: grid;
  grid-template-columns: 0.75fr 1.2fr 1.2fr 1fr;
  gap: 4px;
  padding: 4px;
  border-radius: 10px;
  background: var(--soft);
}
.modes button {
  border-radius: 7px;
  min-height: 32px;
  font-size: 13px;
}
.modes button[aria-pressed='true'] {
  background: white;
  box-shadow: 0 1px 4px #26314321;
  color: #b34216;
  font-weight: 600;
}
.steps {
  grid-template-columns: repeat(3, 1fr);
  margin-bottom: 10px;
}
.reset {
  margin-right: auto;
  color: var(--gray);
}
@media (max-width: 460px) {
  .modes:not(.steps) {
    grid-template-columns: repeat(2, 1fr);
  }
  .options,
  footer {
    padding-inline: 15px;
  }
}
</style>
