<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowUpRight, CodeXml, FileText, MessageSquare, Folder, Sigma, Link2, Box } from 'lucide-vue-next'
import type { RefDiagram, RefEdge, Page } from './model'
import MathText from './MathText.vue'
const props = defineProps<{
  diagram: RefDiagram
  page: Page
  selected?: number
  preview?: boolean
  print?: boolean
}>()
const emit = defineEmits<{
  pick: [id: number]
  open: [id: number]
  trace: [text: string]
  explain: [edge: RefEdge]
  inspect: [id?: number]
}>()
const origin = computed(() => props.diagram.nodes[0]?.x || 0)
const hover = ref<number>(),
  pinned = ref<number>()
const edgeId = computed(() => hover.value ?? pinned.value)
const current = computed(() => props.diagram.edges.find((e) => e.id === edgeId.value))
const headers = computed(() => new Map(props.diagram.nodes.map((n) => [n.id, n])))
const objects = computed(
  () => new Map([...props.page.objects, ...props.page.notes, props.page.layer].map((n) => [n.id, n])),
)
const kin: Record<string, string> = {
  lean: 'Lean 4',
  annotation: '批注',
  text: '文字',
  latex: '公式',
  portal: '跨层',
  layer: '层',
  sketch: '图内',
}
const icon: Record<string, typeof Sigma> = {
  lean: CodeXml,
  annotation: MessageSquare,
  text: FileText,
  latex: Sigma,
  portal: Link2,
  layer: Folder,
  sketch: Box,
}
const highlights = computed(() => {
  const related = new Set<number>()
  if (current.value) {
    related.add(current.value.source)
    related.add(current.value.target)
  } else if (props.selected && props.selected !== props.diagram.neighborhood) {
    related.add(props.selected)
    for (const e of props.diagram.edges) {
      if (e.source === props.selected) related.add(e.target)
      if (e.target === props.selected) related.add(e.source)
    }
  }
  return related
})
const order = computed(() => [...props.diagram.edges].sort((a, b) => Number(hot(a)) - Number(hot(b))))
function hot(e: RefEdge) {
  if (current.value) return e.id === current.value.id
  return (
    !!props.selected &&
    props.selected !== props.diagram.neighborhood &&
    (props.selected === e.source || props.selected === e.target)
  )
}
function toggle(e: RefEdge) {
  if (e.link_id && !props.preview && !props.print) {
    pinned.value = e.id
    emit('explain', e)
  } else pinned.value = pinned.value === e.id ? undefined : e.id
}
watch(
  () => props.selected,
  () => (pinned.value = undefined),
)
watch(
  () => props.diagram,
  () => {
    pinned.value = undefined
    hover.value = undefined
  },
)
function symbol(id: number) {
  return id > 0 ? '#' + id : headers.value.get(id)?.symbol
}
function edgeText(e: RefEdge) {
  return (
    symbol(e.source) +
    ' ' +
    headers.value.get(e.source)?.title +
    ' → ' +
    symbol(e.target) +
    ' ' +
    headers.value.get(e.target)?.title +
    ' · ' +
    e.relation
  )
}
watch(current, (e) => emit('trace', e ? edgeText(e) : ''))
function point([x, y]: number[]) {
  return x + ' ' + y
}
function angle(pts: number[][]) {
  const [a, b] = pts[pts.length - 2],
    [x, y] = pts[pts.length - 1]
  return (Math.atan2(y - b, x - a) * 180) / Math.PI
}
function rounded(pts: number[][]) {
  let d = 'M' + point(pts[0])
  for (let k = 1; k < pts.length - 1; k++) {
    const [x, y] = pts[k]
    const [a, b] = pts[k - 1],
      [c, f] = pts[k + 1]
    const r = Math.min(9, Math.hypot(x - a, y - b) / 2, Math.hypot(x - c, y - f) / 2)
    d += ' L' + point([x + Math.sign(a - x) * r, y + Math.sign(b - y) * r])
    d += ' Q' + point([x, y]) + ' ' + point([x + Math.sign(c - x) * r, y + Math.sign(f - y) * r])
  }
  return d + ' L' + point(pts[pts.length - 1])
}
function path(e: RefEdge) {
  if (e.points) return rounded(e.points)
  const x = origin.value,
    dir = Math.sign(e.ty - e.sy),
    r = Math.min(11, Math.abs(e.ty - e.sy) / 2)
  return (
    'M' +
    x +
    ' ' +
    e.sy +
    ' H' +
    (e.x + r) +
    ' Q' +
    e.x +
    ' ' +
    e.sy +
    ' ' +
    e.x +
    ' ' +
    (e.sy + dir * r) +
    ' V' +
    (e.ty - dir * r) +
    ' Q' +
    e.x +
    ' ' +
    e.ty +
    ' ' +
    (e.x + r) +
    ' ' +
    e.ty +
    ' H' +
    (x - 10)
  )
}
function textWidth(s: string) {
  return [...s].reduce((total, ch) => total + (ch === ' ' ? 4 : ch.codePointAt(0)! < 128 ? 7 : 12), 0)
}
function shortLabel(e: RefEdge) {
  if (textWidth(e.relation) <= 56) return e.relation
  let value = ''
  for (const ch of e.relation) {
    if (textWidth(value + ch) > 44) break
    value += ch
  }
  return value + '…'
}
function labelWidth(e: RefEdge) {
  return Math.min(68, Math.max(38, textWidth(shortLabel(e)) + 14))
}
function previewText(id: number) {
  const obj = objects.value.get(id)
  if (!obj) {
    const refs = props.diagram.edges.filter((e) => e.source === id).length
    const cited = props.diagram.edges.filter((e) => e.target === id).length
    return (id > 0 ? '跨层 · ' : '') + '引用 ' + refs + ' · 被引用 ' + cited
  }
  if (obj.kind === 'lean') {
    const all = obj.text.split(/\r?\n/)
    const line =
      all.find((s) => /^\s*(?:theorem|lemma|example)\b/.test(s)) ||
      all.find((s) => /^\s*def\b/.test(s)) ||
      all[0]
    return line.slice(0, 140)
  }
  return (obj.text || obj.description || '').replace(/\s+/g, ' ').slice(0, 155)
}
</script>
<template>
  <div
    class="ref-map"
    :class="{
      tracing: !!current || (!!selected && selected !== diagram.neighborhood),
      flow: diagram.layout !== 'list',
      dense: diagram.dense && diagram.layout !== 'list',
    }"
    :data-layout="diagram.layout"
    :data-neighborhood="diagram.neighborhood"
    :style="{ width: diagram.width + 'px', height: diagram.height + 'px' }"
    @click.self="pinned = undefined"
  >
    <svg
      :width="diagram.width"
      :height="diagram.height"
      class="ref-links"
      aria-label="引用方向，圆点为起点，箭头指向被引用对象"
      @click.self="pinned = undefined"
    >
      <g
        v-for="e in order"
        :key="e.id"
        class="ref-arrow"
        :class="{ hot: hot(e) }"
        :style="{ color: e.color }"
        :data-edge-id="e.id"
        :data-link-id="e.link_id"
        :aria-haspopup="e.link_id && !preview ? 'dialog' : undefined"
        :data-from="e.source"
        :data-to="e.target"
        :data-track="e.slot"
        :data-track-x="e.x"
        role="button"
        :tabindex="print ? -1 : 0"
        :aria-label="edgeText(e)"
        :aria-pressed="pinned === e.id"
        @pointerenter="hover = e.id"
        @pointerleave="hover = undefined"
        @focus="hover = e.id"
        @blur="hover = undefined"
        @click.stop="toggle(e)"
        @keydown.enter.prevent="toggle(e)"
        @keydown.space.prevent="toggle(e)"
        @keydown.esc="hover = pinned = undefined"
      >
        <title>{{ edgeText(e) }}{{ e.link_id && !preview ? ' · 点击查看关系说明' : '' }}</title>
        <path :d="path(e)" class="ref-halo" />
        <path :d="path(e)" class="ref-stroke" :stroke-dasharray="e.dash || undefined" />
        <path :d="path(e)" class="ref-hit" />
        <template v-if="e.points">
          <circle :cx="e.points[0][0]" :cy="e.points[0][1]" r="4" fill="currentColor" />
          <path
            :transform="
              'translate(' + point(e.points[e.points.length - 1]) + ') rotate(' + angle(e.points) + ')'
            "
            d="M0 0 L-12 -6.5 L-12 6.5 Z"
            fill="currentColor"
            class="ref-tip"
          />
          <g v-if="e.label" :transform="'translate(' + point(e.label) + ')'">
            <rect
              :x="-labelWidth(e) / 2"
              y="-11"
              :width="labelWidth(e)"
              height="22"
              rx="6"
              fill="white"
              stroke="currentColor"
              stroke-opacity="0.48"
            />
            <text text-anchor="middle" y="4.5" font-size="12" font-weight="550" fill="#384150">
              {{ shortLabel(e) }}
            </text>
          </g>
        </template>
        <template v-else>
          <circle :cx="origin - 5" :cy="e.sy" r="5.5" stroke="white" stroke-width="2" fill="currentColor" />
          <path :d="'M' + (origin - 1) + ' ' + e.ty + 'l-13 -7.5v15Z'" fill="currentColor" class="ref-tip" />
          <g :transform="'translate(' + (origin - 68) + ' ' + e.sy + ')'">
            <rect x="-45" y="-12" width="90" height="24" rx="6" fill="white" stroke="currentColor" />
            <text x="-35" y="4.5" font-size="12" font-weight="600" fill="#353a44">
              {{ [...e.relation].length > 5 ? [...e.relation].slice(0, 4).join('') + '…' : e.relation }}
            </text>
            <text x="37" y="4.5" class="ref-count" text-anchor="end">{{ e.id }}</text>
          </g>
          <g :transform="'translate(' + (origin - 36) + ' ' + e.ty + ')'">
            <rect x="-13" y="-10" width="26" height="20" rx="6" fill="white" stroke="currentColor" />
            <text y="4.5" class="ref-count" text-anchor="middle">{{ e.id }}</text>
          </g>
        </template>
      </g>
    </svg>
    <article
      v-for="n in diagram.nodes"
      :key="n.id"
      class="ref-node"
      :class="{ connected: highlights.has(n.id), picked: selected === n.id }"
      :data-card="n.id"
      :data-depth="n.distance"
      @focusin="emit('inspect', n.id)"
      @focusout="emit('inspect', undefined)"
      :data-name="n.title"
      :data-kind="n.kind"
      :data-state="n.status || objects.get(n.id)?.verification"
      :data-pending="page.notes.filter((v) => v.target_id === n.id && !v.resolved).length"
      :style="{
        width: n.w + 'px',
        height: n.h + 'px',
        left: n.x + 'px',
        top: n.y + 'px',
        zIndex: selected === n.id ? 2 : 1,
      }"
      @click="emit('pick', n.id)"
      @dblclick="n.id > 0 && emit('open', n.id)"
    >
      <button
        v-if="diagram.layout !== 'list' && n.id > 0 && !preview && !print"
        class="node-type ref-open"
        :class="'type-' + n.kind"
        :aria-label="'打开引用对象 #' + n.id"
        title="查看原文"
        @click.stop="emit('open', n.id)"
      >
        <component :is="icon[n.kind] || FileText" :size="18" class="kind-mark" />
        <ArrowUpRight :size="18" class="open-mark" />
      </button>
      <span v-else class="node-type" :class="'type-' + n.kind"
        ><component :is="icon[n.kind] || FileText" :size="18"
      /></span>
      <div class="ref-info">
        <div class="ref-title">
          <button
            :title="n.title"
            :aria-label="n.title + (n.layer_name ? ' · ' + n.layer_name : '') + ' ' + symbol(n.id)"
            class="ellipsis"
            @click.stop="emit('pick', n.id)"
          >
            {{ n.title }}
          </button>
          <small>{{ symbol(n.id) }}</small>
        </div>
        <p
          v-if="!diagram.dense || diagram.layout === 'list'"
          class="ref-excerpt ellipsis"
          :class="{ mono: n.kind === 'lean' }"
          :title="previewText(n.id)"
        >
          <MathText v-if="n.kind === 'latex'" :text="'$' + previewText(n.id) + '$'" />
          <template v-else-if="n.kind === 'lean'">{{ previewText(n.id) }}</template>
          <MathText
            v-else
            :text="
              previewText(n.id) ||
              (n.id < 0 ? '自定义图内节点' : n.kind === 'portal' ? '关联的层或对象' : kin[n.kind] || n.kind)
            "
          />
        </p>
      </div>
      <button
        v-if="diagram.layout === 'list' && n.id > 0 && !preview && !print"
        class="icon ref-open"
        :aria-label="'打开引用对象 #' + n.id"
        title="查看原文"
        @click.stop="emit('open', n.id)"
      >
        <ArrowUpRight :size="17" />
      </button>
    </article>
  </div>
</template>
<style scoped>
.ref-map {
  position: relative;
  color: var(--ink);
  cursor: grab;
}
.ref-links {
  position: absolute;
  inset: 0;
  overflow: visible;
}
.ref-arrow {
  cursor: pointer;
  outline: 0;
}
.ref-halo,
.ref-stroke,
.ref-hit {
  fill: none;
  stroke-linejoin: round;
  stroke-linecap: round;
}
.ref-halo {
  stroke: #f7f7f5;
  stroke-width: 8;
}
.ref-stroke {
  stroke: currentColor;
  stroke-width: 3.4;
}
.ref-hit {
  stroke: transparent;
  stroke-width: 16;
  pointer-events: stroke;
}
.ref-count {
  font: 600 12px var(--mono);
  fill: #363b44;
}
.ref-node {
  position: absolute;
  display: flex;
  align-items: center;
  gap: 13px;
  cursor: pointer;
  border: 1px solid #d8dadf;
  background: white;
  border-radius: 11px;
  padding: 13px 14px 13px 19px;
  box-shadow: 0 2px 6px #26314308;
  outline-offset: 2px;
}
.node-type {
  display: grid;
  place-items: center;
  width: 33px;
  height: 33px;
  border-radius: 9px;
  color: #68549d;
  background: #f0edfa;
  flex: none;
}
.type-lean {
  color: #395fa5;
  background: #ecf2fe;
}
.type-latex {
  color: #bc5022;
  background: #fff0e4;
}
.type-portal {
  color: #25745c;
  background: #e4f4ec;
}
.type-annotation {
  color: #9c640c;
  background: #fff3cc;
}
.ref-info {
  flex: 1;
  min-width: 0;
}
.ref-title {
  display: flex;
  gap: 10px;
  align-items: center;
}
.ref-title button {
  display: block;
  text-align: left;
  font-size: 17px;
  font-weight: 620;
  min-width: 0;
}
.ref-title small {
  font: 13px var(--mono);
  color: #596274;
  flex: none;
}
.ref-excerpt {
  color: #616977;
  font-size: 14px;
  margin-top: 4px;
  line-height: 1.6;
}
.ref-excerpt.mono {
  font-size: 13px;
}
.ref-node:hover,
.ref-node.connected {
  border-color: #e09d7d;
}
.ref-node.picked {
  outline: 2px solid var(--orange);
}
.tracing .ref-arrow:not(.hot) {
  opacity: 0.21;
}
.tracing .ref-node:not(.connected) {
  opacity: 0.52;
}
.ref-arrow.hot .ref-stroke,
.ref-arrow:focus-visible .ref-stroke {
  stroke-width: 5;
}
.ref-arrow:focus-visible rect {
  stroke-width: 3;
}
.flow .ref-node {
  gap: 10px;
  padding: 10px 12px;
  box-shadow:
    0 2px 3px #28334008,
    0 4px 10px #28334005;
}
.flow .ref-title {
  gap: 6px;
  justify-content: space-between;
}
.flow .ref-title button {
  font-size: 16px;
  line-height: 1.5;
}
.flow .ref-title small {
  font-size: 12px;
  color: #6a7382;
}
.flow .ref-excerpt {
  font-size: 13px;
  line-height: 1.55;
  margin-top: 3px;
}
.ref-open .open-mark,
.ref-open:is(:hover, :focus-visible) .kind-mark {
  display: none;
}
.ref-open:is(:hover, :focus-visible) .open-mark {
  display: block;
}
.flow .ref-stroke {
  stroke-width: 2.6;
}
.flow .ref-arrow.hot .ref-stroke,
.flow .ref-arrow:focus-visible .ref-stroke {
  stroke-width: 4;
}
.flow .ref-arrow.hot rect {
  stroke-opacity: 1;
  stroke-width: 1.6;
}
.dense .ref-node {
  gap: 8px;
  padding: 7px 10px;
}
.dense .node-type {
  width: 26px;
  height: 26px;
  border-radius: 7px;
}
.dense .ref-title {
  flex-direction: column-reverse;
  align-items: flex-start;
  gap: 0;
}
.dense .ref-title button {
  max-width: 100%;
  font-size: 16px;
}
.dense .ref-title small {
  font-size: 11px;
}
.dense .ref-arrow:not(.hot) .ref-stroke {
  stroke-width: 3;
}
.flow.tracing .ref-arrow:not(.hot) {
  opacity: 0.13;
}
@media (forced-colors: active) {
  .ref-stroke,
  .ref-arrow rect {
    stroke: CanvasText;
  }
  .ref-tip,
  .ref-arrow text,
  .ref-arrow circle {
    fill: CanvasText;
  }
  .ref-halo {
    stroke: Canvas;
  }
  .ref-arrow rect {
    fill: Canvas;
  }
}
</style>
