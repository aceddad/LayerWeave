<script setup lang="ts">
// Project the graph of a damped wave into a small mathematical engraving.
const curves: string[] = []
function line(a: number, swap: boolean) {
  const pts = []
  for (let j = 0; j <= 90; j++) {
    const b = (j - 45) / 45
    const [x, y] = swap ? [a, b] : [b, a]
    const z = Math.sin(3 * x + 0.38) * Math.cos(2.7 * y) * Math.exp(-0.28 * (x * x + y * y))
    pts.push((128 + 94 * x - 63 * y).toFixed(1) + ',' + (87 + 12 * x + 33 * y - 51 * z).toFixed(1))
  }
  curves.push('M' + pts.join('L'))
}
for (let i = -18; i <= 18; i++) {
  line(i / 18, false)
  line(i / 18, true)
}
</script>
<template>
  <svg class="surface" viewBox="0 0 256 142" fill="none" aria-hidden="true">
    <path v-for="(d, i) in curves" :key="i" :d="d" stroke="currentColor" stroke-width=".65" />
  </svg>
</template>
