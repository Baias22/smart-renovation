"""v14: уточнение расчёта материалов (слои грунтовки, затирка упаковками, геометрия комнаты)."""
from fastapi.testclient import TestClient
import main
from room_geometry import room_geometry
import pytest

client = TestClient(main.app)


def _material(surface, name):
    materials = client.get(f"/materials?surface={surface}").json()
    return next(item for item in materials if item["name"] == name)


def _estimate(surface, area, condition, material_name, **extra):
    material = _material(surface, material_name)
    r = client.post("/estimate", json={
        "scenario": "partial", "room_type": "bedroom",
        "surfaces": [{"surface": surface, "area_m2": area, "condition": condition, "material_id": material["id"], **extra}],
    })
    assert r.status_code == 200
    return r.json()


def _line(body, name):
    return next(x for x in body["purchase_list"] if x["name"] == name)


# ---------- грунтовка: слой перед каждым следующим слоем отделки ----------
@pytest.mark.parametrize("condition,layers,needed,buckets", [
    ("good", 1, 5.78, 1),      # 35 × 0,15 × 1 × 1,10
    ("medium", 2, 11.55, 2),   # под шпаклёвку + под краску
    ("poor", 3, 17.33, 2),     # под штукатурку + под шпаклёвку + под краску
])
def test_wall_primer_layers_depend_on_condition(condition, layers, needed, buckets):
    body = _estimate("wall", 35, condition, "Краска интерьерная 10 кг")
    primer = _line(body, "Грунтовка универсальная")
    assert primer["coats"] == layers
    assert primer["needed_quantity"] == needed
    assert primer["purchase_quantity"] == buckets


def test_direct_primer_calculation_stays_single_layer():
    primer = _material("wall", "Грунтовка универсальная")
    r = client.post("/materials/calculate", json={"material_id": primer["id"], "area_m2": 35, "surface": "wall"}).json()
    assert r["needed_quantity"] == 5.78 and r["purchase_quantity"] == 1


# ---------- затирка продаётся упаковками по 2 кг ----------
def test_grout_is_rounded_up_to_whole_2kg_packs():
    body = _estimate("floor", 16, "medium", "Керамическая плитка", perimeter_m=16)
    grout = _line(body, "Затирка для швов")
    assert grout["pack_size"] == 2.0 and grout["packs_to_buy"] == 1
    assert grout["purchase_quantity"] == 2.0 and grout["estimated_total_kgs"] == 280  # 2 кг × 140 = упаковка FIXLINE 280 сом


def test_grout_second_pack_when_needed():
    body = _estimate("floor", 40, "medium", "Керамическая плитка")
    grout = _line(body, "Затирка для швов")
    assert grout["packs_to_buy"] == 3 and grout["purchase_quantity"] == 6.0  # 40 × 0,113 × 1,10 = 4,97 кг


# ---------- предупреждение: вспомогательный материал выбран как основной ----------
def test_auxiliary_material_as_main_gets_warning():
    body = _estimate("floor", 16, "medium", "Затирка для швов")
    assert any("вспомогательный материал" in w for w in body["warnings"])


def test_finish_material_has_no_auxiliary_warning():
    body = _estimate("wall", 20, "good", "Краска интерьерная 10 кг")
    assert not any("вспомогательный материал" in w for w in body["warnings"])


# ---------- геометрия комнаты ----------
def test_room_geometry_formulas():
    g = room_geometry(4, 4, 2.7, doors=1, windows=1)
    assert g["floor_area_m2"] == 16 and g["perimeter_m"] == 16
    assert g["wall_area_gross_m2"] == 43.2
    assert g["openings_area_m2"] == 3.3 and g["wall_area_m2"] == 39.9


def test_room_geometry_endpoint_and_validation():
    ok = client.get("/rooms/geometry", params={"length_m": 5, "width_m": 3.2, "height_m": 2.5, "doors": 2, "windows": 2})
    assert ok.status_code == 200 and ok.json()["wall_area_m2"] == 34.4
    assert client.get("/rooms/geometry", params={"length_m": 4, "width_m": 4, "height_m": 1}).status_code == 422
    assert client.get("/rooms/geometry", params={"length_m": 1, "width_m": 1, "height_m": 2.0, "doors": 5}).status_code == 422
