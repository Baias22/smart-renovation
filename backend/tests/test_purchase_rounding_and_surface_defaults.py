from fastapi.testclient import TestClient
import main

client = TestClient(main.app)


def _material(surface, name):
    materials = client.get(f"/materials?surface={surface}").json()
    return next(item for item in materials if item["name"] == name)


def test_tile_spacers_are_rounded_up_to_whole_250_piece_packs():
    tile = _material("floor", "Керамическая плитка")
    response = client.post("/estimate", json={
        "scenario": "partial", "room_type": "bathroom",
        "surfaces": [{"surface": "floor", "area_m2": 16, "material_id": tile["id"]}],
    })
    assert response.status_code == 200
    spacers = next(x for x in response.json()["purchase_list"] if x["name"] == "Крестики для плитки")
    assert spacers["unit"] == "упаковка 250 шт."
    assert spacers["needed_quantity"] == 0.84
    assert spacers["packs_to_buy"] == 1
    assert spacers["purchase_quantity"] == 1


def test_tile_spacers_round_up_when_more_than_one_pack_is_needed():
    tile = _material("floor", "Керамическая плитка")
    response = client.post("/estimate", json={
        "scenario": "partial", "room_type": "bathroom",
        "surfaces": [{"surface": "floor", "area_m2": 40, "material_id": tile["id"]}],
    })
    spacers = next(x for x in response.json()["purchase_list"] if x["name"] == "Крестики для плитки")
    assert spacers["packs_to_buy"] == 3
    assert spacers["purchase_quantity"] == 3


def test_good_wall_does_not_add_putty_automatically():
    paint = _material("wall", "Краска интерьерная 10 кг")
    response = client.post("/estimate", json={
        "scenario": "partial", "room_type": "bedroom",
        "surfaces": [{"surface": "wall", "area_m2": 20, "condition": "good", "material_id": paint["id"]}],
    })
    names = {x["name"] for x in response.json()["purchase_list"]}
    assert "Шпаклёвка финишная 25 кг" not in names
    assert "Грунтовка универсальная" in names


def test_medium_wall_putty_is_calculated_from_full_area_without_extra_input():
    paint = _material("wall", "Краска интерьерная 10 кг")
    response = client.post("/estimate", json={
        "scenario": "partial", "room_type": "bedroom",
        "surfaces": [{"surface": "wall", "area_m2": 20, "condition": "medium", "material_id": paint["id"]}],
    })
    putty = next(x for x in response.json()["purchase_list"] if x["name"] == "Шпаклёвка финишная 25 кг")
    assert putty["required_base_quantity"] == 21.12
    assert putty["purchase_quantity"] == 1
    assert "на всю площадь поверхности" in " ".join(putty["assumptions"])
