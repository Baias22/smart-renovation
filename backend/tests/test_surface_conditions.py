from schemas import SurfaceInput
from consumption import estimate
from planner import build_plan


def test_new_surface_condition_values_are_accepted():
    for condition in ("good", "medium", "poor"):
        item = SurfaceInput(surface="wall", area_m2=20, condition=condition)
        assert item.condition == condition


def test_poor_condition_assumes_thicker_plaster_than_medium():
    medium = estimate("Штукатурка гипсовая 30 кг", 20, "medium")
    poor = estimate("Штукатурка гипсовая 30 кг", 20, "poor")
    assert medium["thickness_mm"] == 5.0
    assert poor["thickness_mm"] == 15.0
    assert poor["required_base"] > medium["required_base"]


def test_medium_condition_adds_local_repair_not_demolition_stage():
    plan = build_plan("partial", [SurfaceInput(surface="wall", area_m2=20, condition="medium")])
    codes = [stage["code"] for stage in plan]
    assert "wall_repair" in codes
    assert "demolition" not in codes


def test_poor_condition_adds_demolition_and_surface_repair():
    plan = build_plan("partial", [SurfaceInput(surface="wall", area_m2=20, condition="poor")])
    codes = [stage["code"] for stage in plan]
    assert "demolition" in codes
    assert "wall_preparation" in codes


def test_good_condition_does_not_add_preparation_stage():
    plan = build_plan("partial", [SurfaceInput(surface="wall", area_m2=20, condition="good", material_id=1)])
    codes = [stage["code"] for stage in plan]
    assert "wall_preparation" not in codes
    assert "wall_repair" not in codes
