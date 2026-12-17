"""PDF text extraction and conservative renovation-estimate inspection."""
import io
import re
import os
import pdfplumber
from PIL import Image, ImageOps, ImageEnhance


class PDFParseError(Exception):
    pass


def _ocr_image(image: Image.Image, lang: str = "rus+eng") -> str:
    """OCR one image using the local Tesseract binary (no cloud/API required)."""
    try:
        import pytesseract
        tesseract_cmd = os.getenv("TESSERACT_CMD")
        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    except ImportError as exc:
        raise PDFParseError("Для распознавания сканов установите OCR-зависимости: pip install -r requirements-ocr.txt") from exc
    try:
        image = ImageOps.grayscale(image)
        image = ImageEnhance.Contrast(image).enhance(1.6)
        if image.width < 1800:
            scale = min(2.0, 1800 / max(image.width, 1))
            image = image.resize((int(image.width * scale), int(image.height * scale)))
        return pytesseract.image_to_string(image, lang=lang, config="--oem 3 --psm 6").strip()
    except Exception as exc:
        message = str(exc)
        if "tesseract" in message.lower() or "not installed" in message.lower():
            raise PDFParseError("Не найден Tesseract OCR. Установите Tesseract OCR для Windows и языковые пакеты Russian и English, затем перезапустите Backend.") from exc
        if "rus" in message.lower() or "language" in message.lower() or "traineddata" in message.lower():
            raise PDFParseError("Tesseract не нашёл языковые данные rus/eng. Установите языковые пакеты Russian и English.") from exc
        raise PDFParseError(f"Не удалось распознать изображение: {exc}") from exc


def extract_text_from_image(data: bytes) -> str:
    if not data:
        raise PDFParseError("Файл пустой")
    try:
        image = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception as exc:
        raise PDFParseError("Не удалось открыть изображение. Поддерживаются JPG, PNG и WEBP.") from exc
    text = _ocr_image(image)
    if not text:
        raise PDFParseError("На фотографии не удалось распознать текст. Сделайте снимок ровно, без бликов и с хорошим освещением.")
    return text


def extract_text_from_pdf(data: bytes) -> tuple[str, int, int]:
    """Extract native PDF text and OCR pages that are scans or image-only."""
    if not data:
        raise PDFParseError("Файл пустой")
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if len(pdf.pages) > 20:
                raise PDFParseError("Для проверки поддерживаются PDF до 20 страниц.")
            chunks = []
            ocr_pages = 0
            for page_number, page in enumerate(pdf.pages, start=1):
                page_text = (page.extract_text() or "").strip()
                # OCR scan-only pages and pages with too little searchable text.
                if len(page_text) < 35:
                    rendered = page.to_image(resolution=180).original.convert("RGB")
                    ocr_text = _ocr_image(rendered)
                    if ocr_text:
                        ocr_pages += 1
                        page_text = (page_text + "\n" + ocr_text).strip()
                if page_text:
                    chunks.append(f"[Страница {page_number}]\n{page_text}")
    except PDFParseError:
        raise
    except Exception as exc:
        raise PDFParseError("Не удалось прочитать PDF. Проверьте, что файл не повреждён.") from exc
    text = "\n\n".join(chunks).strip()
    if not text:
        raise PDFParseError("В PDF не найден распознаваемый текст. Проверьте качество скана.")
    return text, len(pdf.pages), ocr_pages


SECTION_KEYWORDS = {
    "demolition": ("демонтаж", "снятие старого", "разбор", "demolition"),
    "electrical": ("электрик", "провод", "розет", "выключател", "electrical"),
    "plumbing": ("сантех", "труба", "смесител", "канализац", "plumbing"),
    "rough_materials": ("штукатур", "стяжк", "шпакл", "грунтов", "rough materials"),
    "finish_materials": ("плитк", "обои", "краск", "ламинат", "напольн", "finish materials"),
    "waste_removal": ("вывоз мусора", "мешки мусора", "waste removal"),
    "delivery": ("доставк", "delivery"),
}

QUESTION_TEMPLATES = {
    "demolition": "Нужен ли демонтаж старой отделки? Если да, попросите указать объём и цену отдельно.",
    "electrical": "Нужны ли изменения электрики? Уточните количество точек и состав работ.",
    "plumbing": "Нужны ли сантехнические работы? Уточните, входят ли материалы и монтаж.",
    "rough_materials": "Уточнены ли подготовка и черновые материалы: грунтовка, выравнивание, стяжка или шпаклёвка?",
    "finish_materials": "Указаны ли конкретные чистовые материалы, их количество и единицы измерения?",
    "waste_removal": "Уточните, включены ли сбор и вывоз строительного мусора.",
    "delivery": "Уточните, включена ли доставка материалов и как рассчитывается её стоимость.",
}


def _number(value: str) -> float:
    cleaned = value.replace("\u00a0", "").replace(" ", "").replace(",", ".")
    return float(cleaned)


def inspect_estimate_text(text: str) -> dict:
    normalized = text.lower()
    found = [code for code, words in SECTION_KEYWORDS.items() if any(w in normalized for w in words)]
    missing = [code for code in SECTION_KEYWORDS if code not in found]

    # Parse only clear line patterns: description + quantity + unit price + line total.
    # Numbers are interpreted in that order only when at least three numeric fields exist.
    line_items = []
    arithmetic_issues = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if len(stripped) < 5:
            continue
        nums = re.findall(r"(?<![\w/])\d+(?:[ \u00a0]\d{3})*(?:[.,]\d{1,2})?(?!\w)", stripped)
        if len(nums) < 3:
            continue
        try:
            qty, unit_price, line_total = (_number(x) for x in nums[-3:])
        except ValueError:
            continue
        description = re.sub(r"\s+", " ", stripped)
        description = re.sub(r"[\d][\d \u00a0]*(?:[.,]\d{1,2})?", "", description).strip(" \t-:;|")
        if not description or qty <= 0 or unit_price < 0 or line_total < 0:
            continue
        expected = qty * unit_price
        difference = round(line_total - expected, 2)
        item = {
            "line": line_no,
            "description": description[:180],
            "quantity": qty,
            "unit_price": unit_price,
            "line_total": line_total,
            "calculated_total": round(expected, 2),
            "arithmetic_matches": abs(difference) <= max(1.0, abs(expected) * 0.01),
        }
        line_items.append(item)
        if not item["arithmetic_matches"]:
            arithmetic_issues.append({
                "line": line_no,
                "description": description[:180],
                "shown_total": line_total,
                "calculated_total": round(expected, 2),
                "difference": difference,
            })

    # A declared grand total is reported for manual comparison; we do not assume all
    # detected lines are billable items or that the PDF has a single consistent format.
    declared_total = None
    total_match = re.search(
        r"(?:итого|всего|общая стоимость|к оплате|grand total)\s*[:\-]?\s*([\d \u00a0]+(?:[.,]\d{1,2})?)",
        text, re.I,
    )
    if total_match:
        try:
            declared_total = _number(total_match.group(1))
        except ValueError:
            declared_total = None

    questions = [QUESTION_TEMPLATES[x] for x in missing]
    if not line_items:
        questions.append("Не удалось уверенно распознать строки с количеством, ценой за единицу и суммой. Проверьте позиции вручную.")
    if declared_total is None:
        questions.append("В документе не найден явно обозначенный итог. Попросите мастера указать общую сумму.")
    return {
        "detected_sections": found,
        "possibly_missing_sections": missing,
        "questions_for_contractor": questions,
        "line_items": line_items[:200],
        "arithmetic_issues": arithmetic_issues[:100],
        "declared_total_kgs": declared_total,
        "parsed_line_totals_sum": round(sum(x["line_total"] for x in line_items), 2),
        "note": "Предварительная автоматическая проверка текста. Распознавание строк зависит от формата PDF; результаты нужно сверить с оригиналом. Отсутствие раздела не означает, что работа обязательна.",
    }
