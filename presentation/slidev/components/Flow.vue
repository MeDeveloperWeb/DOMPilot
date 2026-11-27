<script setup lang="ts">
// Horizontal pipeline: boxes joined by arrows. Each box reveals on click when `clicks` is true.
defineProps<{
  items: { label: string; sub?: string; kind?: string }[]
  clicks?: boolean
  size?: string
}>()
</script>

<template>
  <div class="flow" :style="{ fontSize: size || '1rem' }">
    <template v-for="(it, i) in items" :key="i">
      <div v-if="i > 0" class="arrow" v-motion
        :initial="{ opacity: 0, x: -10 }" :enter="{ opacity: 1, x: 0, transition: { delay: 120 * i } }">
        <svg width="34" height="14" viewBox="0 0 34 14"><path d="M0 7 H26 M20 1 L30 7 L20 13" fill="none" stroke="#8B98A5" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
      </div>
      <component :is="clicks ? 'v-click' : 'div'">
        <div class="box" :class="it.kind || 'grey'" v-motion
          :initial="{ opacity: 0, scale: 0.85, y: 12 }"
          :enter="{ opacity: 1, scale: 1, y: 0, transition: { type: 'spring', stiffness: 220, damping: 18, delay: clicks ? 0 : 120 * i } }">
          <span>{{ it.label }}</span>
          <small v-if="it.sub">{{ it.sub }}</small>
        </div>
      </component>
    </template>
  </div>
</template>

<style scoped>
.flow { display: flex; align-items: center; flex-wrap: nowrap; gap: 0.35em; }
.arrow { display: flex; align-items: center; }
.flow .box { font-size: 1em; min-width: 6.2em; }
</style>
