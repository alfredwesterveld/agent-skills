# /// script
# requires-python = ">=3.9"
# dependencies = ["pypdfium2>=5,<6", "pillow>=10"]
# ///
"""Turn a PDF into agent-readable files: text.md + extracted images + page renders.

Output lands in a temp cache that expires (default 24 h). Each run purges expired
entries, so no cron/scheduler is needed on any OS.

Usage: uv run --script pdf_read.py FILE.pdf [--pages 1-5,8] [--out DIR] [--render auto|all|none]
       uv run --script pdf_read.py --purge          # delete expired cache entries now
       uv run --script pdf_read.py --purge --all    # delete the whole cache
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

CACHE = Path(os.environ.get("PDF_READ_CACHE") or Path(tempfile.gettempdir()) / "pdf-read")
MIN_IMG_PX = 24          # skip icons/rules/spacers smaller than this on either side
SCAN_CHARS = 25          # a page with fewer text chars than this counts as "no text layer"


def purge(ttl_h: float, everything: bool = False) -> int:
    if not CACHE.is_dir():
        return 0
    n, now = 0, time.time()
    for d in CACHE.iterdir():
        meta = d / "manifest.json"
        try:
            expires = json.loads(meta.read_text())["expires_epoch"] if meta.exists() else d.stat().st_mtime + ttl_h * 3600
        except Exception:
            expires = 0
        if everything or expires < now:
            shutil.rmtree(d, ignore_errors=True)
            n += 1
    return n


def parse_pages(spec: str | None, total: int) -> list[int]:
    if not spec:
        return list(range(total))
    out: list[int] = []
    for part in spec.split(","):
        a, _, b = part.strip().partition("-")
        lo, hi = int(a), int(b or a)
        out += [p - 1 for p in range(lo, min(hi, total) + 1) if 1 <= p <= total]
    return sorted(set(out))


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def extract(pdf: Path, out: Path, pages: list[int] | None, render: str, dpi: int, want_images: bool, password: str | None) -> dict:
    import pypdfium2 as pdfium
    import pypdfium2.raw as c

    doc = pdfium.PdfDocument(str(pdf), password=password)
    idx = parse_pages(None, len(doc)) if pages is None else pages
    (out / "images").mkdir(parents=True, exist_ok=True)
    (out / "pages").mkdir(exist_ok=True)
    md, scans, rendered, images = [f"# {pdf.name}\n"], [], [], []

    for i in idx:
        page = doc[i]
        tp = page.get_textpage()
        text = tp.get_text_bounded().replace("\r\n", "\n").replace("\r", "\n").strip()
        tp.close()
        md.append(f"\n## Page {i + 1}\n")
        md.append(text if text else "_(no text layer on this page)_")

        page_imgs, img_cover = [], 0.0
        pw, ph = page.get_size()
        if want_images or len(text) < SCAN_CHARS:
            for k, obj in enumerate(page.get_objects(filter=(c.FPDF_PAGEOBJ_IMAGE,), max_depth=5)):
                try:
                    try:
                        l, b, r, t = obj.get_bounds()
                        img_cover = max(img_cover, (r - l) * (t - b) / (pw * ph))
                    except Exception:
                        pass
                    w, h = obj.get_px_size()
                    if not want_images or min(w, h) < MIN_IMG_PX:
                        continue
                    stem = out / "images" / f"p{i + 1}-{k + 1}"
                    try:
                        obj.extract(str(stem), fb_format="png")
                    except Exception:
                        obj.get_bitmap(render=True).to_pil().save(f"{stem}.png")
                    f = next(stem.parent.glob(stem.name + ".*"))
                    page_imgs.append(f)
                except Exception as e:  # one bad image must not kill the run
                    print(f"warn: page {i + 1} image {k + 1}: {e}", file=sys.stderr)
        for f in page_imgs:
            md.append(f"\n![image p{i + 1}](images/{f.name})")
        images += page_imgs

        # scan = (almost) no text, and either nothing else or one big image filling the page
        no_text = not text or (len(text) < SCAN_CHARS and img_cover > 0.5)
        if no_text:
            scans.append(i + 1)
        if render == "all" or (render == "auto" and no_text):
            f = out / "pages" / f"p{i + 1}.png"
            page.render(scale=dpi / 72).to_pil().save(f)
            rendered.append(f)
            md.append(f"\n![page {i + 1} render](pages/{f.name})")
        page.close()
    total = len(doc)
    doc.close()
    (out / "text.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return {"total_pages": total, "pages_done": [p + 1 for p in idx], "no_text_pages": scans,
            "images": [str(p) for p in images], "page_renders": [str(p) for p in rendered]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", nargs="?")
    ap.add_argument("--pages", help="1-based, e.g. 1-5,8")
    ap.add_argument("--out", help="write here instead of the expiring cache (never auto-deleted)")
    ap.add_argument("--render", choices=["auto", "all", "none"], default="auto",
                    help="page PNGs: auto = only pages without text (scans), all = every page (charts/vector art)")
    ap.add_argument("--dpi", type=int, default=110)
    ap.add_argument("--no-images", action="store_true")
    ap.add_argument("--password")
    ap.add_argument("--ttl-hours", type=float, default=float(os.environ.get("PDF_READ_TTL_HOURS", 24)))
    ap.add_argument("--purge", action="store_true", help="delete expired cache entries and exit")
    ap.add_argument("--all", action="store_true", help="with --purge: delete the whole cache")
    a = ap.parse_args()

    removed = purge(a.ttl_hours, everything=a.purge and a.all)
    if a.purge:
        print(f"purged {removed} entr{'y' if removed == 1 else 'ies'} from {CACHE}")
        return 0
    if not a.pdf:
        ap.error("give a PDF path")
    pdf = Path(a.pdf).expanduser().resolve()
    if not pdf.is_file():
        print(f"error: not a file: {pdf}", file=sys.stderr)
        return 2

    key = f"{sha(pdf)}-{hashlib.sha256(f'{a.pages}|{a.render}|{a.dpi}|{a.no_images}'.encode()).hexdigest()[:6]}"
    out = Path(a.out).expanduser().resolve() if a.out else CACHE / key
    now = time.time()
    expires = None if a.out else now + a.ttl_hours * 3600
    manifest = out / "manifest.json"

    if not a.out and manifest.exists():
        info = json.loads(manifest.read_text())
        info["expires_epoch"] = expires  # reuse refreshes the TTL
        manifest.write_text(json.dumps(info, indent=2))
        info["cached"] = True
    else:
        out.mkdir(parents=True, exist_ok=True)
        import pypdfium2 as pdfium  # noqa: F401  (fail early with a clear message)
        n = len(pdfium.PdfDocument(str(pdf), password=a.password))
        pages = None if not a.pages else parse_pages(a.pages, n)
        info = extract(pdf, out, pages, a.render, a.dpi, not a.no_images, a.password)
        info.update(source=str(pdf), out_dir=str(out), text=str(out / "text.md"), expires_epoch=expires)
        manifest.write_text(json.dumps(info, indent=2))
        info["cached"] = False

    exp = "never (--out)" if expires is None else time.strftime("%Y-%m-%d %H:%M", time.localtime(expires))
    chars = (out / "text.md").stat().st_size
    print(f"text:    {out / 'text.md'}  ({chars} bytes, pages {_ranges(info['pages_done'])} of {info['total_pages']})")
    print(f"images:  {len(info['images'])}" + (f"  in {out / 'images'}" if info["images"] else ""))
    if info["page_renders"]:
        print(f"renders: {len(info['page_renders'])}  in {out / 'pages'}")
    if info["no_text_pages"]:
        print(f"no text layer (scan?) on pages: {_ranges(info['no_text_pages'])} -> read the page renders")
    print(f"expires: {exp}{'  (cache hit)' if info['cached'] else ''}")
    return 0


def _ranges(nums: list[int]) -> str:
    if not nums:
        return "-"
    out, start = [], nums[0]
    for a, b in zip(nums, nums[1:] + [None]):
        if b != a + 1:
            out.append(f"{start}" if start == a else f"{start}-{a}")
            start = b
    return ",".join(out)


if __name__ == "__main__":
    sys.exit(main())
