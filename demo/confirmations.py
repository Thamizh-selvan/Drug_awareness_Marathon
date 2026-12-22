from email.message import EmailMessage
from datetime import datetime, timezone
from io import BytesIO
import os
import re
from pathlib import Path
import smtplib
import ssl
from xml.sax.saxutils import escape

from jinja2 import Environment, FileSystemLoader, select_autoescape
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph

ROOT = Path(__file__).resolve().parents[1]
pdfmetrics.registerFont(TTFont("EventTamil", ROOT / "backend/assets/fonts/NotoSansTamil-Regular.ttf"))


def pdf_text(value):
    return re.sub(r"([\u0b80-\u0bff]+)", r'<font name="EventTamil">\1</font>', escape(value))


def tshirt_printing_notice(config, entry):
    policy = config.get("registration", {}).get("tshirt_personalisation")
    if not policy or not entry.get("created_at"):
        return None
    created = datetime.fromisoformat(entry["created_at"])
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    cutoff = datetime.fromisoformat(policy["ends_at"])
    return policy["notice"] if created >= cutoff else None


def confirmation_pdf(config, entry, origin):
    test_only = entry.get("test_only", True)
    output = BytesIO()
    document = canvas.Canvas(output, pagesize=(595, 842))
    document.setTitle(f"{config['event']['name_en']} - {entry['bib']}")
    document.setFillColor(colors.HexColor("#133c33"))
    document.rect(0, 685, 595, 157, fill=1, stroke=0)
    logo = ROOT / "frontend/public" / config["organiser"]["logo"].lstrip("/")
    document.setFillColor(colors.white)
    document.circle(76, 767, 47, fill=1, stroke=0)
    document.drawImage(ImageReader(logo), 32, 723, 88, 88, preserveAspectRatio=True, mask="auto")
    styles = getSampleStyleSheet()
    for name in ("Normal", "Heading2"):
        styles[name].shaping = True
    styles["Heading2"].fontSize = 14
    styles["Heading2"].leading = 18
    styles["Title"].textColor = colors.white
    title = Paragraph(escape(config["event"]["name_en"]), styles["Title"])
    title.wrapOn(document, 420, 100)
    title.drawOn(document, 145, 760)
    document.setFillColor(colors.white)
    document.setFont("Helvetica-Bold", 13)
    document.drawString(145, 726, "TEST MODE / NOT VALID FOR RACE ENTRY" if test_only else "RACE REGISTRATION")
    document.setFillColor(colors.HexColor("#133c33"))
    document.setFont("Helvetica-Bold", 24)
    document.drawCentredString(297, 638, "CONFIRMED - TEST PAYMENT" if test_only else "REGISTRATION CONFIRMED")
    document.setFont("Helvetica-Bold", 48)
    document.drawCentredString(297, 562, entry["bib"])
    document.setFont("Helvetica", 12)
    document.drawCentredString(297, 537, f"Registration number: {entry.get('registration_number') or '-'}")
    route = config["routes"][entry["category"].lower()]
    notice = tshirt_printing_notice(config, entry)
    text = [entry["name"], f"{entry['category'].upper()}: {route['distance_m'] / 1000:.1f} km loop", f"T-shirt: {entry['shirt_size']}", f"Date: {config['event']['date']} / Asia/Kolkata", config["event"]["venue"], "Start &amp; finish: School ground (map link)"]
    position = 515
    for index, value in enumerate(text):
        paragraph = Paragraph(pdf_text(value) if index != 5 else value, styles["Heading2"] if index == 0 else styles["Normal"])
        _, height = paragraph.wrap(499, 100)
        paragraph.drawOn(document, 48, position - height)
        position -= height + (14 if notice else 18)
    point = route["start_finish"]
    document.linkURL(f"https://www.openstreetmap.org/?mlat={point['lat']}&mlon={point['lng']}#map=17/{point['lat']}/{point['lng']}", (48, position, 500, position + 35), relative=0)
    notice_bottom = 320
    if notice:
        paragraph = Paragraph("<b>T-shirt personalisation</b><br/>" + escape(notice), styles["Normal"])
        _, height = paragraph.wrap(499, 90)
        notice_bottom = min(320, position) - height
        paragraph.drawOn(document, 48, notice_bottom)
    document.setFont("Helvetica-Bold", 14)
    document.drawString(48, min(258, notice_bottom - 24), "See you at the finish line")
    document.drawImage(ImageReader(ROOT / "frontend/public" / config["medal"]["fallback"].lstrip("/")), 385, min(193, notice_bottom - 100), 160, 88, preserveAspectRatio=True)
    footer = Paragraph("Organised by " + escape(config["organiser"]["name_en"]), styles["Normal"])
    footer.wrapOn(document, 499, 50)
    footer.drawOn(document, 48, 153)
    contact_text = "<br/>".join(escape(f"{contact['name_en']} {contact['display_phone']}") for contact in config["contacts"])
    contacts = Paragraph(contact_text, styles["Normal"])
    contacts.wrapOn(document, 499, 80)
    contacts.drawOn(document, 48, 95)
    document.setFont("Helvetica", 10)
    total_paid = entry["amount_paise"] + entry.get("upgrade_cash_paise", 0)
    document.drawString(48, 55, "No real payment collected. Organiser verification and live launch pending." if test_only else f"Payment received: INR {total_paid / 100:.2f}. Subject to event rules and eligibility verification.")
    if not test_only and entry.get("upgrade_cash_paise", 0):
        document.drawString(48, 40, f"Original payment: INR {entry['amount_paise'] / 100:.2f}; cash upgrade: INR {entry['upgrade_cash_paise'] / 100:.2f}.")
    document.save()
    return output.getvalue()


def confirmation_email(config, entry, origin):
    templates = Environment(loader=FileSystemLoader(ROOT / "docs"), autoescape=select_autoescape(["html"]))
    return templates.get_template("confirmation-email.html").render(data=config, entry=entry, origin=origin, route=config["routes"][entry["category"].lower()], tshirt_printing_notice=tshirt_printing_notice(config, entry))


def send_email(config, recipient, html, pdf, *, test_only=True):
    host = os.getenv("SMTP_HOST", "")
    sender = os.getenv("SMTP_FROM", "")
    if not host or not sender:
        return "disabled"
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = f"{config['event']['name_en']} - {'test payment' if test_only else 'registration'} confirmed"
    message.set_content("Your test payment is confirmed. This is not a valid race registration. Your TEST bib is attached." if test_only else "Your payment and race registration are confirmed. Your bib is attached.")
    message.add_alternative(html, subtype="html")
    message.add_attachment(pdf, maintype="application", subtype="pdf", filename="test-bib.pdf" if test_only else "race-bib.pdf")
    try:
        with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=10) as server:
            server.starttls(context=ssl.create_default_context())
            if os.getenv("SMTP_USER"):
                server.login(os.environ["SMTP_USER"], os.getenv("SMTP_PASSWORD", ""))
            server.send_message(message)
        return "sent"
    except Exception:
        return "failed"