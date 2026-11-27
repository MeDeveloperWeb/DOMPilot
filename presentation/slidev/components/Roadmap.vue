<script setup lang="ts">
const phases = [
  { n: 0, t: 'Setup', st: 'done' },
  { n: 1, t: 'DOM Extractor', st: 'done' },
  { n: 2, t: 'Dataset prep', st: 'next' },
  { n: 3, t: 'Model + training', st: '' },
  { n: 4, t: 'Evaluation', st: '' },
  { n: 5, t: 'Runtime loop', st: '' },
  { n: 6, t: 'Planner', st: '' },
  { n: 7, t: 'Report + demo', st: '' },
]
</script>

<template>
  <div class="road">
    <div class="track">
      <div class="fill" v-motion :initial="{ width: '0%' }" :enter="{ width: '21.5%', transition: { duration: 900, delay: 300 } }"></div>
    </div>
    <div class="steps">
      <div v-for="(p, i) in phases" :key="p.n" class="step" v-motion
        :initial="{ opacity: 0, y: 10 }" :enter="{ opacity: 1, y: 0, transition: { delay: 150 + i * 90 } }">
        <div class="progress-dot" :class="p.st"></div>
        <div class="t"><span class="muted">P{{ p.n }}</span><br>{{ p.t }}</div>
        <div v-if="p.st === 'next'" class="nx">next</div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.road { width: 100%; position: relative; }
.track { position: absolute; left: 6.25%; right: 6.25%; top: 0.42rem; height: 2px; background: #3A4452; }
.fill { height: 100%; background: #4CC38A; }
.steps { display: flex; justify-content: space-between; position: relative; }
.step { flex: 1; display: flex; flex-direction: column; align-items: center; text-align: center; font-size: 0.85rem; line-height: 1.25; }
.step .t { margin-top: 0.45rem; }
.nx { font-size: 0.7rem; color: #F2A541; margin-top: 0.2rem; letter-spacing: 0.08em; text-transform: uppercase; }
</style>
