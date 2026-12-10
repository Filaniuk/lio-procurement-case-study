import json
import logging
import uuid

from openai import OpenAI
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Organization
from app.schemas.organizations import CommodityRule, OrganizationSettings

logger = logging.getLogger(__name__)

PROMPT = """A customer books some purchases under its own commodity groups. These are its exceptions:
{rules}

Purchase request:
{request}

Does the request buy the kind of item an exception names? Other names, brands, product
codes and languages for the same kind of item count. Amounts are already checked; judge
only the kind of item. Answer with JSON only:
{{"rule": <number of the matching exception, or null if none matches>}}"""


def organization_rules(db: Session, organization_id: uuid.UUID) -> list[CommodityRule]:
    org = db.get(Organization, organization_id)
    return OrganizationSettings(**(org.settings or {})).commodity_rules


def rule_commodity_group(
    rules: list[CommodityRule], title: str, lines: list[tuple[str, float | None]]
) -> int | None:
    """Commodity group of the matching exception, if any."""
    unit_prices = [price or 0 for _, price in lines]
    candidates = [rule for rule in rules if _fits_unit_price(rule, unit_prices)]
    if not candidates:
        return None
    request = "\n".join([title, *(description for description, _ in lines)])
    try:
        rule = _ask_ai(candidates, request)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Commodity rule AI call failed, using synonyms: %s", exc)
        rule = _match_synonyms(candidates, request)
    return rule.commodity_group_id if rule else None


def _fits_unit_price(rule: CommodityRule, unit_prices: list[float]) -> bool:
    if rule.min_unit_price is None and rule.max_unit_price is None:
        return True
    return any(
        (rule.min_unit_price is None or price > rule.min_unit_price)
        and (rule.max_unit_price is None or price <= rule.max_unit_price)
        for price in unit_prices
    )


def _ask_ai(rules: list[CommodityRule], request: str) -> CommodityRule | None:
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured")
    client = OpenAI(api_key=settings.openai_api_key, timeout=10, max_retries=1)
    response = client.chat.completions.create(
        model=settings.openai_model,
        messages=[
            {
                "role": "user",
                "content": PROMPT.format(
                    rules="\n".join(_describe(i, rule) for i, rule in enumerate(rules, 1)),
                    request=request,
                ),
            }
        ],
        temperature=0,
        response_format={"type": "json_object"},
    )
    number = json.loads(response.choices[0].message.content)["rule"]
    if number is None:
        return None
    if not 1 <= number <= len(rules):
        raise ValueError(f"AI answered unknown rule {number}")
    return rules[number - 1]


def _describe(number: int, rule: CommodityRule) -> str:
    examples = f" (e.g. {', '.join(rule.synonyms)})" if rule.synonyms else ""
    return f"{number}. {rule.items}{examples}"


def _match_synonyms(rules: list[CommodityRule], request: str) -> CommodityRule | None:
    text = request.lower()
    for rule in rules:
        if any(term.lower() in text for term in [rule.items, *rule.synonyms]):
            return rule
    return None
