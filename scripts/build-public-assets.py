import argparse
import json
from datetime import date
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw, ImageFont, ImageOps
import yaml

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--logo-source", type=Path)
parser.add_argument("--brand-only", action="store_true")
arguments = parser.parse_args()
PUBLIC = ROOT / "frontend/public"
config = yaml.safe_load((ROOT / "backend/app/config/event.yaml").read_text(encoding="utf-8"))
brand = PUBLIC / "brand"
routes = PUBLIC / "routes"
brand.mkdir(parents=True, exist_ok=True)
routes.mkdir(parents=True, exist_ok=True)
medals = PUBLIC / "medal"
medals.mkdir(parents=True, exist_ok=True)
inputs = ROOT / "inputs/inputs_1"
sources = {
    "association-logo.png": "logo-32 (1).png",
    "logo-512.png": "finisher-medal.webp",
    "logo-192.png": "association-logo (1).png",
    "logo-180.png": "favicon (1).ico",
    "logo-32.png": "finisher-medal.jpg",
    "favicon.ico": "logo-512 (1).png",
}
if inputs.exists():
    if not (brand / "association-logo.png").exists() and not arguments.logo_source:
        for target, source in sources.items():
            shutil.copyfile(inputs / source, brand / target)
    if not arguments.brand_only:
        shutil.copyfile(inputs / "3k.gpx", medals / "finisher-medal.jpg")
        shutil.copyfile(inputs / "7k (1).gpx", medals / "finisher-medal.webp")
with Image.open(arguments.logo_source or brand / "association-logo.png") as source:
    current_logo = ImageOps.exif_transpose(source).convert("RGB")
current_logo = ImageOps.pad(current_logo, (max(current_logo.size),) * 2, color="black")
current_logo.save(brand / "association-logo.png", optimize=True)
for size in (32, 180, 192, 512):
    current_logo.resize((size, size), Image.Resampling.LANCZOS).save(brand / f"logo-{size}.png", optimize=True)
current_logo.save(brand / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
namespace = "http://www.topografix.com/GPX/1/1"
ET.register_namespace("", namespace)
gpx_sources = {"3k": "README (1).md", "7k": "CLAUDE_CODE_PROMPT (1).md"}
for category, route in ({} if arguments.brand_only else config["routes"]).items():
    document = ET.parse(inputs / gpx_sources[category] if inputs.exists() else ROOT / f"{category}.gpx")
    document.getroot().set("creator", config["event"]["name_en"])
    document.find(f"{{{namespace}}}metadata/{{{namespace}}}name").text = f"{config['event']['name_en']} - {category.upper()}"
    def coordinates(point):
        return [float(point.attrib["lon"]), float(point.attrib["lat"]), float(point.findtext(f"{{{namespace}}}ele"))]
    track = [coordinates(point) for point in document.findall(f".//{{{namespace}}}trkpt")]
    expected = [route["start_finish"]["lng"], route["start_finish"]["lat"]]
    if track[0][:2] != expected or track[-1][:2] != expected:
        raise ValueError(f"{category} must close at its configured start_finish.")
    if category == "7k" and inputs.exists():
        data = json.loads((inputs / "event.update (1).yaml").read_text(encoding="utf-8"))
    else:
        features = [{"type": "Feature", "properties": {"name": f"{category.upper()} course", "distance_m": route["distance_m"], "elevation_gain_m": route["elevation_gain_m"], "start_equals_finish": True}, "geometry": {"type": "LineString", "coordinates": track}}]
        for point in document.findall(f"{{{namespace}}}wpt"):
            features.append({"type": "Feature", "properties": {"name": point.findtext(f"{{{namespace}}}name")}, "geometry": {"type": "Point", "coordinates": coordinates(point)}})
        data = {"type": "FeatureCollection", "features": features}
    line = next(feature for feature in data["features"] if feature["geometry"]["type"] == "LineString")
    if line["geometry"]["coordinates"] != track:
        raise ValueError(f"{category} GeoJSON and GPX coordinates disagree.")
    for destination in (ROOT, routes):
        (destination / f"{category}.geojson").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    document.write(ROOT / f"{category}.gpx", encoding="utf-8", xml_declaration=True)
    document.write(routes / f"{category}.gpx", encoding="utf-8", xml_declaration=True)
for extension in (() if arguments.brand_only else ("jpg", "webp")):
    with Image.open(medals / f"finisher-medal.{extension}") as image:
        for width in (480, 768):
            resized = image.resize((width, round(image.height * width / image.width)), Image.Resampling.LANCZOS)
            resized.save(medals / f"finisher-medal-{width}.{extension}", quality=85)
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
logo.thumbnail((260, 260), Image.Resampling.LANCZOS)
canvas.paste(logo, (30, 175), logo)
with Image.open(medals / "finisher-medal.jpg") as medal:
    crop = ImageOps.fit(medal.convert("RGB"), (350, 574), centering=(0.5, 0.5))
    canvas.paste(crop, (850, 28))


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
    if draw.textlength(proposed, font=font(55)) > 480 and line:
        lines.append(line)
        line = word
    else:
        line = proposed
lines.append(line)
draw.multiline_text((325, 160), "\n".join(lines), font=font(55), fill="#ffc20e", spacing=12)
draw.text((325, 370), date.fromisoformat(config["event"]["date"]).strftime("%d %b %Y"), font=font(32), fill="white")
draw.text((325, 425), config["event"]["tagline_en"], font=font(25), fill="white")
canvas.save(brand / "og-image.png", optimize=True)
print("Generated logo sizes, favicon, manifest and social image." if arguments.brand_only else "Validated closed loops and generated brand, medal and social assets.")