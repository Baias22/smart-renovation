"""Product-aware consumption rules for Smart Renovation.

All defaults are system-selected so a homeowner does not have to estimate average
layer thickness. Product datasheet values are distinguished from planning defaults.
"""
from __future__ import annotations
import math

# Defaults are planning assumptions, not a substitute for an on-site measurement.
# Product-specific technical values are cited in source_note/source_url.
PROFILES = {
    "Штукатурка гипсовая 30 кг": {
        "kind": "plaster", "pack_kg": 30.0, "kg_m2_per_10mm": 8.5,
        "default_thickness_mm": {"unfinished": 10.0, "needs_repair": 15.0, "medium": 5.0, "poor": 15.0},
        "source_note": "AlinEX GRENDER: около 8,5 кг/м² при слое 10 мм; толщина слоя автоматически принята как плановое допущение 10 мм для нового основания и 15 мм для ремонта.",
        "source_url": "https://front.alinagroupproject.kz/catalog/gipsovaia-stukaturnaia-smes-alinex-grender",
    },
    "Клей плиточный 25 кг": {
        "kind": "adhesive", "pack_kg": 25.0, "kg_m2": 6.5,
        "source_note": "AlinEX SET 300: 5–8 кг/м² при слое 3–5 мм; расчёт использует середину диапазона 6,5 кг/м².",
        "source_url": "https://www.alinex.uz/ru/catalog/plitocnyi-klei-alinex-set-300",
    },
    "Затирка для швов": {
        "kind": "grout", "tile_length_mm": 600.0, "tile_width_mm": 600.0,
        "tile_thickness_mm": 10.0, "joint_width_mm": 3.0, "factor": 1.13,
        "pack_kg": 2.0,
        "source_note": "Формула производителя/техкарты по размеру плитки, толщине и ширине шва; автоматически принят стандартный формат 600×600 мм, толщина 10 мм, шов 3 мм.",
        "source_url": "https://cdn.vseinstrumenti.ru/instruction/nomenclaturecontent/202212/18563139.pdf",
    },
    "Шпаклёвка финишная 25 кг": {
        "kind": "putty", "pack_kg": 25.0, "kg_m2_per_mm": 1.2,
        "default_thickness_mm": {"unfinished": 1.0, "needs_repair": 1.5, "ready": 0.0, "good": 0.0, "medium": 0.8, "poor": 1.5},
        "source_note": "Плановая норма 1,2 кг/м²/мм; для конкретной партии Verolit расход необходимо сверить с упаковкой. Толщина выбрана автоматически по состоянию основания.",
        "source_url": "https://kurulushtsh.kg/product/shpaklevka-finishnaya-verolit-25kg/",
    },
    "Грунтовка универсальная": {
        "kind": "primer", "pack_kg": 10.0, "kg_m2": 0.15,
        # Грунтуют перед каждым новым слоем: под штукатурку, под шпаклёвку, под краску.
        # good: только под краску; medium: под шпаклёвку + под краску; остальное: под все три слоя.
        "layers_by_condition": {"ready": 1, "good": 1, "medium": 2, "unfinished": 3, "needs_repair": 3, "poor": 3},
        "source_note": "Плановый расход 150 г/м² за слой; фактический расход зависит от впитываемости основания и инструкции производителя.",
        "source_url": "https://plittorg.kg/",
    },
    "Потолочная грунтовка": {
        "kind": "primer", "pack_kg": 10.0, "kg_m2": 0.15,
        "source_note": "Плановый расход 150 г/м² за слой; фактический расход зависит от впитываемости основания и инструкции производителя.",
        "source_url": "https://plittorg.kg/",
    },
    "Краска интерьерная 10 кг": {
        "kind": "paint", "pack_kg": 10.0, "kg_m2_per_coat": 0.25, "coats": 2,
        "source_note": "Для Gipso EKO не найдена открытая техническая норма расхода; использовано консервативное плановое допущение 0,25 кг/м² на слой, 2 слоя. Проверьте этикетку конкретного ведра.",
        "source_url": "https://glavsklad.kg/katalog/kraski-i-otdelka/kraski-i-emali/vodoemulsionnye",
    },
}


def estimate(profile_name: str, area_m2: float, condition: str | None = "unfinished", coats: int = 1):
    """condition=None означает прямой расчёт одного материала без контекста поверхности:
    толщины берутся как для «unfinished», грунтовка считается в один слой."""
    p = PROFILES.get(profile_name)
    if not p:
        return None
    explicit_condition = condition
    condition = condition or "unfinished"
    kind = p["kind"]
    result = {"method": kind, "assumptions": [], "source_note": p["source_note"], "source_url": p["source_url"], "pack_kg": p.get("pack_kg")}
    if kind == "plaster":
        thickness = p["default_thickness_mm"].get(condition, 10.0)
        kg = area_m2 * p["kg_m2_per_10mm"] * thickness / 10.0
        result.update(required_base=kg, base_unit="kg", thickness_mm=thickness, coats=1, packs_raw=kg / p["pack_kg"])
        result["assumptions"].append(f"Автоматически принято: средний слой {thickness:g} мм по состоянию основания.")
    elif kind == "adhesive":
        kg = area_m2 * p["kg_m2"]
        result.update(required_base=kg, base_unit="kg", consumption_kg_m2=p["kg_m2"], coats=1, packs_raw=kg / p["pack_kg"])
    elif kind == "grout":
        a, b, h, joint, factor = (p[k] for k in ("tile_length_mm", "tile_width_mm", "tile_thickness_mm", "joint_width_mm", "factor"))
        kg_m2 = ((a + b) / (a * b)) * joint * h * factor
        kg = area_m2 * kg_m2
        result.update(required_base=kg, base_unit="kg", consumption_kg_m2=kg_m2, coats=1, packs_raw=kg / p["pack_kg"])
        result["assumptions"].append("Для расчёта принята плитка 600×600 мм, толщина 10 мм и шов 3 мм (формат плитки пока не вводится пользователем); затирка покупается упаковками по 2 кг.")
    elif kind == "putty":
        thickness = p["default_thickness_mm"].get(condition, 1.0)
        kg = area_m2 * p["kg_m2_per_mm"] * thickness
        result.update(required_base=kg, base_unit="kg", thickness_mm=thickness, coats=1, packs_raw=kg / p["pack_kg"])
        if thickness <= 0:
            result["assumptions"].append("При хорошем состоянии финишная шпаклёвка не добавляется автоматически.")
        else:
            result["assumptions"].append(f"Автоматически принято: финишный слой {thickness:g} мм на всю площадь поверхности; дополнительная площадь дефектов от пользователя не требуется.")
    elif kind == "primer":
        layers = p.get("layers_by_condition", {}).get(explicit_condition, 1) if explicit_condition else 1
        kg = area_m2 * p["kg_m2"] * layers
        result.update(required_base=kg, base_unit="kg", consumption_kg_m2=p["kg_m2"], coats=layers, packs_raw=kg / p["pack_kg"])
        if layers > 1:
            result["assumptions"].append(f"Автоматически принято: {layers} слоя грунтовки (перед каждым последующим слоем отделки) по {p['kg_m2']*1000:g} г/м² на слой.")
    elif kind == "paint":
        actual_coats = int(p.get("coats", coats))
        kg = area_m2 * p["kg_m2_per_coat"] * actual_coats
        result.update(required_base=kg, base_unit="kg", consumption_kg_m2=p["kg_m2_per_coat"], coats=actual_coats, packs_raw=kg / p["pack_kg"])
    return result
