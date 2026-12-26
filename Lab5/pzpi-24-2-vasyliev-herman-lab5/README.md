# Облік операцій комірки · локальна демонстрація

## Підготовка у PowerShell

Почніть у каталозі з цим README та platformio.ini. Використовуйте Windows x64, Python 3.13 і OpenSSL з PATH або зі складу Git for Windows. Для першого завантаження залежностей потрібне з’єднання з Інтернетом. Якщо Git розміщено нестандартно, додайте його каталог usr\bin до PATH лише для поточного сеансу PowerShell.

```powershell
python -m venv ..\.venv
$py = (Resolve-Path ..\.venv\Scripts\python.exe).Path
& $py -m pip install -r server/requirements.txt
& $py -m pip install ziglang==0.13.0
$env:ZIG_GLOBAL_CACHE_DIR = "$PWD\.zig-cache"
$env:ZIG_LOCAL_CACHE_DIR = "$PWD\.zig-cache-local"
& $py -m ziglang cc -x c++ -std=c++11 -fno-exceptions -fno-rtti -Iinclude sim/main.cpp -o sim/cell.exe
```

Для повторного запуску в новому терміналі знову задайте `$py` командою вище. Перед повторним складанням закрийте sim/cell.exe. Для перевірки симулятора плата не потрібна.

## Локальні ресурси Swagger UI

До першого запуску сервера або тестів відновіть ресурси swagger-ui-dist 5.31.0 з npm. FastAPI підключає каталог static під час імпорту. Потрібні стандартні команди PowerShell і tar.exe. Архів та розпаковані файли ігноруються Git.

```powershell
$url = 'https://registry.npmjs.org/swagger-ui-dist/-/swagger-ui-dist-5.31.0.tgz'
Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile swagger-ui.tgz -ErrorAction Stop
$expected = 'AAA99E75E9195DF28679E7DE0471F9105FFCA237EDE301822A2F4CB0FE72B9E5'
if ((Get-FileHash swagger-ui.tgz -Algorithm SHA256).Hash -ne $expected) { throw 'SHA-256 mismatch' }
New-Item -ItemType Directory -Force static | Out-Null
tar.exe -xf swagger-ui.tgz -C static --strip-components 1 package/LICENSE package/NOTICE package/swagger-ui.css package/swagger-ui-bundle.js package/swagger-ui-bundle.js.LICENSE.txt
if ($LASTEXITCODE) { throw 'Swagger UI extraction failed' }
```

## Запуск у PowerShell

Після підготовки демонстрація працює локально без Інтернету. Звільніть порт 8443 і перевірте системний час.

```powershell
& $py -B -X utf8 run.py
```

Окремо запускати Uvicorn, demo.py або sim/demo_https.py не потрібно. Не використовуйте -O, бо перевірки виконуються через assert.

Процес запускає один сервер на 127.0.0.1. У runs/<час запуску>/cell.sqlite3 створюється окрема база. D1 прив’язаний до C1, замовлення O1 — втулка. Зміна № 1 історична, у всіх запитах демонстрації вибирайте № 2. Повторний запуск залишає попередню базу на диску й утворює нову. Для завершення пройдіть усі п’ять пауз Enter. Ctrl+C перериває запуск. Якщо порт зайнято, завершіть попередній сеанс.

## Swagger UI

Відкрийте https://127.0.0.1:8443/docs на цьому ж ПК. Сертифікат самопідписаний, чинний добу і створюється заново для кожного сеансу. Браузер може попередити про недовіру. Перед продовженням звірте SHA-256 у відомостях сертифіката з консоллю. За розбіжності припиніть сеанс. Не змінюйте системне сховище довіри. Якщо браузер блокує доступ, усі дії доступні через сценарій у консолі. HTTPX довіряє лише сертифікату сеансу, перевіряє IP, не використовує проксі. Swagger UI 5.31.0 завантажується із static/ (swagger-ui-dist, LICENSE, NOTICE). Зовнішня модель вимкнена для цього процесу.

Authorize → HTTPBasic → ім’я та відповідний одноразово виведений пароль. Для зміни ролі використайте Logout та Authorize. Ключ пристрою передається автоматично без виведення. Не показуйте облікові дані під час демонстрації. Виберіть GET → Try it out → задайте key, shift_id або інші фільтри → Execute. Сценарій сам виконує зміни, під час пауз використовуйте лише GET. Доступ до виробничих даних мають усі три ролі. Для /users, /settings, /audit, /activity потрібен administrator. Для /shifts/2/summary потрібен planner. Рішення надсилається від operator.

## Попередній план демонстрації

- **00:00–00:45** Запустити run.py, показати адресу сервера та спільну базу. Приховати паролі.
- **00:45–01:45** Після Enter показати /users, /settings та /audit?status=403. Пояснити ролі й поріг 3 с.
- **01:45–02:40** Натиснути Enter. Пояснити попередження для 5 операцій та зміну плану до 4. Переглянути /shifts/2.
- **02:40–03:35** Показати параметри C++, відповідь heartbeat і три події в черзі. Перевірити порожній список /passages?shift_id=2.
- **03:35–04:40** Відновити передавання клавішею Enter. Зіставити коди 201 і 200 та ідентифікатори. Переглянути два проходи.
- **04:40–05:40** Показати /stops/2 та /shifts/2/metrics. Пояснити запропоновану причину й нульову тривалість підтверджених простоїв.
- **05:40–06:45** Натиснути Enter. Зіставити 403 і 201 для рішення, показати /stops/2/decisions і оновлені показники.
- **06:45–08:00** Показати планувальнику архів і підсумок, адміністратору — /activity та /audit. Завершити сеанс і перевірити результат SQLite.

Для архіву GET /archive задайте cell_id=1 і day за датою початку зміни в UTC з консолі. У /audit можна вибрати actor=planner та status=403. Для GET /shifts/2/summary очікуються source=local, R1, 5 с, stop_ids=[2]. Підсумок перелічує підтверджені події, але не доводить, що саме вони пояснюють весь дефіцит.

## Налаштування й межі

У run.py функція exercise задає норматив 4 с, тривалість 16 с, поріг 3 с через PUT /settings. Реальний час сервера визначає початок і кінець зміни. Не зупиняйте процес між створенням плану та heartbeat. Після heartbeat можна затриматись на будь-якій паузі. Сервер прив’язує запізнілі події за часом спостереження. У sim/demo_https.py функція scenario подає відліки з віртуальними мілісекундами та чекає, доки час останнього проходу настане на сервері. Черга утримується програмно, потім кожне повідомлення надсилається двічі до ack. З’єднання Wi-Fi фізично не розривається.

Для ручної перевірки окремо запустіть .\sim\cell.exe і вводьте по рядку:

```text
set device 1
set stable 30
set interval 250
set retry 5
set heartbeat 10
set retry 0
plan 2 0 16000 3
tick 100 1 0 0
tick 130 1 0 0
status
peek
```

Нульовий retry має дати error. tick задає час у мс, перекриття променя, вібрацію та кнопку. Очікується один прохід. Завершіть через Ctrl+C. Симулятор обробляє сигнали та JSON, HTTPS виконує Python. Поля api, retry та heartbeat проходять перевірку формату в C++, сам транспорт у демонстрації керується сценарієм. Черга у пам’яті містить до 64 подій. Перезапуск процесу втрачає невідправлені дані.

Код ESP32 у src/main.cpp використовує GPIO25/26/27, Serial 115200, set ssid, set pass, set api, set device, set key, ca (PEM), save, reboot та reset. Локальна адреса 127.0.0.1 доступна тільки ПК. Для реальної плати потрібен доступний із мережі сервер із відповідним сертифікатом. Фізичні датчики, BLE, NVS та справжня LLM до перевірки не входять. Вебклієнт та Android відкладені.

## Повторні перевірки

```powershell
& $py -B -X utf8 run.py --check
& $py -B -m pytest sim -q -p no:cacheprovider
Push-Location server
& $py -B -m pytest -q -p no:cacheprovider
Pop-Location
```

--check виконує той самий сценарій без пауз на вільному порту з тимчасовою БД. Ознаки успіху — код виходу 0, PASS і SQLite reopened з двома проходами, однією зупинкою та успішними перевірками цілісності.

## Збірка прошивки ESP32

Цей крок потрібен лише для прошивки. PlatformIO отримає платформу Espressif32, Arduino Framework і ArduinoJson за параметрами platformio.ini. Виконуйте команди з каталогу проєкту.

```powershell
& $py -m pip install platformio==6.2.0
$env:PLATFORMIO_CORE_DIR = "$PWD\.platformio"
& $py -m platformio run -e esp32dev -j 3
```

Результат збірки для ESP32 Dev Module міститься у `.pio/build/esp32dev/firmware.bin`.
