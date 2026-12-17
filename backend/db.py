from pathlib import Path
import os
import sqlite3
DB_PATH = Path(os.environ.get("SMART_RENOVATION_DB", Path(__file__).resolve().parent / "reference.db")).resolve()
DEMO_MATERIALS = [
    # Цены-ориентиры из открытых прайсов магазинов Бишкека. Это не гарантированная цена сделки.
    ("Керамическая плитка", "м²", "finish", "floor", 700, 1.0, 10),
    ("Ламинат 32 класса", "м²", "finish", "floor", 600, 1.0, 8),
    ("Краска интерьерная 10 кг", "ведро 10 кг", "finish", "wall", 520, 40.0, 10),
    ("Штукатурка гипсовая 30 кг", "мешок", "base", "wall", 625, 3.0, 10),
    ("Клей плиточный 25 кг", "мешок", "auxiliary", "floor", 520, 4.0, 5),
    ("Затирка для швов", "кг", "auxiliary", "floor", 140, 5.0, 5),
    ("Крестики для плитки", "упаковка 250 шт.", "auxiliary", "floor", 70, 20.0, 5),
    ("Грунтовка универсальная", "кг", "base", "wall", 60, 5.0, 10),
    ("Шпаклёвка финишная 25 кг", "мешок", "base", "wall", 380, 8.0, 10),
    ("Подложка под ламинат", "м²", "auxiliary", "floor", 33, 1.0, 5),
    ("Плинтус напольный", "пог. м", "auxiliary", "floor", 199, 1.0, 5),
    ("Потолочная грунтовка", "кг", "base", "ceiling", 35, 5.0, 10),
    ("ПВХ-полотно натяжного потолка", "м²", "finish", "ceiling", 200, 1.0, 5),
]
DEMO_SOURCE = "Рыночный ориентир по открытым прайсам Бишкека; цена и наличие требуют подтверждения"
# Дополнительные ДЕМО-параметры (не рыночные данные!): на чём основан расчёт и каким размером
# упаковки продаётся материал. pack_size — в единицах материала (л, кг, пог. м).
# Для мешков/упаковок/рулонов/штук упаковкой считается сама единица, pack_size не нужен.
DEMO_MATERIAL_EXTRAS = {
    "Краска интерьерная 10 кг": ("area", 1),
    "Грунтовка универсальная": ("area", 5),
    "Потолочная грунтовка": ("area", 5),
    "Затирка для швов": ("area", 2),
    "Плинтус напольный": ("perimeter", 2.5),
}
DEMO_LABOR = [
    ("wall_finish", "м²", 80, 700),
    ("floor_finish", "м²", 200, 1200),
    ("ceiling_finish", "м²", 180, 800),
    ("preparation", "м²", 50, 300),
]
SECTIONS = [("preparation","Подготовка и демонтаж"),("electrical","Электрика"),("plumbing","Сантехника"),("wall_finish","Отделка стен"),("floor_finish","Отделка пола"),("ceiling_finish","Отделка потолка"),("final_work","Завершающие работы"),("delivery","Доставка"),("waste_removal","Вывоз мусора")]
def get_conn():
    c=sqlite3.connect(DB_PATH,timeout=10); c.row_factory=sqlite3.Row; c.execute("PRAGMA foreign_keys=ON"); return c
def cols(c,t): return {r[1] for r in c.execute(f"PRAGMA table_info({t})")}
def add(c,t,n,d):
    if n not in cols(c,t): c.execute(f"ALTER TABLE {t} ADD COLUMN {n} {d}")
def init_db():
    with get_conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS sections(code TEXT PRIMARY KEY,name TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS materials(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,unit TEXT NOT NULL DEFAULT 'шт.',category TEXT,compatible_surface TEXT,price_kgs REAL,coverage_per_unit REAL,waste_percent REAL NOT NULL DEFAULT 10,source TEXT,price_date TEXT,is_placeholder INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS labor_rates(id INTEGER PRIMARY KEY AUTOINCREMENT,work_code TEXT NOT NULL,unit TEXT NOT NULL,min_price REAL NOT NULL,max_price REAL NOT NULL,source TEXT,price_date TEXT,is_placeholder INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS material_dependencies(
            parent_material_id INTEGER NOT NULL REFERENCES materials(id),
            child_material_id INTEGER NOT NULL REFERENCES materials(id),
            PRIMARY KEY(parent_material_id, child_material_id)
        );
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS auth_tokens(
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS user_projects(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL DEFAULT 'Мой ремонт',
            project_data TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, id)
        );
        CREATE INDEX IF NOT EXISTS idx_projects_user_updated ON user_projects(user_id, updated_at DESC);
        """)
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_material_demo_unique ON materials(name, source)")
        for n,d in [("category","TEXT"),("compatible_surface","TEXT"),("price_kgs","REAL"),("coverage_per_unit","REAL"),("waste_percent","REAL NOT NULL DEFAULT 10"),("source","TEXT"),("price_date","TEXT"),("is_placeholder","INTEGER NOT NULL DEFAULT 1"),
                     # Этап A: безопасная миграция — только добавляем столбцы, данные не трогаем.
                     ("quantity_basis","TEXT NOT NULL DEFAULT 'area'"),("pack_size","REAL"),("coats","INTEGER NOT NULL DEFAULT 1")]: add(c,"materials",n,d)
        legacy=Path(__file__).resolve().parent/"smart_estimate.db"
        if legacy.exists():
            old=sqlite3.connect(legacy)
            try:
                tabs={r[0] for r in old.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "catalog_items" in tabs:
                    for name,unit,price in old.execute("SELECT name,unit,price FROM catalog_items"):
                        if not c.execute("SELECT 1 FROM materials WHERE name=? AND source='legacy catalog; unverified'",(name,)).fetchone():
                            c.execute("INSERT INTO materials(name,unit,price_kgs,source,is_placeholder) VALUES(?,?,?,'legacy catalog; unverified',1)",(name,unit or "шт.",price))
            finally: old.close()
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_labor_demo_unique ON labor_rates(work_code, source)")
        c.executemany("INSERT OR IGNORE INTO sections(code,name) VALUES(?,?)",SECTIONS)
        # Явно демонстрационные цены для MVP. Это не рыночные котировки.
        for name,unit,category,surface,price,coverage,waste in DEMO_MATERIALS:
            c.execute("""INSERT INTO materials
                (name,unit,category,compatible_surface,price_kgs,coverage_per_unit,waste_percent,source,price_date,is_placeholder)
                SELECT ?,?,?,?,?,?,?,?,?,0
                WHERE NOT EXISTS (SELECT 1 FROM materials WHERE name=?)""",
                (name,unit,category,surface,price,coverage,waste,
                 "Рыночный ориентир по открытым прайсам Бишкека; цена и наличие требуют подтверждения","2026-12-17",name))
        c.execute("DELETE FROM materials WHERE name='Штукатурка гипсовая (пример)' AND source='DEMO — условная цена для прототипа' AND EXISTS (SELECT 1 FROM materials newer WHERE newer.name='Штукатурка гипсовая 30 кг (пример)' AND newer.source='DEMO — условная цена для прототипа')")
        c.execute("UPDATE materials SET price_kgs=450,coverage_per_unit=1.5,unit='мешок',name='Штукатурка гипсовая 30 кг (пример)' WHERE name='Штукатурка гипсовая (пример)' AND source='DEMO — условная цена для прототипа'")
        for name,(basis,pack) in DEMO_MATERIAL_EXTRAS.items():
            c.execute("UPDATE materials SET quantity_basis=?,pack_size=COALESCE(pack_size,?) WHERE name=?",(basis,pack,name))
        # Обновляем уже созданные базы: старые нулевые/демо-цены заменяются
        # источнико-ориентированными ценами рынка Бишкека.
        market_prices = {
            "Керамическая плитка": (700, "flat.kg, ориентир для плитки для пола 700–4 000 сом/м²; взят нижний порог"),
            "Ламинат 32 класса": (600, "Lalafo Бишкек, объявление Kastamonu/Floorpan, 32 класс, 8 мм, от 600 сом/м²; обновлено 13.12.2026"),
            "Краска интерьерная 10 кг": (520, "Главный Склад, ГИПСО ЕКО интерьерная 10 кг — 520 сом/ведро"),
            "Штукатурка гипсовая 30 кг": (625, "ПлитТорг, Alinex GRENDER гипсовая штукатурка 30 кг — 625 сом/мешок"),
            "Клей плиточный 25 кг": (520, "ПлитТорг, Alinex SET 300 плиточный клей 25 кг — 520 сом/мешок"),
            "Затирка для швов": (140, "ПлитТорг, Alinex FIXLINE 2 кг — 280 сом; пересчёт 140 сом/кг"),
            "Крестики для плитки": (70, "Lalafo Бишкек, крестики Sparta 2 мм, упаковка 250 шт. — 70 сом/упаковка"),
            "Грунтовка универсальная": (600, "ПлитТорг, Verolit грунтовка 10 кг — 600 сом/ведро"),
            "Шпаклёвка финишная 25 кг": (380, "ПлитТорг, Verolit финишная шпаклёвка 25 кг — 380 сом/мешок"),
            "Подложка под ламинат": (33, "Bazar.kg, NEOFOAM Classic 3 мм, упаковка 1×10 м (10 м²) — 330 сом; пересчёт 33 сом/м²"),
            "Плинтус напольный": (199, "Flagma Бишкек, напольный МДФ-плинтус M&V Company — от 199 сом/пог. м; цена зависит от профиля"),
            "ПВХ-полотно натяжного потолка": (200, "servisi.kg, матовое/сатиновое ПВХ-полотно от 200 сом/м²; монтаж отдельно"),
            "Потолочная грунтовка": (600, "ПлитТорг, Verolit грунтовка 10 кг — 600 сом/ведро"),
        }
        # Canonical names used by v6 are migrated in place so saved material IDs remain stable.
        canonical_renames = {
            "Ламинат 32 класс": "Ламинат 32 класса",
            "Краска интерьерная": "Краска интерьерная 10 кг",
            "Натяжной потолок (материал, ориентир)": "ПВХ-полотно натяжного потолка",
        }
        for old_name, new_name in canonical_renames.items():
            old_row = c.execute("SELECT id FROM materials WHERE name=?", (old_name,)).fetchone()
            new_row = c.execute("SELECT id FROM materials WHERE name=?", (new_name,)).fetchone()
            if old_row and not new_row:
                c.execute("UPDATE materials SET name=? WHERE id=?", (new_name, old_row["id"]))
            elif old_row and new_row:
                c.execute("UPDATE materials SET price_kgs=NULL, source='legacy catalog; unverified', is_placeholder=1 WHERE id=?", (old_row["id"],))
        # Переименовываем прежние демонстрационные позиции без потери их ID и связей.
        legacy_names = {
            "Керамическая плитка (пример)": "Керамическая плитка",
            "Ламинат (пример)": "Ламинат 32 класса",
            "Краска интерьерная (пример)": "Краска интерьерная 10 кг",
            "Штукатурка гипсовая 30 кг (пример)": "Штукатурка гипсовая 30 кг",
            "Клей плиточный 25 кг (пример)": "Клей плиточный 25 кг",
            "Затирка для швов (пример)": "Затирка для швов",
            "Крестики для плитки (пример)": "Крестики для плитки",
            "Грунтовка универсальная (пример)": "Грунтовка универсальная",
            "Шпаклёвка финишная 20 кг (пример)": "Шпаклёвка финишная 25 кг",
            "Подложка под ламинат (пример)": "Подложка под ламинат",
            "Плинтус напольный (пример)": "Плинтус напольный",
            "Потолочная грунтовка (пример)": "Потолочная грунтовка",
            "Натяжной потолок (пример)": "ПВХ-полотно натяжного потолка",
        }
        for old_name, new_name in legacy_names.items():
            old_row = c.execute("SELECT id FROM materials WHERE name=?", (old_name,)).fetchone()
            new_row = c.execute("SELECT id FROM materials WHERE name=?", (new_name,)).fetchone()
            if old_row and not new_row:
                c.execute("UPDATE materials SET name=? WHERE id=?", (new_name, old_row["id"]))
        for old_name, new_name in legacy_names.items():
            old_row = c.execute("SELECT id FROM materials WHERE name=?", (old_name,)).fetchone()
            new_row = c.execute("SELECT id FROM materials WHERE name=?", (new_name,)).fetchone()
            if old_row and new_row:
                c.execute("UPDATE materials SET price_kgs=NULL, source='legacy catalog; unverified', is_placeholder=1 WHERE id=?", (old_row["id"],))
        for material_name, (price, detail) in market_prices.items():
            rows = c.execute("SELECT id FROM materials WHERE name=?", (material_name,)).fetchall()
            for row in rows:
                c.execute("""UPDATE materials SET price_kgs=?, source=?, price_date=?, is_placeholder=0
                    WHERE id=?""", (price, f"{detail} [catalogue row {row['id']}]", "2026-12-17", row["id"]))
        c.execute("UPDATE materials SET unit='ведро 10 кг', coverage_per_unit=50, pack_size=1, quantity_basis='area' WHERE name IN ('Грунтовка универсальная','Потолочная грунтовка')")
        c.execute("UPDATE materials SET unit='упаковка 250 шт.' WHERE name='Крестики для плитки'")
        c.execute("UPDATE materials SET coverage_per_unit=3 WHERE name='Штукатурка гипсовая 30 кг'")
        # Product-specific consumption assumptions. Paint coverage is per 10 kg bucket per coat.
        c.execute("UPDATE materials SET coats=2, coverage_per_unit=40, unit='ведро 10 кг', pack_size=1 WHERE name='Краска интерьерная 10 кг'")
        c.execute("UPDATE materials SET coats=1, coverage_per_unit=50, unit='ведро 10 кг', pack_size=1, quantity_basis='area' WHERE name IN ('Грунтовка универсальная','Потолочная грунтовка')")
        c.execute("UPDATE materials SET coats=1, coverage_per_unit=8, unit='мешок', pack_size=1 WHERE name='Шпаклёвка финишная 25 кг'")
        # M&V skirting is priced per running metre, not as a 2.5 m pack.
        c.execute("UPDATE materials SET quantity_basis='perimeter', pack_size=NULL, unit='пог. м', coverage_per_unit=1 WHERE name='Плинтус напольный'")
        # Подложка продаётся упаковками по 10 м², а не по отдельному квадратному метру.
        c.execute("UPDATE materials SET unit='упаковка 10 м²', price_kgs=330, coverage_per_unit=10, pack_size=1, quantity_basis='area', waste_percent=5, source='Bazar.kg, NEOFOAM Classic 3 мм, комплект 1×10 м (10 м²) — 330 сом за упаковку' WHERE name='Подложка под ламинат'")
        # Для основного каталога сохраняем фактическую массу упаковки в unit/profile calc.
        c.execute("UPDATE materials SET unit='мешок', coverage_per_unit=3.5294, pack_size=1, waste_percent=10 WHERE name='Штукатурка гипсовая 30 кг'")
        c.execute("UPDATE materials SET unit='мешок', coverage_per_unit=3.8462, pack_size=1, waste_percent=10 WHERE name='Клей плиточный 25 кг'")
        c.execute("UPDATE materials SET unit='мешок', coverage_per_unit=20.8333, pack_size=1, waste_percent=10 WHERE name='Шпаклёвка финишная 25 кг'")
        c.execute("UPDATE materials SET unit='кг', coverage_per_unit=1, pack_size=NULL, waste_percent=10 WHERE name='Затирка для швов'")
        # У ставок работ — опубликованные прайсы мастеров, а не тестовые числа.
        labor_sources = {
            "wall_finish": ("Mastera.kg: покраска стен от 80; декоративная штукатурка от 700 сом/м²", 80, 700),
            "floor_finish": ("Mastera.kg: укладка ламината от 200, кафеля от 800, крупноформатной плитки от 1 500 сом/м²", 200, 1500),
            "ceiling_finish": ("Mastera.kg: покраска потолка от 180; гипсокартонный потолок от 800 сом/м²", 180, 800),
            "preparation": ("Mastera.kg: грунтовка стен от 50, штукатурка/выравнивание от 300 сом/м²", 50, 300),
        }
        # Rebuild the small labour-rate table deterministically; each work type gets one source row.
        c.execute("DELETE FROM labor_rates")
        for work_code, (source_text, low, high) in labor_sources.items():
            c.execute("""INSERT INTO labor_rates(work_code,unit,min_price,max_price,source,price_date,is_placeholder)
                VALUES(?,?,?,?,?,?,0)""",
                (work_code, "м²", low, high, source_text, "2026-12-17"))
        # Убираем старые demo-дубликаты с пометкой «(пример)» и пересобираем связи.
        c.execute("DELETE FROM material_dependencies")
        c.execute("DELETE FROM materials WHERE name LIKE '%(пример)' AND source LIKE 'DEMO%'")
        # Комплекты сопутствующих материалов для сценариев плитки, краски и ламината.
        tile=c.execute("SELECT id FROM materials WHERE name='Керамическая плитка'").fetchone()
        if tile:
            for child_name in ("Клей плиточный 25 кг","Затирка для швов","Крестики для плитки"):
                child=c.execute("SELECT id FROM materials WHERE name=?",(child_name,)).fetchone()
                if child:
                    c.execute("INSERT OR IGNORE INTO material_dependencies(parent_material_id,child_material_id) VALUES(?,?)",(tile["id"],child["id"]))
        paint=c.execute("SELECT id FROM materials WHERE name='Краска интерьерная 10 кг'").fetchone()
        if paint:
            for child_name in ("Грунтовка универсальная", "Шпаклёвка финишная 25 кг"):
                child=c.execute("SELECT id FROM materials WHERE name=?",(child_name,)).fetchone()
                if child:
                    c.execute("INSERT OR IGNORE INTO material_dependencies(parent_material_id,child_material_id) VALUES(?,?)",(paint["id"],child["id"]))
        laminate=c.execute("SELECT id FROM materials WHERE name='Ламинат 32 класса'").fetchone()
        if laminate:
            for child_name in ("Подложка под ламинат","Плинтус напольный"):
                child=c.execute("SELECT id FROM materials WHERE name=?",(child_name,)).fetchone()
                if child:
                    c.execute("INSERT OR IGNORE INTO material_dependencies(parent_material_id,child_material_id) VALUES(?,?)",(laminate["id"],child["id"]))

