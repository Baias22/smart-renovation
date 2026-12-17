"""Улучшенный быстрый предпросмотр отделки (без AI, только OpenCV + NumPy).

Что делает по сравнению с простой заливкой текстурой:
  1. Материалы строятся процедурно в высоком разрешении: доски с волокнами и швами,
     плитка с затиркой и фасками, мрамор с прожилками, кирпич, бетон и т.д.
     Все текстуры бесшовные и имеют реальный масштаб (пикселей на метр).
  2. Текстура ложится на плоскость комнаты через гомографию: рисунок уходит
     в перспективу, плитки/доски уменьшаются вдаль и не «плывут».
  3. Свет берётся из исходного фото: плавные переходы освещения, тени от мебели,
     контактные тени у границ, цветовая температура снимка.
  4. Края смешиваются мягко, добавляется лёгкая зернистость и мягкость, как на фото,
     а у глянцевых полов - слабое отражение комнаты.

Ничего не скачивается, платные сервисы не используются.
"""
from __future__ import annotations

import numpy as np
import cv2

TEX = 1024  # базовый размер текстуры в пикселях

# --------------------------------------------------------------------------- #
# Вспомогательные функции
# --------------------------------------------------------------------------- #

def _srgb_to_lin(x):
    x = np.clip(x, 0.0, 1.0)
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32)


def _lin_to_srgb(x):
    x = np.clip(x, 0.0, 1.0)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055).astype(np.float32)


def _smoothstep(a, b, x):
    t = np.clip((x - a) / max(b - a, 1e-6), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _pnoise(rng, sx, sy, shape=(TEX, TEX)):
    """Периодический (бесшовный) шум: белый шум, отфильтрованный гауссианом в Фурье-области.
    sx, sy - сигма по осям в пикселях. Нормирован: среднее 0, std 1."""
    h, w = shape
    n = rng.standard_normal((h, w)).astype(np.float32)
    fy = np.fft.fftfreq(h)[:, None]
    fx = np.fft.fftfreq(w)[None, :]
    g = np.exp(-2 * np.pi ** 2 * ((sx * fx) ** 2 + (sy * fy) ** 2)).astype(np.float32)
    out = np.fft.ifft2(np.fft.fft2(n) * g).real.astype(np.float32)
    out -= out.mean()
    out /= out.std() + 1e-6
    return out


def _fbm(rng, shape=(TEX, TEX), sigmas=(90, 40, 16, 6, 2), weights=(1.0, .8, .6, .45, .3)):
    acc = np.zeros(shape, np.float32)
    for s, w in zip(sigmas, weights):
        acc += w * _pnoise(rng, s, s, shape)
    acc /= acc.std() + 1e-6
    return acc


def _wblur(img, sigma):
    """Гауссово размытие с «заворачиванием» краёв (для бесшовных текстур)."""
    pad = int(3 * sigma) + 2
    pw = ((pad, pad), (pad, pad)) + ((0, 0),) * (img.ndim - 2)
    p = np.pad(img, pw, mode="wrap")
    p = cv2.GaussianBlur(p, (0, 0), sigma)
    return p[pad:-pad, pad:-pad]


def _rgb(c):
    return np.array(c, np.float32) / 255.0


def _finish(img):
    return np.clip(img, 0, 1).astype(np.float32)


def _bevel(img, height, strength=0.35, soft=1.1, seam_dark=0.55):
    """Лёгкая фаска по карте высот: свет сверху-слева, швы темнее."""
    hb = _wblur(height.astype(np.float32), soft)
    gy = hb - np.roll(hb, 1, axis=0)
    gx = hb - np.roll(hb, 1, axis=1)
    light = 1.0 + strength * (0.7 * gy + 0.3 * gx) * 6.0
    seam = 1.0 - seam_dark * (1.0 - hb)
    return img * (light * seam)[..., None]


# --------------------------------------------------------------------------- #
# Генераторы материалов. Каждый возвращает (изображение float32 RGB 0..1, пикселей на метр)
# --------------------------------------------------------------------------- #

def _wood(base_rgb, seed, rows=16):
    rng = np.random.default_rng(seed)
    H = W = TEX
    fine = _pnoise(rng, 38, 0.9)
    mid = _pnoise(rng, 110, 5)
    low = _pnoise(rng, 220, 26)
    warp = _pnoise(rng, 140, 22)
    base = _rgb(base_rgb)
    img = np.zeros((H, W, 3), np.float32)
    height = np.ones((H, W), np.float32)
    ph = H // rows
    for r in range(rows):
        y0 = r * ph
        nseg = int(rng.integers(2, 4))
        cuts = np.sort(rng.choice(np.arange(0, W, 16), nseg, replace=False))
        for i in range(nseg):
            a = int(cuts[i])
            b = int(cuts[(i + 1) % nseg]) + (W if i == nseg - 1 else 0)
            if b - a < 8:
                continue
            xs = np.arange(a, b) % W
            yy = (np.arange(y0, y0 + ph) + int(rng.integers(0, H))) % H
            xx = (xs + int(rng.integers(0, W))) % W
            ix = np.ix_(yy, xx)
            f, m, lo, wp = fine[ix], mid[ix], low[ix], warp[ix]
            yloc = np.arange(ph, dtype=np.float32)[:, None] / ph
            rings = 0.5 + 0.5 * np.sin(2 * np.pi * (yloc * rng.uniform(1.6, 3.2) + 0.30 * wp + rng.random()))
            tone = 1.0 + rng.normal(0, 0.055)
            shade = tone * (1 + 0.065 * f + 0.045 * m + 0.05 * lo - 0.075 * rings)
            tint = 1 + rng.normal(0, 0.018, 3)
            col = base[None, None, :] * shade[..., None] * tint[None, None, :]
            img[y0:y0 + ph][:, xs] = col
            # шов в начале доски и в начале ряда
            height[y0:y0 + ph, a % W:(a % W) + 2] = 0.0
            if (a % W) + 2 > W:
                height[y0:y0 + ph, 0:((a % W) + 2) - W] = 0.0
        height[y0:y0 + 2, :] = 0.0
    img = _bevel(img, height, 0.30, 1.0)
    return _finish(img), 400.0


def _herringbone(base_rgb, seed):
    rng = np.random.default_rng(seed)
    s, L = 20, 4                       # клетка 20 px, блок 1x4 клетки
    period = 8 * s                     # период рисунка 8x8 клеток
    reps = 6
    size = period * reps
    base = _rgb(base_rgb)
    img = np.zeros((size, size, 3), np.float32)
    height = np.ones((size, size), np.float32)
    fine = _pnoise(rng, 26, 0.8, (size, size))
    mid = _pnoise(rng, 40, 5, (size, size))
    a, b, p = (8, 0), (1, 1), (-4, -3)   # решётка «ёлочки», проверена на точное покрытие
    n = size // s
    for i in range(-n - 8, n + 8):
        for j in range(-n - 8, n + 8):
            ox = i * a[0] + j * b[0]
            oy = i * a[1] + j * b[1]
            for kind, (x, y, w, h) in (
                ("h", (ox, oy, L, 1)),
                ("v", (ox + p[0] + 8, oy + p[1], 1, L)),
            ):
                x0, y0, x1, y1 = x * s, y * s, (x + w) * s, (y + h) * s
                if x1 <= 0 or y1 <= 0 or x0 >= size or y0 >= size:
                    continue
                tone = 1 + rng.normal(0, 0.06)
                tint = 1 + rng.normal(0, 0.015, 3)
                xa, xb, ya, yb = max(0, x0), min(size, x1), max(0, y0), min(size, y1)
                grain = (fine[ya:yb, xa:xb] * 0.05 + mid[ya:yb, xa:xb] * 0.04)
                if kind == "v":
                    grain = grain.T[:yb - ya, :xb - xa] if grain.T.shape[0] >= yb - ya and grain.T.shape[1] >= xb - xa else grain
                img[ya:yb, xa:xb] = base * (tone * (1 + grain))[..., None] * tint
                height[ya:yb, xa:min(xb, xa + 1)] = 0
                height[ya:min(yb, ya + 1), xa:xb] = 0
                if x1 <= size:
                    height[ya:yb, max(0, x1 - 1):min(size, x1)] = 0
                if y1 <= size:
                    height[max(0, y1 - 1):min(size, y1), xa:xb] = 0
    img = _bevel(img, height, 0.35, 0.9)
    return _finish(img), 285.0


def _tiles(base_rgb, grout_rgb, n, tone_var, seed, grout_px=5, veins=0.0):
    rng = np.random.default_rng(seed)
    size = TEX
    cell = size // n
    base, grout = _rgb(base_rgb), _rgb(grout_rgb)
    mott = _fbm(rng, (size, size), (60, 24, 9), (1, .6, .4))
    img = np.zeros((size, size, 3), np.float32)
    height = np.ones((size, size), np.float32)
    for r in range(n):
        for c in range(n):
            y0, x0 = r * cell, c * cell
            tone = 1 + rng.normal(0, tone_var)
            tint = 1 + rng.normal(0, tone_var * .25, 3)
            img[y0:y0 + cell, x0:x0 + cell] = base * tone * tint
    img *= (1 + 0.018 * mott)[..., None]
    if veins > 0:
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
        vein_total = np.zeros((size, size), np.float32)
        for (ax, ay, amp, turb, wmin, wmax, wgt) in ((1, 1, .55, .35, .015, .07, 1.0), (2, 1, .45, .30, .008, .030, .55), (1, 2, .40, .25, .006, .022, .35)):
            warp = _fbm(rng, (size, size), (260, 130), (1, .6))
            fine_w = _fbm(rng, (size, size), (40, 14), (1, .6))
            t = 2 * np.pi * (ax * xx / size + ay * yy / size) + amp * warp * 2.2 + turb * fine_w
            wdt = wmin + (wmax - wmin) * _smoothstep(-1.0, 1.4, _pnoise(rng, 160, 160))
            v = np.abs(np.sin(t))
            core = np.exp(-(v / wdt) ** 1.4)
            halo = _wblur(core, 10.0)
            vein_total += wgt * (core + 0.5 * halo)
        vein = np.clip(vein_total, 0, 1)
        vcol = _rgb((118, 122, 130))
        img = img * (1 - veins * 0.62 * vein[..., None]) + vcol * (veins * 0.62 * vein[..., None])
    half = grout_px // 2
    gm = np.zeros((size, size), np.float32)
    for k in range(n):
        p = k * cell
        for d in range(-half - 1, grout_px - half + 1):
            gm[:, (p + d) % size] = 1.0
            gm[(p + d) % size, :] = 1.0
    gm = _wblur(gm, 0.7)
    img = img * (1 - gm[..., None]) + (grout * (1 + 0.04 * _pnoise(rng, 2, 2)[..., None])) * gm[..., None]
    height = 1.0 - np.clip(gm * 1.3, 0, 1)
    img = _bevel(img, height, 0.30, 1.1, seam_dark=0.22)
    return _finish(img)


def _terrazzo(seed):
    rng = np.random.default_rng(seed)
    size = TEX
    base = _rgb((226, 222, 214))
    img = np.ones((size, size, 3), np.float32) * base
    img *= (1 + 0.02 * _fbm(rng, (size, size), (50, 14, 4), (1, .7, .5)))[..., None]
    pal = [(176, 124, 104), (122, 132, 148), (74, 74, 80), (190, 168, 130), (205, 202, 196), (150, 150, 150), (108, 124, 112)]
    u8 = (np.clip(img, 0, 1) * 255).astype(np.uint8)
    for _ in range(850):
        cx, cy = int(rng.integers(0, size)), int(rng.integers(0, size))
        r = float(rng.uniform(3, 15) * (1.0 if rng.random() < .85 else 1.8))
        n = int(rng.integers(5, 9))
        ang = np.sort(rng.uniform(0, 2 * np.pi, n))
        rad = r * rng.uniform(.55, 1.0, n)
        pts = np.stack([np.cos(ang) * rad, np.sin(ang) * rad], 1)
        col = pal[int(rng.integers(0, len(pal)))]
        col = tuple(int(np.clip(c * rng.uniform(.88, 1.1), 0, 255)) for c in col)
        for ox in (-size, 0, size):
            for oy in (-size, 0, size):
                P = (pts + [cx + ox, cy + oy]).astype(np.int32)
                if P[:, 0].max() < 0 or P[:, 1].max() < 0 or P[:, 0].min() >= size or P[:, 1].min() >= size:
                    continue
                cv2.fillConvexPoly(u8, P, col, cv2.LINE_AA)
    img = u8.astype(np.float32) / 255.0
    return _finish(img), 330.0


def _paint(rgb, seed, roughness=1.0):
    rng = np.random.default_rng(seed)
    base = _rgb(rgb)
    low = _fbm(rng, (TEX, TEX), (200, 90), (1, .6))
    stip = _pnoise(rng, 1.1, 1.1)
    img = base[None, None, :] * (1 + roughness * (0.012 * low + 0.010 * stip))[..., None]
    return _finish(img), 400.0


def _wallpaper_stripes(seed):
    rng = np.random.default_rng(seed)
    size = TEX
    a, b = _rgb((233, 227, 214)), _rgb((219, 210, 190))
    xs = np.arange(size)
    stripe = ((xs // 128) % 2).astype(np.float32)
    img = np.where(stripe[None, :, None] > 0, b, a) * np.ones((size, 1, 1), np.float32)
    line = np.zeros(size, np.float32)
    for k in range(0, size, 128):
        line[k % size] = 1.0
        line[(k + 1) % size] = 0.5
    img = img * (1 - 0.10 * line[None, :, None])
    weave = _pnoise(rng, 0.9, 6) * 0.006 + _pnoise(rng, 6, 0.9) * 0.006
    img = img * (1 + weave)[..., None] * (1 + 0.012 * _fbm(rng, (size, size), (120, 40), (1, .6)))[..., None]
    return _finish(img), 800.0


def _wallpaper_floral(seed):
    rng = np.random.default_rng(seed)
    size = TEX
    base = (231, 226, 214)
    u8 = np.ones((size, size, 3), np.uint8) * np.array(base, np.uint8)
    cell = size // 2

    def motif(cx, cy, scale, hue):
        for ox in (-size, 0, size):
            for oy in (-size, 0, size):
                x, y = cx + ox, cy + oy
                if x < -150 or y < -150 or x > size + 150 or y > size + 150:
                    continue
                for k in range(6):                       # листья
                    ang = k * 60 + 30
                    ex = int(x + np.cos(np.radians(ang)) * 62 * scale)
                    ey = int(y + np.sin(np.radians(ang)) * 62 * scale)
                    cv2.ellipse(u8, (ex, ey), (int(30 * scale), int(10 * scale)), ang, 0, 360, (164, 182, 160), -1, cv2.LINE_AA)
                for k in range(8):                       # лепестки
                    ang = k * 45
                    ex = int(x + np.cos(np.radians(ang)) * 24 * scale)
                    ey = int(y + np.sin(np.radians(ang)) * 24 * scale)
                    cv2.ellipse(u8, (ex, ey), (int(22 * scale), int(10 * scale)), ang, 0, 360, hue, -1, cv2.LINE_AA)
                    cv2.ellipse(u8, (ex, ey), (int(22 * scale), int(10 * scale)), ang, 0, 360, tuple(int(c * .86) for c in hue), 1, cv2.LINE_AA)
                cv2.circle(u8, (x, y), int(9 * scale), (206, 178, 120), -1, cv2.LINE_AA)

    motif(cell // 2, cell // 2, 1.0, (196, 156, 160))
    motif(cell // 2 + cell, cell // 2 + cell, 1.0, (196, 156, 160))
    motif(cell // 2 + cell, cell // 2, 0.7, (176, 170, 198))
    motif(cell // 2, cell // 2 + cell, 0.7, (176, 170, 198))
    img = u8.astype(np.float32) / 255.0
    img *= (1 + 0.014 * _fbm(rng, (size, size), (120, 30, 2), (1, .6, .4)))[..., None]
    return _finish(img), 520.0


def _wallpaper_linen(seed):
    rng = np.random.default_rng(seed)
    size = TEX
    base = _rgb((216, 207, 190))
    h = _pnoise(rng, 0.8, 7)
    v = _pnoise(rng, 7, 0.8)
    slub = _pnoise(rng, 30, 1.0) * 0.5 + _pnoise(rng, 1.0, 30) * 0.5
    img = base[None, None, :] * (1 + 0.016 * h + 0.016 * v + 0.012 * slub)[..., None]
    img *= (1 + 0.015 * _fbm(rng, (size, size), (150, 50), (1, .6)))[..., None]
    return _finish(img), 700.0


def _concrete(seed):
    rng = np.random.default_rng(seed)
    size = TEX
    base = _rgb((156, 158, 158))
    f = _fbm(rng, (size, size), (150, 60, 22, 7, 2), (1, .8, .6, .5, .35))
    pores = _pnoise(rng, 1.6, 1.6)
    pore = _smoothstep(1.9, 2.8, pores)
    img = base[None, None, :] * (1 + 0.07 * f - 0.28 * pore)[..., None]
    cloud = _fbm(rng, (size, size), (180, 80), (1, .7))
    img *= (1 + 0.03 * cloud)[..., None]
    for k in (0, size // 2):                                  # щиты опалубки
        img[:, k:k + 2] *= 0.78
        img[k:k + 2, :] *= 0.78
    for px in (size // 4, 3 * size // 4):                     # отверстия стяжек
        for py in (size // 4, 3 * size // 4):
            cv2.circle(img, (px, py), 7, (0.35, 0.35, 0.35), -1, cv2.LINE_AA)
            cv2.circle(img, (px, py), 9, (0.52, 0.53, 0.53), 1, cv2.LINE_AA)
    return _finish(img), 500.0


def _brick(seed):
    rng = np.random.default_rng(seed)
    cols, rows = 4, 12
    bw, bh = 256, 85                    # кирпич ~ 225x75 мм (раствор внутри размера)
    W, H = cols * bw, rows * bh
    pal = [(144, 74, 56), (156, 82, 60), (132, 66, 50), (164, 94, 70), (120, 62, 48)]
    mortar = _rgb((196, 190, 180))
    img = np.ones((H, W, 3), np.float32) * mortar
    height = np.zeros((H, W), np.float32)
    mott = _fbm(rng, (H, W), (30, 12, 4, 1.5), (1, .8, .6, .5))
    gap = 9
    for r in range(rows):
        off = (bw // 2) if r % 2 else 0
        for c in range(cols + 1):
            x0 = c * bw - off
            col = _rgb(pal[int(rng.integers(0, len(pal)))]) * (1 + rng.normal(0, .06))
            xa, xb = x0 + gap // 2, x0 + bw - gap // 2
            ya, yb = r * bh + gap // 2, (r + 1) * bh - gap // 2
            xs = np.arange(xa, xb) % W
            ys = np.arange(ya, yb) % H
            block = col[None, None, :] * (1 + 0.10 * mott[np.ix_(ys, xs)])[..., None]
            img[np.ix_(ys, xs)] = block
            height[np.ix_(ys, xs)] = 1.0
    img *= (1 + 0.03 * _pnoise(rng, 1.2, 1.2, (H, W)))[..., None]
    img = _bevel(img, height, 0.55, 1.6)
    return _finish(img), 1100.0


# --------------------------------------------------------------------------- #
# Каталог материалов
#  gloss      - сила отражения (только пол)
#  contrast   - насколько переносить контраст освещения исходника (0..1)
# --------------------------------------------------------------------------- #

_CACHE: dict[str, tuple[np.ndarray, float]] = {}

MATERIALS = {
    "wood":            dict(gen=lambda: _wood((184, 140, 94), 21), gloss=0.05, contrast=1.0),
    "wood-light":      dict(gen=lambda: _wood((216, 186, 144), 22), gloss=0.05, contrast=1.0),
    "wood-dark":       dict(gen=lambda: _wood((94, 64, 44), 23), gloss=0.12, contrast=1.0),
    "herringbone":     dict(gen=lambda: _herringbone((190, 148, 102), 24), gloss=0.06, contrast=1.0),
    "tile":            dict(gen=lambda: (_tiles((214, 210, 203), (176, 172, 166), 4, 0.018, 31, 5), 800.0), gloss=0.20, contrast=1.0),
    "tile-large":      dict(gen=lambda: (_tiles((226, 226, 224), (196, 194, 190), 2, 0.012, 32, 4, veins=0.5), 850.0), gloss=0.30, contrast=1.0),
    "marble":          dict(gen=lambda: (_tiles((236, 234, 230), (206, 204, 200), 2, 0.010, 33, 3, veins=1.0), 850.0), gloss=0.55, contrast=1.0),
    "terrazzo":        dict(gen=lambda: _terrazzo(34), gloss=0.20, contrast=1.0),
    "paint-white":     dict(gen=lambda: _paint((238, 236, 231), 41), gloss=0.0, contrast=0.85),
    "paint-beige":     dict(gen=lambda: _paint((224, 207, 180), 42), gloss=0.0, contrast=0.85),
    "paint-sage":      dict(gen=lambda: _paint((148, 168, 146), 43), gloss=0.0, contrast=0.85),
    "paint-blue":      dict(gen=lambda: _paint((140, 165, 190), 44), gloss=0.0, contrast=0.85),
    "ceiling-white":   dict(gen=lambda: _paint((246, 246, 243), 45, 0.6), gloss=0.0, contrast=0.75),
    "wallpaper":       dict(gen=lambda: _wallpaper_stripes(46), gloss=0.0, contrast=0.9),
    "wallpaper-floral": dict(gen=lambda: _wallpaper_floral(47), gloss=0.0, contrast=0.9),
    "wallpaper-linen": dict(gen=lambda: _wallpaper_linen(48), gloss=0.0, contrast=0.9),
    "concrete":        dict(gen=lambda: _concrete(49), gloss=0.02, contrast=1.0),
    "brick":           dict(gen=lambda: _brick(50), gloss=0.0, contrast=1.0),
}

# приблизительный размер плоскости в метрах и «типичный альбедо» старой отделки
SURFACE_INFO = {
    "floor":   dict(short=4.0, assumed_albedo=0.25, ao=0.16, shade_k=1.00, expo_max=1.55),
    "wall":    dict(short=2.6, assumed_albedo=0.55, ao=0.14, shade_k=0.95, expo_max=1.30),
    "ceiling": dict(short=4.0, assumed_albedo=0.75, ao=0.12, shade_k=0.80, expo_max=1.05),
}


def get_texture(kind: str):
    if kind not in _CACHE:
        out = MATERIALS[kind]["gen"]()
        img, ppm = out
        _CACHE[kind] = (img, float(ppm))
    return _CACHE[kind]


def _mips(img, levels=6):
    out = [img]
    for _ in range(levels - 1):
        h, w = out[-1].shape[:2]
        if min(h, w) < 16:
            break
        out.append(cv2.resize(out[-1], (max(1, w // 2), max(1, h // 2)), interpolation=cv2.INTER_AREA))
    return out


# --------------------------------------------------------------------------- #
# Геометрия
# --------------------------------------------------------------------------- #

def _extreme_quad(poly):
    pts = poly.astype(np.float32)
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).ravel()
    # TL, TR, BR, BL
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], np.float32)


def _quad_ok(quad, poly):
    if len(np.unique(quad.round(0), axis=0)) < 4:
        return False
    if not cv2.isContourConvex(quad.reshape(-1, 1, 2)):
        return False
    qa = cv2.contourArea(quad)
    pa = cv2.contourArea(poly.astype(np.float32).reshape(-1, 1, 2))
    return qa > 0.35 * pa and qa < 4.0 * pa + 1


def _rect_aspect(quad, w, h):
    """Оценка w/h прямоугольника по его перспективному образу (метод Zhang-He),
    главная точка - центр кадра, фокус ~0.85 от большей стороны. None - если не вышло."""
    try:
        f = 0.85 * max(w, h)
        u0, v0 = w / 2.0, h / 2.0
        m1, m2, m4, m3 = [np.array([p[0], p[1], 1.0]) for p in quad]   # TL TR BR BL
        k2 = np.dot(np.cross(m1, m4), m3) / np.dot(np.cross(m2, m4), m3)
        k3 = np.dot(np.cross(m1, m4), m2) / np.dot(np.cross(m3, m4), m2)
        n2 = k2 * m2 - m1
        n3 = k3 * m3 - m1
        Ainv = np.linalg.inv(np.array([[f, 0, u0], [0, f, v0], [0, 0, 1.0]]))
        M = Ainv.T @ Ainv
        r2 = (n2 @ M @ n2) / (n3 @ M @ n3)
        if not np.isfinite(r2) or r2 <= 0:
            return None
        return float(np.clip(np.sqrt(r2), 0.25, 6.0))
    except Exception:
        return None


def _plane_homography(poly, surface, w, h):
    quad = _extreme_quad(poly)
    if not _quad_ok(quad, poly):
        x, y, bw, bh = cv2.boundingRect(poly)
        quad = np.array([[x, y], [x + bw, y], [x + bw, y + bh], [x, y + bh]], np.float32)
    aspect = _rect_aspect(quad, w, h)
    info = SURFACE_INFO[surface]
    if surface == "wall":
        hm = info["short"]
        wm = hm * (aspect if aspect else 1.6)
    else:
        wm = info["short"]
        hm = wm / (aspect if aspect else 1.0)
    wm, hm = float(np.clip(wm, 1.0, 14.0)), float(np.clip(hm, 1.0, 14.0))
    dst = np.array([[0, 0], [wm, 0], [wm, hm], [0, hm]], np.float32)
    return cv2.getPerspectiveTransform(quad, dst), quad


# --------------------------------------------------------------------------- #
# Освещение
# --------------------------------------------------------------------------- #

def _masked_blur(val, m, sigma):
    num = cv2.GaussianBlur(val * m, (0, 0), sigma)
    den = cv2.GaussianBlur(m, (0, 0), sigma)
    return num / np.maximum(den, 1e-4), den


def _lowres(a, ds):
    if ds <= 1:
        return a
    h, w = a.shape[:2]
    return cv2.resize(a, (max(8, int(w / ds)), max(8, int(h / ds))), interpolation=cv2.INTER_AREA)


def _lighting(lum_lin, m, scene_mean_lin, surface, diag, contrast):
    """Возвращает карту множителя освещения на кропе (float32) и общую экспозицию."""
    h, w = lum_lin.shape
    ds = max(1.0, max(h, w) / 480.0)
    Ls, ms = _lowres(lum_lin, ds), _lowres(m, ds)
    sd = diag / ds
    low, _ = _masked_blur(Ls, ms, max(2.0, 0.030 * sd))
    mid, _ = _masked_blur(Ls, ms, max(1.2, 0.007 * sd))
    wsum = float(ms.sum()) + 1e-6
    region_mean = float((Ls * ms).sum() / wsum)
    shade = low / max(region_mean, 1e-4)                          # плавное освещение
    shade = np.clip(shade, 0.45, 1.75)
    k = SURFACE_INFO[surface]["shade_k"] * contrast
    shade = 1.0 + k * (shade - 1.0)
    ratio = np.clip(mid / np.maximum(low, 1e-4), 0.0, 1.3)       # тени мельче масштаба освещения
    wgt = 1.0 - _smoothstep(0.72, 0.90, ratio)
    shadow = 1.0 + (np.minimum(ratio, 1.0) - 1.0) * wgt * 0.92
    shadow = np.clip(shadow, 0.30, 1.0)
    light = shade * shadow
    light = cv2.resize(light, (w, h), interpolation=cv2.INTER_CUBIC) if ds > 1 else light
    # экспозиция: что за освещённость у поверхности, учитывая её старый вид и всю сцену
    e_region = region_mean / SURFACE_INFO[surface]["assumed_albedo"]
    e_scene = scene_mean_lin / 0.20
    expo = float(np.clip(np.sqrt(max(e_region, 1e-3) * max(e_scene, 1e-3)), 0.55, SURFACE_INFO[surface]["expo_max"]))
    return light.astype(np.float32), expo


def _soft_knee(x, knee=0.70):
    return np.where(x < knee, x, knee + (1 - knee) * np.tanh((x - knee) / (1 - knee))).astype(np.float32)


# --------------------------------------------------------------------------- #
# Главная функция
# --------------------------------------------------------------------------- #

def apply_material(image_bgr, active_mask, protect_mask, poly, kind, surface):
    """Кладёт материал `kind` на поверхность. Возвращает новое изображение BGR uint8.

    image_bgr    - текущее изображение (uint8, BGR)
    active_mask  - uint8 0/255, куда можно наносить (уже без защищённых областей)
    protect_mask - uint8 0/255, защищённые объекты (для мягкого края)
    poly         - int32 Nx2, контур поверхности (для перспективы)
    """
    if kind not in MATERIALS:
        raise KeyError(kind)
    surface = surface if surface in SURFACE_INFO else "wall"
    H, W = image_bgr.shape[:2]
    diag = float(np.hypot(W, H))
    x, y, bw, bh = cv2.boundingRect(active_mask)
    if bw < 4 or bh < 4:
        return image_bgr
    margin = int(max(12, 0.07 * diag))
    x0, y0 = max(0, x - margin), max(0, y - margin)
    x1, y1 = min(W, x + bw + margin), min(H, y + bh + margin)
    crop = image_bgr[y0:y1, x0:x1]
    ch, cw = crop.shape[:2]
    am = active_mask[y0:y1, x0:x1]
    pm = protect_mask[y0:y1, x0:x1]

    # --- мягкий край: чуть расширяем область, чтобы не остался «ореол» старой отделки
    am_d = cv2.dilate(am, np.ones((3, 3), np.uint8), iterations=1)
    pm_soft = cv2.GaussianBlur(cv2.dilate(pm, np.ones((3, 3), np.uint8)), (0, 0), 1.1).astype(np.float32) / 255.0
    alpha = cv2.GaussianBlur(am_d, (0, 0), 1.0).astype(np.float32) / 255.0
    alpha = alpha * (1.0 - pm_soft)

    # --- анализ исходного освещения (в линейном пространстве)
    rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    lin = _srgb_to_lin(rgb)
    lum = lin @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    mf = (am > 0).astype(np.float32)
    outside = (mf < 0.5) & (pm_soft < 0.5)
    scene_lin = lin[outside] if outside.any() else lin.reshape(-1, 3)
    scene_mean = float(max(1e-3, (scene_lin @ np.array([0.2126, 0.7152, 0.0722], np.float32)).mean()))
    # баланс белого: только по малонасыщенным пикселям (цветная стена/мебель не должна «красить» остальное)
    sc = _lin_to_srgb(scene_lin)
    sat = (sc.max(axis=1) - sc.min(axis=1)) / np.maximum(sc.max(axis=1), 1e-3)
    neutral = scene_lin[(sat < 0.28) & (sc.max(axis=1) > 0.12)]
    if len(neutral) > 0.02 * len(scene_lin) and len(neutral) > 200:
        mean_rgb = neutral.mean(axis=0)
        tint = mean_rgb / max(float(mean_rgb.mean()), 1e-4)
        tint = np.clip(tint, 0.88, 1.12) ** 0.5
        tint = tint / float(tint.mean())
    else:
        tint = np.ones(3, np.float32)

    contrast = MATERIALS[kind]["contrast"]
    light, expo = _lighting(lum, mf, scene_mean, surface, diag, contrast)

    # --- контактные тени у границ области
    dist = cv2.distanceTransform((am > 0).astype(np.uint8), cv2.DIST_L2, 3)
    r_ao = max(4.0, 0.012 * diag)
    ao = 1.0 - SURFACE_INFO[surface]["ao"] * np.exp(-dist / r_ao)

    # --- текстура на плоскости (гомография + mip-уровни)
    tex, ppm = get_texture(kind)
    Hm, _ = _plane_homography(poly, surface, W, H)
    gx, gy = np.meshgrid(np.arange(x0, x1, dtype=np.float32) + 0.5, np.arange(y0, y1, dtype=np.float32) + 0.5)
    den = Hm[2, 0] * gx + Hm[2, 1] * gy + Hm[2, 2]
    den = np.where(np.abs(den) < 1e-6, 1e-6, den)
    u = (Hm[0, 0] * gx + Hm[0, 1] * gy + Hm[0, 2]) / den
    v = (Hm[1, 0] * gx + Hm[1, 1] * gy + Hm[1, 2]) / den
    valid = den > 0
    tu, tv = u * ppm, v * ppm                                         # в текселях, непрерывные
    dux, duy = np.gradient(tu, axis=1), np.gradient(tu, axis=0)
    dvx, dvy = np.gradient(tv, axis=1), np.gradient(tv, axis=0)
    sx, sy = np.hypot(dux, dvx), np.hypot(duy, dvy)
    foot = 0.6 * np.maximum(sx, sy) + 0.4 * np.minimum(sx, sy)
    lod = np.clip(np.log2(np.maximum(foot, 1e-3)) + 0.25, 0.0, 5.0)
    lod = np.where(valid, lod, 5.0).astype(np.float32)
    th, tw = tex.shape[:2]
    mips = _mips(tex, 6)
    albedo = np.zeros((ch, cw, 3), np.float32)
    wsum = np.zeros((ch, cw), np.float32)
    for li, mip in enumerate(mips):
        wl = np.clip(1.0 - np.abs(lod - li), 0.0, 1.0)
        if li == len(mips) - 1:                                       # последний уровень берёт «остаток»
            wl = np.maximum(wl, (lod > li).astype(np.float32))
        if not wl.any():
            continue
        mh, mw = mip.shape[:2]
        sc_x, sc_y = mw / tw, mh / th
        mx = ((np.mod(tu, tw) * sc_x) + 1.0).astype(np.float32)       # +1: рамка wrap-паддинга
        my = ((np.mod(tv, th) * sc_y) + 1.0).astype(np.float32)
        padded = np.pad(mip, ((1, 1), (1, 1), (0, 0)), mode="wrap")
        sample = cv2.remap(padded, mx, my, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        albedo += sample * wl[..., None]
        wsum += wl
    albedo /= np.maximum(wsum, 1e-4)[..., None]
    mean_col = tex.reshape(-1, 3).mean(axis=0)
    albedo = np.where(valid[..., None], albedo, mean_col[None, None, :])
    albedo = cv2.GaussianBlur(albedo, (0, 0), 0.55)                    # мягкость, как у фотографии
    albedo_lin = _srgb_to_lin(albedo)

    # --- сборка света
    col_lin = albedo_lin * (expo * light * ao)[..., None] * tint[None, None, :]

    # --- отражение комнаты на глянцевом полу
    gloss = MATERIALS[kind]["gloss"] if surface == "floor" else 0.0
    if gloss > 0.0:
        ys_in = np.where((am > 0).any(axis=1))[0]
        if len(ys_in) > 8:
            top, bot = float(ys_in.min()), float(ys_in.max())
            yy = np.arange(ch, dtype=np.float32)[:, None] * np.ones((1, cw), np.float32)
            src_y = 2.0 * top - yy
            ok = (src_y >= 0) & (src_y < ch - 1) & (am > 0)
            if ok.any():
                refl_src = cv2.GaussianBlur(lin, (0, 0), max(2.0, 0.006 * diag))
                refl = cv2.remap(refl_src, (np.arange(cw, dtype=np.float32)[None, :] * np.ones((ch, 1), np.float32)),
                                 src_y.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
                t = np.clip((yy - top) / max(bot - top, 1.0), 0, 1)       # 0 - вдали, 1 - рядом
                fres = 0.04 + 0.40 * (1 - t) ** 2
                fade = np.exp(-np.maximum(yy - top, 0) / max(1.0, 0.30 * (bot - top)))
                b = (gloss * fres * fade * ok)[..., None]
                col_lin = col_lin * (1 - b) + refl * b

    col_lin = _soft_knee(col_lin)
    out_rgb = _lin_to_srgb(col_lin)

    # --- зерно как у снимка
    grain = np.random.default_rng(7).normal(0, 0.006, (ch, cw, 1)).astype(np.float32)
    out_rgb = np.clip(out_rgb + grain * (0.5 + out_rgb.mean(axis=2, keepdims=True)), 0, 1)

    # --- смешивание
    res_rgb = rgb * (1 - alpha[..., None]) + out_rgb * alpha[..., None]
    res_bgr = cv2.cvtColor((np.clip(res_rgb, 0, 1) * 255.0 + 0.5).astype(np.uint8), cv2.COLOR_RGB2BGR)
    out = image_bgr.copy()
    out[y0:y1, x0:x1] = res_bgr
    return out
