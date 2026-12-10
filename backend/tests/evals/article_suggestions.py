import logging
from types import SimpleNamespace

from app.data.articles import ARTICLES
from app.services.article_suggestions import suggest_articles

logger = logging.getLogger(__name__)

CATALOG = [SimpleNamespace(**article) for article in ARTICLES]

CASES = [
    ("Lenovo ThinkPad business laptop 14 inch, Intel i7, 32 GB RAM, 1 TB SSD", 'Business laptop 14" i7 / 32 GB / 1 TB SSD'),
    ("Business laptop 14in i5 16GB 512GB SSD", 'Business laptop 14" i5 / 16 GB / 512 GB SSD'),
    ("HP 207A cyan toner cartridge", "Toner cartridge cyan"),
    ("Black high-yield toner cartridge", "Toner cartridge black, high-yield"),
    ("Ergonomic mesh office chair with lumbar support", "Office chair ergonomic mesh"),
    ("Copy paper letter size, 20 lb, 500 sheets per ream", "Copy paper letter 20 lb, 500 sheets"),
    ("USB-C docking station with dual 4K output", "Docking station USB-C, dual 4K"),
    ("Cat 7 patch cable, 15 ft", "Patch cable Cat 7 15 ft"),
    ("Nitrile coated safety gloves, size L", "Safety gloves nitrile-coated"),
    ("Magnetic whiteboard 3 x 4 ft", "Whiteboard 3×4 ft magnetic"),
    ("24 inch IPS monitor, 1080p", "24-inch monitor 1080p IPS"),
    ("Ball bearing 6301 ZZ, pack of 10", "Ball bearing 6301 ZZ"),
    ("Cyan toner for HP printer", "Toner cartridge cyan"),
    ("Notebook 14 inch, i7, 32GB, 1TB SSD", 'Business laptop 14" i7 / 32 GB / 1 TB SSD'),
    ("cyan ton", "Toner cartridge cyan"),
    ("ergonomic ch", "Office chair ergonomic mesh"),
    ("Moss wall installation, 12 sqm", "Custom moss wall, preserved reindeer moss, made to measure"),
    ("Gaming laptop RTX 4080, 64 GB RAM", None),
    ("Catering for team offsite, 40 people", None),
    ("Height-adjustable office desk", None),
]


def main() -> None:
    logging.basicConfig(format="%(message)s")
    logger.setLevel(logging.INFO)
    correct = 0
    for line, expected in CASES:
        suggestions = suggest_articles(CATALOG, line)
        got = suggestions[0].description if suggestions else None
        correct += got == expected
        mark = "OK  " if got == expected else "FAIL"
        logger.info(f"  {mark} {line[:48]:48} expected={expected} got={got}")
    logger.info(f"top suggestion: {correct}/{len(CASES)}")


if __name__ == "__main__":
    main()
