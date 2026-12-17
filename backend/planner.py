"""Build an ordered, condition-aware renovation plan."""

SURFACE_LABELS = {"wall": "стен", "floor": "пола", "ceiling": "потолка"}
PREP_ORDER = {"ceiling": 0, "wall": 1, "floor": 2}
FINISH_ORDER = {"ceiling": 0, "wall": 1, "floor": 2}
FINISH_CODES = {"wall": "wall_finish", "floor": "floor_finish", "ceiling": "ceiling_finish"}


def build_plan(scenario, surfaces, needs_electrical=False, needs_plumbing=False,
               include_delivery=False, include_waste_removal=False):
    """Create practical phases. Engineering is scheduled before closing/finishing surfaces."""
    ordered = sorted(surfaces, key=lambda item: PREP_ORDER[item.surface])
    stages = []

    def add(code, title, description, surface=None, actions=None, materials=None):
        stages.append({
            "order": len(stages) + 1,
            "code": code,
            "title": title,
            "description": description,
            "surface": surface,
            "actions": actions or [],
            "materials": materials or [],
        })

    active = [item for item in ordered if item.condition not in ("ready", "good") or item.material_id is not None]
    needs_work = any(item.condition not in ("ready", "good") for item in ordered)
    if scenario == "full_room" or needs_work:
        add("preparation", "Подготовка помещения",
            "Освободить помещение и защитить окна, двери и поверхности, которые не ремонтируются.",
            actions=["Освободить рабочую зону", "Закрыть окна, двери и сохраняемые покрытия", "Организовать безопасное хранение материалов"])
    if any(item.condition in ("unfinished", "needs_repair", "poor") for item in ordered):
        add("demolition", "Демонтаж и очистка",
            "Удалить только непрочные, повреждённые или мешающие новому покрытию слои.",
            actions=["Проверить старые покрытия", "Удалить непрочные участки", "Собрать и отсортировать строительные отходы"])
    if needs_electrical:
        add("electrical", "Черновые электромонтажные работы",
            "Выполнить электромонтаж до чистовой отделки; схему и безопасность должен проверить квалифицированный специалист.",
            actions=["Согласовать расположение розеток и выключателей", "Проложить необходимые кабели и подготовить подрозетники", "Проверить линии до закрытия штроб"])
    if needs_plumbing:
        add("plumbing", "Черновые сантехнические работы",
            "Выполнить водоснабжение и канализацию до закрытия стен и пола.",
            actions=["Согласовать точки подключения", "Проложить трубы и установить необходимые выводы", "Проверить соединения на герметичность"])

    for item in ordered:
        if item.condition in ("ready", "good"):
            continue
        surface = item.surface
        label = SURFACE_LABELS[surface]
        if item.condition in ("unfinished", "poor"):
            title = f"Подготовка {label}"
            description = f"Подготовить основание {label} к выбранной чистовой отделке."
            actions = ["Очистить поверхность от пыли и загрязнений", "Проверить геометрию и ровность", "Выполнить необходимое выравнивание", "Нанести совместимую грунтовку и дать высохнуть"]
        else:
            title = f"Ремонт и выравнивание {label}"
            description = f"Устранить повреждения и подготовить основание {label} к новой отделке."
            actions = ["Удалить непрочные участки", "Заделать трещины и локальные дефекты", "Выровнять поверхность подходящей смесью", "Загрунтовать после высыхания"]
        add(f"{surface}_preparation" if item.condition in ("unfinished", "poor") else f"{surface}_repair",
            title, description, surface=surface, actions=actions)

    for item in ordered:
        if item.condition in ("ready", "good") and item.material_id is None:
            continue
        surface = item.surface
        actions = {
            "wall": ["Нанести выбранное стеновое покрытие по инструкции производителя", "Соблюсти межслойную сушку", "Проверить равномерность цвета и фактуры"],
            "ceiling": ["Смонтировать или нанести выбранную отделку потолка", "Проверить стыки, плоскость и качество покрытия"],
            "floor": ["Проверить влажность и ровность основания", "Уложить выбранное напольное покрытие с технологическими зазорами", "Установить плинтус и оформить примыкания"],
        }[surface]
        materials = ([{"material_id": item.material_id, "role": "main_material"}] if item.material_id else [])
        add(FINISH_CODES[surface], f"Чистовая отделка {SURFACE_LABELS[surface]}",
            f"Выполнить выбранную чистовую отделку {SURFACE_LABELS[surface]}.",
            surface=surface, actions=actions, materials=materials)

    if scenario == "full_room" or needs_work:
        add("final_work", "Финальная проверка и уборка",
            "Проверить качество ремонта и подготовить помещение к использованию.",
            actions=["Проверить стыки, примыкания и работу инженерных точек", "Устранить замеченные дефекты", "Убрать строительные остатки и защитные материалы", "Принять результат по чек-листу"])
    if include_delivery:
        add("delivery", "Доставка материалов", "Сверить заказ и принять материалы по количеству и целостности.",
            actions=["Сверить список покупок", "Проверить комплектность и состояние поставки"])
    if include_waste_removal:
        add("waste_removal", "Вывоз строительного мусора", "Организовать вывоз отходов после демонтажа и завершения работ.",
            actions=["Упаковать отходы", "Согласовать место и время вывоза"])
    return stages
