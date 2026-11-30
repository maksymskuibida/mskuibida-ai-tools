---
name: packaging-brand-delivery
description: Builds a brand delivery package from frozen logo files. The package holds lockups and colour versions as SVG, PDF and PNG, a favicon set with a simplified 16 px icon, Android adaptive icon layers, social images, colour and type tokens for the web, a README and a short brand guide with clear space and minimum sizes. It is checked by eye, then delivered as files or as a pull request into the right repository. Use when a logo is approved and its files are needed, or when a delivery must be rebuilt after a change.
---

# Packaging brand delivery

`SCRIPTS` means `${CLAUDE_PLUGIN_ROOT}/scripts`. If your brief gives a settings command, run its `amendments` first and follow them. Build from frozen files only. A package built before the shape and colour freezes has to be rebuilt.

## Build

1. **Write `delivery/spec.json`** (full shape in the docstring of `SCRIPTS/deliver.py`):
   - **`symbol` and `lockups`:** each as `{"full", "one-colour", "reversed"}`.
   - **`favicon16`:** the simplified small symbol, if Stage 5 made one.
   - **`palette`:** names, hex values and roles, all passing contrast.
   - **`type`:** family, weights, source URL, roles.
   - **`appIcon`:** foreground, background, monochrome, `fit: "safe"`.
   - **`social`.**
   - **`clearSpace` and `minSize`:** for example "the height of the symbol's bowl" and "24 px / 8 mm".
   - **`strings`:** the README headings in the language the client's team reads.
2. **Run** `python3 SCRIPTS/deliver.py delivery/spec.json --out delivery`. Read every warning:
   - **"Not a true cut-out":** a version has a filled background where it should be transparent.
   - **"One-colour uses several colours"**
   - **"Foreground outside the safe circle":** Android will crop it. Use `fit: "safe"` or fix the art.
3. **Write the brand guide** (`delivery/brand-guide.md`), short, in the team's language:
   - the logo and its idea in two lines
   - the versions and when to use each
   - clear space and minimum sizes
   - colours with roles and contrast ratios
   - type
   - don'ts, with pictures where useful: no stretching, no recolouring, no effects, never the lockup shrunk for small uses

## Check by eye (Read each)

- `favicon/` at 16 and 32 px on a light and a dark tab (`smallsizes.py`)
- the Android foreground over its background, with the safe circle in mind
- one PNG of each lockup in each colour version
- `tokens/colors.css`, against the palette

## Deliver

- **Files only:** the package stays in `delivery/`. Send the forwardable files the client listed at kickoff to the chat.
- **A repository:**
  1. Check access: `gh repo view <repo> --json viewerPermission`.
  2. With WRITE, MAINTAIN or ADMIN, clone it, make a branch, copy the package where the client said, commit and open a pull request. Never push to main.
  3. Without write access, fork the repository and open the pull request from the fork.
  4. Ask before creating a repository that does not exist.
  5. Never delete files the repository already has without the client's yes.

## Hand back

The package path or the PR link, the warnings and what you did about them, and what you checked by eye. Under 200 words.
