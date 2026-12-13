"""CSV downloads: UTF-8 with a BOM (Excel opens accents and Somali names correctly), CRLF rows, and
spreadsheet-formula injection blocked (a text cell starting with = + - @ or a tab/CR gets a leading ')."""
import csv
import io
from numbers import Number

from django.http import HttpResponse

BOM = "﻿"
DANGEROUS = ("=", "+", "-", "@", "\t", "\r")


def cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, Number):
        return value
    text = str(value)
    return "'" + text if text.startswith(DANGEROUS) else text


def response(filename, header, rows):
    buffer = io.StringIO()
    buffer.write(BOM)
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow([cell(v) for v in row])
    out = HttpResponse(buffer.getvalue().encode("utf-8"), content_type="text/csv; charset=utf-8")
    out["Content-Disposition"] = f'attachment; filename="{filename}"'
    out["Cache-Control"] = "no-store"
    out["X-Content-Type-Options"] = "nosniff"
    return out
