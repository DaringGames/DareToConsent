# Build print decks

Home printing uses 54 cards: the dedication/instructions pair first, two Dare Menus and 51 consent cards. Professional modes keep 55 cards with three menus. Pink replaces the old Light Pink name. Every consent color has three fronts and one shared back.

The default home layout keeps each set on one sheet, places its three responses apart and selects color groups using measured contrast along the cut edges. It compares both the fronts and mirrored backs. All 12 cut boundaries on each of six sheets are scored in CIELAB; weak boundaries receive a penalty. Dynamic programming finds the best partition within the tested upright Latin-square layouts and all pose assignments. Cards remain upright. `--layout legacy` restores alphabetical rows; `--layout-report layout.json` saves the scores and exact placements.

Use Python 3.11 or newer. Install the runtime dependencies with `python3 -m pip install -r requirements.txt`.

From this folder, build the lossless home master:

```sh
python3 -B build_deck.py \
  "../original assets/2026 redesign/Print/HomePrinting-full-quality.pdf" \
  --layout-report "Cutting layout.json"
```

Then make an upload-sized copy directly from that master:

```sh
python3 -B compress_pdf.py \
  "../original assets/2026 redesign/Print/HomePrinting-full-quality.pdf" \
  "../Cards/HomePrinting.pdf" \
  --max-bytes 104857600 --target-bytes 104750000 --minimum-quality 80 \
  --keep-lossless "../Cards/Dare Menu Cards/DareMenuFront.png" \
  --keep-lossless "../Cards/Dare Menu Cards/DareMenuBack.png" \
  --keep-lossless "../Cards/Text Cards/Instructions.png" \
  --keep-lossless "../Cards/Text Cards/Dedication.png" \
  --report "github-compression.json"
```

For a decimal 100 MB upload cap, use the same command with
`--max-bytes 100000000 --target-bytes 99900000`, a separate report, and output
`../original assets/2026 redesign/Print/HomePrinting-100MB.pdf`.
Never use an already compressed copy as input.
Each output gets a matching `.sha256` sidecar. After rebuilding, use that new
checksum or the new report's hash; the local-copy example below describes the
currently prepared local file.

The size tuner preserves all image pixel dimensions, page drawing instructions,
page boxes, cut marks and duplex placement. It searches for the highest common
JPEG quality that fits, then uses spare bytes to improve individual images.
JPEG color sampling is 4:4:4. The four menu/instructions/dedication images remain
lossless. JPEG quality numbers are encoder settings, not percentages of retained
image quality. A source already below the cap is copied without recompression.

The menu uses the four PNG exports in `Cards/Dare Menu Cards`. Export subsequent XCF edits to that folder before rebuilding. The text faces default to the saved blush-gradient files in `Cards/Text Cards`, or `Cards/Text Cards - Full Bleed` for bleed mode. Explicit `--menu-dir`, `--dedication`, and `--instructions` paths override these defaults. `--cards-dir` changes the parent directory for consent and default text-card assets.

Black’s approved PDF supplied exact foreground and lettering pixels. Restored native groups place these over the improved background and add proper bleed; recovery records remain with the private source artwork.

The US Letter layout preserves the tested legacy grid. Cards are 2.50 × 3.50 inches, starting 0.50 inches from the left and 0.25 inches from the top. Cut marks extend through the outer margins. All six sheets are full, producing 12 PDF pages. Print at Actual Size or 100%, two-sided, with long-edge flip. For short-edge printing, add `--flip short-edge` and select the matching printer setting. Both modes mirror the backs to their corresponding fronts.

Use `--mode stream` for 110 alternating front/back pages at trim size. Use `--mode bleed` for the same 55-card order at 2.74 × 3.74 inches, with a centered 2.50 × 3.50 inch PDF TrimBox. Bleed mode uses 2192 × 2992 images and the redesign's 96 px inset at 800 ppi.

`--consent-override Color=/path/to/proofs` selects a color's saved proofs. The folder needs `yes-trim.png`, `no-trim.png`, `heck-trim.png`, and `back-trim.png`, or the corresponding `-bleed.png` files in bleed mode. Missing or malformed assets are reported together before the PDF is written. Source image resolution and lossless image data are preserved in binary Flate streams. Encoding uses a local temporary directory; chunked copying, fsync and SHA verification protect large shared-volume outputs before atomic replacement.

Run the regression fixture from this folder:

```sh
uv run --with-requirements requirements.txt python -B -m unittest discover -p 'test_*.py'
```

It checks the first text-card pair, both duplex flips, all legacy image positions, 12 home pages, the 55-card/110-page professional stream, explicit text overrides, mode-aware bleed paths, and contrast layouts that preserve all cards, color sets and matching backs.
Compression tests additionally check the byte budget, protected text pixels,
repeated-image reuse, unchanged geometry and protection against overwriting the
master or needlessly recompressing a file that already fits.

## Verified local transfer

Run this command from the Print folder on the computer where you want the local PDF. It uses Python's standard library, streams file data, verifies SHA-256, and atomically replaces the destination after successful verification. Every PDF byte is preserved.

```sh
python3 -B copy_verified.py \
  "../Cards/HomePrinting.pdf" \
  "~/Downloads/Dare to Consent - Home Printing.pdf" \
  --sha256 d99f6da45fc38f54366bee76fe68ff56dad3f491c661eb6aa6d590d6eca7da81
```

Add `--sha256` followed by the published hash to check the source against the supplied checksum as well. The helper prints the copied file's hash and local destination. This provides a data-only transfer route independent of Finder's metadata copying.

## Upload versions and hosting

| Version | Location | Verified size |
|---|---|---:|
| GitHub upload | `Cards/HomePrinting.pdf` | 104,733,865 bytes; 99.88 MiB |
| Decimal 100 MB upload | `original assets/2026 redesign/Print/HomePrinting-100MB.pdf` | 99,832,780 bytes |
| Lossless master | `original assets/2026 redesign/Print/HomePrinting-full-quality.pdf` | 513,136,068 bytes |

The GitHub version now fits ordinary Git's 100 MiB file limit and is tracked at
the original download path. The other two files stay in the ignored source
folder. Use the decimal 100 MB version for hosts with that cap. itch.io states a
1 GB default per-file limit, so the lossless master should fit that default;
confirm the actual account uploader limit before publishing. A GitHub Release
can optionally host the lossless master, but is no longer needed for the main
download. No file was uploaded or pushed as part of this preparation.

Both compact versions keep the full 800 ppi image dimensions. Their compression
is lossy, unlike the master; normal print-scale comparisons showed no noticeable
degradation, with only microscopic grain/edge differences at enlarged scale.
The box PDF fits the limits losslessly. Its example cards are refreshed when the underlying card artwork changes.

## Verify a finished home PDF

Run `python3 -B verify_deck.py "../original assets/2026 redesign/Print/HomePrinting-full-quality.pdf" --layout-report "Cutting layout.json" --output "Verified deck.json"`. It checks every 2000×2800 pixel image against its PNG source, all 108 placements, exact card/page dimensions and mirrored long-edge backs. This strict pixel check applies to the lossless master, not its JPEG upload derivatives.

`compress_pdf.py` verifies each derivative before publication: original image
dimensions, page boxes and drawing-stream hashes; shared image count; 4:4:4 JPEG
sampling; protected lossless pixels; original master checksum; and final byte
limit. `Verified uploads.json` records both final files and per-image settings
and error measurements. Independent Poppler rendering checks covered every page.

`Verified assets.json` records the 72 trim/bleed pairs checked for exact 96 px centered crops, matching dimensions and fully opaque output.

## November 24 consistency update

Yellow and Red now use the same broad-ray background as the other 15 colors, retaining their palettes. Three older Yellow pose backgrounds are hidden so every pose uses its common background. Lavender’s back label is centered in its existing plaque. All 72 trim/bleed pairs passed exact 96 px crop checks; the 126 unaffected PNGs are unchanged. The lossless master and both upload copies were rebuilt from the new exports and independently rendered.

## November 24 Gentler rays rollout

The approved minimum6 L* stripe contrast is applied where needed to Yellow, Red, Light Blue, White and Pink. The other12backgrounds remain unchanged. One shared mask lightens pale rays while preserving dark rays; portrait/text/surface layers and card geometry are unchanged. Forty trim/bleed PNGs were refreshed and104are byte-identical. All72pairs retain exact96pxcrops and800ppi. Current source hashes, retained reusable base inputs and the approved transform are identified by `original assets/2026 redesign/XCF pilot/Current backgrounds.json`. Native masters, home sheets and dependent box/promo examples have been updated and checked.
