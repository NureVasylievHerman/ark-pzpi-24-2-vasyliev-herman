# Специфікація REST API

Базова адреса при локальному запуску — http://127.0.0.1:8000. Приклади нижче виконано послідовно на окремій копії демонстраційних даних. Тіла запитів та відповідей мають формат JSON. Для 204 тіло відсутнє.

Параметр шляху `key` — ідентифікатор запису. Необов’язковий параметр запиту `shift_id` у журналах обмежує вибірку однією зміною. Обидва параметри є додатними цілими числами. Без фільтра GET повертає всі записи за зростанням id. Ключі та зовнішні ключі мають діапазон 1…9223372036854775807.

POST створює запис, PUT повністю замінює доступні для зміни поля. Поля id та shift_id проходу призначає сервер. Час у прикладах — ISO 8601 з часовим поясом. Межі зміни включають початок і виключають кінець. Зупинка має закінчитися в межах зміни або в момент її завершення. Її reason_id може бути null і означає лише запропоновану причину.

Код 404 вказує на відсутній ключ, 409 — на конфлікт або захищений запис, 422 — на помилку валідації, 405 — на непідтримуваний метод. Відповідь містить detail. У разі 422 це список помилок із розташуванням поля, в інших випадках — рядок. Повні схеми, типи та обмеження наведено в [openapi.json](openapi.json).

## Комірки • /cells

Створити запис.

### POST /cells

Запит

```json
{
  "code": "C2",
  "name": "Комірка 2"
}
```

Відповідь 201

```json
{
  "id": 2,
  "code": "C2",
  "name": "Комірка 2"
}
```

### GET /cells

Відповідь 200

```json
[
  {
    "id": 1,
    "code": "C1",
    "name": "Комірка 1"
  },
  {
    "id": 2,
    "code": "C2",
    "name": "Комірка 2"
  }
]
```

### GET /cells/2

Відповідь 200

```json
{
  "id": 2,
  "code": "C2",
  "name": "Комірка 2"
}
```

### PUT /cells/2

Запит

```json
{
  "code": "updated",
  "name": "Комірка 2"
}
```

Відповідь 200

```json
{
  "id": 2,
  "code": "updated",
  "name": "Комірка 2"
}
```

### DELETE /cells/2

Відповідь 204

## Замовлення • /orders

Створити запис.

### POST /orders

Запит

```json
{
  "code": "O2",
  "name": "Вал"
}
```

Відповідь 201

```json
{
  "id": 2,
  "code": "O2",
  "name": "Вал"
}
```

### GET /orders

Відповідь 200

```json
[
  {
    "id": 1,
    "code": "O1",
    "name": "Втулка"
  },
  {
    "id": 2,
    "code": "O2",
    "name": "Вал"
  }
]
```

### GET /orders/2

Відповідь 200

```json
{
  "id": 2,
  "code": "O2",
  "name": "Вал"
}
```

### PUT /orders/2

Запит

```json
{
  "code": "updated",
  "name": "Вал"
}
```

Відповідь 200

```json
{
  "id": 2,
  "code": "updated",
  "name": "Вал"
}
```

### DELETE /orders/2

Відповідь 204

## Причини • /reasons

Створити запис.

### POST /reasons

Запит

```json
{
  "code": "R2",
  "name": "Налагодження"
}
```

Відповідь 201

```json
{
  "id": 2,
  "code": "R2",
  "name": "Налагодження"
}
```

### GET /reasons

Відповідь 200

```json
[
  {
    "id": 1,
    "code": "R1",
    "name": "Очікування матеріалу"
  },
  {
    "id": 2,
    "code": "R2",
    "name": "Налагодження"
  }
]
```

### GET /reasons/2

Відповідь 200

```json
{
  "id": 2,
  "code": "R2",
  "name": "Налагодження"
}
```

### PUT /reasons/2

Запит

```json
{
  "code": "updated",
  "name": "Налагодження"
}
```

Відповідь 200

```json
{
  "id": 2,
  "code": "updated",
  "name": "Налагодження"
}
```

### DELETE /reasons/2

Відповідь 204

## Нормативи • /standards

Створити запис.

### POST /standards

Запит

```json
{
  "code": "T2",
  "seconds": 90
}
```

Відповідь 201

```json
{
  "id": 2,
  "code": "T2",
  "seconds": 90
}
```

### GET /standards

Відповідь 200

```json
[
  {
    "id": 1,
    "code": "T1",
    "seconds": 120
  },
  {
    "id": 2,
    "code": "T2",
    "seconds": 90
  }
]
```

### GET /standards/2

Відповідь 200

```json
{
  "id": 2,
  "code": "T2",
  "seconds": 90
}
```

### PUT /standards/2

Запит

```json
{
  "code": "updated",
  "seconds": 90
}
```

Відповідь 200

```json
{
  "id": 2,
  "code": "updated",
  "seconds": 90
}
```

### DELETE /standards/2

Відповідь 204

## Пристрої • /devices

Створити запис.

### POST /devices

Запит

```json
{
  "code": "D2",
  "cell_id": 1
}
```

Відповідь 201

```json
{
  "id": 2,
  "code": "D2",
  "cell_id": 1
}
```

### GET /devices

Відповідь 200

```json
[
  {
    "id": 1,
    "code": "D1",
    "cell_id": 1
  },
  {
    "id": 2,
    "code": "D2",
    "cell_id": 1
  }
]
```

### GET /devices/2

Відповідь 200

```json
{
  "id": 2,
  "code": "D2",
  "cell_id": 1
}
```

### PUT /devices/2

Запит

```json
{
  "code": "updated",
  "cell_id": 1
}
```

Відповідь 200

```json
{
  "id": 2,
  "code": "updated",
  "cell_id": 1
}
```

### DELETE /devices/2

Відповідь 204

## Зміни • /shifts

Створити запис.

### POST /shifts

Запит

```json
{
  "cell_id": 1,
  "order_id": 1,
  "standard_id": 1,
  "target": 240,
  "starts_at": "2099-01-01T08:00:00Z",
  "ends_at": "2099-01-01T16:00:00Z"
}
```

Відповідь 201

```json
{
  "id": 2,
  "starts_at": "2099-01-01T08:00:00Z",
  "ends_at": "2099-01-01T16:00:00Z",
  "cell_id": 1,
  "order_id": 1,
  "standard_id": 1,
  "target": 240
}
```

### GET /shifts

Відповідь 200

```json
[
  {
    "id": 1,
    "starts_at": "2025-01-02T08:00:00Z",
    "ends_at": "2025-01-02T16:00:00Z",
    "cell_id": 1,
    "order_id": 1,
    "standard_id": 1,
    "target": 240
  },
  {
    "id": 2,
    "starts_at": "2099-01-01T08:00:00Z",
    "ends_at": "2099-01-01T16:00:00Z",
    "cell_id": 1,
    "order_id": 1,
    "standard_id": 1,
    "target": 240
  }
]
```

### GET /shifts/2

Відповідь 200

```json
{
  "id": 2,
  "starts_at": "2099-01-01T08:00:00Z",
  "ends_at": "2099-01-01T16:00:00Z",
  "cell_id": 1,
  "order_id": 1,
  "standard_id": 1,
  "target": 240
}
```

### PUT /shifts/2

Запит

```json
{
  "cell_id": 1,
  "order_id": 1,
  "standard_id": 1,
  "target": 210,
  "starts_at": "2099-01-01T08:00:00Z",
  "ends_at": "2099-01-01T16:00:00Z"
}
```

Відповідь 200

```json
{
  "id": 2,
  "starts_at": "2099-01-01T08:00:00Z",
  "ends_at": "2099-01-01T16:00:00Z",
  "cell_id": 1,
  "order_id": 1,
  "standard_id": 1,
  "target": 210
}
```

### DELETE /shifts/2

Відповідь 204

## Проходи • /passages

Зареєструвати прохід за часом спостереження.

### POST /passages

Запит

```json
{
  "device_id": 1,
  "event_id": "p-03",
  "observed_at": "2025-01-02T09:00:00Z"
}
```

Відповідь 201

```json
{
  "id": 3,
  "device_id": 1,
  "event_id": "p-03",
  "observed_at": "2025-01-02T09:00:00Z",
  "shift_id": 1
}
```

### GET /passages?shift_id=1

Відповідь 200

```json
[
  {
    "id": 1,
    "device_id": 1,
    "event_id": "p-01",
    "observed_at": "2025-01-02T10:00:00Z",
    "shift_id": 1
  },
  {
    "id": 2,
    "device_id": 1,
    "event_id": "p-02",
    "observed_at": "2025-01-02T10:15:00Z",
    "shift_id": 1
  },
  {
    "id": 3,
    "device_id": 1,
    "event_id": "p-03",
    "observed_at": "2025-01-02T09:00:00Z",
    "shift_id": 1
  }
]
```

### GET /passages/3

Відповідь 200

```json
{
  "id": 3,
  "device_id": 1,
  "event_id": "p-03",
  "observed_at": "2025-01-02T09:00:00Z",
  "shift_id": 1
}
```

### POST /passages

Запит

```json
{
  "device_id": 1,
  "event_id": "p-03",
  "observed_at": "2025-01-02T09:00:00Z"
}
```

Відповідь 200

```json
{
  "id": 3,
  "device_id": 1,
  "event_id": "p-03",
  "observed_at": "2025-01-02T09:00:00Z",
  "shift_id": 1
}
```

## Зупинки • /stops

Записати закритий інтервал без підтвердження причини.

### POST /stops

Запит

```json
{
  "shift_id": 1,
  "starts_at": "2025-01-02T11:00:00Z",
  "ends_at": "2025-01-02T11:05:00Z",
  "reason_id": 1,
  "vibration": false
}
```

Відповідь 201

```json
{
  "id": 2,
  "starts_at": "2025-01-02T11:00:00Z",
  "ends_at": "2025-01-02T11:05:00Z",
  "shift_id": 1,
  "reason_id": 1,
  "vibration": false
}
```

### GET /stops?shift_id=1

Відповідь 200

```json
[
  {
    "id": 1,
    "starts_at": "2025-01-02T10:03:00Z",
    "ends_at": "2025-01-02T10:15:00Z",
    "shift_id": 1,
    "reason_id": 1,
    "vibration": false
  },
  {
    "id": 2,
    "starts_at": "2025-01-02T11:00:00Z",
    "ends_at": "2025-01-02T11:05:00Z",
    "shift_id": 1,
    "reason_id": 1,
    "vibration": false
  }
]
```

### GET /stops/2

Відповідь 200

```json
{
  "id": 2,
  "starts_at": "2025-01-02T11:00:00Z",
  "ends_at": "2025-01-02T11:05:00Z",
  "shift_id": 1,
  "reason_id": 1,
  "vibration": false
}
```

## Приклади помилок

### GET /orders/999

Відповідь 404

```json
{
  "detail": "orders: запис 999 відсутній"
}
```

### DELETE /shifts/1

Відповідь 409

```json
{
  "detail": "Зміна вже почалася"
}
```

### POST /standards

Запит

```json
{
  "code": "X",
  "seconds": 0
}
```

Відповідь 422

```json
{
  "detail": [
    {
      "type": "greater_than",
      "loc": [
        "body",
        "seconds"
      ],
      "msg": "Input should be greater than 0",
      "input": 0,
      "ctx": {
        "gt": 0
      }
    }
  ]
}
```
