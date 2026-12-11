---
name: pdf-read
description: Read a PDF as text plus its images. Converts the PDF to text.md (per-page, with image links), extracts embedded images as files, and renders pages that have no text layer (scans) as PNG so a vision model can read them. Output goes to a temp cache that expires after 24 hours. Use when the user gives a .pdf to read, summarize, search, quote or extract from, especially large PDFs, PDFs with pictures, scanned PDFs, or when the agent cannot open PDFs itself. Works on macOS, Linux and Windows; only needs `uv`.
---

# pdf-read

Run the script next to this file with `uv` (it fetches its own Python deps on first run, ~8 MB, then cached):

```bash
uv run --script <this-skill-dir>/scripts/pdf_read.py "path/to/file.pdf"
```

It prints where everything is:

```
text:    <cache>/<hash>/text.md  (… bytes, pages 1-12 of 12)
images:  3  in <cache>/<hash>/images
renders: 1  in <cache>/<hash>/pages
no text layer (scan?) on pages: 7 -> read the page renders
expires: 2026-12-13 06:40
```

## Workflow

1. Run the command. If `uv` is missing, see "No uv" below.
2. Read `text.md`. Large file → read it in parts or search it (`rg`) instead of loading it all.
3. Look at an image (`images/p<page>-<n>.<ext>`) only when the question is about it, or the text points at it (figure, chart, photo, signature). `text.md` links each image under its page.
4. Pages listed under "no text layer" are scans: read their `pages/p<N>.png` with your image/vision tool. Do not claim a scan is empty.
5. Charts or diagrams drawn as vectors are not "images": if a page's meaning is visual, rerun with `--render all --pages N`.

Options: `--pages 1-5,9` · `--render auto|all|none` (default auto = scans only) · `--dpi 150` · `--no-images` · `--password X` · `--out DIR`.

## Retention

- Default: OS temp dir (`pdf-read/` in it), entries expire **24 h** after the last use. Every run deletes expired entries, so no scheduler is needed; the OS also clears temp on its own.
- Same PDF + same options again within 24 h → cache hit, nothing re-extracted, expiry reset.
- `--ttl-hours 72` or env `PDF_READ_TTL_HOURS` changes the window; env `PDF_READ_CACHE` moves the cache.
- `uv run --script …/pdf_read.py --purge` deletes expired entries now; `--purge --all` empties the cache.

**Keep it longer** (never auto-deleted):

```bash
uv run --script <this-skill-dir>/scripts/pdf_read.py file.pdf --out ./file-extracted
```

or copy a cache entry: `cp -r "<out dir from the output>" ./keep/` (Windows: `Copy-Item -Recurse "<out dir>" .\keep\`).

## No uv

Install it once (single static binary, no admin rights, no Python needed):

- macOS / Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Windows (PowerShell): `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
- Or `brew install uv` / `winget install astral-sh.uv`

Tell the user before installing anything; do not install silently.

## Limits

- No OCR: scans come out as page images for a vision model, not as text.
- Text order follows the PDF's content stream; multi-column layouts and tables can interleave. Check the page render if the order looks wrong.
- Encrypted PDFs need `--password`.
- Engine: PDFium (Google's PDF engine, via pypdfium2, Apache-2.0/BSD).
