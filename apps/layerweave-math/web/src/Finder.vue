<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { Search as SearchIcon, X, FileText, MessageSquare, Layers3, ArrowUpRight } from 'lucide-vue-next'
import { request, kindNames, type Space, type SearchResult, type Layer, type FinderMode } from './model'
const p = defineProps<{ space: Space; layers: Layer[]; stars: number[]; mode: FinderMode; initial: string }>()
const emit = defineEmits<{ close: []; jump: [id: number] }>()
const dialog = ref<HTMLDialogElement>()
const term = ref(p.initial),
  status = ref(''),
  result = ref<SearchResult>(),
  err = ref(''),
  loading = ref(false)
const layers = computed(() =>
  p.layers.filter(
    (l) =>
      p.mode !== 'notes' &&
      (p.mode === 'all' || p.stars.includes(l.id)) &&
      l.name.toLowerCase().includes(term.value.toLowerCase()),
  ),
)
let token = 0
async function fetchPage(offset = 0) {
  if (p.mode === 'stars') return
  const id = ++token
  loading.value = true
  err.value = ''
  try {
    const r = await request<SearchResult>(p.space, 'search', {
      query: term.value,
      offset,
      ...(p.mode === 'notes' ? { kind: 'annotation' } : {}),
      ...(
        { open: { resolved: false }, closed: { resolved: true }, stale: { stale: true } } as Record<
          string,
          object
        >
      )[status.value],
    })
    if (id === token)
      result.value = { ...r, items: offset ? [...(result.value?.items || []), ...r.items] : r.items }
  } catch (e) {
    err.value = (e as Error).message
  } finally {
    if (id === token) loading.value = false
  }
}
watch([term, status], () => fetchPage())
onMounted(() => {
  dialog.value?.showModal()
  fetchPage()
})
</script>
<template>
  <dialog class="finder" aria-labelledby="find-title" ref="dialog" @close="emit('close')">
    <div class="modal-head">
      <h1 id="find-title">{{ { all: '搜索工作簿', notes: '全部批注', stars: '我的收藏' }[mode] }}</h1>
      <button class="icon" aria-label="关闭" @click="dialog?.close()"><X :size="18" /></button>
    </div>
    <search>
      <SearchIcon :size="18" /><input
        type="search"
        autofocus
        v-model="term"
        aria-label="搜索"
        :placeholder="mode === 'stars' ? '搜索收藏的层' : '输入关键词、标签或声明名'"
      />
      <select v-if="mode === 'notes'" v-model="status" aria-label="状态">
        <option value="">全部</option>
        <option value="open">未解决</option>
        <option value="closed">已解决</option>
        <option value="stale">需复核</option>
      </select>
    </search>
    <div class="results">
      <button v-for="l in layers" @click="emit('jump', l.id)">
        <Layers3 :size="17" /><span>{{ l.name }}</span
        ><ArrowUpRight :size="16" />
      </button>
      <button v-for="o in result?.items" @click="emit('jump', o.id)">
        <component :is="o.kind === 'annotation' ? MessageSquare : FileText" :size="17" />
        <span
          >{{ o.name
          }}<small
            >{{
              o.kind === 'annotation'
                ? o.stale
                  ? '需复核'
                  : o.resolved
                    ? '已解决'
                    : '未解决'
                : kindNames[o.kind] || o.kind
            }}
            · #{{ o.id }}</small
          ><span class="ellipsis">{{ o.preview }}</span></span
        ><ArrowUpRight :size="16" />
      </button>
      <div class="empty" v-if="err">{{ err }}</div>
      <p class="empty" v-else-if="!loading && !layers.length && !result?.items.length">
        {{ mode === 'stars' ? '点击题目旁的星标来收藏' : '没有匹配的内容' }}
      </p>
      <button v-if="result?.next_offset" :disabled="loading" @click="fetchPage(result.next_offset)">
        加载更多
      </button>
    </div>
  </dialog>
</template>
