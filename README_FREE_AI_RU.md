# Бесплатный AI-worker для Smart Renovation

## Что изменено
- Backend умеет работать через временный Gradio worker в Kaggle (`SR_AI_PROVIDER=kaggle_gradio`).
- Backend передаёт в worker исходное фото, маску поверхности, промпт и параметры SDXL.
- Композитинг результата и сохранение пикселей за пределами маски остаются на стороне backend.
- Платные API, API-ключи и автоматические платежи не используются.

## Ограничения бесплатного варианта
- Kaggle предоставляет GPU только в рамках бесплатной квоты и при доступности ресурсов.
- Временная Gradio-ссылка работает, пока запущена Kaggle-сессия; это не круглосуточный production-сервер.
- Ссылка Gradio может быть доступна другим людям, которым она известна. Не загружайте конфиденциальные фотографии; после тестирования остановите сессию и удалите временную ссылку из `.env`.
- Если Kaggle завершит сессию или квота закончится, генерация вернёт понятную ошибку 503. Платного fallback нет.
- Лицензию SDXL Inpainting нужно проверить до коммерческого запуска.

## Подключение
1. Импортируйте `Smart_Renovation_Free_Kaggle_Worker.ipynb` в Kaggle.
2. В Kaggle включите Internet и Accelerator → GPU (если доступно).
3. Выполните ноутбук. Последняя ячейка напечатает временную Gradio-ссылку.
4. В backend создайте `.env` на основе `.env.example` и вставьте ссылку:

```env
SR_AI_PROVIDER=kaggle_gradio
SR_KAGGLE_GRADIO_URL=https://...gradio.live
```

5. Установите зависимость backend:

```powershell
py -m pip install -r requirements-ai.txt
```

6. Перезапустите FastAPI. Проверьте `http://127.0.0.1:8000/visualize/ai-status` — поле `ready` должно быть `true`.
7. В приложении выделите поверхность, выберите материал и запустите фотореалистичную генерацию.

## Вернуться к локальному режиму
Удалите `SR_AI_PROVIDER` и `SR_KAGGLE_GRADIO_URL` из `.env` либо задайте `SR_AI_PROVIDER=local`.


## Дополнения для AI/ML-критерия хакатона
- SAM 2 promptable segmentation: `POST /visualize/sam2-segment` (клики в координатах 0..1).
- Data Analytics: `GET /analytics/catalog-quality`.
- Полное описание моделей, данных, ограничений и метрик: `AI_ML_ARCHITECTURE_RU.md`.
- Установка SAM 2: `py -m pip install -r requirements-vision.txt`.
