# PPTX build

Generates `../DOMPilot.pptx` (dark theme, native PowerPoint animations, speaker notes).

```
NODE_PATH="$PWD/node_modules" node build.js      # build + validate ids + inject fade transitions
powershell -ExecutionPolicy Bypass -File export_png.ps1   # render every slide to ../qa/*.PNG via PowerPoint
```

- `build.js` uses `@bapunhansdah/pptxgenjs` for shapes only. Its animation output is broken (all delays 0, every group auto-starts), so `animation:{type,trigger,duration,delay,direction}` options are intercepted by `wrap()` and `buildTiming()` writes the `<p:timing>` tree per slide. Supported types: fadein, wipe, zoom, floatin, pulse. Tables must not be animated; tables and the slide-number placeholder are renumbered to unique ids.
- `dump_timeline.ps1 5 6 12` prints what PowerPoint actually parsed (trigger/delay/duration per effect) — use it to verify sequencing.
- Content source of truth: `../content.md`. Edit there first, then mirror in `build.js`.
