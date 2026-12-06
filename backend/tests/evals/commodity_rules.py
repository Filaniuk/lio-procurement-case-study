import logging

from app.core.config import settings
from app.schemas.organizations import CommodityRule
from app.seed import ACME_COMMODITY_RULES
from app.services.commodity_rules import rule_commodity_group
from tests.evals.extraction import _configure_openai

logger = logging.getLogger(__name__)

RULES = [CommodityRule(**rule) for rule in ACME_COMMODITY_RULES]

CASES = [
    ("Cable ties", "Nylon cable ties 8 in, black, pack of 100", 130, 11),
    ("Zip ties", "UV resistant zip ties 12 in", 85, 11),
    ("Fastening supplies", "Kabelbinder schwarz 200 mm, 500 Stück", 60, 11),
    ("Printer supplies", "HP 26A black toner cartridge", 356, 29),
    ("Printer supplies", "Brother TN-760 high yield cartridge", 240, 29),
    ("Project tool", "Project management software, annual subscription, 5 users", 600, 2001),
    ("Office licenses", "Microsoft 365 Business Basic, 10 users, 12 months", 720, 2001),
    ("Design tool", "Figma Professional plan, monthly, 3 editors", 45, 2001),
    ("Enterprise software", "Annual software subscription, enterprise, 200 users", 18000, None),
    ("Sales training", "Online training subscription for the sales team", 900, None),
    ("Laptops", "Business laptop 14 in, 16 GB", 1500, None),
    ("Printer", "HP LaserJet Pro M404dn printer", 400, None),
    ("Cabling", "Electrical cable 3x1.5 mm, 100 m roll", 250, None),
]


def _score(label: str) -> int:
    correct = 0
    for title, line, unit_price, expected in CASES:
        got = rule_commodity_group(RULES, title, [(line, unit_price)])
        correct += got == expected
        mark = "OK  " if got == expected else "FAIL"
        logger.info(f"  {mark} {line[:52]:52} expected={expected} got={got}")
    logger.info(f"{label}: {correct}/{len(CASES)}\n")
    return correct


def main() -> None:
    logging.basicConfig(format="%(message)s")
    logger.setLevel(logging.INFO)
    _configure_openai()
    logger.info(f"model={settings.openai_model}")
    _score("ai")
    logger.info("Synonyms only: AI turned off")
    settings.openai_api_key = None
    logging.getLogger("app.services.commodity_rules").disabled = True
    _score("synonyms only")


if __name__ == "__main__":
    main()
