import logging
import re
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, settings
from app.db.base import Base
from app.seed import seed_commodity_groups
from app.services.extraction import extract_vendor_data
from app.services.pdf import extract_text

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
QUOTES_DIR = REPO_ROOT.parent / "quotes"
RUNS = 3

GROUND_TRUTH = {
    "QT-4120-Cust-14918.pdf": {
        "vendor": ["greenmantle"],
        "tax_id": "85-3252405",
        "total": 1686.14,
        "line_totals": [715.26, 622.00],
        "commodity_group_ids": {15},
    },
    "QT-OF2312380-Cust-57692.pdf": {
        "vendor": ["verdeform", "bloomcraft"],
        "tax_id": "",
        "total": 1413.10,
        "line_totals": [716.56, 120.49, 350.00],
        "commodity_group_ids": {15},
    },
    "QuoteA0492_23.Pdf": {
        "vendor": ["hollis"],
        "tax_id": "94-1985704",
        "total": 2042.15,
        "line_totals": [1560.00, 320.00],
        "commodity_group_ids": {15},
    },
    "Quote_1__Lio_Technologies_Inc__1x_MBA___2214703918.pdf": {
        "vendor": ["apple"],
        "tax_id": "94-2404110",
        "total": 1534.59,
        "line_totals": [1409.06],
        "commodity_group_ids": {29},
    },
    "Quote_Hartwell_Cleveland_ACME_Grinding_Machine.pdf": {
        "vendor": ["hartwell"],
        "tax_id": "",
        "total": 18402.50,
        "line_totals": [15000.00, 2000.00],
        "commodity_group_ids": {45},
    },
}

FIELDS = ["no_error", "vendor", "tax_id", "total", "lines", "commodity"]


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def _close(a: float, b: float) -> bool:
    return abs(a - b) < 0.01


def score(truth: dict, response) -> dict[str, bool]:
    if not response.success or response.data is None:
        return {field: False for field in FIELDS}
    data = response.data
    line_totals = [line.total_price for line in data.order_lines]
    return {
        "no_error": True,
        "vendor": any(v in data.vendor_name.lower() for v in truth["vendor"]),
        "tax_id": _digits(data.vat_id) == _digits(truth["tax_id"]),
        "total": _close(data.total_cost, truth["total"]),
        "lines": len(line_totals) == len(truth["line_totals"])
        and _close(sum(line_totals), sum(truth["line_totals"])),
        "commodity": data.commodity_group_id in truth["commodity_group_ids"],
    }


def _configure_openai() -> None:
    if settings.openai_api_key:
        return
    from_repo = Settings(_env_file=REPO_ROOT / ".env")
    settings.openai_api_key = from_repo.openai_api_key
    settings.openai_model = from_repo.openai_model


def _commodity_db() -> Session:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    seed_commodity_groups(db)
    db.commit()
    return db


def _report(filename: str, response, result: dict[str, bool]) -> None:
    failed = [field for field, ok in result.items() if not ok]
    logger.info(f"{filename[:30]:30} " + ("OK" if not failed else "FAIL " + ",".join(failed)))
    if not response.success:
        logger.info(f"    error: {response.error[:200]}")
    elif failed:
        data = response.data
        logger.info(
            f"    vendor={data.vendor_name!r} tax_id={data.vat_id!r} "
            f"total={data.total_cost} "
            f"lines={[line.total_price for line in data.order_lines]} "
            f"group={data.commodity_group_id} {data.commodity_group_name!r} "
            f"department={data.department!r}"
        )


def _evaluate(db: Session, filename: str, truth: dict) -> list[dict[str, bool]]:
    text = extract_text((QUOTES_DIR / filename).read_bytes())
    results = []
    for _ in range(RUNS):
        response = extract_vendor_data(text, db)
        result = score(truth, response)
        _report(filename, response, result)
        results.append(result)
    return results


def main() -> None:
    logging.basicConfig(format="%(message)s")
    logger.setLevel(logging.INFO)
    _configure_openai()
    db = _commodity_db()
    logger.info(f"model={settings.openai_model} runs={RUNS}")

    results = [
        result
        for filename, truth in GROUND_TRUTH.items()
        for result in _evaluate(db, filename, truth)
    ]

    logger.info("\nsummary")
    for field in FIELDS:
        logger.info(f"  {field:10} {sum(r[field] for r in results)}/{len(results)}")
    logger.info(f"  {'fields':10} {sum(sum(r.values()) for r in results)}/{len(results) * len(FIELDS)}")


if __name__ == "__main__":
    main()
