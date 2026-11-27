<script setup lang="ts">
// System architecture (synopsis Fig. 2). Reveals along the data flow with clicks.
</script>

<template>
  <div class="arch">
    <svg viewBox="0 -26 920 426" width="100%" height="100%">
      <defs>
        <marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0 0 L10 5 L0 10 z" fill="#8B98A5" />
        </marker>
      </defs>

      <!-- 1 goal -->
      <g v-click="1">
        <rect x="10" y="300" width="190" height="64" rx="8" fill="#1A2029" stroke="#3A4452" stroke-width="1.5"/>
        <text x="105" y="326" class="lbl">User goal</text>
        <text x="105" y="346" class="sub">"Flights Delhi → Mumbai"</text>
      </g>
      <!-- 2 planner -->
      <g v-click="2">
        <path d="M105 300 V124" class="arr"/>
        <rect x="10" y="60" width="190" height="64" rx="8" fill="rgba(91,156,246,0.12)" stroke="#5B9CF6" stroke-width="1.5"/>
        <text x="105" y="86" class="lbl">LLM Planner</text>
        <text x="105" y="106" class="sub">splits goal into steps</text>
      </g>
      <!-- 3 dompilot -->
      <g v-click="3">
        <path d="M200 92 H318" class="arr"/>
        <text x="259" y="80" class="note">step instruction</text>
        <rect x="320" y="20" width="300" height="150" rx="10" fill="rgba(76,195,138,0.08)" stroke="#4CC38A" stroke-width="1.5"/>
        <text x="470" y="12" class="ttl">DOMPilot (executor)</text>
        <rect x="335" y="50" width="90" height="100" rx="6" fill="rgba(76,195,138,0.18)" stroke="#4CC38A"/>
        <text x="380" y="105" class="lbl">Encoder</text>
        <g v-for="(h, i) in ['Element head', 'Operation head', 'Value head']" :key="h">
          <rect x="460" :y="46 + i * 36" width="145" height="28" rx="5" fill="rgba(76,195,138,0.18)" stroke="#4CC38A"/>
          <text x="532" :y="65 + i * 36" class="lbl small">{{ h }}</text>
          <path :d="`M425 ${60 + i * 36} H458`" class="arr"/>
        </g>
      </g>
      <!-- 4 exec -->
      <g v-click="4">
        <path d="M620 92 H718" class="arr"/>
        <text x="669" y="80" class="note">typed action</text>
        <rect x="720" y="60" width="190" height="64" rx="8" fill="rgba(242,165,65,0.12)" stroke="#F2A541" stroke-width="1.5"/>
        <text x="815" y="86" class="lbl">Execution Engine</text>
        <text x="815" y="106" class="sub">Playwright</text>
      </g>
      <!-- 5 web -->
      <g v-click="5">
        <path d="M815 124 V298" class="arr"/>
        <text x="828" y="200" class="note left">click / type /</text>
        <text x="828" y="216" class="note left">select / scroll</text>
        <rect x="720" y="300" width="190" height="64" rx="8" fill="#1A2029" stroke="#3A4452" stroke-width="1.5"/>
        <text x="815" y="326" class="lbl">Web page</text>
        <text x="815" y="346" class="sub">in Chrome</text>
      </g>
      <!-- 6 extractor -->
      <g v-click="6">
        <path d="M720 332 H562" class="arr"/>
        <text x="641" y="322" class="note">page state</text>
        <rect x="370" y="300" width="190" height="64" rx="8" fill="rgba(242,165,65,0.12)" stroke="#F2A541" stroke-width="1.5"/>
        <text x="465" y="326" class="lbl">DOM Extractor</text>
        <text x="465" y="346" class="sub">numbered element list</text>
        <path d="M465 300 V172" class="arr"/>
        <text x="478" y="240" class="note left">elements</text>
      </g>
      <!-- 7 loop -->
      <g v-click="7">
        <path d="M815 60 V-8 H105 V58" class="arr dashed"/>
        <text x="460" y="-13" class="note">step result / done</text>
      </g>
    </svg>
  </div>
</template>

<style scoped>
.arch { width: 100%; height: 100%; }
.lbl { fill: #E6EDF3; font-size: 15px; text-anchor: middle; font-family: inherit; }
.lbl.small { font-size: 13px; }
.sub { fill: #8B98A5; font-size: 12px; text-anchor: middle; }
.ttl { fill: #4CC38A; font-size: 13px; text-anchor: middle; letter-spacing: 0.04em; }
.note { fill: #8B98A5; font-size: 12px; font-style: italic; text-anchor: middle; }
.note.left { text-anchor: start; }
.arr { fill: none; stroke: #8B98A5; stroke-width: 1.6; marker-end: url(#ah); }
.arr.dashed { stroke-dasharray: 5 4; }
svg g.slidev-vclick-target { transition: opacity 0.4s ease; }
</style>
