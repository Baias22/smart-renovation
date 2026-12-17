from io import BytesIO
import base64
import re
from pathlib import Path
from xml.sax.saxutils import escape
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether, Image

FONT_DIR = Path(__file__).parent / "assets"
FONT_DIR.mkdir(exist_ok=True)
FONT = FONT_DIR / "DejaVuSans.ttf"
if not FONT.exists():
    candidate = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if candidate.exists(): FONT = candidate
if FONT.exists() and "DejaVu" not in pdfmetrics.getRegisteredFontNames():
    pdfmetrics.registerFont(TTFont("DejaVu", str(FONT)))
BASE_FONT = "DejaVu" if FONT.exists() else "Helvetica"


def _p(value):
    return escape(str(value if value is not None else "—")).replace("\n", "<br/>")

def build_renovation_pdf(data: dict) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=16*mm, leftMargin=16*mm, topMargin=15*mm, bottomMargin=15*mm, title="Smart Renovation — план ремонта", author="Smart Renovation")
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="SRTitle", parent=styles["Title"], fontName=BASE_FONT, fontSize=20, leading=25, alignment=TA_CENTER, textColor=colors.HexColor("#172b4d"), spaceAfter=5*mm))
    styles.add(ParagraphStyle(name="SRH", parent=styles["Heading2"], fontName=BASE_FONT, fontSize=13, leading=17, textColor=colors.HexColor("#172b4d"), spaceBefore=5*mm, spaceAfter=2*mm))
    styles.add(ParagraphStyle(name="SRBody", parent=styles["BodyText"], fontName=BASE_FONT, fontSize=8.5, leading=12, spaceAfter=1.5*mm))
    styles.add(ParagraphStyle(name="SRSmall", parent=styles["BodyText"], fontName=BASE_FONT, fontSize=7, leading=9, textColor=colors.HexColor("#596579")))
    styles.add(ParagraphStyle(name="SRCell", parent=styles["BodyText"], fontName=BASE_FONT, fontSize=7.5, leading=10))
    story=[]
    def money(x):
        amount = Decimal(str(x or 0)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        return f"{amount:,.0f}".replace(",", " ") + " сом"
    story += [Paragraph("SMART RENOVATION", styles["SRTitle"]), Paragraph("План ремонта и предварительная смета", styles["SRH"]), Paragraph(f"Дата формирования: {datetime.now().strftime('%d.%m.%Y %H:%M')}", styles["SRSmall"]), Spacer(1,3*mm)]
    room=data.get("room_type", "Помещение")
    scenario="Полный ремонт" if data.get("scenario")=="full_room" else "Частичный ремонт"
    story += [Paragraph("Параметры проекта", styles["SRH"]), Paragraph(f"Помещение: {_p(room)} · {_p(scenario)}", styles["SRBody"])]
    surfaces=data.get("surfaces") or []
    if surfaces:
        rows=[["Поверхность","Площадь","Периметр"]]
        names={"wall":"Стены","floor":"Пол","ceiling":"Потолок"}
        for x in surfaces:
            rows.append([names.get(x.get("surface"),x.get("surface","—")), f"{x.get('area_m2','—')} м²", f"{x.get('perimeter_m','—')} м" if x.get('perimeter_m') else "—"])
        t=Table(rows,colWidths=[65*mm,45*mm,45*mm],repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor('#eaf0f7')),("FONTNAME",(0,0),(-1,-1),BASE_FONT),("FONTSIZE",(0,0),(-1,-1),8),("GRID",(0,0),(-1,-1),.35,colors.HexColor('#d5dce5')),("PADDING",(0,0),(-1,-1),6)])); story.append(t)
    # User-generated room previews are passed from the visualizer as compressed data URLs.
    stage_images = data.get("stage_images") or []
    valid_stage_images = []
    for stage in stage_images[:10]:
        raw = stage.get("image") if isinstance(stage, dict) else None
        if not isinstance(raw, str) or not raw.startswith("data:image/") or "," not in raw:
            continue
        try:
            image_bytes = base64.b64decode(raw.split(",", 1)[1], validate=True)
            if len(image_bytes) > 5 * 1024 * 1024:
                continue
            valid_stage_images.append((stage, image_bytes))
        except Exception:
            continue
    if valid_stage_images:
        story.append(Paragraph("Визуализация ремонта: до и по этапам", styles["SRH"]))
        story.append(Paragraph("Изображения сформированы визуализатором на основе загруженной фотографии. Подготовительные этапы показывают исходное состояние комнаты.", styles["SRSmall"]))
        for stage, image_bytes in valid_stage_images:
            title = _p(stage.get("title", "Этап ремонта"))
            order = _p(stage.get("order", ""))
            description = _p(stage.get("description", ""))
            img = Image(BytesIO(image_bytes))
            max_w, max_h = 175 * mm, 105 * mm
            factor = min(max_w / img.imageWidth, max_h / img.imageHeight, 1)
            img.drawWidth = img.imageWidth * factor
            img.drawHeight = img.imageHeight * factor
            story.append(KeepTogether([Paragraph(f"Этап {order}. {title}", styles["SRBody"]), img, Paragraph(description, styles["SRSmall"]), Spacer(1, 3 * mm)]))

    costs=data.get("costs") or {}; total=costs.get("total") or {}; mats=costs.get("materials") or {}; labor=costs.get("labor") or {}
    story += [Paragraph("Предварительный расчёт", styles["SRH"])]
    cost_rows=[["Статья","Сумма"],["Материалы",money(mats.get("total_kgs"))],["Работы",money(labor.get("total_kgs"))],["Итого",money(total.get("total_kgs"))]]
    t=Table(cost_rows,colWidths=[85*mm,70*mm]); t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor('#eaf0f7')),("BACKGROUND",(0,3),(-1,3),colors.HexColor('#f1f5f9')),("FONTNAME",(0,0),(-1,-1),BASE_FONT),("FONTSIZE",(0,0),(-1,-1),8),("GRID",(0,0),(-1,-1),.35,colors.HexColor('#d5dce5')),("PADDING",(0,0),(-1,-1),6)])); story.append(t)
    story.append(Paragraph("Список материалов для закупки", styles["SRH"]))
    purchases=data.get("purchase_list") or []
    rows=[["Материал","Поверхность","Количество","Цена","Источник"]]
    names={"wall":"Стены","floor":"Пол","ceiling":"Потолок"}
    for x in purchases:
        qty="Нужно уточнить" if x.get("purchase_quantity") is None else f"{x.get('purchase_quantity')} {x.get('unit','')}"
        price="Не рассчитана" if x.get("estimated_total_kgs") is None else money(x.get("estimated_total_kgs"))
        if x.get("coats", 1) > 1: qty += f" ({x.get('coats')} слоя)"
        if x.get("waste_percent"): qty += f"; запас {x.get('waste_percent')}%"
        if x.get("required_base_quantity") is not None: qty += f"; расходная масса {x.get('required_base_quantity')} {x.get('required_base_unit') or ''}"
        if x.get("thickness_mm"): qty += f"; автоматический слой {x.get('thickness_mm')} мм"
        if x.get("consumption_kg_m2"): qty += f"; расход {x.get('consumption_kg_m2')} кг/м²"
        if x.get("assumptions"): qty += "; " + "; ".join(x.get("assumptions"))
        if x.get("status") != "ok" and x.get("note"): qty += f" — {x.get('note')}"
        elif x.get("quantity_basis") == "perimeter": qty += "; проёмы не вычтены"
        source_text=x.get("source") or "Источник не указан"
        if x.get("consumption_source_note"): source_text += "\nНорма расхода: " + x.get("consumption_source_note")
        rows.append([Paragraph(_p(x.get("name")),styles["SRCell"]),names.get(x.get("surface"),x.get("surface","—")),Paragraph(_p(qty),styles["SRCell"]),price,Paragraph(_p(source_text),styles["SRCell"])])
    if len(rows)==1: rows.append(["Материалы не выбраны","—","—","—","—"])
    t=Table(rows,colWidths=[42*mm,22*mm,27*mm,25*mm,55*mm],repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor('#eaf0f7')),("FONTNAME",(0,0),(-1,-1),BASE_FONT),("FONTSIZE",(0,0),(-1,-1),7),("GRID",(0,0),(-1,-1),.3,colors.HexColor('#d5dce5')),("VALIGN",(0,0),(-1,-1),'TOP'),("PADDING",(0,0),(-1,-1),4)])); story.append(t)
    labor_items=labor.get("items") or []
    if labor_items:
        story.append(Paragraph("Работы и ориентировочные расценки", styles["SRH"]))
        lr=[["Поверхность","Площадь","Диапазон","Источник"]]
        for x in labor_items:
            lr.append([f"{names.get(x.get('surface'),x.get('surface','—'))} · {x.get('work_name','Работы')}",f"{x.get('area_m2','—')} м²",f"{money(x.get('min_kgs'))} – {money(x.get('max_kgs'))}",Paragraph(_p(x.get("source")),styles["SRCell"])])
        t=Table(lr,colWidths=[30*mm,25*mm,45*mm,71*mm],repeatRows=1); t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor('#eaf0f7')),("FONTNAME",(0,0),(-1,-1),BASE_FONT),("FONTSIZE",(0,0),(-1,-1),7),("GRID",(0,0),(-1,-1),.3,colors.HexColor('#d5dce5')),("VALIGN",(0,0),(-1,-1),'TOP'),("PADDING",(0,0),(-1,-1),4)])); story.append(t)
    story.append(Paragraph("Этапы ремонта", styles["SRH"]))
    for stage in data.get("plan") or []:
        content=f"<b>{int(stage.get('order',0)):02d}. {_p(stage.get('title'))}</b><br/>{_p(stage.get('description'))}"
        actions=stage.get("actions") or []
        if actions: content += "<br/>" + "<br/>".join("• "+_p(a) for a in actions)
        story.append(Paragraph(content,styles["SRBody"]))
    story.append(Paragraph("Источники информации", styles["SRH"]))
    sources=[]
    for x in purchases + labor_items:
        src=x.get("source"); url=x.get("source_url")
        if src and (src,url) not in sources: sources.append((src,url))
        csrc=x.get("consumption_source_note"); curl=x.get("consumption_source_url")
        if csrc and ("Норма расхода: "+csrc,curl) not in sources:
            sources.append(("Норма расхода: "+csrc,curl))
    if sources:
        for src,url in sources:
            label=_p(src)
            if url: label += f" · <link href='{_p(url)}' color='#2458a6'>{_p(url)}</link>"
            dates = sorted({str(x.get("price_date")) for x in purchases + labor_items if x.get("source") == src and x.get("price_date")})
            if dates: label += " · проверено: " + _p(", ".join(dates))
            story.append(Paragraph("• "+label,styles["SRSmall"]))
    else: story.append(Paragraph("Источники цен не указаны.",styles["SRSmall"]))
    story.append(Paragraph("Предупреждения и ограничения", styles["SRH"]))
    warnings=data.get("warnings") or []
    if warnings:
        for w in warnings: story.append(Paragraph("• "+_p(w),styles["SRSmall"]))
    else: story.append(Paragraph("Расчёт предварительный. Перед покупкой уточните цены и наличие у продавцов.",styles["SRSmall"]))
    story.append(Spacer(1,3*mm))
    story.append(Paragraph("Важно: цены являются ориентировочными данными из открытых прайс-листов и объявлений. Они могут измениться; наличие, доставка, характеристики товара и объём работ требуют подтверждения у продавца или подрядчика. Нормы расхода и число слоёв — предварительные расчётные допущения MVP; сверьте их с технической инструкцией конкретного продукта. Документ не является коммерческой офертой или окончательной сметой. Доставка, вывоз мусора, электрика и сантехника не включаются в сумму без отдельного тарифа.",styles["SRSmall"]))
    doc.build(story)
    return buffer.getvalue()
