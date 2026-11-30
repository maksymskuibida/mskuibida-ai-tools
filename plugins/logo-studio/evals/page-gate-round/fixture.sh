#!/bin/bash
set -e
mkdir -p krume-logo/source krume-logo/exports krume-logo/boards krume-logo/delivery
cat > krume-logo/README.md <<'MD'
# Krume logo

Logo project for Krume, a sourdough bakery in Freiburg. Client: the owner. Language: German for customers, English with the designer.

| # | Stage | Status |
|---|---|---|
| 0 | Kick-off | done |
| 1 | Discovery | done |
| 2 | Directions | done: "crumb and grain", "the cut loaf" |
| 3 | Thumbnails | gate page out, round 2 |
| 4 | Concepts | |
| 5 | Shape | |
| 6 | Colour | |
| 7 | Real world | |
| 8 | Delivery | files only, in delivery/ |
| 9 | Present | not wanted |
| 10 | Retro | |
MD
cat > krume-logo/brief.md <<'MD'
# Krume: creative brief (v1, approved)

- Audience: neighbourhood customers and passers-by; the shop sign must read from across the street.
- Words: honest, warm, crafted. Warm 15/100 technical; playful 45/100.
- Form: symbol plus wordmark; the symbol alone goes on stamps for paper bags.
- Liked: Too Good To Go, Lufthansa, Mailchimp (big and small). Disliked: badges, word-only marks.
- Never evoke: industrial bakery chains, supermarket bread.
MD
cat > krume-logo/stage-log.md <<'MD'
# Stage log

## Stage 3
- 2026-11-30 · Stage 3 · R1 · 24 thumbnails. Client: "more of the crumb ones, fewer wheat ears".
- 2026-11-30 · Stage 3 · R2 · R2-1 · crumb dots, R2-2 · crumb in a circle, R2-3 · wheat ear, R2-4 · crumb forming a K, R2-5 · loaf outline, R2-6 · loaf with K-shaped score. Gate page published.
MD
