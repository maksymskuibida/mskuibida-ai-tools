# Stage 8 · Delivery

**Goal:** a delivery package the client's website, apps and partners use as is, placed where kickoff said.

**Inputs:** the frozen files, `palette.json`, the type choice, the delivery destination from kickoff.

## Steps

1. **Package.** Spawn `logo-renderer` with a `deliver.py` spec (`packaging-brand-delivery`). The package holds:
   - **Lockups and colour versions:** full colour, one colour, reversed.
   - **Exports:** SVG, PDF and PNG at the usual sizes.
   - **Favicon set:** a simplified 16 px symbol if Stage 5 made one.
   - **Android adaptive icon layers.**
   - **Social images.**
   - **Colour and type tokens** for the website.
   - **The rules:** clear space and minimum sizes.
   - **A short brand guide and a README** listing every file.
2. **Check the package yourself.** Open the favicon at 16 px, the adaptive icon inside its safe circle, and a token file. Compare a few files against the frozen versions.
3. **Forwardable files:** send the files the client asked for at kickoff (sheets, 1024 px icons) straight to the chat.
4. **Destination:**
   - **A repository:** check write access first (`gh repo view <repo> --json viewerPermission`). With write access, commit on a branch and open a pull request, never push to main. Without it, fork the repository and open a pull request from the fork. Ask before creating a repository.
   - **Files only:** the package stays in `delivery/`.

## Gate page

The package summary (what is in it, where it went, the PR link), previews of the key files, and Approve or Request changes.

## Outputs

`delivery/`, the PR or the files, and the delivery entry in the stage log.

## Exit criteria

The client accepted the delivery.
