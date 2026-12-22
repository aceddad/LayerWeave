<script setup lang="ts">
import katex from 'katex'
import { computed } from 'vue'
const p = defineProps<{ text: string; display?: boolean }>()
function render(value: string, block: boolean) {
  try {
    return katex.renderToString(value, {
      displayMode: block,
      trust: false,
      throwOnError: true,
      strict: 'ignore',
      maxExpand: 500,
      maxSize: 30,
    })
  } catch {
    return null
  }
}
const parts = computed(() => {
  if (p.display) return [{ html: render(p.text, true), value: p.text, code: false }]
  return p.text.split(/(\$\$[\s\S]*?\$\$|\$[^$\n]+\$|\x60[^\x60\n]+\x60)/g).map((value) => {
    const block = value.startsWith('$$')
    return {
      value,
      code: value.startsWith('\x60'),
      html:
        value.startsWith('$') && value.endsWith('$')
          ? render(block ? value.slice(2, -2) : value.slice(1, -1), block)
          : null,
    }
  })
})
</script>
<template>
  <template v-for="(part, i) in parts" :key="i">
    <span v-if="part.html" v-html="part.html"></span>
    <code v-else-if="part.code">{{ part.value.slice(1, -1) }}</code>
    <span v-else>{{ part.value }}</span>
  </template>
</template>
