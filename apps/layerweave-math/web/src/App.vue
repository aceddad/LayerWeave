<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, nextTick } from 'vue'
import {
  Search,
  ChartNoAxesColumn,
  PanelsTopLeft,
  GitFork,
  BookText,
  ChevronRight,
  Star,
  MessageSquare,
  Plus,
  PanelLeft,
  PanelRight,
  BookOpen,
  Download,
  FolderPlus,
  FileText,
  Pencil,
  X,
  ChevronsUpDown,
  RefreshCw,
  Layers3,
  Maximize,
  Minimize,
} from 'lucide-vue-next'
import Board from './Board.vue'
import type { Aim, Detail } from './geometry'
import Tree from './Tree.vue'
import Surface from './Surface.vue'
import ObjectBlock from './ObjectBlock.vue'
import Inspector from './Inspector.vue'
import Editor from './Editor.vue'
import Finder from './Finder.vue'
import ResearchView from './ResearchView.vue'
import MathText from './MathText.vue'
import {
  spaceNames,
  request,
  getRoot,
  saveFile,
  type Index,
  type Page,
  type Space,
  type Entry,
  type Edit,
  type FinderMode,
} from './model'

const query = new URLSearchParams(location.search)
const board = ref<InstanceType<typeof Board>>()
const referenceView = ref(query.get('detail') === 'references' && !query.has('line'))
const canvas = ref(referenceView.value || query.get('canvas') === '1')
const initialLayer = Number(query.get('layer'))
const aim: Aim | undefined = query.has('item')
  ? { item_id: Number(query.get('item')), line: Number(query.get('line')) || undefined }
  : query.has('x') && query.has('y')
    ? {
        center_x: Number(query.get('x')),
        center_y: Number(query.get('y')),
        zoom: Number(query.get('zoom')) || 1,
      }
    : undefined
const detailParam = query.get('detail')
const initialAim =
  detailParam && ['overview', 'summary', 'detail', 'references'].includes(detailParam)
    ? {
        ...aim,
        detail: detailParam as Detail,
        layout: query.get('layout') || undefined,
        neighborhood: Number(query.get('neighborhood')) || undefined,
        direction:
          query.get('direction') === 'incoming'
            ? ('incoming' as const)
            : query.get('direction') === 'outgoing'
              ? ('outgoing' as const)
              : ('both' as const),
        depth: Number(query.get('depth')) || 1,
        max_nodes: Number(query.get('max_nodes')) || undefined,
        relations: query.has('relation') ? query.getAll('relation') : undefined,
      }
    : aim
const space = ref<Space>('main'),
  spaces = ref<Space[]>([])
const index = ref<Index>({ layers: [], annotation_count: 0 }),
  page = ref<Page>()
const stars = ref<number[]>([]),
  collapsed = ref<number[]>([])
const width = ref(innerWidth),
  left = ref(innerWidth >= 920),
  right = ref(!canvas.value && innerWidth >= 1130)
const inspector = ref<InstanceType<typeof Inspector>>()
const reportID = ref<number>()
const active = ref<Entry>(),
  sheet = ref<HTMLElement>(),
  finder = ref<FinderMode>(),
  term = ref(''),
  edit = ref<Edit>()
const toast = ref(''),
  error = ref(''),
  loading = ref(true),
  connected = ref(true)
const reader = ref(false),
  prevPanels = ref<boolean[]>([])
const layers = computed(() => index.value.layers)
const current = computed(() => page.value?.layer.id)
const children = computed(() => layers.value.filter((l) => l.parent_id === current.value))
const tags = computed(() => [...new Set(page.value?.objects.flatMap((o) => o.tags))])
const crumbs = computed(() => {
  const a = []
  let id = current.value
  for (let k = 0; k < layers.value.length; k++) {
    const l = layers.value.find((x) => x.id === id)
    if (!l) break
    a.unshift(l)
    id = l.parent_id || undefined
  }
  return a
})
const key = (what: string) => 'lw-math:' + space.value + ':' + what
let timer: number,
  toastTimer: number,
  loadID = 0
function flash(msg: string) {
  toast.value = msg
  clearTimeout(toastTimer)
  toastTimer = window.setTimeout(() => (toast.value = ''), 2800)
}
function report(e: unknown) {
  flash((e as Error).message)
}
function toggle(id: number, ids: number[]) {
  return ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]
}
function star(id: number) {
  stars.value = toggle(id, stars.value)
  localStorage.setItem(key('stars'), JSON.stringify(stars.value))
}
function showFinder(mode: FinderMode, query = '') {
  term.value = query
  finder.value = mode
}
function toggleLeft() {
  if (width.value < 920) right.value = false
  left.value = !left.value
}
function toggleRight() {
  if (width.value < 920) left.value = false
  right.value = !right.value
}
function size() {
  if (width.value >= 1130 !== innerWidth >= 1130) right.value = !canvas.value && innerWidth >= 1130
  if (width.value >= 920 !== innerWidth >= 920) left.value = innerWidth >= 920
  width.value = innerWidth
}
function viewMode(value: boolean, refs = false) {
  if (canvas.value === value && referenceView.value === refs) return
  referenceView.value = refs
  canvas.value = value
  if (!reader.value) right.value = !value && width.value >= 1130
  history.replaceState(
    null,
    '',
    location.pathname + (refs ? '?canvas=1&detail=references' : value ? '?canvas=1' : ''),
  )
}
async function openText(id: number, line?: number) {
  viewMode(false)
  await nextTick()
  await jump(id)
  if (line) document.getElementById('i' + id + 'L' + line)?.scrollIntoView({ block: 'center' })
}
function reading() {
  if (reader.value) {
    ;[left.value, right.value] = prevPanels.value
  } else {
    prevPanels.value = [left.value, right.value]
    left.value = right.value = false
  }
  reader.value = !reader.value
}
async function openBook(s: Space, first?: number) {
  loading.value = true
  space.value = s
  index.value = { layers: [], annotation_count: 0 }
  page.value = undefined
  stars.value = JSON.parse(localStorage.getItem(key('stars')) || '[]')
  localStorage.setItem('lw-math:last', s)
  await refresh(first || Number(localStorage.getItem(key('layer'))))
  collapsed.value = layers.value
    .filter((l) => !l.parent_id && !crumbs.value.some((c) => c.id === l.id))
    .slice(1)
    .map((l) => l.id)
}
async function init() {
  try {
    const opts = await request<{ spaces: Space[] }>('main', 'spaces')
    spaces.value = opts.spaces
    const last = (query.get('space') || localStorage.getItem('lw-math:last')) as Space
    await openBook(
      opts.spaces.includes(last) ? last : opts.spaces.includes('sample') ? 'sample' : 'main',
      initialLayer,
    )
    if (query.get('compare') === '1') reportID.value = 0
  } catch (e) {
    loading.value = false
    connected.value = false
    error.value = '无法连接本地服务，请检查是否已启动。'
  }
}
async function refresh(id = current.value, quiet = false) {
  const token = ++loadID,
    s = space.value
  try {
    const idx = await request<Index>(s, 'outline')
    if (!idx.layers.some((l) => l.id === id))
      id = (idx.layers.find((l) => l.object_count > 0) || idx.layers[0])?.id
    const data = id ? await request<Page>(s, 'show', { layer_id: id }) : undefined
    if (token !== loadID) return
    const moved = current.value !== id
    index.value = idx
    page.value = data
    connected.value = true
    error.value = ''
    if (id) localStorage.setItem(key('layer'), String(id))
    document.title = (data?.layer.name || spaceNames[s]) + ' · LayerWeave Math'
    if (moved) {
      active.value = undefined
      collapsed.value = collapsed.value.filter((i) => !crumbs.value.some((l) => l.id === i))
      await nextTick()
      if (sheet.value) sheet.value.scrollTop = 0
    } else active.value = data?.notes.find((n) => n.id === active.value?.id)
  } catch (e) {
    if (token === loadID) {
      connected.value = false
      if (!quiet) error.value = (e as Error).message
    }
  } finally {
    if (token === loadID) loading.value = false
  }
}
function select(id: number) {
  if (width.value < 920) left.value = false
  if (width.value < 1130) right.value = false
  if (id === current.value) sheet.value?.scrollTo({ top: 0 })
  else refresh(id)
}
async function sync() {
  if (document.hidden || edit.value || loading.value || !spaces.value.length) return
  const s = space.value,
    token = loadID
  try {
    const c = await request<{ cursor: number }>(s, 'cursor')
    if (token !== loadID) return
    connected.value = true
    if ((page.value && c.cursor !== page.value.cursor) || (!page.value && c.cursor > 2) || error.value)
      await refresh(current.value, true)
  } catch {
    connected.value = false
  }
}
function reveal(id: number) {
  if (board.value) {
    try {
      board.value.focus(id)
    } catch (e) {
      report(e)
    }
    return
  }
  const el = document.getElementById('i' + id)
  el?.scrollIntoView({ block: 'center' })
  if (el && !matchMedia('(prefers-reduced-motion: reduce)').matches)
    el.animate([{ backgroundColor: '#ffead2' }, { backgroundColor: 'transparent' }], { duration: 1300 })
}
function locate(n: Entry) {
  active.value = n
  const id = 'i' + n.target_id + (n.anchor && !n.stale ? 'L' + n.anchor.line_start : '')
  if (board.value) {
    try {
      board.value.focus(n.target_id, n.stale ? undefined : n.anchor?.line_start)
    } catch (e) {
      report(e)
    }
  } else if (n.target_id === current.value) sheet.value?.scrollTo({ top: 0 })
  else document.getElementById(id)?.scrollIntoView({ block: 'center' })
  if (width.value < 1130) right.value = false
}
async function openNote(id: number) {
  if (!page.value) return
  const n = page.value.notes.find((t) => t.id === id)
  if (!n) return
  const root = getRoot(page.value.notes, n)
  active.value = root
  if (width.value < 920) left.value = false
  right.value = true
  await nextTick()
  await inspector.value?.reveal(n)
}
async function jump(id: number) {
  reportID.value = undefined
  finder.value = undefined
  if (width.value < 920) left.value = false
  if (width.value < 1130) right.value = false
  try {
    let item = await request<Entry>(space.value, 'read_item', { item_id: id })
    let noteID: number | undefined
    while (item.kind === 'annotation') {
      noteID ??= item.id
      item = await request<Entry>(space.value, 'read_item', { item_id: item.target_id })
    }
    const lid = item.layer_id ?? item.id
    if (lid !== current.value) await refresh(lid)
    await nextTick()
    if (noteID) {
      const n = page.value?.notes.find((n) => n.id === noteID)
      if (n && page.value) locate(getRoot(page.value.notes, n))
      await openNote(noteID)
    } else if (item.entity === 'object') reveal(item.id)
    else sheet.value?.scrollTo({ top: 0 })
  } catch (e) {
    report(e)
  }
}
async function saved(item: Entry) {
  const mode = edit.value?.mode
  edit.value = undefined
  const id = mode === 'layer' ? item.id : item.layer_id || current.value
  await refresh(id)
  if (width.value < 920) left.value = false
  await nextTick()
  if (mode === 'note') await openNote(item.id)
  if (mode === 'object') {
    if (board.value) board.value.fit()
    else reveal(item.id)
  }
  flash('已保存到' + spaceNames[space.value])
}
async function download() {
  if (!page.value) return
  try {
    const result = await request<{ source: string }>(space.value, 'lean_source', { layer_id: current.value })
    saveFile(result.source, page.value.layer.name + '.lean')
    flash('已导出当前层的 Lean 代码')
  } catch (e) {
    report(e)
  }
}
function keys(e: KeyboardEvent) {
  if (e.isComposing || edit.value || finder.value || document.querySelector('dialog[open]')) return
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    showFinder('all')
  }
  if (e.key === 'Escape') {
    if (reader.value) reading()
    if (width.value < 1130) right.value = false
    if (width.value < 920) left.value = false
  }
}
onMounted(() => {
  init()
  timer = window.setInterval(sync, 3500)
  window.addEventListener('keydown', keys)
  window.addEventListener('resize', size)
})
onUnmounted(() => {
  clearInterval(timer)
  window.removeEventListener('keydown', keys)
  window.removeEventListener('resize', size)
})
</script>
<template>
  <div class="app" :class="{ left, right: right && page, reading: reader }">
    <button
      v-if="(left && width < 920) || (right && width < 1130 && page)"
      class="scrim"
      aria-label="关闭面板"
      @click="width < 920 && left ? (left = false) : (right = false)"
    ></button>
    <aside class="sidebar" v-if="left">
      <div class="brand">
        <img src="/mark.svg" alt="" width="32" height="32" /><strong>LayerWeave</strong><span>Math</span
        ><button class="icon sidebar-close" aria-label="关闭目录" @click="toggleLeft">
          <X :size="18" />
        </button>
      </div>
      <div class="shortcuts">
        <button class="search-trigger" @click="showFinder('all')">
          <Search :size="16" />搜索工作簿<kbd>Ctrl K</kbd>
        </button>
        <button @click="showFinder('stars')"><Star :size="17" />我的收藏</button>
        <button @click="showFinder('notes')">
          <MessageSquare :size="16" />全部批注<span class="counter">{{ index.annotation_count }}</span>
        </button>
        <button @click="reportID = 0"><ChartNoAxesColumn :size="17" />研究统计</button>
      </div>
      <nav aria-label="工作簿目录">
        <div class="tree-title">
          工作簿目录<button class="icon" aria-label="新建层" title="新建层" @click="edit = { mode: 'layer' }">
            <Plus :size="17" />
          </button>
        </div>
        <Tree
          :layers
          :active="current"
          :parent="null"
          :collapsed
          @toggle="collapsed = toggle($event, collapsed)"
          @select="select"
        />
        <button v-if="!layers.length && !loading" class="add-child" @click="edit = { mode: 'layer' }">
          <Plus :size="15" />新建第一层
        </button>
      </nav>
      <Surface />
      <div class="book-area">
        <label class="book-select">
          <span class="book-icon"><BookOpen :size="19" /></span>
          <span
            >{{ spaceNames[space]
            }}<small
              ><i :class="{ offline: !connected }"></i>{{ connected ? '本地工作簿' : '连接中断' }}</small
            ></span
          ><ChevronsUpDown :size="16" />
          <select
            aria-label="切换工作簿"
            :value="space"
            @change="openBook(($event.target as HTMLSelectElement).value as Space)"
          >
            <option v-for="s in spaces" :value="s">{{ spaceNames[s] }}</option>
          </select>
        </label>
      </div>
    </aside>
    <header class="toolbar">
      <button class="icon" v-if="!reader" aria-label="切换目录" title="切换目录" @click="toggleLeft">
        <PanelLeft :size="18" />
      </button>
      <button class="icon" v-if="!left" title="搜索工作簿" aria-label="搜索工作簿" @click="showFinder('all')">
        <Search :size="17" />
      </button>
      <div class="trail">
        <template v-for="(l, i) in crumbs" :key="l.id">
          <ChevronRight v-if="i" :size="13" /><button @click="select(l.id)" class="ellipsis">
            {{ l.name }}
          </button> </template
        ><span v-if="!crumbs.length">{{ spaceNames[space] }}</span>
      </div>
      <div v-if="page" class="view-switch" role="group" aria-label="切换视图">
        <button aria-label="阅读" title="阅读" :aria-pressed="!canvas" @click="viewMode(false)">
          <BookText :size="16" /><span>阅读</span>
        </button>
        <button
          aria-label="无限画布"
          title="无限画布"
          :aria-pressed="canvas && !referenceView"
          @click="viewMode(true)"
        >
          <PanelsTopLeft :size="16" /><span>画布</span>
        </button>
        <button
          aria-label="引用图"
          title="引用图"
          :aria-pressed="referenceView"
          @click="viewMode(true, true)"
        >
          <GitFork :size="16" /><span>引用图</span>
        </button>
      </div>
      <button
        class="icon focus-btn"
        :title="reader ? '退出专注阅读' : '专注阅读'"
        aria-label="专注阅读"
        @click="reading"
      >
        <component :is="reader ? Minimize : Maximize" :size="16" />
      </button>
      <button
        class="export"
        title="导出 Lean 源文件"
        aria-label="导出 Lean"
        v-if="page?.objects.some((o) => o.kind === 'lean')"
        @click="download"
      >
        <Download :size="16" /><span>导出 Lean</span>
      </button>
      <button class="primary" v-if="page" @click="edit = { mode: 'object' }">
        <Plus :size="17" />添加对象
      </button>
      <button
        class="icon open-right"
        v-if="page && !reader"
        aria-label="切换批注与关联"
        title="批注与关联"
        @click="toggleRight"
      >
        <PanelRight :size="18" />
      </button>
    </header>
    <main ref="sheet">
      <div class="center-state" v-if="error">
        <p>{{ error }}</p>
        <button class="secondary" @click="init"><RefreshCw :size="16" />重新连接</button>
      </div>
      <div class="center-state" v-else-if="loading">正在打开工作簿…</div>
      <Board
        v-else-if="page && canvas"
        :key="space + '-' + page.layer.id + (referenceView ? '-refs' : '')"
        ref="board"
        :page
        :space
        :aim="
          initialLayer === page.layer.id &&
          query.get('space') === space &&
          referenceView === (initialAim?.detail === 'references')
            ? initialAim
            : referenceView
              ? { detail: 'references' }
              : undefined
        "
        @read="openText"
        @open="openNote"
        @message="flash"
        @changed="refresh()"
      />
      <article class="sheet" v-else-if="page">
        <div class="title-row">
          <h1>{{ page.layer.name }}</h1>
          <button
            class="icon favorite"
            :aria-pressed="stars.includes(page.layer.id)"
            title="收藏此层"
            aria-label="收藏此层"
            @click="star(page.layer.id)"
          >
            <Star :size="20" />
          </button>
          <div class="tools">
            <button
              class="icon"
              aria-label="新建子层"
              title="新建子层"
              @click="edit = { mode: 'layer', parent: page.layer.id }"
            >
              <FolderPlus :size="18" />
            </button>
            <button
              class="icon"
              aria-label="编辑层"
              title="编辑层"
              @click="edit = { mode: 'layer', entry: page.layer }"
            >
              <Pencil :size="16" />
            </button>
          </div>
        </div>
        <div class="meta">
          <button
            v-for="(tag, i) in tags"
            class="tag"
            :class="['apricot', 'mint', 'blue-tag'][i % 3]"
            @click="showFinder('all', tag)"
          >
            {{ tag }}
          </button>
          <span class="object-total"><Layers3 :size="14" />{{ page.objects.length }} 个对象</span>
        </div>
        <p class="prose description" v-if="page.layer.description">
          <MathText :text="page.layer.description" />
        </p>
        <div class="sub-layers" v-if="children.length">
          <button v-for="ch in children" @click="select(ch.id)">
            <FileText :size="17" />{{ ch.name }}<ChevronRight :size="15" />
          </button>
        </div>
        <ObjectBlock
          v-for="o in page.objects"
          :key="o.id"
          :item="o"
          :notes="page.notes.filter((n) => n.target_id === o.id)"
          :focus="active"
          @verify="reportID = o.id"
          @edit="edit = { mode: 'object', entry: o }"
          @note="(line) => (edit = { mode: 'note', target: o, line })"
          @open="openNote"
          @error="flash"
        />
        <button class="append" @click="edit = { mode: 'object' }"><Plus :size="16" />添加对象</button>
      </article>
      <div class="center-state" v-else>
        <img src="/mark.svg" width="52" alt="" />
        <h1>{{ spaceNames[space] }}</h1>
        <p>建立一个层，开始记录题目、想法和证明。</p>
        <button class="primary" @click="edit = { mode: 'layer' }"><Plus :size="17" />新建第一层</button>
      </div>
    </main>
    <Inspector
      v-if="page"
      v-show="right"
      ref="inspector"
      :key="space + '-' + page.layer.id"
      :page
      :space
      :active
      @edit="edit = $event"
      @jump="jump"
      @focus="locate"
      @changed="refresh()"
      @close="right = false"
      @error="flash"
    />
    <Editor v-if="edit" :spec="edit" :layers :page :space @close="edit = undefined" @saved="saved" />
    <ResearchView
      v-if="reportID !== undefined"
      :layer="page?.layer"
      :space
      :target="reportID"
      @jump="jump"
      @close="reportID = undefined"
    />
    <Finder
      v-if="finder"
      :space
      :mode="finder"
      :initial="term"
      :layers
      :stars
      @close="finder = undefined"
      @jump="jump"
    />
    <div v-if="toast" role="status" class="toast">{{ toast }}</div>
  </div>
</template>
