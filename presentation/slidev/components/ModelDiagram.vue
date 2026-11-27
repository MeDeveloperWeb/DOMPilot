<script setup lang="ts">
// Inside DOMPilot (synopsis Fig. 4): input pair → encoder → three heads → typed output.
const heads = [
  { t: 'Element head', s: 'score + softmax → target t', in: 'h₀ … hₙ' },
  { t: 'Operation head', s: 'CLICK / TYPE / SELECT / SCROLL / DONE', in: 'hₜ' },
  { t: 'Value head', s: 'span start / end in instruction', in: 'tokens of q' },
]
</script>

<template>
  <div class="model">
    <v-click>
      <div class="row mono input">[CLS] type Delhi in origin [SEP] [1] input "Where from?"</div>
      <div class="cap">one pair per element i = 0 … N</div>
    </v-click>
    <v-click>
      <div class="down"></div>
      <div class="row enc"><span>Pretrained encoder (MiniLM / DeBERTa)</span><span class="tag">borrowed, fine-tuned</span></div>
    </v-click>
    <div class="heads">
      <v-click v-for="(h, i) in heads" :key="h.t">
        <div class="head">
          <div class="down"><span class="hl">{{ h.in }}</span></div>
          <div class="box green">
            <span>{{ h.t }}</span>
            <small>{{ h.s }}</small>
          </div>
        </div>
      </v-click>
    </div>
    <v-click>
      <div class="down"></div>
      <div class="row mono out">{ op: TYPE, target: 1, value: "Delhi", conf: 0.94 }</div>
    </v-click>
  </div>
</template>


<style scoped>
.model { display: flex; flex-direction: column; align-items: center; width: 100%; }
.row { width: 100%; text-align: center; padding: 0.55rem 0.8rem; border-radius: 8px; border: 1.5px solid #3A4452; background: #1A2029; font-size: 1rem; }
.row.input { font-size: 0.88rem; white-space: nowrap; }
.row.enc { border-color: #4CC38A; background: rgba(76,195,138,0.10); display: flex; justify-content: space-between; align-items: center; }
.row.out { border-color: #F2A541; background: rgba(242,165,65,0.10); }
.tag { font-size: 0.75rem; color: #8B98A5; white-space: nowrap; }
.cap { font-size: 0.8rem; color: #8B98A5; font-style: italic; text-align: center; margin-top: 0.25rem; }
.down { height: 1.6rem; width: 100%; display: flex; justify-content: center; align-items: center; position: relative; }
.down::before { content: ''; position: absolute; left: 50%; top: 0; bottom: 0; width: 1.5px; background: #8B98A5; }
.down::after { content: ''; position: absolute; left: 50%; bottom: 0; transform: translateX(-50%); border: 5px solid transparent; border-top: 7px solid #8B98A5; }
.hl { position: relative; z-index: 1; font-size: 0.75rem; color: #8B98A5; font-style: italic; background: #0F1419; padding: 0 0.3rem; margin-left: 3rem; }
.heads { display: flex; gap: 0.8rem; width: 100%; }
.heads > * { flex: 1; }
.head { display: flex; flex-direction: column; align-items: stretch; }
.head .box { width: 100%; font-size: 0.98rem; }
</style>
