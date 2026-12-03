from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response
from PIL import Image, ImageDraw
from urllib.parse import unquote
import io
import os
import re
import subprocess
import tempfile

app = FastAPI(title="Barcode API")

GS = "\x1d"
MAX_DATA_LEN = 4096
LINEAR_FORMATS = {
    "ean13": ("EANX_CHK", 13, "EAN-13"),
    "ean8": ("EANX_CHK", 8, "EAN-8"),
    "upca": ("UPCA_CHK", 12, "UPC-A"),
    "upce": ("UPCE_CHK", 8, "UPC-E"),
    "itf14": ("ITF14", 14, "ITF-14"),
}
LINEAR_TYPES_BY_LENGTH = {8: "ean8", 12: "upca", 13: "ean13", 14: "itf14"}
TYPE_ALIASES = {
    "ean-13": "ean13",
    "ean-8": "ean8",
    "upc-a": "upca",
    "upc-e": "upce",
    "itf-14": "itf14",
    "datamatrix-gs1": "gs1-dm",
}
SUPPORTED_TYPES = "auto, ean13, ean8, upca, upce, itf14, qr, gs1-dm"


@app.get("/health")
def health():
    return {"ok": True}


def resize_png(png_bytes: bytes, w: int, h: int) -> bytes:
    with Image.open(io.BytesIO(png_bytes)) as img:
        img = img.resize((w, h), Image.Resampling.NEAREST)
        out = io.BytesIO()
        img.save(out, format="PNG")
        return out.getvalue()


def invalid_check_digit_png(w: int, h: int) -> bytes:
    canvas = Image.new("RGB", (w, h), "white")
    draw = ImageDraw.Draw(canvas)
    label = "Invalid check digit" if w >= 130 else "Invalid\ncheck\ndigit"
    draw.multiline_text((w / 2, h / 2), label, fill="black", anchor="mm", align="center")
    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


def fit_linear_png(png_bytes: bytes, w: int, h: int) -> bytes:
    with Image.open(io.BytesIO(png_bytes)) as img:
        scale = max(1, min(w // img.width, h // img.height))
        symbol_width, symbol_height = img.width * scale, img.height * scale
        width, height = max(w, symbol_width), max(h, symbol_height)
        canvas = Image.new("RGB", (width, height), "white")
        symbol = img.resize((symbol_width, symbol_height), Image.Resampling.NEAREST)
        canvas.paste(symbol, ((width - symbol_width) // 2, (height - symbol_height) // 2))
        out = io.BytesIO()
        canvas.save(out, format="PNG")
        return out.getvalue()


def has_gs1_check_digit(data: str) -> bool:
    total = sum(
        int(digit) * (3 if index % 2 == 0 else 1)
        for index, digit in enumerate(reversed(data[:-1]))
    )
    return (total + int(data[-1])) % 10 == 0


def expand_upce(data: str) -> str | None:
    number_system, a, b, c, d, e, selector, check_digit = data
    if number_system not in "01":
        return None

    # Expand the UPC-E body to UPC-A before calculating the check digit.
    if selector in "012":
        body = f"{a}{b}{selector}0000{c}{d}{e}"
    elif selector == "3" and c not in "012":
        body = f"{a}{b}{c}00000{d}{e}"
    elif selector == "4" and d != "0":
        body = f"{a}{b}{c}{d}00000{e}"
    elif selector in "56789" and e != "0":
        body = f"{a}{b}{c}{d}{e}0000{selector}"
    else:
        return None

    return f"{number_system}{body}{check_digit}"


def detect_barcode_type(data: str) -> str:
    decoded = decode_input(data)
    if decoded.startswith("\\F") or re.match(r"01[0-9]{14}.", decoded):
        return "gs1-dm"

    if re.fullmatch(r"[0-9]+", data):
        if len(data) == 8 and not has_gs1_check_digit(data):
            expanded = expand_upce(data)
            if expanded is not None and has_gs1_check_digit(expanded):
                return "upce"
        return LINEAR_TYPES_BY_LENGTH.get(len(data), "qr")

    return "qr"


def make_png(
    zint_type: str,
    data: str,
    extra_args: list[str] | None = None,
) -> bytes:
    with tempfile.TemporaryDirectory() as td:
        output_path = os.path.join(td, "barcode.png")

        cmd = ["zint", "-b", zint_type]

        if extra_args:
            cmd.extend(extra_args)

        cmd.extend(["-d", data, "-o", output_path])

        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=10,
        )

        if proc.returncode != 0:
            raise HTTPException(
                status_code=422,
                detail=(proc.stderr or proc.stdout or "zint failed").strip(),
            )

        with open(output_path, "rb") as f:
            return f.read()


def decode_input(raw: str) -> str:
    decoded = unquote(raw)

    return (
        decoded
        .replace("\\u001D", GS)
        .replace("\\u001d", GS)
        .replace("\\x1D", GS)
        .replace("\\x1d", GS)
        .replace("%1D", GS)
        .replace("%1d", GS)
        .replace("<GS>", GS)
    )


def strip_fnc1_prefix(raw: str) -> str:
    if raw.startswith("\\F"):
        return raw[2:]
    return raw

def is_plain_datamatrix_mark(raw: str) -> bool:
    value = strip_fnc1_prefix(raw)

    # Формат 2: \F01 + GTIN14 + serial без AI21
    if (
        value.startswith("01")
        and len(value) > 16
        and value[2:16].isdigit()
    ):
        return not value[16:].startswith("21")

    # Формат 3: просто числовая марка/код, не GS1
    if value.isdigit() and 8 <= len(value) <= 64:
        return True

    return False

def normalize_gs1_mark(raw: str) -> str:
    raw = strip_fnc1_prefix(decode_input(raw))

    if not raw.startswith("01") or len(raw) < 16:
        raise HTTPException(400, "GS1 mark must start with 01 + GTIN14")

    gtin = raw[2:16]
    rest = raw[16:]

    if not gtin.isdigit():
        raise HTTPException(400, "GTIN after AI 01 must be 14 digits")

    if not rest.startswith("21"):
        raise HTTPException(400, "Expected AI 21 after GTIN")

    rest = rest[2:]
    parts = rest.split(GS)

    if len(parts) < 1:
        raise HTTPException(400, "Expected AI 21 serial")

    serial = parts[0]

    if not serial:
        raise HTTPException(400, "AI 21 serial is empty")

    result = f"[01]{gtin}[21]{serial}"

    supported_ais = ("240", "91", "92", "93")

    for part in parts[1:]:
        if not part:
            continue

        matched_ai = None
        value = ""

        for ai in supported_ais:
            if part.startswith(ai):
                matched_ai = ai
                value = part[len(ai):]
                break

        if matched_ai is None:
            raise HTTPException(400, f"Unsupported AI after GS: {part[:4]}")

        if not value:
            raise HTTPException(400, f"AI {matched_ai} value is empty")

        result += f"[{matched_ai}]{value}"

    return result


@app.get("/barcode.png")
def barcode_png(
    type: str = Query(..., description=SUPPORTED_TYPES),
    data: str = Query(..., description="Barcode data"),
    w: int = Query(150, ge=50, le=1000),
    h: int = Query(150, ge=50, le=1000),
    qr_on_invalid_checksum: bool | None = Query(
        None, description="On invalid check digit: true returns QR, false returns an error image"
    ),
):
    barcode_type = type.lower()
    barcode_type = TYPE_ALIASES.get(barcode_type, barcode_type)

    if not data:
        raise HTTPException(400, "data is required")

    if len(data) > MAX_DATA_LEN:
        raise HTTPException(400, "data is too long")

    if barcode_type == "auto":
        barcode_type = detect_barcode_type(data)

    invalid_check_digit = False
    if barcode_type in LINEAR_FORMATS:
        zint_type, digits, label = LINEAR_FORMATS[barcode_type]
        if not re.fullmatch(rf"[0-9]{{{digits}}}", data):
            raise HTTPException(400, f"{label} must be exactly {digits} digits")
        check_data = expand_upce(data) if barcode_type == "upce" else data
        error_message = (
            "Invalid UPC-E data or check digit"
            if barcode_type == "upce"
            else f"Invalid {label} check digit"
        )
        if check_data is None:
            raise HTTPException(400, error_message)
        invalid_check_digit = not has_gs1_check_digit(check_data)
        if invalid_check_digit:
            if qr_on_invalid_checksum is None:
                raise HTTPException(400, error_message)
            if qr_on_invalid_checksum:
                barcode_type = "qr"

    if invalid_check_digit and qr_on_invalid_checksum is False:
        png = invalid_check_digit_png(w, h)
    elif barcode_type in LINEAR_FORMATS:
        extra_args = ["--scale=1", "--quietzones"]
        if barcode_type == "ean13":
            extra_args.append("--height=70")
        # Older Zint versions only accept the ITF-14 body and append its check digit.
        zint_data = data[:-1] if barcode_type == "itf14" else data
        png = fit_linear_png(make_png(zint_type, zint_data, extra_args), w, h)

    elif barcode_type == "qr":
        png = make_png(
            "QRCODE",
            data,
            extra_args=[
                "--scale=8",
                "--border=4",
                "--notext",
            ],
        )

    elif barcode_type == "gs1-dm":
        decoded_data = decode_input(data)
        plain_data = strip_fnc1_prefix(decoded_data)

        if is_plain_datamatrix_mark(decoded_data):
            png = make_png(
                "DATAMATRIX",
                plain_data,
                extra_args=[
                    "--square",
                    "--notext",
                    "--scale=8",
                    "--border=10",
                ],
            )
        else:
            zint_data = normalize_gs1_mark(data)

            png = make_png(
                "DATAMATRIX",
                zint_data,
                extra_args=[
                    "--gs1",
                    "--gssep",
                    "--square",
                    "--notext",
                    "--scale=8",
                    "--border=10",
                ],
            )

    else:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported type. Use: {SUPPORTED_TYPES}",
        )

    if barcode_type not in LINEAR_FORMATS:
        png = resize_png(png, w, h)

    return Response(
        content=png,
        media_type="image/png",
        headers={"Cache-Control": "public,max-age=86400"},
    )
