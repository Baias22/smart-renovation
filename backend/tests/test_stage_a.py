"""Этап A: плинтус по периметру, совместимость материалов, упаковки, структура стоимости, миграция БД."""
import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import db
import main
from main import summarize_costs

client = TestClient(main.app)


def mat(name_part):
    """Найти демо-материал по части названия."""
    return next(m for m in client.get("/materials").json() if name_part in m["name"])


def estimate(surfaces, **extra):
    body = {"scenario": "partial", "room_type": "bedroom", "surfaces": surfaces, **extra}
    return client.post("/estimate", json=body)


def item(resp, name_part):
    return next(x for x in resp.json()["purchase_list"] if name_part in x["name"])


# ---------- 1. Плинтус: только по периметру ----------
def test_skirting_without_perimeter_needs_input():
    r = estimate([{"surface": "floor", "area_m2": 16, "material_id": mat("Ламинат")["id"]}])
    assert r.status_code == 200
    s = item(r, "Плинтус")
    assert s["status"] == "needs_input"
    assert s["purchase_quantity"] is None and s["estimated_total_kgs"] is None
    assert any("периметр" in w for w in r.json()["warnings"])
    assert any("Плинтус" in u for u in r.json()["costs"]["unpriced_items"])
    assert r.json()["costs"]["total"]["is_complete"] is False


def test_skirting_uses_perimeter_not_area():
    # Плинтус продаётся по погонному метру: периметр 16 м + 5% запас = 16.8 м
    r = estimate([{"surface": "floor", "area_m2": 16, "perimeter_m": 16, "material_id": mat("Ламинат")["id"]}])
    s = item(r, "Плинтус")
    assert s["status"] == "ok" and s["quantity_basis"] == "perimeter" and s["basis_value"] == 16
    assert s["needed_quantity"] == 16.8 and s["packs_to_buy"] is None and s["purchase_quantity"] == 16.8
    assert s["estimated_total_kgs"] == 3343


def test_skirting_result_differs_from_area_for_long_room():
    # Узкая комната 2x8: площадь 16, периметр 20 — результат должен зависеть от периметра
    r = estimate([{"surface": "floor", "area_m2": 16, "perimeter_m": 20, "material_id": mat("Ламинат")["id"]}])
    assert item(r, "Плинтус")["needed_quantity"] == 21.0


def test_perimeter_validation():
    base = {"surface": "floor", "area_m2": 16, "material_id": 3}
    assert estimate([{**base, "perimeter_m": 5}]).status_code == 422       # меньше квадрата 4x4
    assert estimate([{**base, "perimeter_m": -1}]).status_code == 422
    assert estimate([{**base, "perimeter_m": 0}]).status_code == 422
    wall = {"surface": "wall", "area_m2": 16, "perimeter_m": 16}
    assert estimate([wall]).status_code == 422                              # периметр только для пола
    assert estimate([{**base, "perimeter_m": 16}]).status_code == 200


def test_old_requests_without_perimeter_still_work():
    r = estimate([{"surface": "floor", "area_m2": 12, "material_id": mat("Керамическая плитка")["id"]}])
    assert r.status_code == 200 and r.json()["costs"]["total"]["is_complete"] is True


# ---------- 2. Совместимость материала и поверхности ----------
def test_incompatible_material_is_rejected_in_estimate():
    r = estimate([{"surface": "floor", "area_m2": 10, "material_id": mat("Краска")["id"]}])
    assert r.status_code == 422 and "wall" in r.json()["error"]["message"]


def test_incompatible_material_is_rejected_in_calculate():
    paint = mat("Краска")["id"]
    assert client.post("/materials/calculate", json={"material_id": paint, "area_m2": 10, "surface": "ceiling"}).status_code == 422
    assert client.post("/materials/calculate", json={"material_id": paint, "area_m2": 10, "surface": "wall"}).status_code == 200
    assert client.post("/materials/calculate", json={"material_id": paint, "area_m2": 10}).status_code == 200  # без surface как раньше


def test_all_catalog_dependencies_match_parent_surface():
    with db.get_conn() as c:
        rows = c.execute("""SELECT p.name pn,p.compatible_surface ps,ch.name cn,ch.compatible_surface cs
            FROM material_dependencies d JOIN materials p ON p.id=d.parent_material_id
            JOIN materials ch ON ch.id=d.child_material_id""").fetchall()
    assert rows
    for r in rows:
        assert r["ps"] == r["cs"], f"{r['cn']} не подходит к поверхности {r['ps']} материала {r['pn']}"


# ---------- 3. Необходимое количество и количество к покупке ----------
def test_bags_round_up_and_show_both_quantities():
    r = client.post("/materials/calculate", json={"material_id": mat("Клей плиточный")["id"], "area_m2": 12}).json()
    assert r["needed_quantity"] == 85.8 and r["purchase_quantity"] == 4 and r["packs_to_buy"] == 4
    assert r["estimated_total_kgs"] == 4 * 520


def test_paint_is_bought_in_cans():
    # Плановая норма 0,25 кг/м² на слой; два слоя и 10% запаса: 19,25 кг, две упаковки по 10 кг.
    r = client.post("/materials/calculate", json={"material_id": mat("Краска")["id"], "area_m2": 35}).json()
    assert r["needed_quantity"] == 19.25 and r["coats"] == 2 and r["pack_size"] == 10
    assert r["packs_to_buy"] == 2 and r["purchase_quantity"] == 2
    assert r["estimated_total_kgs"] == 1040
    # 45 m² -> 24.75 kg -> 3 buckets
    r = client.post("/materials/calculate", json={"material_id": mat("Краска")["id"], "area_m2": 45}).json()
    assert r["packs_to_buy"] == 3 and r["purchase_quantity"] == 3


def test_area_materials_without_pack_round_up_to_hundredths():
    r = client.post("/materials/calculate", json={"material_id": mat("Ламинат")["id"], "area_m2": 10.01}).json()
    assert r["pack_size"] is None and r["packs_to_buy"] is None
    assert r["needed_quantity"] == 10.81 and r["purchase_quantity"] == 10.82  # 10.8108 -> купить вверх


def test_exact_pack_boundary_is_not_bumped_up():
    # 4 м² × 6,5 кг = 26 кг: без запаса всё равно нужны 2 мешка по 25 кг.
    r = client.post("/materials/calculate", json={"material_id": mat("Клей плиточный")["id"], "area_m2": 4, "waste_percent": 0}).json()
    assert r["packs_to_buy"] == 2


def test_waste_percent_zero_is_respected():
    r = client.post("/materials/calculate", json={"material_id": mat("Ламинат")["id"], "area_m2": 10, "waste_percent": 0}).json()
    assert r["needed_quantity"] == 10 and r["waste_percent"] == 0


def test_invalid_inputs():
    assert client.post("/materials/calculate", json={"material_id": 999, "area_m2": 10}).status_code == 404
    assert client.post("/materials/calculate", json={"material_id": 3, "area_m2": 0}).status_code == 422
    assert client.post("/materials/calculate", json={"material_id": 3, "area_m2": -5}).status_code == 422


# ---------- 4. Структура стоимости ----------
def test_costs_structure_and_totals():
    r = estimate([{"surface": "floor", "area_m2": 12, "material_id": mat("Керамическая плитка")["id"]}]).json()
    c = r["costs"]
    assert set(c) == {"currency", "materials", "labor", "unpriced_items", "total", "price_mode", "not_included"}
    items = [x["estimated_total_kgs"] for x in r["purchase_list"] if x["estimated_total_kgs"] is not None]
    assert c["materials"]["total_kgs"] == round(sum(items), 2)
    assert c["materials"]["market_estimate_kgs"] == c["materials"]["total_kgs"] and c["materials"]["demo_kgs"] == 0
    assert c["total"]["is_complete"] is True
    assert c["labor"]["total_kgs"] == 12 * 1500
    assert c["labor"]["items"][0]["price_kgs"] == 12 * 1500
    assert c["total"]["total_kgs"] == round(c["materials"]["total_kgs"] + 12 * 1500, 2)
    assert r["price_mode"] == "MARKET_ESTIMATE" and any("ориентиры по открытым прайсам Бишкека" in w for w in r["warnings"])
    assert "labor_estimate" not in r


def test_surface_without_material_marks_total_incomplete():
    r = estimate([{"surface": "wall", "area_m2": 20}]).json()
    assert r["purchase_list"] == [] and r["costs"]["materials"]["total_kgs"] == 0
    assert r["costs"]["total"]["is_complete"] is False and r["costs"]["unpriced_items"]
    assert r["costs"]["labor"]["items"][0]["surface"] == "wall"


def test_not_included_lists_unpriced_extras():
    r = estimate([{"surface": "floor", "area_m2": 10}], needs_electrical=True, include_delivery=True).json()
    assert r["costs"]["not_included"] == ["delivery", "electrical"]


def test_multiple_surfaces_are_summed():
    r = estimate([{"surface": "wall", "area_m2": 35, "material_id": mat("Краска")["id"]},
                  {"surface": "ceiling", "area_m2": 16, "material_id": mat("ПВХ-полотно")["id"]}]).json()
    assert {x["surface"] for x in r["purchase_list"]} == {"wall", "ceiling"}
    assert r["costs"]["labor"]["total_kgs"] == 35 * (700 + 300) + 16 * 800


def test_summarize_costs_verified_vs_demo_and_modes():
    base = {"status": "ok", "estimated_total_kgs": 100.0}
    s = summarize_costs([{**base, "is_placeholder": False}, {**base, "estimated_total_kgs": 50.0, "is_placeholder": True}], [], [])
    assert s["materials"] == {"market_estimate_kgs": 100.0, "verified_kgs": 0, "demo_kgs": 50.0, "total_kgs": 150.0} and s["price_mode"] == "DEMO_ONLY"
    s = summarize_costs([{**base, "is_placeholder": False}], [], [])
    assert s["price_mode"] == "MARKET_ESTIMATE" and s["total"]["is_complete"] is True
    assert summarize_costs([], [], ["x"])["price_mode"] == "NO_PRICES"
    s = summarize_costs([{**base, "is_placeholder": False}, {"status": "needs_input", "estimated_total_kgs": None, "is_placeholder": True}], [], ["x"])
    assert s["materials"]["total_kgs"] == 100.0 and s["total"]["is_complete"] is False


def test_legacy_material_still_blocked_in_estimate():
    legacy = next(m for m in client.get("/materials?include_unverified=true").json() if m["source"] == "legacy catalog; unverified")
    assert estimate([{"surface": "floor", "area_m2": 10, "material_id": legacy["id"]}]).status_code == 409


# ---------- 5. Безопасная миграция БД ----------
def test_migration_keeps_old_data_and_is_idempotent(tmp_path, monkeypatch):
    old = Path(__file__).parent / "fixtures" / "reference_v7.db"   # настоящая БД версии v7 (до Этапа A)
    work = tmp_path / "reference.db"
    shutil.copy(old, work)
    with sqlite3.connect(work) as c:
        assert "quantity_basis" not in {r[1] for r in c.execute("PRAGMA table_info(materials)")}
    monkeypatch.setattr(db, "DB_PATH", work)
    db.init_db()
    with sqlite3.connect(work) as c:
        cols = {r[1] for r in c.execute("PRAGMA table_info(materials)")}
        assert {"quantity_basis", "pack_size", "coats"} <= cols
        after_first = c.execute("SELECT id,name,unit,price_kgs,source FROM materials ORDER BY id").fetchall()
    db.init_db()   # повторный запуск не должен создавать дубликаты
    with sqlite3.connect(work) as c:
        after = c.execute("SELECT id,name,unit,price_kgs,source FROM materials ORDER BY id").fetchall()
        assert after == after_first
        assert any(row[3] > 0 for row in after)
        assert c.execute("SELECT 1 FROM materials WHERE name LIKE 'Плинтус%' AND quantity_basis='perimeter' AND pack_size IS NULL").fetchone() is not None
        assert c.execute("SELECT COUNT(*) FROM material_dependencies").fetchone()[0] == 7
        assert c.execute("SELECT COUNT(*) FROM labor_rates").fetchone()[0] == 4


def test_planner_uses_fixed_ceiling_wall_floor_order():
    response = estimate([
        {"surface": "floor", "area_m2": 12, "condition": "unfinished"},
        {"surface": "wall", "area_m2": 20, "condition": "unfinished"},
        {"surface": "ceiling", "area_m2": 12, "condition": "unfinished"},
    ])
    assert response.status_code == 200
    plan = response.json()["plan"]
    finishes = [item["surface"] for item in plan if item["code"] in {"wall_finish", "floor_finish", "ceiling_finish"}]
    assert finishes == ["ceiling", "wall", "floor"]
    assert [item["order"] for item in plan] == list(range(1, len(plan) + 1))


def test_planner_includes_actions_and_surface_fields():
    response = estimate([{"surface": "wall", "area_m2": 20, "condition": "unfinished", "material_id": mat("Краска")["id"]}])
    assert response.status_code == 200
    stage = next(item for item in response.json()["plan"] if item["code"] == "wall_finish")
    assert stage["surface"] == "wall"
    assert stage["actions"]
    assert stage["materials"][0]["material_id"] == mat("Краска")["id"]


def test_planner_respects_ready_surface_condition():
    response = estimate([{"surface": "wall", "area_m2": 20, "condition": "ready"}])
    assert response.status_code == 200
    codes = [item["code"] for item in response.json()["plan"]]
    assert "preparation" not in codes
    assert "wall_preparation" not in codes
    assert "wall_repair" not in codes
    assert "wall_finish" not in codes


def test_planner_adds_repair_stage_for_damaged_surface():
    response = estimate([{"surface": "wall", "area_m2": 20, "condition": "needs_repair"}])
    assert response.status_code == 200
    codes = [item["code"] for item in response.json()["plan"]]
    assert "wall_repair" in codes
    assert "wall_preparation" not in codes


def test_duplicate_surfaces_are_rejected():
    response = estimate([
        {"surface": "wall", "area_m2": 20},
        {"surface": "wall", "area_m2": 10},
    ])
    assert response.status_code == 422


def test_unknown_request_fields_are_rejected():
    response = client.post("/estimate", json={
        "scenario": "partial", "room_type": "bedroom", "level": "premium",
        "surfaces": [{"surface": "wall", "area_m2": 20}],
    })
    assert response.status_code == 422


def test_error_response_has_consistent_shape():
    response = client.post("/estimate", json={
        "scenario": "partial", "room_type": "bedroom", "surfaces": [{"surface": "wall", "area_m2": 0}]
    })
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["message"]


def test_plan_stage_materials_are_enriched_from_purchase_list():
    paint = mat("Краска")
    response = estimate([{"surface": "wall", "area_m2": 20, "material_id": paint["id"]}])
    assert response.status_code == 200
    stage = next(x for x in response.json()["plan"] if x["code"] == "wall_finish")
    assert any(x["material_id"] == paint["id"] and x["name"] == paint["name"] for x in stage["materials"])


def test_api_tests_use_temporary_database():
    from db import DB_PATH
    assert DB_PATH.name.startswith("smart_renovation_pytest_")
    assert DB_PATH.name != "reference.db"


def test_paint_estimate_includes_two_coats_primer_and_putty():
    paint = mat("Краска")
    r = estimate([{"surface": "wall", "area_m2": 35, "material_id": paint["id"], "condition": "unfinished"}])
    assert r.status_code == 200
    items = r.json()["purchase_list"]
    names = {x["name"]: x for x in items}
    assert names[paint["name"]]["coats"] == 2
    assert names[paint["name"]]["purchase_quantity"] == 2
    assert "Грунтовка универсальная" in names
    assert "Шпаклёвка финишная 25 кг" in names
    assert all(x["estimated_total_kgs"] is not None for x in items)


def test_plaster_is_added_for_damaged_wall_only():
    paint = mat("Краска")
    r = estimate([{"surface": "wall", "area_m2": 20, "material_id": paint["id"], "condition": "needs_repair"}])
    names = {x["name"] for x in r.json()["purchase_list"]}
    assert "Штукатурка гипсовая 30 кг" in names


def test_skirting_is_priced_per_metre_not_fake_bundle():
    laminate = mat("Ламинат")
    r = estimate([{"surface": "floor", "area_m2": 16, "perimeter_m": 16, "material_id": laminate["id"]}])
    skirting = item(r, "Плинтус")
    assert skirting["unit"] == "пог. м"
    assert skirting["pack_size"] is None
    assert skirting["purchase_quantity"] == 16.8
    assert skirting["estimated_total_kgs"] == 3343


def test_unselected_optional_services_are_not_listed_as_missing():
    r = estimate([{"surface": "floor", "area_m2": 10, "material_id": mat("Ламинат")["id"], "perimeter_m": 13}])
    assert r.json()["costs"]["not_included"] == []
    assert not any("доставка" in w or "вывоз мусора" in w for w in r.json()["warnings"])


def test_selected_electrical_and_plumbing_are_explicitly_unpriced():
    r = estimate([{"surface": "wall", "area_m2": 20, "material_id": mat("Краска")["id"]}], needs_electrical=True, needs_plumbing=True)
    body = r.json()
    assert body["costs"]["not_included"] == ["electrical", "plumbing"]
    assert body["costs"]["total"]["is_complete"] is False
    assert any("электрика" in w and "сантехника" in w for w in body["warnings"])


def test_primer_is_purchased_as_actual_10kg_bucket():
    primer = mat("Грунтовка универсальная")
    r = client.post("/materials/calculate", json={"material_id": primer["id"], "area_m2": 35, "surface": "wall"}).json()
    assert r["unit"] == "ведро 10 кг"
    assert r["price_per_unit_kgs"] == 600
    assert r["needed_quantity"] == 5.78
    assert r["purchase_quantity"] == 1
    assert r["estimated_total_kgs"] == 600


def test_pdf_export_contains_current_estimate_and_returns_pdf():
    paint = mat("Краска")
    response = estimate([{"surface": "wall", "area_m2": 35, "material_id": paint["id"], "condition": "unfinished"}])
    assert response.status_code == 200
    payload = {**response.json(), "room_type": "Спальня"}
    pdf = client.post("/export/pdf", json=payload)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF-")
    assert len(pdf.content) > 5_000


def test_plaster_uses_automatic_default_layer_without_user_input():
    plaster = mat("Штукатурка гипсовая 30 кг")
    r = client.post("/materials/calculate", json={"material_id": plaster["id"], "area_m2": 20, "surface": "wall"}).json()
    assert r["thickness_mm"] == 10
    assert r["required_base_quantity"] == 187.0  # 20 × 8.5 × 1.10
    assert r["packs_to_buy"] == 7
    assert any("автоматически принято" in a.lower() for a in r["assumptions"])


def test_repair_condition_automatically_uses_larger_plaster_layer():
    plaster = mat("Штукатурка гипсовая 30 кг")
    response = client.post("/estimate", json={
        "scenario": "partial", "room_type": "bedroom",
        "surfaces": [{"surface": "wall", "area_m2": 20, "condition": "needs_repair", "material_id": mat("Краска") ["id"]}]
    })
    assert response.status_code == 200
    plaster_line = next(x for x in response.json()["purchase_list"] if x["name"] == plaster["name"])
    assert plaster_line["thickness_mm"] == 15
    assert plaster_line["required_base_quantity"] == 280.5


def test_tile_adhesive_uses_manufacturer_consumption_range_midpoint():
    adhesive = mat("Клей плиточный")
    r = client.post("/materials/calculate", json={"material_id": adhesive["id"], "area_m2": 10}).json()
    assert r["consumption_kg_m2"] == 6.5
    assert r["required_base_quantity"] == 71.5
    assert r["packs_to_buy"] == 3
    assert "AlinEX SET 300" in r["consumption_source_note"]


def test_unfinished_wall_automatically_includes_plaster_and_preparation_materials():
    paint = mat("Краска")
    response = client.post("/estimate", json={
        "scenario": "partial", "room_type": "bedroom",
        "surfaces": [{"surface": "wall", "area_m2": 35, "condition": "unfinished", "material_id": paint["id"]}]
    })
    assert response.status_code == 200
    rows = response.json()["purchase_list"]
    names = {x["name"] for x in rows}
    assert "Штукатурка гипсовая 30 кг" in names
    assert "Грунтовка универсальная" in names
    assert "Шпаклёвка финишная 25 кг" in names
    plaster = next(x for x in rows if x["name"] == "Штукатурка гипсовая 30 кг")
    assert plaster["thickness_mm"] == 10
