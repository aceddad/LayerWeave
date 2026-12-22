<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  Sigma,
  AlignLeft,
  CodeXml,
  Copy,
  Check,
  MessageSquarePlus,
  Pencil,
  Maximize2,
  Minimize2,
  MessageSquare,
  WrapText,
} from 'lucide-vue-next'
import MathText from './MathText.vue'
import { copy, verificationNames, type Entry } from './model'
const p = defineProps<{ item: Entry; notes: Entry[]; focus?: Entry }>()
const emit = defineEmits<{
  edit: []
  verify: []
  note: [line?: number]
  open: [id: number]
  error: [message: string]
}>()
const kind = computed(() => p.item.kind)
const icon = computed(() => (kind.value === 'lean' ? CodeXml : kind.value === 'latex' ? Sigma : AlignLeft))
const copied = ref(false)
const wrap = ref(innerWidth < 768)
const enlarged = ref<HTMLDialogElement>()
async function copyCode() {
  try {
    await copy(p.item.text)
    copied.value = true
    setTimeout(() => (copied.value = false), 1800)
  } catch {
    emit('error', '复制失败，请直接选择代码复制')
  }
}
import { tokenize } from './lean'
const lines = computed(() =>
  p.item.text.split(/\r\n?|\n/).map((line, i) => {
    const marked = p.notes.find(
      (n) =>
        !n.stale && n.anchor && n.anchor.line_start <= i + 1 && n.anchor.line_end >= i + 1 && !n.resolved,
    )
    return {
      tokens: tokenize(line),
      marked,
    }
  }),
)
</script>
<template>
  <section
    class="entry"
    :id="'i' + item.id"
    :class="{ focused: focus?.target_id === item.id && !focus?.anchor }"
  >
    <div class="entry-head">
      <component
        :is="icon"
        :size="20"
        class="section-icon"
        :class="kind === 'lean' ? 'blue' : kind === 'latex' ? 'orange' : 'violet'"
      />
      <h2>{{ item.name }}</h2>
      <button
        v-if="item.verification && (kind === 'lean' || item.verification !== 'unverified')"
        class="review-pill"
        :data-state="item.verification"
        :aria-label="'核验记录 #' + item.id"
        @click="emit('verify')"
      >
        {{ verificationNames[item.verification] }}
      </button>
      <button class="note-count" v-if="notes.length" title="查看批注" @click="emit('open', notes[0].id)">
        <MessageSquare :size="14" />{{ notes.length }}
      </button>
      <div class="tools">
        <button class="icon" title="添加批注" aria-label="添加批注" @click="emit('note')">
          <MessageSquarePlus :size="16" />
        </button>
        <button class="icon" title="编辑对象" aria-label="编辑对象" @click="emit('edit')">
          <Pencil :size="15" />
        </button>
      </div>
    </div>
    <div v-if="kind === 'latex'" class="formula"><MathText display :text="item.text" /></div>
    <template v-else-if="kind === 'lean'">
      <div class="code-box" :class="{ wrap }">
        <div class="code-head">
          <span class="lean-symbol" aria-hidden="true">λ</span> Lean 4
          <span class="decl-name ellipsis" v-if="item.metadata?.declaration">{{
            item.metadata.declaration
          }}</span>
          <div class="tools">
            <button
              class="icon"
              title="自动换行"
              aria-label="自动换行"
              :aria-pressed="wrap"
              @click="wrap = !wrap"
            >
              <WrapText :size="16" />
            </button>
            <button class="icon" title="复制代码" aria-label="复制代码" @click="copyCode">
              <component :is="copied ? Check : Copy" :size="16" />
            </button>
            <button class="icon" title="展开代码" aria-label="展开代码" @click="enlarged?.showModal()">
              <Maximize2 :size="16" />
            </button>
          </div>
        </div>
        <pre
          role="region"
          tabindex="0"
          :aria-label="item.name"
        ><code><span v-for="(line,i) in lines" :key="i" class="code-line" :id="'i'+item.id+'L'+(i+1)" :class="{marked:line.marked,active:focus?.target_id===item.id&&focus?.anchor&&!focus.stale&&focus.anchor.line_start<=i+1&&focus.anchor.line_end>=i+1}"><button class="line-no" :title="'批注第 '+(i+1)+' 行'" :aria-label="'批注第 '+(i+1)+' 行'" @click="emit('note',i+1)">{{i+1}}</button><span class="syntax"><span v-for="(t,j) in line.tokens" :key="j" :class="t.c">{{t.v}}</span></span><button v-if="line.marked?.anchor?.line_start===i+1" class="line-note" title="查看行批注" aria-label="查看行批注" @click="emit('open',line.marked.id)"><MessageSquare :size="14"/></button></span></code></pre>
      </div>
      <dialog ref="enlarged" class="large-code" :aria-label="item.name">
        <div class="modal-head">
          <h1>{{ item.name }}</h1>
          <button class="icon" aria-label="复制" @click="copyCode">
            <component :is="copied ? Check : Copy" /></button
          ><button class="icon" aria-label="还原" @click="enlarged?.close()"><Minimize2 /></button>
        </div>
        <pre
          role="region"
          tabindex="0"
          :aria-label="item.name"
        ><code><span v-for="(line,i) in lines" :key="i" class="code-line"><span class="line-no">{{i+1}}</span><span class="syntax"><span v-for="(t,j) in line.tokens" :key="j" :class="t.c">{{t.v}}</span></span></span></code></pre>
      </dialog>
    </template>
    <div v-else class="prose"><MathText :text="item.text" /></div>
  </section>
</template>
