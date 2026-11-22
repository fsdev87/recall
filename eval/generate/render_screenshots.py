"""Gold first, then the image: renders screenshots_source.txt to 50 PNGs and their test.jsonl.

Uses the installed Chrome (playwright channel="chrome"). Deterministic: effects are seeded by id.
"""

import datetime as dt
import html
import io
import json
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "datasets" / "screenshots"

PALETTES = [("#14213d", "#fca311"), ("#2d1e2f", "#f7c59f"), ("#0b3c49", "#e8f1f2"), ("#5b1a18", "#fde8cd"),
            ("#1b4332", "#d8f3dc"), ("#f4f1de", "#3d405b"), ("#ffe66d", "#222222"), ("#3a0ca3", "#f8f9fa")]
FONTS = ["Georgia", "Arial", "Verdana", "Trebuchet MS", "Segoe UI", "Times New Roman"]
EVENT = ("event_poster", "invitation", "ticket")


def read_source() -> list[dict]:
    rows = []
    for line in (HERE / "screenshots_source.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("//"):
            continue
        head, layout, effect, uploaded, title, date, at, venue, other = [part.strip() for part in line.split("|")]
        category, persona = head.split()
        printed_date, gold_date = [part.strip() for part in date.rsplit("=", 1)]
        printed_time, gold_time = [part.strip() for part in at.rsplit("=", 1)]
        none = lambda value: None if value == "-" else value
        rows.append(
            {
                "id": f"s{len(rows) + 1:02}",
                "persona": persona,
                "category": category,
                "layout": layout,
                "effect": effect,
                "uploaded_at": f"2026-{uploaded}T12:00:00+05:00",
                "title": none(title),
                "printed_date": none(printed_date),
                "printed_time": none(printed_time),
                "date": none(gold_date),
                "time": none(gold_time),
                "venue": none(venue),
                "other": [part.strip() for part in other.split(";")],
            }
        )
    return rows


def check(row: dict) -> None:
    """The printed date must agree with its gold: day, month and any weekday."""
    if not row["date"]:
        return
    day, text = dt.date.fromisoformat(row["date"]), row["printed_date"].lower()
    assert str(day.day) in text or f"{day.day:02}" in text, (row["id"], "day")
    named_month = day.strftime("%B").lower()[:3] in text
    assert named_month or f"{day.month:02}" in text, (row["id"], "month")
    for index, name in enumerate(("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")):
        if name in text or text.startswith(name[:3]):
            assert day.weekday() == index, (row["id"], f"{row['printed_date']} is not a {name}")
    assert day >= dt.date.fromisoformat(row["uploaded_at"][:10]), (row["id"], "before the upload")


def page(row: dict, rng: random.Random) -> tuple[str, int, int]:
    e = lambda value: html.escape(value or "")
    back, ink = rng.choice(PALETTES)
    font = rng.choice(FONTS)
    title, day, at, venue = (e(row[k]) for k in ("title", "printed_date", "printed_time", "venue"))
    extra, layout = [e(item) for item in row["other"]], row["layout"]
    lines = lambda tag="p": "".join(f"<{tag}>{item}</{tag}>" for item in extra)
    width, height, base = 520, 680, f"background:{back};color:{ink};font-family:{font}"

    if layout == "bold":
        body = f"""<div style="{base};padding:40px"><p style="letter-spacing:3px">{extra[0].upper()}</p>
        <h1 style="font-size:52px;line-height:1">{title}</h1><hr><h2>{day}</h2><h2>{at}</h2>
        <h3>{venue}</h3>{''.join(f'<p>{x}</p>' for x in extra[1:])}</div>"""
    elif layout == "split":
        body = f"""<div style="display:flex;padding:0;{base}"><div style="width:42%;padding:26px;background:{ink};
        color:{back}"><h2>{day}</h2><h3>{at}</h3><p>{venue}</p></div>
        <div style="padding:26px"><h1>{title}</h1>{lines()}</div></div>"""
    elif layout == "serif":
        body = f"""<div style="{base};font-family:Georgia;text-align:center;padding:50px 30px">
        <p><i>{extra[0]}</i></p><h1 style="font-size:44px">{title}</h1><p>~</p>
        <p style="font-size:24px">{day}<br>{at}<br>{venue}</p>{''.join(f'<small>{x}<br></small>' for x in extra[1:])}</div>"""
    elif layout == "grid":
        cell = "border:2px solid;padding:14px;margin:8px 0"
        body = f"""<div style="{base};padding:28px"><h1 style="font-size:40px">{title}</h1>
        <div style="{cell}"><b>WHEN</b><br>{day}, {at}</div><div style="{cell}"><b>WHERE</b><br>{venue}</div>{lines()}</div>"""
    elif layout == "mono":
        body = f"""<div style="background:#101010;color:#7CFC9A;font-family:Consolas;padding:34px">
        <p>&gt; event</p><h1>{title}</h1><p>date: {day}</p><p>time: {at}</p><p>venue: {venue}</p>{lines()}</div>"""
    elif layout == "card":
        body = f"""<div style="background:#fffaf0;color:#6b4f2a;font-family:Georgia;text-align:center;padding:38px;
        border:14px double #c9a227;box-sizing:border-box"><p><i>{extra[0]}</i></p><h1>{title}</h1>
        <p style="font-size:22px">{day}</p><p style="font-size:22px">{at}</p><p>{venue}</p>
        {''.join(f'<p><small>{x}</small></p>' for x in extra[1:])}</div>"""
    elif layout == "chat":
        width, height = 420, 640
        bubble = "background:#fff;border-radius:12px;padding:9px 13px;margin:9px;max-width:80%"
        said = [title, *extra[:1]]
        if row["category"] in EVENT:
            said.append(f"{day}, {at}, {venue}")
        said += extra[1:]
        bubbles = "".join(f'<div style="{bubble}">{item}</div>' for item in said if item)
        body = f"""<div style="background:#e5ddd5;font-family:Segoe UI;color:#111;padding-bottom:20px">
        <div style="background:#075e54;color:#fff;padding:14px">Group chat</div>{bubbles}</div>"""
    elif layout == "email":
        width, height = 620, 520
        body = f"""<div style="background:#fff;color:#222;font-family:Arial;padding:22px"><small>Inbox</small>
        <h2>{title}</h2><hr>{lines()}<table cellpadding="5"><tr><td><b>Date</b><td>{day}<tr><td><b>Time</b><td>{at}
        <tr><td><b>Venue</b><td>{venue}</table></div>"""
    elif layout == "boarding":
        width, height = 660, 360
        body = f"""<div style="background:#f7f9fc;color:#102a43;font-family:{font};padding:20px;border-left:18px solid {back}">
        <b>{extra[0]}</b><h1>{title}</h1><table cellpadding="7"><tr><td>DATE<br><b>{day}</b>
        <td>DEPARTURE<br><b>{at}</b><td>FROM<br><b>{venue}</b></table>
        <p>{' &nbsp;|&nbsp; '.join(extra[1:])}</p></div>"""
    elif layout == "stub":
        width, height = 600, 400
        body = f"""<div style="{base};padding:24px;border:5px dashed {ink};box-sizing:border-box">
        <small>TICKET</small><h1>{title}</h1><p>{day} &middot; {at}</p><p>{venue}</p>{lines('small')}</div>"""
    elif layout == "recipe":
        body = f"""<div style="background:#fff8ee;color:#3b2f2f;font-family:{font};padding:30px"><h1>{title}</h1>
        <h3>Recipe</h3><ul>{lines('li')}</ul></div>"""
    elif layout == "notes":
        width, height = 420, 560
        body = f"""<div style="background:#fff7a8;color:#333;font-family:Segoe Print, Segoe UI;padding:24px">
        <h2>{title}</h2><ul>{lines('li')}</ul></div>"""
    elif layout == "receipt":
        width, height = 340, 520
        body = f"""<div style="background:#fff;color:#000;font-family:Consolas;padding:22px;text-align:center">
        <h3>{title}</h3>{lines()}<p>Thank you</p></div>"""
    elif layout == "menu":
        body = f"""<div style="{base};padding:30px"><h1>{title}</h1>{lines('h3')}</div>"""
    elif layout == "table":
        cells = "".join(f'<tr><td style="border:1px solid #999;padding:12px">{item}' for item in extra)
        body = f"""<div style="background:#fff;color:#222;font-family:Arial;padding:24px"><h2>{title}</h2>
        <table style="border-collapse:collapse">{cells}</table></div>"""
    elif layout == "news":
        body = f"""<div style="background:#fff;color:#111;font-family:Times New Roman;padding:30px"><small>{extra[0]}</small>
        <h1>{title}</h1>{''.join(f'<p>{x}</p>' for x in extra[1:])}</div>"""
    else:
        raise ValueError(layout)

    css = "<style>html,body{margin:0;height:100%} body>div{min-height:100%;box-sizing:border-box} small{display:block}</style>"
    return f"<!doctype html><meta charset='utf-8'>{css}{body}", width, height


def disturb(png: bytes, effect: str, seed: int) -> Image.Image:
    image, rng = Image.open(io.BytesIO(png)).convert("RGB"), np.random.default_rng(seed)
    if effect == "small":
        return image.resize((image.width * 55 // 100, image.height * 55 // 100))
    if effect in ("rot", "photo"):
        angle = float(rng.uniform(2, 7)) * (1 if seed % 2 else -1)
        table = tuple(int(x) for x in rng.integers(70, 130, 3))
        image = image.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=table)
    if effect in ("blur", "photo"):
        image = image.filter(ImageFilter.GaussianBlur(1.4 if effect == "blur" else 0.8))
    if effect in ("noise", "photo"):
        pixels = np.asarray(image).astype(np.float32)
        pixels += rng.normal(0, 22 if effect == "noise" else 9, (*pixels.shape[:2], 1))
        if effect == "photo":
            pixels *= np.linspace(1.08, 0.68, pixels.shape[1])[None, :, None]  # uneven light
        image = Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8))
        image = image.quantize(64).convert("RGB")  # keeps the files small
    return image


def build() -> list[dict]:
    rows = read_source()
    assert len(rows) == 50, len(rows)
    for row in rows:
        check(row)
    (OUT / "images").mkdir(parents=True, exist_ok=True)
    with sync_playwright() as tools:
        browser = tools.chromium.launch(channel="chrome", headless=True)
        for number, row in enumerate(rows, start=1):
            body, width, height = page(row, random.Random(number))
            tab = browser.new_page(viewport={"width": width, "height": height})
            tab.set_content(body)
            image = disturb(tab.screenshot(full_page=True), row["effect"], number)
            image.save(OUT / "images" / f"{row['id']}.png", optimize=True)
            tab.close()
        browser.close()

    records = [
        {
            "id": row["id"],
            "persona": row["persona"],
            "image_path": f"eval/datasets/screenshots/images/{row['id']}.png",
            "uploaded_at": row["uploaded_at"],
            "effect": row["effect"],
            "layout": row["layout"],
            "gold": {
                "category": row["category"],
                "title": row["title"],
                "date": row["date"],
                "time": row["time"],
                "venue": row["venue"],
            },
        }
        for row in rows
    ]
    text = "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records)
    (OUT / "test.jsonl").write_text(text, encoding="utf-8", newline="\n")
    return records


if __name__ == "__main__":
    print(len(build()), "screenshots")
