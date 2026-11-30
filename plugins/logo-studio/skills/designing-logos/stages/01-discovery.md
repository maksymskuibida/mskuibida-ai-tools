# Stage 1 · Discovery

**Goal:** a one-page creative brief that every later stage is judged against, instead of taste alone.

**Inputs:** the README's brand context and the kickoff answers.

## Steps

1. **Questionnaire.** Build one gate page (`building-gate-pages`, `questions`) with about 12 questions. Mark a proposal on each but never pre-select it. Use real options only, multi-select where it fits, and a 5-step single choice where the answer is a scale. Cover:
   - **Audience:** who must the logo win over first?
   - **Personality:** three words.
   - **Scales:** warm ↔ technical, playful ↔ serious, local ↔ international, each 0 to 100.
   - **Form:** symbol plus wordmark, wordmark only, or emblem. Does the symbol have to work alone?
   - **The name:** how should its parts read (for example two halves of one name)?
   - **Colour wishes**, and colours to avoid.
   - **Never evoke:** a multi-select of real risks for this product.
   - **The large uses versus the small uses:** which ones win when they conflict?
   - **The success test:** how will the client know the logo is right?
2. **Twenty real logos, always.** A non-designer cannot name brands from memory, so never ask "which logos do you like" as open text. Show 20 real logos and let the client rate each big and small (Like / Not sure / Dislike):
   - **Mix the groups:** the product's field, calm and precise, warm and human, bold and playful, local institutions.
   - **The small view** of each brand is its real small form, its symbol or app icon, never the lockup shrunk. Cut the symbol out of the official file. Never redraw it.
   - **Sources:** official files, Wikimedia Commons or the brand's site. Spawn `logo-researcher` to collect the files and their sources.
3. **Read the pattern across the answers,** not each answer alone. In the first run the client liked exactly the logos that were a bare symbol when small. Name any tension between answers (for example liking the visibility of fast-food logos while ruling out the fast-food feel).
4. **Write `brief.md`:**
   - the job
   - who it must win over
   - personality, with the scale numbers
   - form
   - the taste it aims at: what the liked logos share
   - colour
   - must never evoke
   - where it lives and what wins
   - the success test

   Mark your interpretations so the client can correct them.

## Gate page

The brief on the page, with each interpretation flagged, and Approve or Request changes.

## Outputs

`brief.md` (version 1), the answers in the stage log in the client's own words, and the rated logos with their sources in `research/`.

## Exit criteria

The client approved the brief. Every flagged interpretation was confirmed or corrected.
