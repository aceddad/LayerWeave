<script setup lang="ts">
import { computed, ref, nextTick } from 'vue'
import {
  MessagesSquare,
  ArrowUp,
  Link2,
  ChevronDown,
  Plus,
  ArrowUpRight,
  CheckCircle2,
  ArrowRight,
  CornerDownRight,
  Pencil,
  Reply,
  X,
  MessageSquare,
  Check,
  TextQuote,
} from 'lucide-vue-next'
import { request, getRoot, type Page, type Space, type Entry, type Edit } from './model'
import MathText from './MathText.vue'
const p = defineProps<{ page: Page; space: Space; active?: Entry }>()
const emit = defineEmits<{
  close: []
  edit: [spec: Edit]
  jump: [id: number]
  focus: [n: Entry]
  changed: []
  error: [message: string]
}>()
const tab = ref<'notes' | 'links'>('notes')
const filter = ref('全部批注')
const roots = computed(() =>
  p.page.notes.filter((n) => [p.page.layer, ...p.page.objects].some((it) => it.id === n.target_id)),
)
const threads = computed(() =>
  roots.value.filter(
    (n) =>
      filter.value === '全部批注' ||
      (filter.value === '需复核' ? n.stale : filter.value === '已解决' ? n.resolved : !n.resolved),
  ),
)
const replies = (note: Entry) =>
  p.page.notes.filter((n) => n.id !== note.id && getRoot(p.page.notes, n).id === note.id)
const target = (n: Entry) => [p.page.layer, ...p.page.objects].find((t) => t.id === n.target_id)
const text = ref(''),
  dest = ref(p.page.layer.id),
  reply = ref<Entry>(),
  busy = ref(false),
  box = ref<HTMLTextAreaElement>()
const hidden = ref<number[]>([])
function fold(id: number) {
  hidden.value = hidden.value.includes(id) ? hidden.value.filter((x) => x !== id) : [...hidden.value, id]
}
function startReply(n: Entry) {
  reply.value = n
  box.value?.focus()
}
async function send() {
  if (busy.value || !text.value.trim()) return
  busy.value = true
  try {
    await request(p.space, 'annotate', { target_id: reply.value?.id ?? dest.value, text: text.value.trim() })
    if (reply.value) hidden.value = hidden.value.filter((x) => x !== getRoot(p.page.notes, reply.value!).id)
    text.value = ''
    reply.value = undefined
    filter.value = '全部批注'
    emit('changed')
  } catch (e) {
    emit('error', (e as Error).message)
  } finally {
    busy.value = false
  }
}
async function resolve(n: Entry) {
  try {
    await request(p.space, 'edit_item', { item_id: n.id, expected_version: n.version, resolved: !n.resolved })
    emit('changed')
  } catch (e) {
    emit('error', (e as Error).message)
  }
}
async function reveal(n: Entry) {
  tab.value = 'notes'
  filter.value = '全部批注'
  const root = getRoot(p.page.notes, n)
  hidden.value = hidden.value.filter((x) => x !== root.id)
  await nextTick()
  document.getElementById('n' + root.id)?.scrollIntoView({ block: 'nearest' })
}
defineExpose({ reveal })
</script>
<template>
  <aside class="inspector" aria-label="批注与关联">
    <div class="tabs">
      <button :aria-pressed="tab === 'notes'" @click="tab = 'notes'">
        <MessageSquare :size="16" />批注<span>{{ roots.length }}</span>
      </button>
      <button :aria-pressed="tab === 'links'" @click="tab = 'links'">
        <Link2 :size="17" />关联<span>{{ page.links.length }}</span>
      </button>
      <button class="icon compact-close" aria-label="关闭侧栏" @click="emit('close')">
        <X :size="17" />
      </button>
    </div>
    <template v-if="tab === 'notes'">
      <div class="aside-tools">
        <label class="select-wrap"
          >{{ filter }}<ChevronDown :size="14" />
          <select aria-label="筛选批注" v-model="filter">
            <option>全部批注</option>
            <option>未解决</option>
            <option>已解决</option>
            <option>需复核</option>
          </select>
        </label>
        <button
          class="icon"
          aria-label="新建批注"
          title="新建批注"
          @click="emit('edit', { mode: 'note', target: page.layer })"
        >
          <Plus :size="18" />
        </button>
      </div>
      <div class="thread-list">
        <article
          v-for="(n, i) in threads"
          :key="n.id"
          :id="'n' + n.id"
          class="thread"
          :class="{ selected: active?.id === n.id, resolved: n.resolved }"
        >
          <div class="thread-top">
            <button class="source" :class="{ code: target(n)?.kind === 'lean' }" @click="emit('focus', n)">
              <TextQuote v-if="target(n)?.kind !== 'lean'" :size="14" /><span v-else class="mono"
                >&lt;/&gt;</span
              >
              <span class="ellipsis"
                >{{ target(n)?.id === page.layer.id ? '整题' : target(n)?.name
                }}{{
                  n.anchor
                    ? ' · 第 ' +
                      n.anchor.line_start +
                      (n.anchor.line_end !== n.anchor.line_start ? '–' + n.anchor.line_end : '') +
                      ' 行'
                    : ''
                }}</span
              >
              <ArrowUpRight :size="13" />
            </button>
            <button
              class="icon done"
              :class="{ green: n.resolved }"
              :aria-label="n.resolved ? '重新打开' : '标为已解决'"
              :title="n.resolved ? '重新打开' : '标为已解决'"
              @click="resolve(n)"
            >
              <CheckCircle2 :size="17" />
            </button>
          </div>
          <button v-if="n.anchor" class="excerpt" @click="emit('focus', n)" :title="n.anchor.quote">
            {{ n.anchor.quote.trim() }}
          </button>
          <p><MathText :text="n.text" /></p>
          <div class="thread-bottom">
            <span v-if="n.resolved" class="green"><Check :size="14" />已解决</span>
            <span v-if="n.stale" class="tag warn">需复核</span
            ><span v-for="t in n.tags" :key="t" class="tag" :class="{ mint: i % 2 }">{{ t }}</span>
            <div class="tools">
              <button
                class="icon"
                title="编辑批注"
                aria-label="编辑批注"
                @click="emit('edit', { mode: 'note', entry: n, target: target(n) })"
              >
                <Pencil :size="14" />
              </button>
              <button class="icon" title="回复" aria-label="回复" @click="startReply(n)">
                <Reply :size="16" />
              </button>
            </div>
          </div>
          <div v-if="replies(n).length" class="replies">
            <button class="fold" @click="fold(n.id)" :aria-expanded="!hidden.includes(n.id)">
              <MessagesSquare :size="14" />{{ replies(n).length }} 条回复<ChevronDown
                :size="14"
                :class="{ up: !hidden.includes(n.id) }"
              />
            </button>
            <template v-if="!hidden.includes(n.id)">
              <div class="reply" v-for="r in replies(n)" :key="r.id">
                <CornerDownRight :size="14" />
                <div>
                  <small v-if="r.target_id !== n.id"
                    >回复「{{ page.notes.find((v) => v.id === r.target_id)?.text.slice(0, 16) }}」</small
                  ><MathText :text="r.text" />
                  <div class="tools">
                    <button
                      class="icon"
                      aria-label="编辑回复"
                      @click="
                        emit('edit', {
                          mode: 'note',
                          entry: r,
                          target: page.notes.find((x) => x.id === r.target_id),
                        })
                      "
                    >
                      <Pencil :size="13" /></button
                    ><button class="icon" aria-label="继续回复" @click="startReply(r)">
                      <Reply :size="14" />
                    </button>
                  </div>
                </div>
              </div>
            </template>
          </div>
        </article>
        <p class="empty" v-if="!threads.length">暂无{{ filter === '全部批注' ? '' : filter }}批注</p>
      </div>
      <form class="composer" @submit.prevent="send">
        <div class="input-box">
          <div v-if="reply" class="replying">
            <span class="ellipsis">回复「{{ reply.text }}」</span
            ><button class="icon" aria-label="取消回复" type="button" @click="reply = undefined">
              <X :size="14" />
            </button>
          </div>
          <textarea
            aria-label="批注内容"
            rows="2"
            ref="box"
            v-model="text"
            placeholder="写下批注…"
            @keydown.ctrl.enter.prevent="!$event.isComposing && send()"
          ></textarea>
          <div>
            <label class="select-wrap" v-if="!reply"
              ><MessageSquare :size="14" />{{
                dest === page.layer.id ? '整题' : page.objects.find((o) => o.id === dest)?.name
              }}<ChevronDown :size="13" />
              <select aria-label="批注位置" v-model="dest">
                <option :value="page.layer.id">整题</option>
                <option v-for="o in page.objects" :value="o.id">{{ o.name }}</option>
              </select></label
            >
            <button
              class="send"
              aria-label="发送批注"
              title="发送批注 (Ctrl+Enter)"
              :disabled="busy || !text.trim()"
            >
              <ArrowUp :size="18" />
            </button>
          </div>
        </div>
      </form>
    </template>
    <template v-else>
      <div class="aside-tools">
        <span>双向关联</span
        ><button class="icon" title="新建关联" aria-label="新建关联" @click="emit('edit', { mode: 'link' })">
          <Plus :size="18" />
        </button>
      </div>
      <div class="thread-list">
        <article v-for="l in page.links" :key="l.id" class="thread link">
          <button @click="emit('jump', l.source.id)">{{ l.source.name }}<ArrowUpRight :size="14" /></button>
          <span><ArrowRight :size="15" />{{ l.relation }}</span>
          <button @click="emit('jump', l.target.id)">{{ l.target.name }}<ArrowUpRight :size="14" /></button>
        </article>
        <p v-if="!page.links.length" class="empty">暂无关联</p>
      </div>
    </template>
  </aside>
</template>
