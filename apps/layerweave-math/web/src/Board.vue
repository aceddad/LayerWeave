<script setup lang="ts">
import { computed, ref, nextTick, onMounted, onBeforeUnmount, watch } from 'vue'
import {
  BookOpen,
  Braces,
  ArrowUpRight,
  CodeXml,
  AlignLeft,
  Sigma,
  MessageSquare,
  GripHorizontal,
  Folder,
  Minus,
  Plus,
  Scan,
  Hand,
  MousePointer2,
  LayoutGrid,
  GitFork,
  List,
  Network,
  Waypoints,
  SlidersHorizontal,
  Undo2,
  Camera as CameraIcon,
  Link as Chain,
  LocateFixed,
  Crosshair,
  Move,
  Check,
  X,
} from 'lucide-vue-next'
import {
  request,
  copy,
  verificationNames,
  type Page,
  type RefDiagram,
  type RefLayout,
  type RefEdge,
  type RefQuery,
  viewDirections,
  type Space,
} from './model'
import {
  type Camera,
  type XY,
  type Rect,
  type Card,
  type Aim,
  type Detail,
  denseGrid,
  contents,
  place,
  route,
  zoomLimit,
  center,
  bounds,
} from './geometry'
import MathText from './MathText.vue'
import ReferenceMap from './ReferenceMap.vue'
import ReferenceEditor from './ReferenceEditor.vue'
import LinkNoteDialog from './LinkNoteDialog.vue'
import ReferenceFilter from './ReferenceFilter.vue'
import { tokenize } from './lean'
import './board.css'
const p = defineProps<{ page: Page; space: Space; print?: boolean; aim?: Aim }>()
const emit = defineEmits<{
  read: [id: number, line?: number]
  open: [id: number]
  message: [msg: string]
  changed: []
}>()
const stage = ref<HTMLElement>(),
  ready = ref(false),
  positionBox = ref<HTMLDialogElement>()
const measured = ref<Record<number, { w: number; h: number }>>({})
const override = ref({ ...p.page.layout }),
  revision = ref(p.page.revision)
const selected = ref<number>(),
  lineNo = ref<number>(),
  hand = ref(false),
  dragging = ref(false),
  saving = ref(false),
  capturing = ref(false)
const view = ref({ w: 1, h: 1 }),
  cam = ref<Camera>({ x: 0, y: 0, zoom: 1 }),
  coords = ref<XY>({ x: 0, y: 0 })
const input = ref(''),
  live = ref(''),
  frameError = ref('')
const scene = computed(() => contents(p.page))
const levels = { overview: '总览', summary: '摘要', detail: '全文' }
const preferred = computed<Detail>(() => {
  const count = scene.value.cards.length
  const lineCount = p.page.objects.reduce((n, o) => n + o.text.split('\n').length, 0)
  if (count >= 12 || (lineCount > 150 && count > 5)) return 'overview'
  if (lineCount > 55 || count > 8) return 'summary'
  return 'detail'
})
const tier = ref<Detail>(
  p.aim?.line
    ? 'detail'
    : p.aim?.detail && p.aim.detail !== 'auto'
      ? p.aim.detail
      : p.aim?.item_id
        ? 'detail'
        : preferred.value,
)
const referenceMode = computed(() => tier.value === 'references')
const editingRefs = ref(false)
const trace = ref('')
const viewingEdge = ref<RefEdge>()
const inspecting = ref<number>()
const filtering = ref(false)
function noteSaved() {
  emit('message', '关系说明已保存')
  emit('changed')
}
const refCaption = computed(() => {
  if (trace.value && !inspecting.value) return trace.value
  const n = diagram.value.nodes.find((n) => n.id === (inspecting.value || selected.value))
  if (!n) return ''
  const edges = diagram.value.edges
  return (
    (n.id > 0 ? '#' + n.id : n.symbol) +
    '  ' +
    n.title +
    (n.layer_name ? ' · ' + n.layer_name : '') +
    (n.distance ? ' · 第 ' + n.distance + ' 层' : '') +
    ' · 图内引用 ' +
    edges.filter((e) => e.source === n.id).length +
    ' 项 · 被引用 ' +
    edges.filter((e) => e.target === n.id).length +
    ' 次'
  )
})
const projected = ref<RefDiagram>()
const diagram = computed(() => projected.value || p.page.references)
const directions = [
  { id: 'down', label: '纵向', icon: Network },
  { id: 'right', label: '横向', icon: GitFork },
  { id: 'list', label: '列表', icon: List },
] as const
let generation = 0
function currentQuery(): RefQuery {
  const d = diagram.value
  return {
    neighborhood: d.neighborhood || undefined,
    relations: d.relations ?? undefined,
    direction: d.direction,
    depth: d.depth,
    max_nodes: d.max_nodes || undefined,
  }
}
async function arrange(layout: RefLayout, query: RefQuery = currentQuery(), initial = false) {
  const ticket = ++generation
  try {
    const result =
      layout === p.page.references.layout && !query.neighborhood && !query.relations && !query.max_nodes
        ? undefined
        : await request<RefDiagram & { cursor: number }>(p.space, 'reference_diagram', {
            layer_id: p.page.layer.id,
            layout,
            ...query,
          })
    if (!alive || ticket !== generation) return
    if (result && result.cursor !== p.page.cursor) {
      emit('changed')
      return
    }
    projected.value = result
    inspecting.value = undefined
    if (result?.fallback) emit('message', result.fallback)
    const keep = selected.value && nodes.value[selected.value] ? selected.value : 0
    if (!initial) {
      select(query.neighborhood || keep)
      fitNow()
    } else if (selected.value && !keep) select(query.neighborhood || 0)
  } catch (e) {
    if (ticket !== generation) return
    emit('message', (e as Error).message)
    if (initial) {
      projected.value = undefined
      select(0)
      fitNow()
    }
  }
}
function nearby() {
  if (selected.value)
    void arrange(diagram.value.layout, {
      neighborhood: selected.value,
      relations: diagram.value.relations ?? undefined,
    })
}
function applyFilter(query: RefQuery) {
  void arrange(diagram.value.layout, query)
}
function showMore() {
  void arrange(diagram.value.layout, {
    ...currentQuery(),
    max_nodes: Math.min(800, (diagram.value.max_nodes || 80) * 2),
  })
}
function openRef(id: number) {
  const entry = scene.value.cards.find((c) => c.id === id)
  if (entry) go(entry)
  else if (id > 0) emit('read', id)
}
function savedRefs() {
  editingRefs.value = false
  selected.value = undefined
  emit('changed')
  emit('message', '引用图已更新')
}
const compact = computed(() => tier.value !== 'detail')
const summaries = computed(() =>
  Object.fromEntries(
    scene.value.cards.map((c) => {
      const text = c.entry?.text || c.entry?.description || ''
      const lines = text.split(/\r?\n/)
      const decl = lines.filter((l) =>
        /^\s*(?:private\s+|noncomputable\s+)?(?:theorem|lemma|def|structure|inductive|class|instance)\b/.test(
          l,
        ),
      )
      const pending = p.page.notes.filter((n) => n.target_id === c.id && !n.resolved).length
      const refs = scene.value.wires.filter((w) => w.from === c.id || w.to === c.id).length
      const anchor = p.page.notes.find((n) => n.target_id === c.id && n.anchor && !n.stale)?.anchor
      const landmark = anchor?.line_start || Number(c.entry?.metadata?.line)
      const anchorLine =
        Number.isInteger(landmark) && lines[landmark - 1] ? 'L' + landmark + '  ' + lines[landmark - 1] : ''
      const excerpt =
        c.kind === 'lean'
          ? anchorLine ||
            decl.find((x) => x.trimStart().startsWith('theorem ')) ||
            decl[0] ||
            lines.find((l) => l.trim() && !l.startsWith('import ')) ||
            lines[0]
          : text
      const state = c.entry?.verification
      return [
        c.id,
        {
          excerpt: excerpt.slice(0, 165),
          lines: lines.length - (lines.length > 1 && lines.at(-1) === '' ? 1 : 0),
          refs,
          pending,
          label: state ? verificationNames[state] : c.tag || c.title,
          state,
        },
      ]
    }),
  ),
)
const code = computed(() =>
  Object.fromEntries(
    p.page.objects
      .filter((o) => o.kind === 'lean')
      .map((o) => [o.id, o.text.split(/\r\n?|\n/).map(tokenize)]),
  ),
)
const nodes = computed<Record<number, Rect>>(() =>
  tier.value === 'references'
    ? Object.fromEntries(diagram.value.nodes.map((n) => [n.id, n]))
    : tier.value === 'detail'
      ? place(scene.value.columns, measured.value, override.value)
      : denseGrid(scene.value.cards, tier.value, override.value),
)
const world = computed(() =>
  referenceMode.value
    ? { x: 0, y: 0, w: diagram.value.width, h: diagram.value.height }
    : bounds(Object.values(nodes.value)),
)
const chosen = computed(() => scene.value.cards.find((c) => c.id === selected.value))
const wires = computed(() =>
  scene.value.wires
    .filter((w) => !compact.value || w.from === selected.value || w.to === selected.value)
    .filter((w) => w.to !== w.from && nodes.value[w.from] && nodes.value[w.to])
    .map((w) => route(nodes.value[w.from], nodes.value[w.to], w)),
)
const transform = computed(() => {
  const { x, y, zoom } = cam.value
  return { left: view.value.w / 2 - x * zoom, top: view.value.h / 2 - y * zoom, zoom }
})
const paper = computed(() => {
  const { left, top, zoom } = transform.value
  const size = 22 * zoom * Math.pow(2, -Math.round(Math.log2(zoom)))
  return {
    backgroundSize: size + 'px ' + size + 'px',
    backgroundPosition: (left % size) + 'px ' + (top % size) + 'px',
  }
})
const rootStyle = computed(() => {
  const { left, top, zoom } = transform.value
  return { transform: 'translate(' + left + 'px,' + top + 'px) scale(' + zoom + ')' }
})
const mini = computed(() => {
  const { x, y, zoom } = cam.value
  const w = view.value.w / zoom,
    h = view.value.h / zoom
  const box = { x: x - w / 2, y: y - h / 2, w, h }
  const r = bounds([world.value, box])
  const scale = Math.min(146 / r.w, 88 / r.h)
  return { scale, cx: 79 - (r.x + r.w / 2) * scale, cy: 50 - (r.y + r.h / 2) * scale, box }
})
function mapRect(r: Rect) {
  const m = mini.value
  return { x: m.cx + r.x * m.scale, y: m.cy + r.y * m.scale, width: r.w * m.scale, height: r.h * m.scale }
}
function fromMap(e: MouseEvent) {
  const r = (e.currentTarget as Element).getBoundingClientRect(),
    m = mini.value
  cam.value = {
    ...cam.value,
    x: (((e.clientX - r.left) * 158) / r.width - m.cx) / m.scale,
    y: (((e.clientY - r.top) * 100) / r.height - m.cy) / m.scale,
  }
}
const key =
  (referenceMode.value ? 'lw-ref-v2:' : 'lw-board-v4:') +
  p.space +
  ':' +
  p.page.layer.id +
  (innerWidth < 735 ? ':narrow' : '')
const limit = (n: number) => Math.min(1e7, Math.max(-1e7, n))
function local(e: MouseEvent) {
  const r = stage.value!.getBoundingClientRect()
  return { x: e.clientX - r.left - view.value.w / 2, y: e.clientY - r.top - view.value.h / 2 }
}
function scale(z: number, at: XY = { x: 0, y: 0 }) {
  const { x, y, zoom } = cam.value
  const next = zoomLimit(z),
    f = 1 / zoom - 1 / next
  if (!referenceMode.value && !switching && preferred.value !== 'detail') {
    const point = { x: x + at.x / zoom, y: y + at.y / zoom }
    const nearest = scene.value.cards.reduce((best, c) => {
      const dist = (id: number) => {
        const m = center(nodes.value[id])
        return Math.hypot(m.x - point.x, m.y - point.y)
      }
      return dist(c.id) < dist(best.id) ? c : best
    })
    const id = at.x || at.y ? nearest.id : selected.value || nearest.id
    if (next > zoom && next > 1.25 && tier.value !== 'detail') {
      void mode(tier.value === 'overview' ? 'summary' : 'detail', id)
      return
    }
    if (next < zoom && next < 0.48 && tier.value !== 'overview') {
      void mode(tier.value === 'detail' ? 'summary' : 'overview', tier.value === 'detail' ? id : undefined)
      return
    }
  }
  cam.value = { x: limit(x + at.x * f), y: limit(y + at.y * f), zoom: next }
}
function wheel(e: WheelEvent) {
  if (dragging.value) return
  const t = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1)
  scale(
    cam.value.zoom * Math.exp(-Math.sign(t) * Math.min(0.45, Math.abs(t) * (e.ctrlKey ? 0.012 : 0.0016))),
    local(e),
  )
}
function fitNow() {
  const r = world.value,
    { w, h } = view.value
  const z = zoomLimit(
    Math.min(
      p.print ? 1.6 : 1.16,
      (w - (p.print ? 90 : 56)) / r.w,
      Math.max(
        100,
        h -
          (p.print
            ? 90
            : referenceMode.value
              ? (w <= 1040 ? 226 : 158) + (diagram.value.neighborhood || diagram.value.truncated ? 76 : 0)
              : 158),
      ) / r.h,
    ),
  )
  cam.value = { ...center(r), zoom: z }
}
function focusNow(id: number, line?: number, z?: number) {
  const r = nodes.value[id]
  if (!r) {
    if (id === p.page.layer.id && line == null) {
      fit()
      return
    }
    throw Error('当前画布没有 #' + id)
  }
  if (referenceMode.value && line == null) {
    const list = diagram.value.layout === 'list'
    const width = list ? diagram.value.width : r.w
    cam.value = {
      x: list ? width / 2 : r.x + r.w / 2,
      y: r.y + r.h / 2,
      zoom: zoomLimit(z ?? Math.min(1.35, (view.value.w - 44) / width)),
    }
    select(id)
    return
  }
  let y = r.y + r.h / 2
  if (line != null) {
    const el = stage.value?.querySelector<HTMLElement>('[data-card="' + id + '"] [data-line="' + line + '"]')
    if (!el) throw Error('找不到指定的 Lean 行')
    y = r.y + el.offsetTop + el.offsetHeight / 2
  }
  const { w, h } = view.value
  const zoom = zoomLimit(
    z ?? Math.min(line ? 2.4 : 1.8, (w - 56) / r.w, line ? 4 : Math.max(h - (p.print ? 84 : 156), 150) / r.h),
  )
  cam.value = { x: r.x + r.w / 2, y, zoom }
  selected.value = id
  lineNo.value = line
}
let switching = false
async function mode(value: Detail, id?: number, line?: number, z?: number) {
  if (switching) return
  switching = true
  try {
    tier.value = value
    lineNo.value = undefined
    await settle()
    if (id && nodes.value[id]) {
      if (value === 'detail')
        focusNow(
          id,
          line,
          z ?? (line ? undefined : Math.min(1.1, Math.max(0.45, (view.value.w - 68) / nodes.value[id].w))),
        )
      else {
        select(id)
        cam.value = {
          ...center(nodes.value[id]),
          zoom: Math.min(1.04, (view.value.w - 60) / nodes.value[id].w),
        }
      }
    } else fitNow()
  } catch (e) {
    emit('message', (e as Error).message)
  } finally {
    switching = false
  }
}
function fit() {
  if (referenceMode.value) {
    select(0)
    fitNow()
    return
  }
  if (preferred.value !== tier.value) void mode(preferred.value)
  else fitNow()
}
function focus(id: number, line?: number, z?: number) {
  if (referenceMode.value) {
    if (line != null || (!nodes.value[id] && scene.value.cards.some((c) => c.id === id))) {
      emit('read', id, line)
      return
    }
    focusNow(id, undefined, z)
    return
  }
  if (!nodes.value[id] && id !== p.page.layer.id) throw Error('当前画布没有 #' + id)
  if (compact.value || !ready.value) {
    void mode('detail', id, line, z)
    return
  }
  focusNow(id, line, z)
}
function expand(c: Card) {
  if (!compact.value || c.portal || c.kind === 'annotation') go(c)
  else focus(c.id)
}
function find() {
  const match = input.value.trim().match(/^#?(\d+)(?:\s*[:：/L]\s*(\d+))?$/i)
  if (!match) {
    emit('message', '输入编号或编号:行号，例如 6:5')
    return
  }
  try {
    focus(Number(match[1]), match[2] ? Number(match[2]) : undefined)
  } catch (e) {
    emit('message', (e as Error).message)
  }
}
function go(card: Card, line?: number) {
  if (card.kind === 'annotation') emit('open', card.id)
  else emit('read', card.id, line)
}
function select(id: number, line?: number) {
  selected.value = id
  lineNo.value = line
}
function marked(id: number, line: number) {
  return p.page.notes.some(
    (n) =>
      n.target_id === id &&
      !n.stale &&
      !n.resolved &&
      n.anchor &&
      n.anchor.line_start <= line &&
      n.anchor.line_end >= line,
  )
}
const icon = (kind: string) =>
  (
    ({
      lean: CodeXml,
      latex: Sigma,
      annotation: MessageSquare,
      portal: ArrowUpRight,
      layer: Folder,
    }) as Record<string, typeof Sigma>
  )[kind] || AlignLeft
const style = (id: number) => ({
  left: nodes.value[id].x + 'px',
  top: nodes.value[id].y + 'px',
  zIndex: selected.value === id ? 2 : 1,
})
let observer: ResizeObserver | undefined,
  alive = true
function measure() {
  const boxes = stage.value!.querySelectorAll<HTMLElement>('[data-card]')
  const sizes: typeof measured.value = {}
  for (const el of boxes) sizes[Number(el.dataset.card)] = { w: el.offsetWidth, h: el.offsetHeight }
  measured.value = sizes
}
async function settle(initial = false) {
  await nextTick()
  if (!alive) return
  stage.value!.getBoundingClientRect()
  await document.fonts.ready
  if (!alive) return
  measure()
  await nextTick()
  if (initial) {
    const a = p.aim
    if (referenceMode.value && !p.print && (a?.layout || a?.neighborhood || a?.relations || a?.max_nodes)) {
      const layout = directions.find((item) => item.id === a.layout)?.id || p.page.references.layout
      await arrange(
        layout,
        {
          neighborhood: a.neighborhood,
          depth: a.depth,
          direction: a.direction,
          relations: a.relations,
          max_nodes: a.max_nodes,
        },
        true,
      )
      if (!alive) return
      if (a.neighborhood && nodes.value[a.neighborhood]) select(a.neighborhood)
    }
    const last = p.print ? null : localStorage.getItem(key)
    try {
      if (a?.highlight_id) select(a.highlight_id, a.highlight_line)
      if (a?.item_id != null) focusNow(a.item_id, a.line, a.zoom)
      else if (
        a?.center_x != null &&
        a.center_y != null &&
        [a.center_x, a.center_y, a.zoom || 1].every(Number.isFinite)
      )
        cam.value = { x: a.center_x, y: a.center_y, zoom: zoomLimit(a.zoom || 1) }
      else if (last && !a) {
        const prev = JSON.parse(last)
        if (
          prev.detail !== tier.value ||
          ![prev.x, prev.y, prev.zoom].every(Number.isFinite) ||
          prev.zoom <= 0
        )
          fitNow()
        else cam.value = prev
      } else if (!p.print && !compact.value && view.value.w < 720) {
        const first = p.page.objects[0]?.id || scene.value.cards[0].id
        focusNow(first)
      } else {
        fitNow()
        if (!p.print && referenceMode.value && diagram.value.layout === 'list' && cam.value.zoom < 0.6) {
          const zoom = zoomLimit(Math.min(1, (view.value.w - 36) / diagram.value.width))
          cam.value = { x: diagram.value.width / 2, y: (view.value.h / 2 - 84) / zoom, zoom }
        }
        if (a?.zoom) cam.value = { ...cam.value, zoom: zoomLimit(a.zoom) }
      }
    } catch (e) {
      fitNow()
      frameError.value = (e as Error).message
      if (!p.print) emit('message', frameError.value)
    }
  }
  await nextTick()
  ready.value = true
}
function resize() {
  const s = stage.value!
  view.value = { w: s.clientWidth, h: s.clientHeight }
}
onMounted(() => {
  resize()
  observer = new ResizeObserver(resize)
  observer.observe(stage.value!)
  settle(true)
})
onBeforeUnmount(() => {
  alive = false
  observer?.disconnect()
  if (!p.print && ready.value) localStorage.setItem(key, JSON.stringify({ ...cam.value, detail: tier.value }))
})
watch(
  () => p.page,
  async (next, previous) => {
    if (referenceMode.value) {
      if (
        next.references.revision !== previous.references.revision ||
        next.references.problem !== previous.references.problem
      ) {
        generation++
        projected.value = undefined
        select(0)
        fitNow()
      } else if (projected.value) {
        const before = diagram.value
        await arrange(before.layout, currentQuery(), true)
        if (diagram.value.width !== before.width || diagram.value.height !== before.height) fitNow()
      } else if (next.references.source !== previous.references.source) {
        if (selected.value && !nodes.value[selected.value]) select(0)
        fitNow()
      }
    }
    if (next.revision >= revision.value && !dragging.value && !saving.value) {
      override.value = { ...next.layout }
      revision.value = next.revision
    }
    await settle()
  },
)
let persistence: number
watch(cam, () => {
  if (!p.print && ready.value) {
    clearTimeout(persistence)
    persistence = window.setTimeout(
      () => localStorage.setItem(key, JSON.stringify({ ...cam.value, detail: tier.value })),
      180,
    )
  }
})
async function change(id?: number, point?: XY) {
  if (saving.value) return
  saving.value = true
  try {
    const result = await request<{ layout: Record<number, XY>; revision: number }>(
      p.space,
      id ? 'canvas_move' : 'reset_layout',
      {
        layer_id: p.page.layer.id,
        expected_revision: revision.value,
        item_id: id,
        ...point,
      },
    )
    override.value = result.layout
    revision.value = result.revision
    if (!id) fit()
    live.value = id ? '已移动卡片 #' + id : '已恢复自动排列'
    emit('changed')
  } catch (e) {
    override.value = { ...p.page.layout }
    emit('message', (e as Error).message)
    emit('changed')
  } finally {
    saving.value = false
  }
}
function moveBox() {
  if (!selected.value) return
  const r = nodes.value[selected.value]
  coords.value = { x: r.x, y: r.y }
  positionBox.value?.showModal()
}
async function position() {
  const id = selected.value
  if (!id || ![coords.value.x, coords.value.y].every(Number.isFinite)) return
  positionBox.value?.close()
  await change(id, coords.value)
  focus(id)
}
function reset() {
  if (!Object.keys(override.value).length) fit()
  else if (confirm('将本层的卡片恢复为自动排列？正文和关联都会保留。')) change()
}

let drag: { start: XY; cam: Camera; id?: number; orig?: Rect; moved: boolean; scale?: number } | undefined
const points = new Map<number, XY>()
function middle() {
  const [a, b] = [...points.values()]
  return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }
}
function distance() {
  const [a, b] = [...points.values()]
  return Math.max(1, Math.hypot(a.x - b.x, a.y - b.y))
}
function down(e: PointerEvent) {
  const target = e.target as HTMLElement
  const grip = target.closest<HTMLElement>('[data-grip]')
  if (e.button !== 0 && e.button !== 1) return
  if (target.closest('.board-ui,.ref-arrow') || points.size >= 2) return
  const card = target.closest<HTMLElement>('[data-card]')
  let id: number | undefined
  if (card && !hand.value && e.button !== 1) {
    select(Number(card.dataset.card))
    if (!grip) {
      if (e.pointerType !== 'touch' || target.closest('button')) return
    } else {
      if (saving.value) return
      id = Number(card.dataset.card)
    }
  } else if (!card) select(0)
  const here = local(e)
  points.set(e.pointerId, here)
  const capture = grip || stage.value!
  capture.setPointerCapture(e.pointerId)
  if (points.size === 2) {
    if (drag?.id) override.value = { ...p.page.layout }
    drag = { start: middle(), cam: { ...cam.value }, scale: distance(), moved: true }
  } else
    drag = { start: here, cam: { ...cam.value }, id, orig: id ? nodes.value[id] : undefined, moved: false }
}
function move(e: PointerEvent) {
  if (!points.has(e.pointerId) || !drag) return
  points.set(e.pointerId, local(e))
  const multi = points.size === 2,
    now = multi ? middle() : local(e)
  const dx = now.x - drag.start.x,
    dy = now.y - drag.start.y
  if (!drag.moved && Math.hypot(dx, dy) < 3) return
  drag.moved = dragging.value = true
  const z = drag.cam.zoom
  if (drag.id && drag.orig) {
    const x = Math.round(limit(drag.orig.x + dx / z)),
      y = Math.round(limit(drag.orig.y + dy / z))
    override.value = { ...override.value, [drag.id]: { x, y } }
  } else {
    const zoom = multi && drag.scale ? zoomLimit((z * distance()) / drag.scale) : z
    cam.value = {
      zoom,
      x: limit(drag.cam.x + drag.start.x / z - now.x / zoom),
      y: limit(drag.cam.y + drag.start.y / z - now.y / zoom),
    }
  }
}
function end(e: PointerEvent) {
  if (!points.delete(e.pointerId) || !drag) return
  if (points.size === 1) {
    drag = { start: [...points.values()][0], cam: { ...cam.value }, moved: true }
    return
  }
  if (drag.id && drag.moved) {
    if (e.type === 'pointercancel') override.value = { ...p.page.layout }
    else change(drag.id, override.value[drag.id])
  }
  drag = undefined
  dragging.value = false
}
function keypress(e: KeyboardEvent) {
  if ((e.target as HTMLElement).closest('input,dialog') || e.ctrlKey || e.metaKey) return
  const step = e.shiftKey ? 80 : 16
  const dx = e.key === 'ArrowLeft' ? -step : e.key === 'ArrowRight' ? step : 0
  const dy = e.key === 'ArrowUp' ? -step : e.key === 'ArrowDown' ? step : 0
  if (dx || dy) {
    e.preventDefault()
    const id = Number((e.target as HTMLElement).dataset.grip)
    if (id) {
      const r = nodes.value[id]
      change(id, { x: r.x + dx, y: r.y + dy })
    } else
      cam.value = {
        ...cam.value,
        x: cam.value.x + (dx * 3) / cam.value.zoom,
        y: cam.value.y + (dy * 3) / cam.value.zoom,
      }
  }
  if (e.key === '+' || e.key === '=') scale(cam.value.zoom * 1.25)
  if (e.key === '-') scale(cam.value.zoom / 1.25)
  if (e.key === '0') fit()
  if (e.key === 'Escape') {
    select(0)
    hand.value = false
  }
}
async function share() {
  const url = new URL(location.pathname, location.origin)
  const params = url.searchParams
  params.set('canvas', '1')
  params.set('detail', tier.value)
  params.set('space', p.space)
  params.set('layer', String(p.page.layer.id))
  if (referenceMode.value) {
    params.set('layout', diagram.value.layout)
    const q = currentQuery()
    if (q.neighborhood) {
      params.set('neighborhood', String(q.neighborhood))
      params.set('direction', q.direction || 'both')
      params.set('depth', String(q.depth || 1))
    }
    if (q.max_nodes) params.set('max_nodes', String(q.max_nodes))
    for (const r of q.relations || []) params.append('relation', r)
  }
  if (selected.value && !diagram.value.neighborhood) {
    params.set('item', String(selected.value))
    if (lineNo.value) params.set('line', String(lineNo.value))
  } else {
    params.set('x', String(cam.value.x))
    params.set('y', String(cam.value.y))
    params.set('zoom', String(cam.value.zoom))
  }
  try {
    await copy(url.href)
    emit('message', '已复制本地定位链接')
  } catch {
    prompt('本地定位链接', url.href)
  }
}
async function capture() {
  capturing.value = true
  try {
    const { x, y, zoom } = cam.value
    const { png } = await request<{ png: string }>(p.space, 'capture', {
      layer_id: p.page.layer.id,
      center_x: x,
      center_y: y,
      zoom,
      highlight_id: selected.value || undefined,
      highlight_line: lineNo.value,
      width: Math.max(320, Math.min(2560, view.value.w)),
      height: Math.max(240, Math.min(1800, view.value.h)),
      expected_cursor: p.page.cursor,
      detail: tier.value,
      layout: referenceMode.value ? diagram.value.layout : undefined,
      ...(referenceMode.value ? currentQuery() : {}),
    })
    const a = document.createElement('a')
    a.href = 'data:image/png;base64,' + png
    a.download = 'LayerWeave-' + p.page.layer.id + '.png'
    a.click()
    emit('message', '已导出当前画布视野')
  } catch (e) {
    emit('message', (e as Error).message)
  } finally {
    capturing.value = false
  }
}
defineExpose({ focus, fit })
</script>
<template>
  <div
    ref="stage"
    class="board"
    :class="{ printing: p.print, hand, dragging }"
    :style="paper"
    tabindex="0"
    role="region"
    :aria-label="page.layer.name + ' 无限画布'"
    :data-ready="ready"
    :data-detail="tier"
    :data-error="frameError"
    :data-center-x="cam.x"
    :data-center-y="cam.y"
    :data-zoom="cam.zoom"
    @wheel.prevent="wheel"
    @pointerdown="down"
    @pointermove="move"
    @pointerup="end"
    @pointercancel="end"
    @lostpointercapture="end"
    @keydown="keypress"
  >
    <div v-if="referenceMode && !diagram.nodes.length" class="no-references">没有匹配的关系</div>
    <div class="paper" :class="{ unready: !ready }" :style="rootStyle">
      <ReferenceMap
        v-if="referenceMode"
        :diagram
        :page
        :selected
        :print="p.print"
        @pick="select"
        @trace="trace = $event"
        @explain="viewingEdge = $event"
        @inspect="inspecting = $event"
        @open="openRef"
      />
      <template v-else>
        <svg class="wires" width="1" height="1" aria-hidden="true">
          <defs>
            <marker
              id="arrow"
              markerWidth="9"
              markerHeight="9"
              refX="8"
              refY="4.5"
              orient="auto"
              markerUnits="userSpaceOnUse"
            >
              <path d="M0,0 L9,4.5 0,9Z" fill="#a4a7b2" />
            </marker>
          </defs>
          <g
            v-for="(w, j) in wires"
            :key="j"
            :class="{ dashed: w.note, lit: selected === w.from || selected === w.to }"
          >
            <path :d="w.path" fill="none" marker-end="url(#arrow)" />
            <circle :cx="w.x1" :cy="w.y1" r="4" />
            <g :transform="'translate(' + w.x + ' ' + w.y + ')'">
              <rect
                :x="-Math.min(7, w.label.length) * 7 - 10"
                y="-12"
                :width="Math.min(7, w.label.length) * 14 + 20"
                height="24"
                rx="7"
              />
              <text y="5" text-anchor="middle">{{ w.label.slice(0, 7) }}</text>
            </g>
          </g>
        </svg>
        <article
          v-for="c in scene.cards"
          :key="c.id"
          :data-card="c.id"
          :data-kind="c.kind"
          :data-name="c.title"
          :data-state="summaries[c.id].state"
          :data-pending="summaries[c.id].pending"
          class="tile"
          :class="[
            { selected: selected === c.id, finished: c.entry?.resolved },
            'tile-' + (['lean', 'latex', 'annotation', 'portal', 'layer'].includes(c.kind) ? c.kind : 'text'),
          ]"
          :style="style(c.id)"
          @dblclick="expand(c)"
        >
          <template v-if="compact">
            <div class="overview-top">
              <component :is="icon(c.kind)" :size="17" /><span class="index-no">#{{ c.id }}</span>
              <span class="index-info">{{
                c.kind === 'lean'
                  ? summaries[c.id].lines + ' 行'
                  : c.portal
                    ? c.tag
                    : c.kind === 'annotation'
                      ? '批注'
                      : '正文'
              }}</span>
              <button class="grip" :data-grip="c.id" :aria-label="'移动 #' + c.id + '，也可用方向键'">
                <GripHorizontal :size="17" />
              </button>
            </div>
            <button
              class="index-title"
              :title="c.title"
              :aria-label="'展开 #' + c.id + ' ' + c.title"
              @click="expand(c)"
            >
              <span class="ellipsis">{{ c.title }}</span><ArrowUpRight :size="14" />
            </button>
            <div class="index-summary" v-if="tier === 'summary'">
              <MathText :text="summaries[c.id].excerpt || c.tag || c.title" />
            </div>
            <div class="index-bottom">
              <span class="review-pill" :data-state="summaries[c.id].state">{{ summaries[c.id].label }}</span>
              <span>{{ summaries[c.id].refs }} 关联</span>
              <span :class="{ attention: summaries[c.id].pending }">{{ summaries[c.id].pending }} 待办</span>
            </div>
          </template>
          <template v-else>
            <header>
              <component :is="icon(c.kind)" :size="20" />
              <strong class="ellipsis">{{ c.title }}</strong>
              <span class="tile-id">#{{ c.id }}</span>
              <span v-if="c.kind === 'annotation'" class="target-id">指向 #{{ c.entry?.target_id }}</span>
              <button
                type="button"
                class="grip"
                :data-grip="c.id"
                :aria-label="'移动 #' + c.id + '，也可用方向键'"
                title="拖动卡片，或聚焦后用方向键移动"
              >
                <GripHorizontal :size="20" />
              </button>
              <button
                type="button"
                class="go-to"
                :title="c.kind === 'annotation' ? '展开批注' : '打开原文'"
                :aria-label="'打开 #' + c.id"
                @click="go(c)"
              >
                <ArrowUpRight :size="17" />
              </button>
            </header>
            <template v-if="c.portal">
              <div class="portal-caption">{{ c.tag }}</div>
            </template>
            <div v-else-if="c.kind === 'lean'" class="tile-code">
              <div
                v-for="(tokens, j) in code[c.id]"
                :key="j"
                class="row-code"
                :data-line="j + 1"
                :class="{ marked: marked(c.id, j + 1), target: selected === c.id && lineNo === j + 1 }"
                @click="select(c.id, j + 1)"
                @dblclick.stop="go(c, j + 1)"
              >
                <button
                  :aria-label="'定位 #' + c.id + ' 第 ' + (j + 1) + ' 行'"
                  @click.stop="focus(c.id, j + 1)"
                >
                  {{ j + 1 }}
                </button>
                <code class="syntax"
                  ><span v-for="(t, i) in tokens" :key="i" :class="t.c">{{ t.v }}</span></code
                >
              </div>
            </div>
            <div v-else-if="c.kind === 'latex'" class="tile-math">
              <MathText :text="c.entry!.text" display />
            </div>
            <div v-else-if="c.entry?.text || c.entry?.description" class="tile-body">
              <MathText :text="c.entry?.text || c.entry?.description || ''" />
            </div>
            <span v-if="c.tag && !c.portal" class="tile-tag">{{ c.tag }}</span>
            <span
              class="review-pill"
              v-if="c.entry?.verification && c.entry.verification !== 'unverified'"
              :data-state="c.entry.verification"
              >{{ summaries[c.id].label }}</span
            >
          </template>
        </article>
      </template>
    </div>
    <template v-if="!p.print">
      <form class="board-ui point-finder" @submit.prevent="find">
        <Crosshair :size="16" /><input
          aria-label="定位编号或行号"
          placeholder="编号或编号:行号"
          v-model="input"
        />
        <button aria-label="定位" title="定位对象或代码行"><LocateFixed :size="17" /></button>
      </form>
      <div class="board-ui actions">
        <button v-if="referenceMode" title="编排引用图" aria-label="编排引用图" @click="editingRefs = true">
          <Braces :size="17" /><span>编排</span>
        </button>
        <button v-if="chosen && !referenceMode" title="精确移动" aria-label="精确移动" @click="moveBox">
          <Move :size="16" />
        </button>
        <button v-if="chosen" title="打开原文" aria-label="打开原文" @click="go(chosen, lineNo)">
          <BookOpen :size="17" />
        </button>
        <button title="复制定位链接" aria-label="复制定位链接" @click="share"><Chain :size="17" /></button>
        <button
          :disabled="capturing || saving"
          title="导出当前视野 PNG"
          aria-label="画布截图"
          @click="capture"
        >
          <CameraIcon :size="17" /><span>{{ capturing ? '截图中…' : '截图' }}</span>
        </button>
      </div>
      <div
        v-if="referenceMode"
        class="board-ui tier-picker ref-caption"
        :class="{ warning: diagram.problem }"
      >
        <button
          v-for="d in directions"
          :key="d.id"
          :aria-pressed="d.id === diagram.layout"
          :title="d.label + '排列'"
          :aria-label="d.label + '排列'"
          @click="arrange(d.id)"
        >
          <component :is="d.icon" :size="16" :class="{ side: d.id === 'right' }" />{{ d.label }}
        </button>
        <i />
        <button
          aria-label="筛选与展开"
          title="筛选关系类型、方向和层数"
          aria-haspopup="dialog"
          :class="{ filtering: diagram.relations || diagram.neighborhood }"
          @click="filtering = true"
        >
          <SlidersHorizontal :size="16" />筛选<span v-if="diagram.relations"
            >· {{ diagram.relations.length }}</span
          >
        </button>
        <button
          v-if="diagram.neighborhood"
          title="返回完整引用图"
          aria-label="返回全图"
          @click="arrange(diagram.layout, { relations: diagram.relations ?? undefined })"
        >
          <Undo2 :size="16" />全图
        </button>
        <button
          v-if="!diagram.neighborhood || (selected && selected !== diagram.neighborhood)"
          :disabled="!selected"
          :title="selected ? '查看直接引用与被引用' : '先选择一个节点'"
          aria-label="只看相邻"
          @click="nearby"
        >
          <Waypoints :size="16" />只看相邻
        </button>
        <span v-if="diagram.fallback" class="warning">{{ diagram.fallback }}</span>
        <span v-else-if="diagram.problem" class="warning">节点失效 · 已显示自动图</span>
      </div>
      <LinkNoteDialog
        v-if="viewingEdge"
        :space
        :edge="viewingEdge"
        @saved="noteSaved"
        @open="openRef"
        @close="viewingEdge = undefined"
      />
      <ReferenceFilter
        v-if="filtering"
        :diagram
        :selected
        :space
        :layer="page.layer.id"
        :base="page.references"
        @apply="applyFilter"
        @close="filtering = false"
      />
      <div v-if="referenceMode && (diagram.neighborhood || diagram.truncated)" class="board-ui ref-summary">
        <button v-if="diagram.neighborhood" @click="filtering = true" title="修改展开范围">
          {{ viewDirections[diagram.direction] }} · {{ diagram.depth }} 层
        </button>
        <span v-if="diagram.truncated">还有 {{ diagram.hidden_nodes }} 项</span>
        <button v-if="diagram.truncated && (diagram.max_nodes || 0) < 800" @click="showMore">显示更多</button>
        <button
          v-if="diagram.truncated"
          @click="arrange('list', { ...currentQuery(), max_nodes: undefined })"
        >
          完整列表
        </button>
      </div>
      <ReferenceEditor v-if="editingRefs" :page :space @saved="savedRefs" @close="editingRefs = false" />
      <div v-if="!referenceMode" class="board-ui tier-picker" role="group" aria-label="画布信息密度">
        <button
          v-for="(label, key) in levels"
          :aria-pressed="key === tier"
          @click="mode(key, key === 'detail' ? selected || page.objects[0]?.id : undefined)"
        >
          {{ label }}
        </button>
      </div>
      <div
        v-if="referenceMode && refCaption && !viewingEdge"
        class="ref-readout"
        role="status"
        @wheel.stop
        @pointerdown.stop
      >
        {{ refCaption }}
      </div>
      <div class="board-ui dock">
        <button title="选择卡片" aria-label="选择卡片" :aria-pressed="!hand" @click="hand = false">
          <MousePointer2 :size="17" />
        </button>
        <button title="平移画布" aria-label="平移画布" :aria-pressed="hand" @click="hand = true">
          <Hand :size="17" />
        </button>
        <i />
        <button title="缩小" aria-label="缩小" @click="scale(cam.zoom / 1.25)"><Minus :size="16" /></button>
        <button class="percent" title="恢复 100%" aria-label="恢复原始缩放" @click="scale(1)">
          {{ Math.round(cam.zoom * 1000) / 10 }}%
        </button>
        <button title="放大" aria-label="放大" @click="scale(cam.zoom * 1.25)"><Plus :size="16" /></button>
        <i />
        <button title="适应全部 (0)" aria-label="适应全部" @click="fit"><Scan :size="17" /></button>
        <button
          v-if="!referenceMode"
          title="自动排列"
          aria-label="自动排列"
          :disabled="saving"
          @click="reset"
        >
          <LayoutGrid :size="17" />
        </button>
      </div>
      <div class="board-status board-ui">
        <template v-if="referenceMode">
          <span
            >{{ diagram.neighborhood ? '局部' : diagram.custom ? '自定义' : '自动' }} ·
            {{ diagram.nodes.length }} 个节点 · {{ diagram.edges.length }} 条关系</span
          >
          <span>引用者 → 被引用者</span>
        </template>
        <template v-else>
          <span>#{{ selected || page.layer.id }}{{ lineNo ? ' · L' + lineNo : '' }}</span>
          <span>{{ saving ? '保存中…' : Math.round(cam.x) + ', ' + Math.round(cam.y) }}</span></template
        >
      </div>
      <svg
        class="board-ui minimap"
        width="158"
        height="100"
        viewBox="0 0 158 100"
        role="button"
        tabindex="0"
        aria-label="画布缩略图，回车适应全部"
        @click="fromMap"
        @keydown.enter="fit"
      >
        <rect
          v-for="(r, id) in nodes"
          :key="id"
          v-bind="mapRect(r)"
          rx="2"
          :fill="Number(id) === selected ? '#f19870' : '#d3d7df'"
        />
        <rect v-bind="mapRect(mini.box)" rx="2" fill="#ec784211" stroke="#e66a36" stroke-width="1.2" />
      </svg>
      <span class="board-live" role="status">{{ live }}</span>
      <dialog ref="positionBox" class="board-ui coordinate-editor" aria-label="精确移动">
        <form @submit.prevent="position">
          <div class="modal-head">
            <h1>移动 #{{ selected }}</h1>
            <button class="icon" type="button" aria-label="关闭" @click="positionBox?.close()">
              <X :size="18" />
            </button>
          </div>
          <div class="form-body">
            <label
              >X<input type="number" required step="any" min="-10000000" max="10000000" v-model="coords.x"
            /></label>
            <label
              >Y<input type="number" required step="any" min="-10000000" max="10000000" v-model="coords.y"
            /></label>
          </div>
          <footer>
            <button class="primary"><Check :size="16" />移动</button>
          </footer>
        </form>
      </dialog>
    </template>
  </div>
</template>
