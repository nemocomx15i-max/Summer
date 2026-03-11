# Tour Monitor

Мониторинг цен на туры с хранением истории только в Google Sheets.

## Что делает проект

- читает лист `watchlist`
- запускает провайдеры цен
- дописывает историю в `raw_prices`
- пересчитывает `summary`
- пересчитывает `dashboard`

Особенность записи в `raw_prices`:

- если один и тот же туроператор отдает несколько типов номеров, сохраняется только номер с минимальной ценой
- если туроператоров несколько, в истории остаются отдельные строки по каждому оператору

Поддерживаемые источники:

- `demo` для тестового прогона
- `leveltravel` для реального парсинга
- `fstravel` пока в начальной интеграции: провайдер проверяет доступность страницы, но полноценный парсинг выдачи еще не реализован

## Установка

```powershell
python -m pip install -r requirements.txt
python -m playwright install chromium
```

## Google Sheets

Для работы нужен service account с доступом к уже созданной Google-таблице.

1. В Google Cloud включите `Google Sheets API`.
2. Создайте service account и скачайте JSON-ключ.
3. В Google Sheets выдайте доступ `Editor` на `client_email` из JSON.
4. Перед запуском задайте переменную окружения:

```powershell
$env:GOOGLE_SERVICE_ACCOUNT_FILE="D:\path\service_account.json"
```

Можно использовать и JSON целиком:

```powershell
$env:GOOGLE_SERVICE_ACCOUNT_JSON=Get-Content D:\path\service_account.json -Raw
```

Инициализация таблицы:

```powershell
python main.py --google-sheet-id "https://docs.google.com/spreadsheets/d/..." init
```

Запуск мониторинга:

```powershell
python main.py --google-sheet-id "https://docs.google.com/spreadsheets/d/..." run
```

## GitHub Actions

В проекте есть workflow [`.github/workflows/tour-monitor.yml`](/d:/Cursor/Bases/Summer/.github/workflows/tour-monitor.yml).

Для GitHub Actions добавьте secrets:

- `GOOGLE_SERVICE_ACCOUNT_JSON` со всем содержимым JSON-ключа
- `GOOGLE_SHEET_ID` со значением вашей таблицы

После этого workflow можно запустить вручную на вкладке `Actions`, либо он будет запускаться автоматически каждые 3 часа.

Текущее расписание workflow:

- каждые 3 часа

## Как заполнять `watchlist`

- `query_id`: стабильный идентификатор строки, например `Q001`
- `enabled`: `yes` или `no`
- `source`: `demo`, `fstravel`, `leveltravel`
- `country`: страна
- `city_from`: город вылета или код источника, для `leveltravel` например `Moscow-RU`
- `destination`: направление или курорт
- `hotel_name`: название отеля
- `hotel_code`: код отеля или slug из URL
- `checkin_from`: дата заезда в формате `YYYY-MM-DD`
- `checkin_to`: верхняя граница даты, пока используется как справочное поле
- `nights_from`: минимальное число ночей
- `nights_to`: максимальное число ночей
- `adults`: количество взрослых
- `children`: количество детей
- `child_ages`: возраст детей через запятую, например `7` или `7,11`
- `meal`: питание, например `AI`
- `room`: часть названия номера для фильтрации, можно оставить пустым
- `notes`: любые комментарии

## Что хранится в листах

`raw_prices`:

- `checked_at`
- `query_id`
- `source`
- `hotel_name`
- `operator`
- `checkin_date`
- `nights`
- `adults`
- `children`
- `meal`
- `room`
- `price`
- `currency`
- `tour_url`
- `status`
- `notes`

`summary` считает:

- `last_price`
- `prev_price`
- `delta_abs`
- `delta_pct`
- `min_price`
- `max_price`

`dashboard` хранит:

- вертикальный блок с полями `hotel_name`, `checkin_date`, `party`, `nights`, `current_price`, `currency`
- отдельный большой график справа

График строится по минимальной цене за каждый день наблюдения для одной комбинации:

- `hotel_name`
- `checkin_date`
- `party`
- `nights`

Служебный скрытый лист:

- `dashboard_service` хранит нормализованную историю для построения графиков

## Настройка `leveltravel`

Для `leveltravel` нужно искать по странице конкретного отеля.

В `watchlist` укажите:

- `source = leveltravel`
- `city_from = Moscow-RU` или другой код вылета
- `hotel_code = 157296-Amwaj_Beach_Club_Aqua_Park_And_Spa`

Для вылета из Минеральных Вод используйте:

- `city_from = Mineralnye_Vody-Russia`

Если есть ребенок, обязательно заполните:

- `adults = 2`
- `children = 1`
- `child_ages = 7`

Пример URL:

```text
https://level.travel/hotels/157296-Amwaj_Beach_Club_Aqua_Park_And_Spa
```

Из URL в `hotel_code` нужно взять часть после `/hotels/`.

## Ограничения

- `leveltravel` парсится из видимого блока офферов, а не через официальный API
- если структура страницы `level.travel` изменится, парсер может потребовать доработки
- `fstravel` сейчас может упираться в авторизацию или anti-bot защиту на стороне сайта
- для полноценного парсинга `fstravel` желательно использовать прямую ссылку на страницу результата в `hotel_code` или сохранить HTML этой страницы
