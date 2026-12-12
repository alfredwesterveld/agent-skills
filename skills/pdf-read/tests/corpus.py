# /// script
# requires-python = ">=3.9"
# dependencies = ["pypdfium2>=5,<6", "pillow>=10,<13"]
# [tool.uv]
# exclude-newer = "2026-12-05T00:00:00Z"
# ///
"""Real-world PDF corpus test for pdf_read.py.

Downloads a few public PDFs (sha256-checked, cached; never committed: copyright),
derives harder cases from them (phone scan, rotated page, truncated file),
runs pdf_read.py on each and checks the output.

Run: uv run --script tests/corpus.py            (cache: <tmp>/pdf-read-corpus, or $PDF_READ_CORPUS)
"""
import hashlib, json, os, random, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "pdf_read.py"
CORPUS = Path(os.environ.get("PDF_READ_CORPUS") or Path(tempfile.gettempdir()) / "pdf-read-corpus")
CORPUS.mkdir(parents=True, exist_ok=True)
work = Path(tempfile.mkdtemp(prefix="pdf-read-corpus-run-"))
env = {**os.environ, "PDF_READ_CACHE": str(work / "cache")}

SOURCES = {  # name: (url, sha256)  -- update the hash deliberately if a publisher replaces a file
    "attention": ("https://arxiv.org/pdf/1706.03762",
                  "bdfaa68d8984f0dc02beaca527b76f207d99b666d31d1da728ee0728182df697"),
    "resnet": ("https://arxiv.org/pdf/1512.03385",
               "1e0651b6810ecba34a3dbc5b5b0209226f889004607c1f203540a48d64e5a93a"),
    "f1040": ("https://www.irs.gov/pub/irs-pdf/f1040.pdf",
              "b9c7d6f6027374fdd5dc4688bd9c8b1098084fabe719910aa2607c8e897ee2ef"),
    "pdfspec": ("https://opensource.adobe.com/dc-acrobat-sdk-docs/pdfstandards/PDF32000_2008.pdf",
                "9de0ca9e8570d6209e8bd48a355be8eb6ec376acfc3fc3ae97cd8730351417ff"),
}

results = []
def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    results.append(bool(cond))


def fetch(name):
    url, want = SOURCES[name]
    f = CORPUS / f"{name}.pdf"
    if not (f.exists() and hashlib.sha256(f.read_bytes()).hexdigest() == want):
        req = urllib.request.Request(url, headers={"User-Agent": "pdf-read-corpus-test"})
        with urllib.request.urlopen(req, timeout=120) as r:
            data = r.read()
        got = hashlib.sha256(data).hexdigest()
        if got != want:
            print(f"SKIP {name}: publisher changed the file (sha256 {got[:12]}…), update SOURCES")
            return None
        f.write_bytes(data)
    return f


def run(pdf, *a):
    t = time.time()
    r = subprocess.run(["uv", "run", "--quiet", "--script", str(SCRIPT), str(pdf), *a],
                       capture_output=True, text=True, encoding="utf-8", env=env)
    dt = time.time() - t
    info, md = None, ""
    if r.returncode == 0:
        d = Path(next(l.split()[1] for l in r.stdout.splitlines() if l.startswith("text:"))).parent
        info = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        info["dir"] = d
        md = (d / "text.md").read_text(encoding="utf-8")
    return r, info, md, dt


def no_ctrl(md):
    return not any(ord(ch) < 32 and ch not in "\n\t" for ch in md)


def derive(src):
    """Phone scan, rotated page and truncated copy made from a real PDF."""
    import pypdfium2 as pdfium
    from PIL import Image, ImageFilter
    doc = pdfium.PdfDocument(str(src))
    img = doc[0].render(scale=150 / 72, grayscale=True).to_pil().convert("L")
    img = img.rotate(1.7, expand=True, fillcolor=235).filter(ImageFilter.GaussianBlur(0.6))
    rnd = random.Random(1)
    px = img.load()
    for _ in range(img.width * img.height // 40):
        x, y = rnd.randrange(img.width), rnd.randrange(img.height)
        px[x, y] = max(0, min(255, px[x, y] + rnd.randint(-60, 60)))
    scan = work / "phone-scan.pdf"
    img.save(scan, "PDF", resolution=150)

    page = doc[0]
    page.set_rotation(90)
    rotated = work / "rotated.pdf"
    doc.save(str(rotated))
    doc.close()

    data = src.read_bytes()
    truncated = work / "truncated.pdf"
    truncated.write_bytes(data[: int(len(data) * 0.6)])
    return scan, rotated, truncated


def main():
    pdfs = {n: fetch(n) for n in SOURCES}

    if pdfs["attention"]:
        r, m, md, dt = run(pdfs["attention"])
        check(m and m["total_pages"] == 15 and "Attention Is All You Need" in md and "Scaled Dot-Product Attention" in md,
              f"attention: 15 pages, title + section text ({dt:.1f}s)")
        check(m and len(m["images"]) >= 3 and not m["no_text_pages"], "attention: figures extracted, no false scans")
        check(no_ctrl(md), "attention: no control characters")
    if pdfs["resnet"]:
        r, m, md, dt = run(pdfs["resnet"])
        check("reformulate the layers as learning residual functions" in md,
              "resnet: two-column reading order + line-break hyphen joined")
        check(no_ctrl(md) and m["total_pages"] == 12, f"resnet: 12 pages, no control characters ({dt:.1f}s)")
    if pdfs["f1040"]:
        r, m, md, dt = run(pdfs["f1040"])
        check("U.S. Individual Income Tax Return" in md and not m["no_text_pages"],
              f"f1040: form text, no false scans ({dt:.1f}s)")
        check(m["form_fields"] == 0, "f1040: blank form lists no filled fields")
    if pdfs["pdfspec"]:
        r, m, md, dt = run(pdfs["pdfspec"])
        check(m and m["total_pages"] == 756 and "ISO 32000" in md and not m["failed_pages"],
              f"pdfspec: 756 pages, no failures ({dt:.1f}s)")
        check(dt < 120, f"pdfspec: under 120 s (took {dt:.1f}s)")
        r2, *_ = run(pdfs["pdfspec"], "--pages", "500-")
        check("pages 500-756 of 756" in r2.stdout, "pdfspec: open-ended page range on big file")

    src = pdfs["attention"] or pdfs["resnet"]
    if src:
        scan, rotated, truncated = derive(src)
        r, m, md, dt = run(scan)
        check(m and m["no_text_pages"] == [1] and m["page_renders"] == ["pages/p1.png"], "phone scan: flagged, rendered")
        if m:
            from PIL import Image
            with Image.open(m["dir"] / "pages" / "p1.png") as im:
                check(max(im.size) <= 2000, f"phone scan: render capped ({im.size[0]}x{im.size[1]})")
        r, m, md, dt = run(rotated, "--render", "all")
        if m:
            from PIL import Image
            with Image.open(m["dir"] / "pages" / "p1.png") as im:
                check(im.width > im.height and len(md) > 500, "rotated page: text extracted, render is landscape")
        else:
            check(False, f"rotated page: run failed: {r.stderr.strip()}")
        r, m, md, dt = run(truncated)
        check(r.returncode in (0, 3) and "Traceback" not in r.stderr,
              f"truncated file: exit {r.returncode}, no traceback ({(r.stderr or r.stdout).strip().splitlines()[-1][:80]})")

    print(f"\n{sum(results)}/{len(results)} passed  (corpus {CORPUS}, run dir {work})")
    sys.exit(0 if results and all(results) else 1)


main()
