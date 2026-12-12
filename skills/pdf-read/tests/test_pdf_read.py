# /// script
# requires-python = ">=3.9"
# dependencies = ["reportlab>=4,<5", "pillow>=10,<13"]
# [tool.uv]
# exclude-newer = "2026-12-05T00:00:00Z"
# ///
"""End-to-end test for pdf_read.py. Builds fixture PDFs, runs the script, checks results.
Run: uv run --script tests/test_pdf_read.py"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path
from PIL import Image, ImageDraw
from reportlab.lib import pdfencrypt
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "pdf_read.py"
tmp = Path(tempfile.mkdtemp(prefix="pdf-read-test-"))
cache = tmp / "cache"
env = {**os.environ, "PDF_READ_CACHE": str(cache)}
env.pop("PDF_READ_PASSWORD", None)
W, H = A4

photo = tmp / "photo.jpg"
im = Image.new("RGB", (200, 150), "orange"); ImageDraw.Draw(im).ellipse((40, 20, 160, 130), fill="blue"); im.save(photo)
logo = tmp / "logo.png"
im = Image.new("RGB", (120, 80), "green"); ImageDraw.Draw(im).rectangle((10, 10, 110, 70), fill="white"); im.save(logo)
scan = tmp / "scan.png"
im = Image.new("L", (850, 1100), 255); ImageDraw.Draw(im).text((100, 100), "SCANNED PAGE", fill=0); im.save(scan)


def build(path, pages, **kw):
    c = canvas.Canvas(str(path), pagesize=A4, **kw)
    for draw in pages:
        draw(c)
        c.showPage()
    c.save()


pdf = tmp / "fixture.pdf"
build(pdf, [
    lambda c: (c.drawString(72, H - 72, "This is a test"), c.drawImage(str(photo), 72, H - 300, 200, 150),
               c.drawImage(str(logo), W - 150, 30, 120, 80)),
    lambda c: c.drawImage(str(scan), 0, 0, W, H),                                         # pure scan
    lambda c: (c.drawString(72, H - 72, "Third page, text only. Ünïcödé € ✓"), c.drawImage(str(logo), W - 150, 30, 120, 80)),
    lambda c: (c.drawImage(str(scan), 0, 0, W, H),
               c.drawString(20, 10, "Downloaded from portal 2026-12-12 Bates 000123")),   # scan + stamp
])
locked = tmp / "locked.pdf"
build(locked, [lambda c: c.drawString(72, H - 72, "secret text")], encrypt=pdfencrypt.StandardEncryption("pw", canPrint=1))
def form_page(c):
    c.drawString(72, H - 72, "Application form")
    c.acroForm.textfield(name="f1_01", tooltip="Your first name", value="Jane Doe", x=72, y=H - 150, width=200, height=20)
    c.acroForm.textfield(name="f1_02", tooltip="City", value="", x=72, y=H - 200, width=200, height=20)
    c.acroForm.checkbox(name="c1", tooltip="I agree to the terms", checked=True, x=72, y=H - 250, size=16)
    c.acroForm.checkbox(name="c2", tooltip="Send newsletter", checked=False, x=72, y=H - 280, size=16)
form = tmp / "form.pdf"
build(form, [form_page])
hyph = tmp / "hyphen.pdf"
build(hyph, [lambda c: (c.drawString(72, H - 72, "control\x02char test \x14 end"))])
notpdf = tmp / "not.pdf"
notpdf.write_text("hello")


def run(*a, ok=True, extra_env=None):
    r = subprocess.run(["uv", "run", "--quiet", "--script", str(SCRIPT), *map(str, a)],
                       capture_output=True, text=True, encoding="utf-8", env={**env, **(extra_env or {})})
    if ok:
        assert r.returncode == 0, r.stderr
    return r


def text_path(stdout):
    return Path(next(l.split()[1] for l in stdout.splitlines() if l.startswith("text:")))


results = []
def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    results.append(bool(cond))


out = run(pdf).stdout
print(out)
d = text_path(out).parent
md = (d / "text.md").read_text(encoding="utf-8")
m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
check("This is a test" in md, "page 1 text")
check("Ünïcödé € ✓" in md, "unicode text page 3")
check(m["no_text_pages"] == [2, 4], f"scans detected on pages 2 and 4 (stamped) (got {m['no_text_pages']})")
check(m["page_renders"] == ["pages/p2.png", "pages/p4.png"], "auto render only the scan pages")
check(len(m["images"]) == 2, f"photo + logo once; logo deduped, scan not duplicated (got {m['images']})")
logo_file = next(p for p in m["images"] if Path(p).name != Path(m["images"][0]).name)
check(md.count(logo_file) == 2, "deduped logo linked on both pages")
check(all((d / p).stat().st_size > 0 for p in m["images"] + m["page_renders"]), "all files non-empty")
check("(cache hit)" in run(pdf).stdout, "second run is a cache hit")
check("pages 3 of 4" in run(pdf, "--pages", "3", "--no-images").stdout, "--pages subset")
check("pages 3-4 of 4" in run(pdf, "--pages", "3-").stdout, "--pages open-ended 3-")
for bad in ("99", "abc", "0"):
    r = run(pdf, "--pages", bad, ok=False)
    check(r.returncode == 2 and "Traceback" not in r.stderr, f"--pages {bad} -> clean error exit 2")
r = run(locked, ok=False)
check(r.returncode == 3 and "PDF_READ_PASSWORD" in r.stderr, "encrypted PDF -> clean error with hint")
r = run(locked, extra_env={"PDF_READ_PASSWORD": "pw"})
check("secret text" in text_path(r.stdout).read_text(encoding="utf-8"), "PDF_READ_PASSWORD unlocks")
r = run(notpdf, ok=False)
check(r.returncode == 3 and "not a readable PDF" in r.stderr, "non-PDF -> clean error exit 3")
fm = text_path(run(form).stdout).read_text(encoding="utf-8")
check("- Your first name: Jane Doe" in fm and "- I agree to the terms:" in fm, "filled form fields listed")
check("City" not in fm and "newsletter" not in fm, "empty/unchecked fields omitted")
ht = text_path(run(hyph).stdout).read_text(encoding="utf-8")
check(not any(ord(ch) < 32 and ch not in "\n\t" for ch in ht), "no control characters in text.md")
check(not list(cache.glob("*.tmp-*")), "no temp dirs left behind")

keep = tmp / "kept"
run(pdf, "--out", keep)
check((keep / "text.md").exists() and json.loads((keep / "manifest.json").read_text())["expires_epoch"] is None,
      "--out keeps forever")
bystander = cache / "my-notes"
bystander.mkdir()
old = time.time() - 10 * 86400
os.utime(bystander, (old, old))
for mf in cache.glob("*/manifest.json"):
    j = json.loads(mf.read_text())
    j["expires_epoch"] = time.time() - 1
    mf.write_text(json.dumps(j))
run("--purge")
check([p.name for p in cache.iterdir()] == ["my-notes"], "expired entries purged, unrelated dir kept")
run(pdf)
run("--purge", "--all")
check([p.name for p in cache.iterdir()] == ["my-notes"], "--purge --all never touches unrelated dirs")
check((keep / "text.md").exists(), "--out dir untouched by purge")
if hasattr(os, "getuid"):
    check((cache.stat().st_mode & 0o777) == 0o700, "cache dir is private (0700)")

print(f"\n{sum(results)}/{len(results)} passed  (workdir {tmp})")
sys.exit(0 if all(results) else 1)
