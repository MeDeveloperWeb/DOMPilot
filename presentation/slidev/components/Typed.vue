<script setup lang="ts">
// Types `text` character by character when its slide becomes current.
import { ref, watch, onMounted } from 'vue'
import { useSlideContext } from '@slidev/client'

const props = defineProps<{ text: string; speed?: number; delay?: number }>()
const { $page, $nav } = useSlideContext()
const shown = ref('')
let timer: any = null

function start() {
  clearInterval(timer)
  shown.value = ''
  let i = 0
  setTimeout(() => {
    timer = setInterval(() => {
      i++
      shown.value = props.text.slice(0, i)
      if (i >= props.text.length) clearInterval(timer)
    }, props.speed ?? 28)
  }, props.delay ?? 400)
}

watch(() => $nav.currentPage, (p) => { if (p === $page.value) start() })
onMounted(() => { if ($nav.currentPage === $page.value) start(); else shown.value = props.text })
</script>

<template>
  <pre class="typed mono"><code>{{ shown }}<span class="cursor">▍</span></code></pre>
</template>

<style scoped>
.typed { margin: 0; padding: 0.8rem 1rem; font-size: 1.05rem; line-height: 1.5; color: #E6EDF3; background: #1A2029; border: 1px solid #263040; border-radius: 8px; white-space: pre-wrap; }
.cursor { color: #4CC38A; animation: blink 1s steps(1) infinite; }
@keyframes blink { 50% { opacity: 0; } }
</style>
