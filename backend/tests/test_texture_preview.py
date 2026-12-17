import numpy as np
import cv2
import pytest

import texture_preview as tp


def _room(h=360, w=480):
    img = np.full((h, w, 3), (150, 170, 190), np.uint8)
    img[: h // 3] = (205, 208, 210)
    img[2 * h // 3 :] = (90, 105, 120)
    return img


@pytest.mark.parametrize("kind", sorted(tp.MATERIALS))
def test_every_material_renders_inside_mask_only(kind):
    img = _room()
    h, w = img.shape[:2]
    poly = np.array([[0, 2 * h // 3], [w - 1, 2 * h // 3], [w - 1, h - 1], [0, h - 1]], np.int32)
    mask = np.zeros((h, w), np.uint8)
    cv2.fillPoly(mask, [poly], 255)
    protect = np.zeros((h, w), np.uint8)
    cv2.rectangle(protect, (150, 260), (250, 340), 255, -1)
    active = cv2.bitwise_and(mask, cv2.bitwise_not(protect))
    out = tp.apply_material(img, active, protect, poly, kind, "floor")
    assert out.shape == img.shape and out.dtype == np.uint8
    # внутри маски картинка изменилась
    assert np.abs(out[300:355, 20:100].astype(int) - img[300:355, 20:100].astype(int)).mean() > 3
    # далеко за маской и внутри защищённой области пиксели не тронуты
    assert np.array_equal(out[:200], img[:200])
    assert np.array_equal(out[280:320, 170:230], img[280:320, 170:230])


def test_textures_are_seamless():
    # Стык «заворота» не должен быть резче самых резких внутренних переходов текстуры
    # (у досок, плитки и бетона внутри есть собственные швы/стыки).
    for kind in sorted(tp.MATERIALS):
        tex, ppm = tp.get_texture(kind)
        assert ppm > 0 and tex.dtype == np.float32
        for axis in (0, 1):
            other = tuple(a for a in range(3) if a != axis)
            interior = np.abs(np.diff(tex, axis=axis)).mean(axis=other).max()
            wrap = np.abs(np.take(tex, 0, axis=axis) - np.take(tex, -1, axis=axis)).mean()
            assert wrap <= interior * 1.25 + 1e-6, (kind, axis)
