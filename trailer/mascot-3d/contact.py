"""Contact sheet of rendered stills: python contact.py <dir> <out.jpg> [cols]"""
import glob, os, sys
from PIL import Image, ImageDraw
d, out = sys.argv[1], sys.argv[2]
cols = int(sys.argv[3]) if len(sys.argv) > 3 else 4
fs = sorted(glob.glob(os.path.join(d, "f_*.png")))
ims = [Image.open(f).convert("RGB") for f in fs]
w, h = ims[0].size
s = 480 / w
tw, th = int(w * s), int(h * s)
rows = (len(ims) + cols - 1) // cols
sheet = Image.new("RGB", (cols * tw + (cols + 1) * 6, rows * th + (rows + 1) * 6), "#222")
dr = ImageDraw.Draw(sheet)
for i, (f, im) in enumerate(zip(fs, ims)):
    x, y = 6 + (i % cols) * (tw + 6), 6 + (i // cols) * (th + 6)
    sheet.paste(im.resize((tw, th)), (x, y))
    dr.text((x + 6, y + 4), os.path.basename(f)[2:6].lstrip("0"), fill="#ffff66")
sheet.save(out, quality=88)
print("wrote", out, len(ims))
