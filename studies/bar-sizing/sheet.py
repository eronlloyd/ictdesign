import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
src, dst = Path(sys.argv[1]), Path(sys.argv[2]); dst.mkdir(parents=True, exist_ok=True)
names = sorted({p.name.split("--")[0] for p in src.glob("*.png")})
for n in names:
    ims = [Image.open(src / f"{n}--{r}.png").convert("RGB") for r in ("now", "fixed12", "auto")]
    w = max(i.width for i in ims); h = max(i.height for i in ims); pad = 40
    out = Image.new("RGB", (w * 3 + 40, h + pad + 10), "white"); d = ImageDraw.Draw(out)
    try: f = ImageFont.truetype("DejaVuSans.ttf", 26)
    except OSError: f = ImageFont.load_default()
    for k, (im, lab) in enumerate(zip(ims, ("Now: bar_mm=6", "Fixed: bar_mm=12", "Auto: 3/4 band, ≤ 1/4 axis"))):
        x = k * (w + 20); out.paste(im, (x, pad)); d.text((x + 10, 6), lab, fill="black", font=f)
    out.save(dst / f"{n}.png")
    print(dst / f"{n}.png", out.size)
