<script setup lang="ts">
export type Trace = {
  root_id: number
  nodes: number[]
  labels: string[]
  relations: string[]
  graph?: string
  reasons?: string[]
}
defineProps<{ paths: Trace[]; root?: number }>()
defineEmits<{ jump: [id: number] }>()
</script>
<template>
  <div class="traces">
    <div class="path" v-for="p in paths.filter((t) => !root || root === t.root_id)" :key="p.root_id">
      <div class="path-title">
        {{ p.graph === 'before' ? '原依赖路径' : p.nodes.length > 1 ? '最短影响路径' : '直接变化源' }} ·
        {{ p.nodes.length - 1 }} 步
      </div>
      <ol>
        <li v-for="(node, j) in p.nodes" :key="node">
          <span v-if="j" class="rel">{{ p.relations[j - 1] }} →</span>
          <button
            type="button"
            @click="$emit('jump', node)"
            :title="p.labels[j]"
            :aria-label="'打开对象 #' + node"
          >
            <b>#{{ node }}</b
            ><span>{{ p.labels[j] }}</span>
          </button>
        </li>
      </ol>
    </div>
  </div>
</template>
<style scoped>
.path {
  margin: 12px 0;
  padding: 16px 18px;
  background: #f7f8fb;
  border: 1px solid #e6e8ef;
  border-radius: 11px;
}
.path-title {
  color: #606674;
  font-size: 12px;
  font-weight: 550;
  margin-bottom: 10px;
}
ol {
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
li {
  display: flex;
  align-items: center;
  gap: 8px;
  max-width: 100%;
  min-width: 0;
}
.rel {
  color: var(--gray);
  white-space: nowrap;
  font-size: 12px;
}
li button {
  border: 1px solid #d9dce6;
  border-radius: 7px;
  background: white;
  font-size: 13px;
  gap: 6px;
  padding: 9px 10px;
  min-width: 0;
}
li:last-child button {
  color: #a43e18;
  background: #fff2e9;
  border-color: #efba96;
}
li button:hover {
  border-color: var(--orange);
}
b {
  font: 12px var(--mono);
  color: #616a84;
}
li button span {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  max-width: 185px;
}
@media (max-width: 550px) {
  ol,
  li {
    flex-direction: column;
    align-items: flex-start;
  }
  .rel {
    margin-left: 10px;
  }
}
</style>
