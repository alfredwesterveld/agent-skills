# /// script
# requires-python = ">=3.9"
# dependencies = ["pypdfium2>=5,<6", "pillow>=10,<13"]
# [tool.uv]
# exclude-newer = "2026-12-05T00:00:00Z"  # reproducible deps for everyone; bump deliberately for fixes
# ///
"""Turn a PDF into agent-readable files: text.md + extracted images + page renders.

Output lands in a per-user temp cache that expires (default 24 h after last use).
Each run purges expired entries, so no cron/scheduler is needed on any OS.

Usage: uv run --script pdf_read.py FILE.pdf [--pages 1-5,8,10-] [--out DIR] [--render auto|all|none]
       uv run --script pdf_read.py --purge          # delete expired cache entries now
       uv run --script pdf_read.py --purge --all    # delete every cache entry
Password-protected PDF: set PDF_READ_PASSWORD (preferred) or pass --password.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

FORMAT = 2               # bump when output changes, so old cache entries are not reused
MIN_IMG_PX = 64          # skip icons/rules/spacers smaller than this on either side
SCAN_COVER = 0.8         # one image covering this share of the page ...
SCAN_TEXT = 200          # ... with less text than this = scanned page (stamps/Bates lines allowed)
MAX_RENDER_PX = 2000     # longest side of a page render
ENTRY = re.compile(r"^[0-9a-f]{16}-[0-9a-f]{6}(\.tmp-\d+)?$")   # only these dirs are ever deleted
CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def clean(text: str) -> str:
    # PDFium marks a hyphen at a line break as \x02 ("learn\x02ing"): join the word.
    # Other C0 controls are unmapped glyphs that only confuse tools.
    return CTRL.sub("", text.replace("\r\n", "\n").replace("\r", "\n").replace("\x02", "")).strip()


def _wstr(fn, *args) -> str:
    n = fn(*args, None, 0)
    if n <= 2:
        return ""
    buf = ctypes.create_string_buffer(n)
    fn(*args, ctypes.cast(buf, ctypes.POINTER(ctypes.c_ushort)), n)
    return buf.raw[: n - 2].decode("utf-16-le", "replace")


def form_fields(doc, page) -> list[tuple[str, str]]:
    """Filled-in AcroForm values: these are not part of the page's text layer."""
    import pypdfium2.raw as c
    env = getattr(doc, "formenv", None)
    if env is None:
        return []
    out = []
    for k in range(c.FPDFPage_GetAnnotCount(page)):
        annot = c.FPDFPage_GetAnnot(page, k)
        try:
            if c.FPDFAnnot_GetSubtype(annot) != c.FPDF_ANNOT_WIDGET:
                continue
            ftype = c.FPDFAnnot_GetFormFieldType(env, annot)
            if ftype in (c.FPDF_FORMFIELD_CHECKBOX, c.FPDF_FORMFIELD_RADIOBUTTON):
                if not c.FPDFAnnot_IsChecked(env, annot):
                    continue
                value = _wstr(c.FPDFAnnot_GetFormFieldExportValue, env, annot) or "checked"
            elif ftype == c.FPDF_FORMFIELD_PUSHBUTTON:
                continue
            else:
                value = _wstr(c.FPDFAnnot_GetFormFieldValue, env, annot).strip()
            if value:
                label = (_wstr(c.FPDFAnnot_GetFormFieldAlternateName, env, annot)
                         or _wstr(c.FPDFAnnot_GetFormFieldName, env, annot)).strip()
                out.append((" ".join(label.split()) or "?", " ".join(value.split())))
        finally:
            c.FPDFPage_CloseAnnot(annot)
    return out


def cache_root() -> Path:
    if os.environ.get("PDF_READ_CACHE"):
        root = Path(os.environ["PDF_READ_CACHE"]).expanduser()
    else:
        uid = getattr(os, "getuid", lambda: None)()
        root = Path(tempfile.gettempdir()) / ("pdf-read" if uid is None else f"pdf-read-{uid}")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink():
        sys.exit(f"error: cache dir is a symlink, refusing: {root}")
    if hasattr(os, "getuid"):
        st = root.stat()
        if st.st_uid != os.getuid():
            sys.exit(f"error: cache dir not owned by you, refusing: {root}")
        if st.st_mode & 0o077:
            os.chmod(root, 0o700)
    return root


def write_json(path: Path, data: dict) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def purge(root: Path, ttl_h: float, everything: bool = False) -> int:
    n, now = 0, time.time()
    for d in root.iterdir():
        if not ENTRY.match(d.name) or not d.is_dir() or d.is_symlink():
            continue
        try:
            expires = json.loads((d / "manifest.json").read_text(encoding="utf-8"))["expires_epoch"]
        except Exception:  # temp dir of a running/aborted run, or unreadable manifest: go by mtime
            expires = d.stat().st_mtime + ttl_h * 3600
        if everything or expires < now:
            shutil.rmtree(d, ignore_errors=True)
            n += 1
    return n


def parse_pages(spec: str | None, total: int) -> list[int]:
    if not spec:
        return list(range(total))
    out: set[int] = set()
    for part in spec.split(","):
        m = re.fullmatch(r"\s*(\d+)\s*(-\s*(\d*)\s*)?", part)
        if not m:
            raise ValueError(f"bad --pages part {part!r}; use e.g. 1-5,8,10-")
        lo = int(m[1])
        hi = (int(m[3]) if m[3] else total) if m[2] else lo
        out.update(p - 1 for p in range(max(lo, 1), min(hi, total) + 1))
    if not out:
        raise ValueError(f"--pages {spec} selects nothing; the PDF has {total} page(s)")
    return sorted(out)


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def save_image(obj, stem: Path) -> Path:
    """Write an embedded image as .jpg/.png (formats every agent image tool reads)."""
    try:
        obj.extract(str(stem), fb_format="png")
        f = next(stem.parent.glob(stem.name + ".*"))
        if f.suffix.lower() == ".png":
            return f
        if f.suffix.lower() == ".jpg":
            from PIL import Image
            with Image.open(f) as im:
                if im.mode in ("RGB", "L"):
                    return f
        f.unlink()  # JPX / CMYK JPEG / TIFF etc.: re-encode below
    except Exception:
        pass
    out = stem.with_suffix(".png")
    obj.get_bitmap(render=False).to_pil().convert("RGB").save(out)
    return out


def extract(doc, name: str, out: Path, idx: list[int], render: str, dpi: int, want_images: bool) -> dict:
    import pypdfium2.raw as c

    (out / "images").mkdir(parents=True)
    (out / "pages").mkdir()
    md, scans, rendered, images, failed = [f"# {name}\n"], [], [], [], []
    n_fields = 0
    seen: dict[str, str] = {}  # image content hash -> file name (logos repeated on every page)

    for i in idx:
        md.append(f"\n## Page {i + 1}\n")
        page = None
        try:
            page = doc[i]
            tp = page.get_textpage()
            text = clean(tp.get_text_bounded())
            tp.close()
            md.append(text if text else "_(no text layer on this page)_")
            fields = form_fields(doc, page)
            if fields:
                n_fields += len(fields)
                md.append("\n**Form fields (filled in):**\n" + "\n".join(f"- {k}: {v}" for k, v in fields))

            pw, ph = page.get_size()
            objs = list(page.get_objects(filter=(c.FPDF_PAGEOBJ_IMAGE,), max_depth=5))
            cover = []
            for obj in objs:
                try:
                    l, b, r, t = obj.get_bounds()
                    cover.append((r - l) * (t - b) / (pw * ph))
                except Exception:
                    cover.append(0.0)
            scan = not text or (len(text) < SCAN_TEXT and max(cover, default=0) > SCAN_COVER)
            if scan:
                scans.append(i + 1)

            links = []
            for k, (obj, cv) in enumerate(zip(objs, cover)):
                if not want_images or (scan and cv > SCAN_COVER):  # the render shows the scan already
                    continue
                try:
                    w, h = obj.get_px_size()
                    if min(w, h) < MIN_IMG_PX:
                        continue
                    f = save_image(obj, out / "images" / f"p{i + 1}-{k + 1}")
                    digest = hashlib.sha256(f.read_bytes()).hexdigest()
                    if digest in seen:
                        f.unlink()
                        links.append(seen[digest])
                    else:
                        seen[digest] = f.name
                        images.append(f)
                        links.append(f.name)
                except Exception as e:  # one bad image must not kill the run
                    print(f"warn: page {i + 1} image {k + 1}: {e}", file=sys.stderr)
            md += [f"\n![image p{i + 1}](images/{n})" for n in dict.fromkeys(links)]

            if render == "all" or (render == "auto" and scan):
                scale = min(dpi / 72, MAX_RENDER_PX / max(pw, ph))
                f = out / "pages" / f"p{i + 1}.png"
                page.render(scale=scale).to_pil().save(f)
                rendered.append(f)
                md.append(f"\n![page {i + 1} render](pages/{f.name})")
        except Exception as e:
            failed.append(i + 1)
            md.append(f"\n_(page {i + 1} failed: {e})_")
            print(f"warn: page {i + 1} failed: {e}", file=sys.stderr)
        finally:
            if page is not None:
                page.close()

    (out / "text.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return {"total_pages": len(doc), "pages_done": [p + 1 for p in idx], "no_text_pages": scans,
            "failed_pages": failed, "form_fields": n_fields, "images": [f"images/{p.name}" for p in images],
            "page_renders": [f"pages/{p.name}" for p in rendered]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", nargs="?")
    ap.add_argument("--pages", help="1-based, e.g. 1-5,8,10- (10- = 10 to end)")
    ap.add_argument("--out", help="write here instead of the expiring cache (never auto-deleted)")
    ap.add_argument("--render", choices=["auto", "all", "none"], default="auto",
                    help="page PNGs: auto = only scanned pages, all = every page (charts/vector art)")
    ap.add_argument("--dpi", type=int, default=110)
    ap.add_argument("--no-images", action="store_true")
    ap.add_argument("--password", help="prefer env PDF_READ_PASSWORD (not visible in ps/history)")
    ap.add_argument("--ttl-hours", type=float, default=float(os.environ.get("PDF_READ_TTL_HOURS", 24)))
    ap.add_argument("--purge", action="store_true", help="delete expired cache entries and exit")
    ap.add_argument("--all", action="store_true", help="with --purge: delete every cache entry")
    a = ap.parse_args()

    root = cache_root()
    removed = purge(root, a.ttl_hours, everything=a.purge and a.all)
    if a.purge:
        print(f"purged {removed} entr{'y' if removed == 1 else 'ies'} from {root}")
        return 0
    if not a.pdf:
        ap.error("give a PDF path")
    pdf = Path(a.pdf).expanduser().resolve()
    if not pdf.is_file():
        print(f"error: not a file: {pdf}", file=sys.stderr)
        return 2

    import pypdfium2 as pdfium
    password = a.password or os.environ.get("PDF_READ_PASSWORD") or None
    try:
        doc = pdfium.PdfDocument(str(pdf), password=password)
    except pdfium.PdfiumError as e:
        if "password" in str(e).lower():
            hint = "wrong password" if password else "PDF is encrypted; set PDF_READ_PASSWORD and rerun"
        else:
            hint = "not a readable PDF (corrupt or not a PDF)"
        print(f"error: {hint} ({e})", file=sys.stderr)
        return 3
    try:
        if doc.get_formtype() != pdfium.raw.FORMTYPE_NONE:
            try:
                doc.init_forms()
            except Exception as e:
                print(f"warn: form fields unavailable: {e}", file=sys.stderr)
        try:
            idx = parse_pages(a.pages, len(doc))
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2

        opts = f"{FORMAT}|{','.join(map(str, idx))}|{a.render}|{a.dpi}|{a.no_images}"
        key = f"{sha_file(pdf)[:16]}-{hashlib.sha256(opts.encode()).hexdigest()[:6]}"
        expires = None if a.out else time.time() + a.ttl_hours * 3600
        out = Path(a.out).expanduser().resolve() if a.out else root / key
        info = None

        if not a.out and (out / "manifest.json").exists() and (out / "text.md").exists():
            try:
                info = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
                info["expires_epoch"] = expires  # reuse refreshes the TTL
                write_json(out / "manifest.json", info)
                info["cached"] = True
            except Exception:
                info = None
        if info is None:
            if a.out:
                if out.exists() and any(out.iterdir()):
                    print(f"error: --out dir is not empty: {out}", file=sys.stderr)
                    return 2
                work = out
            else:
                # build in a private temp dir, then move into place: no half-written entry is ever visible
                work = out.parent / f"{out.name}.tmp-{os.getpid()}"
                shutil.rmtree(out, ignore_errors=True)  # stale/broken entry
                shutil.rmtree(work, ignore_errors=True)
            work.mkdir(parents=True, exist_ok=True)
            info = extract(doc, pdf.name, work, idx, a.render, a.dpi, not a.no_images)
            info.update(source=str(pdf), expires_epoch=expires)
            write_json(work / "manifest.json", info)
            if work != out:
                try:
                    os.replace(work, out)
                except OSError:  # a concurrent run won the race; use its result
                    shutil.rmtree(work, ignore_errors=True)
            info["cached"] = False
    finally:
        doc.close()

    exp = "never (--out)" if expires is None else time.strftime("%Y-%m-%d %H:%M", time.localtime(expires))
    size = (out / "text.md").stat().st_size
    print(f"text:    {out / 'text.md'}  ({size} bytes, ~{size // 4} tokens, pages {_ranges(info['pages_done'])} of {info['total_pages']})")
    print(f"images:  {len(info['images'])}" + (f"  in {out / 'images'}" if info["images"] else ""))
    if info.get("form_fields"):
        print(f"form:    {info['form_fields']} filled-in field(s), listed under their page in text.md")
    if info["page_renders"]:
        print(f"renders: {len(info['page_renders'])}  in {out / 'pages'}")
    if info["no_text_pages"]:
        print(f"scanned (no usable text) pages: {_ranges(info['no_text_pages'])} -> read the page renders you need")
    if info.get("failed_pages"):
        print(f"FAILED pages: {_ranges(info['failed_pages'])} (see text.md)")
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
