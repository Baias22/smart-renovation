"""Геометрия комнаты: площади и периметр из размеров, а не «на глаз».

Пользователь обычно знает длину, ширину и высоту потолка, но не площадь стен.
Площадь стен = периметр × высота − проёмы. Размеры проёмов — плановые допущения,
они всегда возвращаются в `assumptions` и могут быть заменены реальными замерами.
"""
from __future__ import annotations

DOOR_AREA_M2 = 1.8     # стандартная дверь ≈ 0,9 × 2,0 м
WINDOW_AREA_M2 = 1.5   # типовое окно ≈ 1,2 × 1,25 м (плановое допущение)


def room_geometry(length_m: float, width_m: float, height_m: float = 2.7,
                  doors: int = 1, windows: int = 1,
                  door_area_m2: float = DOOR_AREA_M2, window_area_m2: float = WINDOW_AREA_M2) -> dict:
    if not (0.5 <= length_m <= 100 and 0.5 <= width_m <= 100):
        raise ValueError("Длина и ширина комнаты должны быть от 0,5 до 100 м")
    if not (2.0 <= height_m <= 6.0):
        raise ValueError("Высота потолка должна быть от 2 до 6 м")
    if not (0 <= doors <= 10 and 0 <= windows <= 20):
        raise ValueError("Количество дверей — от 0 до 10, окон — от 0 до 20")
    if door_area_m2 <= 0 or window_area_m2 <= 0:
        raise ValueError("Площадь проёма должна быть больше 0")
    perimeter = 2 * (length_m + width_m)
    floor_area = length_m * width_m
    gross_walls = perimeter * height_m
    openings = doors * door_area_m2 + windows * window_area_m2
    walls = gross_walls - openings
    if walls <= 0:
        raise ValueError("Площадь проёмов больше площади стен: проверьте размеры")
    return {
        "floor_area_m2": round(floor_area, 2),
        "ceiling_area_m2": round(floor_area, 2),
        "perimeter_m": round(perimeter, 2),
        "wall_area_gross_m2": round(gross_walls, 2),
        "openings_area_m2": round(openings, 2),
        "wall_area_m2": round(walls, 2),
        "assumptions": [
            f"Дверь принята {door_area_m2:g} м², окно {window_area_m2:g} м²; откосы и ниши не учитываются.",
            "Площадь потолка принята равной площади пола.",
        ],
    }
