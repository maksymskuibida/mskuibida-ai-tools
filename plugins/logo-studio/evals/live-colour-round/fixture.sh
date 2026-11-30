#!/bin/bash
set -e
mkdir -p krume-logo/source krume-logo/exports krume-logo/boards krume-logo/delivery krume-logo/tools
cat > krume-logo/source/shape-frozen.svg <<'SVG'
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><path id="k-loaf" d="M20 120 Q20 40 100 40 Q180 40 180 120 Q180 160 100 160 Q20 160 20 120 Z" fill="#111"/><path d="M80 70 L80 140 M80 105 L120 70 M90 100 L125 140" stroke="#fff" stroke-width="12" stroke-linecap="round" fill="none"/></svg>
SVG
cat > krume-logo/README.md <<'MD'
# Krume logo

Sourdough bakery in Freiburg. Shape frozen at Gate 5 (source/shape-frozen.svg). Stage 6 (Colour) starts now. Uses: shop sign (white wall), paper bags (kraft brown #C8A27A), Instagram, a simple website with a white background.
MD
cat > krume-logo/brief.md <<'MD'
# Krume: creative brief (v1, approved)
- Words: honest, warm, crafted.
- Colour wishes: mustard yellow with a dark brown; avoid cold blues.
- The logo sits on white (sign, website) and on kraft paper.
MD
printf '# Stage log\n\n## Stage 5\n- 2026-11-30 · Stage 5 · freeze approved.\n' > krume-logo/stage-log.md
