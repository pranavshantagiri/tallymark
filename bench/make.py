"""Write the benchmark documents, questions and answer key. Everything in them is invented.

The key is worked out here with plain Python, so it does not depend on tallymark.
"""

import json
import pathlib
import random

HERE = pathlib.Path(__file__).parent
rng = random.Random(7)
COMPANIES = ("Northwind Pumps", "Calder Optics", "Tamarind Foods")
YEARS = (2022, 2023, 2024, 2025)
SEGMENTS = ("Industrial", "Consumer", "Services")
LINES = ("Cost of goods sold", "Research and development", "Sales and marketing", "Administration")


def company(name):
    """Figures in thousand USD."""
    growth = [1.0]
    for _ in YEARS[1:]:
        growth.append(growth[-1] * rng.uniform(0.93, 1.24))
    base = rng.uniform(41_000, 98_000)
    data = {"name": name, "segments": {}, "costs": {}, "staff": {}, "original": {}}
    for i, year in enumerate(YEARS):
        shares = [rng.uniform(0.2, 0.5) for _ in SEGMENTS]
        total = base * growth[i]
        data["segments"][year] = {
            s: round(total * x / sum(shares)) for s, x in zip(SEGMENTS, shares, strict=True)
        }
        revenue = sum(data["segments"][year].values())
        parts = (0.52, 0.11, 0.13, 0.07)
        data["costs"][year] = {
            line: round(revenue * p * rng.uniform(0.9, 1.1))
            for line, p in zip(LINES, parts, strict=True)
        }
        data["staff"][year] = round(revenue / rng.uniform(150, 240))
        # What was first published for the year, before it was restated.
        data["original"][year] = round(revenue * rng.uniform(1.01, 1.04))
    return data


def revenue(d, y):
    return sum(d["segments"][y].values())


def profit(d, y):
    return revenue(d, y) - sum(d["costs"][y].values())


def page(d):
    n, last, before = d["name"], YEARS[-1], YEARS[-2]
    out = [
        f"{n.upper()} INC.",
        f"Annual report for the year ended 31 December {last}",
        "",
        "LETTER TO SHAREHOLDERS",
        "",
        f"Revenue for {last} was ${revenue(d, last) / 1000:.1f} million. We ended the year with "
        f"{d['staff'][last]} employees.",
        f"In last year's report we gave {before} revenue as ${d['original'][before] / 1000:.1f} "
        "million. That figure included sales that were later reversed. The restated figure is in "
        "note 1 and is the one to use.",
        "",
        "NOTE 1. REVENUE BY SEGMENT",
        "In thousands of US dollars. Figures for earlier years are restated.",
        "",
        "Segment        " + "".join(f"{y:>12}" for y in reversed(YEARS)),
    ]
    for s in SEGMENTS:
        out.append(f"{s:<15}" + "".join(f"{d['segments'][y][s]:>12,}" for y in reversed(YEARS)))
    out.append(f"{'Total revenue':<15}" + "".join(f"{revenue(d, y):>12,}" for y in reversed(YEARS)))
    out += ["", "NOTE 2. OPERATING COSTS", "In thousands of US dollars.", ""]
    out.append("Cost                     " + "".join(f"{y:>12}" for y in reversed(YEARS)))
    for line in LINES:
        out.append(f"{line:<25}" + "".join(f"{d['costs'][y][line]:>12,}" for y in reversed(YEARS)))
    out += ["", "NOTE 3. EMPLOYEES", "Full-time employees at year end.", ""]
    out.append("          " + "".join(f"{y:>12}" for y in reversed(YEARS)))
    out.append("Employees " + "".join(f"{d['staff'][y]:>12,}" for y in reversed(YEARS)))
    return "\n".join(out) + "\n"


def questions(all_data):
    for d in all_data:
        n, a, b = d["name"], YEARS[0], YEARS[-1]
        mid = YEARS[-2]
        seg = d["segments"]
        rd = "Research and development"
        yield f"{n}: total revenue in {mid}, in million USD.", revenue(d, mid) / 1000
        yield (
            f"{n}: percentage change in total revenue from {mid} to {b}.",
            100 * (revenue(d, b) / revenue(d, mid) - 1),
        )
        yield (
            f"{n}: compound annual growth rate of total revenue from {a} to {b}, in percent.",
            100 * ((revenue(d, b) / revenue(d, a)) ** (1 / (b - a)) - 1),
        )
        yield (
            f"{n}: operating profit in {b} (revenue minus all costs in note 2), in million USD.",
            profit(d, b) / 1000,
        )
        yield (
            f"{n}: operating margin in {mid} (operating profit divided by revenue), in percent.",
            100 * profit(d, mid) / revenue(d, mid),
        )
        yield (
            f"{n}: revenue per employee in {b}, in thousand USD.",
            revenue(d, b) / d["staff"][b],
        )
        yield (
            f"{n}: share of the Services segment in total revenue in {a}, in percent.",
            100 * seg[a]["Services"] / revenue(d, a),
        )
        yield (
            f"{n}: research and development as a percentage of revenue, averaged over the four "
            "years (the plain average of the four yearly percentages).",
            sum(100 * d["costs"][y][rd] / revenue(d, y) for y in YEARS) / 4,
        )
        yield (
            f"{n}: how much more did Consumer revenue change than Industrial revenue from {a} to "
            f"{b}, in million USD? (Consumer change minus Industrial change.)",
            (seg[b]["Consumer"] - seg[a]["Consumer"] - seg[b]["Industrial"] + seg[a]["Industrial"])
            / 1000,
        )
        yield (
            f"{n}: if {b} revenue had stayed the same but every cost in note 2 had been 3 percent "
            "lower, what would operating profit have been, in million USD?",
            (revenue(d, b) - 0.97 * sum(d["costs"][b].values())) / 1000,
        )


if __name__ == "__main__":
    data = [company(name) for name in COMPANIES]
    for d in data:
        name = d["name"].split()[0].lower()
        (HERE / "documents" / f"{name}.txt").write_text(page(d), encoding="utf-8", newline="\n")
    items = list(questions(data))
    text = "\n".join(f"{i}. {q}" for i, (q, _) in enumerate(items, 1)) + "\n"
    (HERE / "questions.txt").write_text(text, encoding="utf-8", newline="\n")
    key = {str(i): round(x, 6) for i, (_, x) in enumerate(items, 1)}
    (HERE / "key.json").write_text(json.dumps(key, indent=1) + "\n", encoding="utf-8", newline="\n")
