export type Space = 'main' | 'sample'
export type Layer = { id: number; parent_id: number | null; name: string; object_count: number }
export const verificationNames = {
  passed: '有通过记录',
  failed: '重放失败',
  stale: '需复核',
  snapshot: '快照匹配',
  incomplete: '依赖未登记',
  unverified: '未登记',
}
export type Verification = keyof typeof verificationNames
export const manualReviewNames = {
  none: '未处理',
  pending: '待处理',
  confirmed: '已确认',
  waived: '已豁免',
}
export type ManualReview = keyof typeof manualReviewNames
export type Entry = {
  original_tags?: string[]
  verification?: Verification
  downstream_count?: number
  id: number
  name: string
  entity: 'layer' | 'object'
  version: string
  text: string
  kind: string
  layer_id: number
  position: number
  tags: string[]
  metadata: Record<string, unknown>
  preview: string
  description: string
  parent_id: number | null
  target_id: number
  resolved: boolean
  stale: boolean
  anchor?: { line_start: number; line_end: number; quote: string }
}
type Endpoint = { id: number; name: string; layer_id: number }
export const viewDirections = { outgoing: '它依赖什么', incoming: '谁用到了它', both: '两边都看' } as const
export type Direction = keyof typeof viewDirections
export type RefQuery = {
  neighborhood?: number
  direction?: Direction
  depth?: number
  relations?: string[]
  max_nodes?: number
}
export type RefNode = {
  layer_id?: number
  layer_name?: string
  status?: string
  distance?: number
  id: number
  symbol: string
  title: string
  kind: string
  x: number
  y: number
  w: number
  h: number
}
export type RefLayout = 'down' | 'right' | 'list'
export type RefEdge = {
  link_id?: number
  points?: [number, number][]
  label?: [number, number]
  id: number
  source: number
  target: number
  relation: string
  slot: number
  color: string
  dash: string
  x: number
  sy: number
  ty: number
}
export type RefDiagram = {
  available_relations: string[]
  relations: string[] | null
  direction: Direction
  depth: number
  max_nodes?: number
  hidden_nodes: number
  total_nodes: number
  truncated: boolean
  layout: RefLayout
  neighborhood?: number
  dense?: boolean
  fallback?: string
  nodes: RefNode[]
  edges: RefEdge[]
  lanes: number
  width: number
  height: number
  source: string
  revision: number
  custom: boolean
  problem?: string
}
export type Page = {
  references: RefDiagram
  layout: Record<number, { x: number; y: number }>
  revision: number
  portals: (Endpoint & { child?: boolean })[]
  layer: Entry
  objects: Entry[]
  notes: Entry[]
  links: Array<{ id: number; source: Endpoint; target: Endpoint; relation: string }>
  cursor: number
}
export type Index = { layers: Layer[]; annotation_count: number }
export type SearchResult = { items: Entry[]; total: number; next_offset: number | null }
export type Edit = {
  mode: 'layer' | 'object' | 'note' | 'link'
  entry?: Entry
  parent?: number
  target?: Entry
  line?: number
}
export type FinderMode = 'all' | 'notes' | 'stars'
export const spaceNames = { main: '我的工作簿', sample: '示例工作簿' }
export const kindNames: Record<string, string> = {
  text: '文字',
  lean: 'Lean',
  latex: '公式',
  annotation: '批注',
}
export async function request<T>(space: Space, op: string, args: object = {}): Promise<T> {
  const res = await fetch('/api/' + space + '/' + op, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-LayerWeave': 'math' },
    body: JSON.stringify(args),
  })
  if (!res.ok) throw Error((await res.json().catch(() => null))?.error || '请求失败，请检查本地服务')
  return res.json()
}
export function getRoot(notes: Entry[], item: Entry) {
  let cur = item
  for (let k = 0; k < notes.length; k++) {
    const parent = notes.find((n) => n.id === cur.target_id)
    if (!parent) break
    cur = parent
  }
  return cur
}
export function stripTags(s: string) {
  return s.split(/[,，\s]+/).filter(Boolean)
}
export async function copy(value: string) {
  await navigator.clipboard.writeText(value)
}
export function saveFile(content: string, file: string) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([content], { type: 'text/plain;charset=utf-8' }))
  a.download = file.replace(/[\\/:*?"<>|]/g, '_')
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 3000)
}
