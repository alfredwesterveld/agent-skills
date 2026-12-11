# /// script
# requires-python = ">=3.9"
# dependencies = ["reportlab>=4", "pillow>=10"]
# ///
"""End-to-end test: builds a 3-page PDF (text+photo, full-page scan, text only),
runs pdf_read.py on it, checks text, images, scan detection, cache, TTL purge.
Run: uv run --script tests/test_pdf_read.py"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path
from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "pdf_read.py"
tmp = Path(tempfile.mkdtemp(prefix="pdf-read-test-"))
env = {**os.environ, "PDF_READ_CACHE": str(tmp / "cache")}

photo = tmp / "photo.jpg"
im = Image.new("RGB", (200, 150), "orange"); ImageDraw.Draw(im).ellipse((40, 20, 160, 130), fill="blue"); im.save(photo)
scan = tmp / "scan.png"
im = Image.new("L", (850, 1100), 255); ImageDraw.Draw(im).text((100, 100), "SCANNED PAGE", fill=0); im.save(scan)

pdf = tmp / "fixture.pdf"
W, H = A4
c = canvas.Canvas(str(pdf), pagesize=A4)
c.drawString(72, H - 72, "This is a test"); c.drawImage(str(photo), 72, H - 300, 200, 150); c.showPage()
c.drawImage(str(scan), 0, 0, W, H); c.showPage()
c.drawString(72, H - 72, "Third page, text only. Ünïcödé € ✓"); c.showPage()
c.save()

def run(*a):
    r = subprocess.run(["uv", "run", "--quiet", "--script", str(SCRIPT), *a], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    return r.stdout

out = run(str(pdf))
print(out)
d = Path(next(l.split()[1] for l in out.splitlines() if l.startswith("text:"))).parent
md = (d / "text.md").read_text(encoding="utf-8")
m = json.loads((d / "manifest.json").read_text())
ok = lambda cond, msg: print(("PASS " if cond else "FAIL ") + msg) or cond
results = [
    ok("This is a test" in md, "page 1 text"),
    ok("Ünïcödé € ✓" in md, "unicode text page 3"),
    ok(len(m["images"]) == 2 and all(Path(p).stat().st_size > 0 for p in m["images"]), "2 images extracted (photo + scan)"),
    ok(m["no_text_pages"] == [2], f"scan detected on page 2 only (got {m['no_text_pages']})"),
    ok([Path(p).name for p in m["page_renders"]] == ["p2.png"], "auto render only the scan page"),
    ok("(cache hit)" in run(str(pdf)), "second run is a cache hit"),
    ok("pages 3 of 3" in run(str(pdf), "--pages", "3", "--no-images"), "--pages subset"),
]
keep = tmp / "kept"
run(str(pdf), "--out", str(keep))
results.append(ok((keep / "text.md").exists() and json.loads((keep / "manifest.json").read_text())["expires_epoch"] is None, "--out keeps forever"))
# force-expire every cache entry, then any run purges them
for mf in (tmp / "cache").glob("*/manifest.json"):
    j = json.loads(mf.read_text()); j["expires_epoch"] = time.time() - 1; mf.write_text(json.dumps(j))
run("--purge")
results.append(ok(not any((tmp / "cache").iterdir()), "expired entries purged"))
results.append(ok((keep / "text.md").exists(), "--out dir untouched by purge"))
print(f"\n{sum(results)}/{len(results)} passed  (workdir {tmp})")
sys.exit(0 if all(results) else 1)
