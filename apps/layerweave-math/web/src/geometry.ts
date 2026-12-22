import type { Entry, Page, RefQuery } from './model'
export type XY = { x: number; y: number }
export type Camera = XY & { zoom: number }
export type Rect = XY & { w: number; h: number }
export type Card = { id: number; title: string; kind: string; entry?: Entry; tag?: string; portal?: boolean }
export type Wire = { from: number; to: number; label: string; note: boolean }
export type Detail = 'overview' | 'summary' | 'detail' | 'references'
export type Aim = RefQuery & {
  layout?: string
  detail?: Detail | 'auto'
  item_id?: number
  line?: number
  center_x?: number
  center_y?: number
  zoom?: number
  highlight_id?: number
  highlight_line?: number
}
export const zoomLimit = (z: number) => Math.max(0.00001, Math.min(4, z))
export const center = (r: Rect) => ({ x: r.x + r.w / 2, y: r.y + r.h / 2 })
export function bounds(rects: Rect[]): Rect {
  const x = Math.min(...rects.map((r) => r.x)),
    y = Math.min(...rects.map((r) => r.y))
  return {
    x,
    y,
    w: Math.max(...rects.map((r) => r.x + r.w)) - x,
    h: Math.max(...rects.map((r) => r.y + r.h)) - y,
  }
}
export function contents(page: Page) {
  const columns: [Card[], Card[]] = [[], []]
  const [left, right] = columns
  const wires: Wire[] = page.links.map((l) => ({
    from: l.source.id,
    to: l.target.id,
    label: l.relation,
    note: false,
  }))
  const layer = page.layer
  const hasLayer =
    page.objects.length === 0 ||
    page.portals.some((r) => r.child) ||
    page.notes.some((n) => n.target_id === layer.id) ||
    wires.some((e) => e.from === layer.id || e.to === layer.id)
  if (hasLayer) left.push({ id: layer.id, kind: 'layer', title: layer.name, entry: layer })
  for (const portal of page.portals) {
    const col = portal.child && !page.objects.length ? right : left
    col.push({
      id: portal.id,
      title: portal.name,
      kind: 'portal',
      tag: portal.child ? '子层' : '跨层引用',
      portal: true,
    })
    if (portal.child) wires.push({ from: layer.id, to: portal.id, label: '包含', note: false })
  }
  for (const o of page.objects) {
    const col = o.kind === 'lean' ? right : left
    col.push({ id: o.id, title: o.name, kind: o.kind, entry: o, tag: o.tags[0] })
  }
  for (const n of page.notes) {
    const col = right.some((c) => c.id === n.target_id) ? right : left
    const reply = page.notes.some((t) => t.id === n.target_id)
    const line = n.anchor
      ? ' · L' +
        n.anchor.line_start +
        (n.anchor.line_end !== n.anchor.line_start ? '–' + n.anchor.line_end : '')
      : ''
    col.push({
      id: n.id,
      title: (reply ? '回复' : '批注') + line,
      kind: 'annotation',
      entry: n,
      tag: n.stale ? '需复核' : n.resolved ? '已解决' : n.tags[0],
    })
    wires.push({ from: n.target_id, to: n.id, label: reply ? '回复' : '批注', note: true })
  }
  return { columns, cards: columns.flat(), wires }
}
export function denseGrid(cards: Card[], mode: 'summary' | 'overview', overrides: Record<number, XY>) {
  const result: Record<number, Rect> = {}
  const [w, h, gap] = mode === 'overview' ? [254, 110, 20] : [352, 196, 26]
  const cols = Math.max(1, Math.ceil(Math.sqrt(cards.length * 0.74)))
  const ordered = [
    ...cards.filter((c) => !c.portal && c.kind !== 'annotation'),
    ...cards.filter((c) => c.kind === 'annotation'),
    ...cards.filter((c) => c.portal),
  ]
  ordered.forEach((c, i) => {
    const pos = overrides[c.id] || { x: (i % cols) * (w + gap), y: Math.floor(i / cols) * (h + gap) }
    result[c.id] = { w, h, ...pos }
  })
  return result
}

export function place(
  columns: Card[][],
  sizes: Record<number, { w: number; h: number }>,
  overrides: Record<number, XY>,
) {
  const all: Record<number, Rect> = {}
  let x = 0
  for (const col of columns) {
    let y = 0,
      w = 0
    for (const card of col) {
      const size = sizes[card.id] || { w: card.kind === 'lean' ? 636 : 440, h: 160 }
      all[card.id] = { ...size, ...(overrides[card.id] || { x, y }) }
      w = Math.max(w, size.w)
      y += size.h + 62
    }
    if (col.length) x += w + 142
  }
  return all
}

export function route(a: Rect, b: Rect, wire: Wire) {
  const p = center(a),
    q = center(b)
  const dx = q.x - p.x,
    dy = q.y - p.y
  const gapX = Math.abs(dx) - (a.w + b.w) / 2
  const across = gapX > 25 || (gapX > 0 && Math.abs(dy) < (a.h + b.h) / 2)
  const sx = across ? (Math.sign(dx) * a.w) / 2 : 0,
    sy = across ? 0 : ((Math.sign(dy) || 1) * a.h) / 2
  const ex = across ? (Math.sign(dx) * b.w) / 2 : 0,
    ey = across ? 0 : ((Math.sign(dy) || 1) * b.h) / 2
  const x1 = p.x + sx,
    y1 = p.y + sy,
    x2 = q.x - ex,
    y2 = q.y - ey
  const x = (x1 + x2) / 2,
    y = (y1 + y2) / 2
  const path = across
    ? 'M' + x1 + ' ' + y1 + ' C' + x + ' ' + y1 + ' ' + x + ' ' + y2 + ' ' + x2 + ' ' + y2
    : 'M' + x1 + ' ' + y1 + ' C' + x1 + ' ' + y + ' ' + x2 + ' ' + y + ' ' + x2 + ' ' + y2
  return { x1, y1, x2, y2, x, y, path, ...wire }
}
