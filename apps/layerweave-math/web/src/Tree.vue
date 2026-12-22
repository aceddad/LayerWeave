<script setup lang="ts">
import { computed } from 'vue'
import { Folder, FolderOpen, ChevronRight, FileText } from 'lucide-vue-next'
import type { Layer } from './model'
const props = defineProps<{ layers: Layer[]; parent: number | null; active?: number; collapsed: number[] }>()
const rows = computed(() => props.layers.filter((l) => l.parent_id === props.parent))
const children = (id: number) => props.layers.some((l) => l.parent_id === id)
const emit = defineEmits<{ select: [id: number]; toggle: [id: number] }>()
</script>
<template>
  <ul class="tree">
    <li v-for="row in rows" :key="row.id">
      <div class="branch" :class="{ selected: active === row.id, folder: children(row.id) }">
        <button
          v-if="children(row.id)"
          class="caret icon"
          :aria-expanded="!collapsed.includes(row.id)"
          :aria-label="(collapsed.includes(row.id) ? '展开' : '收起') + row.name"
          @click="emit('toggle', row.id)"
        >
          <ChevronRight :size="14" :class="{ turn: !collapsed.includes(row.id) }" />
        </button>
        <button
          @click="emit('select', row.id)"
          :title="row.name"
          :aria-current="active === row.id ? 'page' : undefined"
          class="tree-link"
        >
          <component
            :is="children(row.id) ? (collapsed.includes(row.id) ? Folder : FolderOpen) : FileText"
            :size="16"
          />
          <span class="ellipsis">{{ row.name }}</span>
        </button>
      </div>
      <Tree
        v-if="children(row.id) && !collapsed.includes(row.id)"
        :layers
        :active
        :collapsed
        :parent="row.id"
        @toggle="emit('toggle', $event)"
        @select="emit('select', $event)"
      />
    </li>
  </ul>
</template>
