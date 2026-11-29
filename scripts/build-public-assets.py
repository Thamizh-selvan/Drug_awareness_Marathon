import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw, ImageFont
import yaml

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "frontend/public"
config = yaml.safe_load((ROOT / "backend/app/config/event.yaml").read_text(encoding="utf-8"))
brand = PUBLIC / "brand"
routes = PUBLIC / "routes"
brand.mkdir(parents=True, exist_ok=True)
routes.mkdir(parents=True, exist_ok=True)
sources = {
    "association-logo.png": "logo-32.png",
    "logo-512.png": "7k.geojson",
    "logo-192.png": "association-logo.png",
    "logo-180.png": "favicon.ico",
    "logo-32.png": "7k.gpx",
    "favicon.ico": "logo-512.png",
}
for target, source in sources.items():
    shutil.copyfile(ROOT / "inputs" / source, brand / target)
namespace = "http://www.topografix.com/GPX/1/1"
ET.register_namespace("", namespace)
for category in config["routes"]:
    shutil.copyfile(ROOT / f"{category}.geojson", routes / f"{category}.geojson")
    document = ET.parse(ROOT / f"{category}.gpx")
    document.getroot().set("creator", config["event"]["name_en"])
    document.find(f"{{{namespace}}}metadata/{{{namespace}}}name").text = f"{config['event']['name_en']} - {category.upper()}"
    document.write(routes / f"{category}.gpx", encoding="utf-8", xml_declaration=True)
manifest = {
    "name": config["event"]["name_en"], "short_name": config["organiser"]["short_name"],
    "start_url": "/", "display": "standalone", "background_color": "#133c33", "theme_color": "#133c33",
    "icons": [{"src": f"/brand/logo-{size}.png", "sizes": f"{size}x{size}", "type": "image/png", "purpose": "any"} for size in (192, 512)],
}
(PUBLIC / "manifest.webmanifest").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
canvas = Image.new("RGB", (1200, 630), "#133c33")
draw = ImageDraw.Draw(canvas)
draw.rectangle((0, 602, 1200, 630), fill="#d7263d")
logo = Image.open(brand / "association-logo.png").convert("RGBA")
logo.thumbnail((420, 420), Image.Resampling.LANCZOS)
canvas.paste(logo, (48, 100), logo)


def font(size):
    for candidate in ("C:/Windows/Fonts/trebucbd.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default(size=size)


words = config["event"]["name_en"].split()
lines = []
line = ""
for word in words:
    proposed = f"{line} {word}".strip()
    if draw.textlength(proposed, font=font(64)) > 635 and line:
        lines.append(line)
        line = word
    else:
        line = proposed
lines.append(line)
draw.multiline_text((510, 160), "\n".join(lines), font=font(64), fill="#ffc20e", spacing=12)
from datetime import date
draw.text((510, 350), date.fromisoformat(config["event"]["date"]).strftime("%d %b %Y"), font=font(36), fill="white")
draw.text((510, 412), config["event"]["tagline_en"], font=font(27), fill="white")
canvas.save(brand / "og-image.png", optimize=True)
print("Copied original brand bytes, updated route metadata, built manifest and 1200x630 OG image.")