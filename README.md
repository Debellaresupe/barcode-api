# Barcode API

Self-hosted HTTP API для генерации штрихкодов и GS1 DataMatrix.

Поддерживаемые типы:

* EAN-13
* EAN-8
* UPC-A
* UPC-E
* ITF-14
* QR Code
* GS1 DataMatrix (Честный Знак, GS1)

---

## Health Check

### Request

```http
GET /health
```

### Response

```json
{
  "ok": true
}
```

---

# Generate Barcode

### Request

```http
GET /barcode.png
```

### Query Parameters

| Parameter | Required | Description                       |
| --------- | -------- | --------------------------------- |
| type      | yes      | Barcode type                      |
| data      | yes      | Data to encode                    |
| w         | no       | Requested width (default 150)  |
| h         | no       | Requested height (default 150) |

### Response

```http
200 OK
Content-Type: image/png
```

---

# EAN-13

### Example

```http
GET /barcode.png?type=ean13&data=4601234567893
```

### cURL

```bash
curl -o ean13.png \
"http://localhost:8000/barcode.png?type=ean13&data=4601234567893"
```

Requirements:

* exactly 13 digits, including a valid check digit

---

# EAN-8

### Example

```http
GET /barcode.png?type=ean8&data=96385074
```

### cURL

```bash
curl -o ean8.png \
"http://localhost:8000/barcode.png?type=ean8&data=96385074"
```

Requirements:

* exactly 8 digits, including a valid check digit

---

# UPC-A, UPC-E и ITF-14

Передавайте полный код с контрольной цифрой и сохраняйте ведущие нули.

| `type` | Длина | Пример `data` |
| --- | ---: | --- |
| `upca` (`upc-a`) | 12 | `036000291452` |
| `upce` (`upc-e`) | 8 | `04252614` |
| `itf14` (`itf-14`) | 14 | `10012345678902` |

# Автоопределение

```http
GET /barcode.png?type=auto&data=036000291452
```

* 12, 13 и 14 цифр определяются как UPC-A, EAN-13 и ITF-14 соответственно. EAN-13 с ведущим нулём сохраняет все 13 цифр.
* Для 8 цифр сначала проверяется контрольная цифра EAN-8, затем структура и контрольная цифра UPC-E. Если подходят оба формата, выбирается EAN-8. Для выбора UPC-E в таком случае передайте `type=upce`.
* Для числовых значений этих длин с неверной контрольной цифрой ответ определяется параметром `qr_on_invalid_checksum`.
* Марки с префиксом `\F` или структурой `01 + GTIN14 + продолжение` обрабатываются так же, как при `type=gs1-dm`.
* Для остальных данных выбирается QR. Для числовой марки без отличительного префикса укажите `type=gs1-dm` явно.

---

# Обработка неверной контрольной цифры

Параметр `qr_on_invalid_checksum` применяется к EAN-13, EAN-8, UPC-A, UPC-E и ITF-14 при явном выборе формата и в режиме `auto`.

* `true` возвращает QR с исходным значением, включая ведущие нули.
* `false` возвращает PNG с надписью `Invalid check digit`.
* Если параметр отсутствует, API возвращает HTTP 400.

При верной контрольной цифре API генерирует выбранный линейный штрихкод. Для неверной длины или структуры явного формата API возвращает HTTP 400.

```http
GET /barcode.png?type=auto&data=04519342778001&qr_on_invalid_checksum=true
```

---

# QR Code

### Example

```http
GET /barcode.png?type=qr&data=Hello%20World
```

### cURL

```bash
curl -o qr.png \
"http://localhost:8000/barcode.png?type=qr&data=Hello%20World"
```

Requirements:

* arbitrary UTF-8 string

---

# GS1 DataMatrix

Supports:

* GS1 marks from Честный Знак
* GS separators
* AI 01
* AI 21
* AI 91
* AI 92
* AI 93

### Example (raw GS separator)

```
010465044027571921K6Y7AM5UICAK4<GS>91IZCC<GS>92WI+.1SIODKC/5_FE2G=69O229Z9XC.S_UHE1YR:PO+CN
```

### URL Encoded Example

```http
GET /barcode.png?type=gs1-dm&data=010465044027571921K6Y7AM5UICAK4%1D91IZCC%1D92WI%2B.1SIODKC%2F5_FE2G%3D69O229Z9XC.S_UHE1YR%3APO%2BCN
```

### cURL

```bash
curl -o mark.png \
"http://localhost:8000/barcode.png?type=gs1-dm&data=010465044027571921K6Y7AM5UICAK4%1D91IZCC%1D92WI%2B.1SIODKC%2F5_FE2G%3D69O229Z9XC.S_UHE1YR%3APO%2BCN"
```

---

# Supported GS Formats

The API automatically recognizes:

### JSON GS

```text
\u001D
```

### Escape Sequence

```text
\x1D
```

### URL Encoded GS

```text
%1D
```

### Placeholder

```text
<GS>
```

### TEC-IT Style Prefix

```text
\F0104603400000029211AzZK?b\x1D93R=92
```

---

# Image Size

Default:

```text
150x150
```

Для линейных кодов модуль занимает минимум 2 пикселя. PNG увеличивается целыми кратными с сохранением пропорций символа и белых полей. Если запрошенный размер меньше исходного символа, соответствующая сторона PNG будет больше запрошенной.

Custom size:

```http
GET /barcode.png?type=gs1-dm&data=...&w=300&h=300
```

---

# Google Sheets

## EAN-13

```excel
=IMAGE("https://barcode.example.com/barcode.png?type=ean13&data=" & ENCODEURL(A2) & "&w=452&h=360";4;360;452)
```

## EAN-8

```excel
=IMAGE("https://barcode.example.com/barcode.png?type=ean8&data=" & ENCODEURL(A2) & "&w=330&h=260";4;260;330)
```

Увеличьте высоту строки и ширину столбца под выбранный размер изображения. Масштаб Google Sheets и браузера влияет на вывод кода на экран.

## GS1 DataMatrix

```excel
=IMAGE("https://barcode.example.com/barcode.png?type=gs1-dm&data=" & ENCODEURL(F2) & "&w=150&h=150";4;150;150)
```

## QR Code

```excel
=IMAGE("https://barcode.example.com/barcode.png?type=qr&data=" & ENCODEURL(A2) & "&w=150&h=150";4;150;150)
```

---

# Error Codes

## 400 Bad Request

Invalid request parameters.

Example:

```json
{
  "detail": "EAN-13 must be exactly 13 digits"
}
```

## 422 Unprocessable Entity

Barcode generation failed.

Example:

```json
{
  "detail": "zint failed"
}
```

## 500 Internal Server Error

Unexpected server error.

---

# Cache

Responses include:

```http
Cache-Control: public,max-age=86400
```

allowing browsers and Google Sheets to cache generated images for 24 hours.
