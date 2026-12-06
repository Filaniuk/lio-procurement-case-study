import json
import logging

from openai import OpenAI
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import CommodityGroup
from app.schemas.extraction import ExtractedVendorData, ExtractionResponse

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are a data extraction and classification specialist. Always respond with "
    "valid JSON only, no markdown or code blocks. Extract all information accurately "
    "from US business documents and classify into the appropriate commodity "
    "group based on the full context of the offer."
)


def _build_prompt(pdf_text: str, commodity_groups_list: str) -> str:
    return f"""You are a data extraction and classification specialist. Extract procurement/vendor offer information from the following US document text AND classify it into the appropriate commodity group.

Document Text:
{pdf_text}

Please extract the following information:
1. Title/Short Description (A brief summary of what this procurement is for - e.g., "Office Equipment Purchase", "Software Licenses", etc.)
2. Buyer Name (Prepared for/Bill To/Customer/addressee - the company receiving the quote)
   Vendor Name (Vendor/Supplier/Seller name - the company issuing the quote, never the buyer)
3. Tax ID (the vendor's EIN/Federal Tax ID/TIN - not LLC No., seller's permit or customer number)
4. Department (the buyer's department, e.g. "Attn: Purchasing" - never a company name)
5. Order Lines/Items (All line items with):
   - Position Description (Description/Product/Item/Article)
   - Unit Price (Unit Price/Price/Rate - net, after line discount)
   - Amount (Qty/Quantity/Count column, not the item number - 1 for a lump sum)
   - Unit (Unit/UoM - e.g., "licenses", "pieces", "ea.", "items")
   - Total Price (Total/Ext. Price/Amount - as printed, do not calculate)
6. Total Cost (Grand Total/Total (gross)/Total (USD) - the final total after tax, shipping and fees, never the Net total)
7. Commodity Group Classification - Select the SINGLE most appropriate commodity group from the list below

Available Commodity Groups (ID | Category | Name):
{commodity_groups_list}

IMPORTANT INSTRUCTIONS:
- For the title, create a SHORT (2-5 words) description based on the main items being purchased
- Extract ALL line items, even if there are many
- Set isAlternative to true for alternative/optional items ("Alternative", "(Alt.)", "instead of", priced without a line total, or listed under an "Alternative" heading); false otherwise
- Item/position numbers (1, 2, 1.1) are not quantities
- Skip tax, shipping and fee rows of the totals section; only item table rows are order lines
- Use null for any value that is not in the document
- For unit prices and totals, extract only the numeric value (remove currency symbols)
- For the unit field, write out abbreviations in plain English (e.g., "ea." -> "pieces", "lic." -> "licenses")
- Be careful with US number formatting (e.g., "1,438.00" = 1438.00)
- For classification, consider the PRIMARY nature and purpose of the items:
  * Branded office decor/furniture (incl. moss walls/art panels) → Office Equipment (15)
  * Traditional promotional items (brochures, giveaways, banners) → Promotional Materials (43)
  * Software/IT products → Software (31) or IT Services (30)
  * Computers, laptops and IT devices → Hardware (29)
  * Industrial machines → Production Machinery (45)
  * If genuinely uncertain, set commodityGroupId to null

Return valid JSON in this exact format:
{{
  "title": "Short description of procurement",
  "buyerName": "Buyer Company Name",
  "vendorName": "Vendor Company Name",
  "vatId": "12-3456789",
  "department": "Department Name",
  "orderLines": [
    {{
      "positionDescription": "Item description",
      "unitPrice": 150.00,
      "amount": 10,
      "unit": "licenses",
      "totalPrice": 1500.00,
      "isAlternative": false
    }}
  ],
  "totalCost": 1500.00,
  "commodityGroupId": 15,
  "commodityGroupName": "Office Equipment"
}}"""


def lines_exceed_total(extracted: ExtractedVendorData) -> bool:
    lines_sum = sum(line.total_price for line in extracted.order_lines)
    return bool(extracted.total_cost) and lines_sum > extracted.total_cost + 0.01


def _printed_in(amount: float, pdf_text: str) -> bool:
    return f"{amount:,.2f}" in pdf_text or f"{amount:.2f}" in pdf_text


def review_feedback(extracted: ExtractedVendorData, pdf_text: str) -> str | None:
    problems = []

    # Total is printed on the quote
    if extracted.total_cost and not _printed_in(extracted.total_cost, pdf_text):
        problems.append(
            f"The total cost {extracted.total_cost:,.2f} does not appear in the quote. "
            "Copy the grand total exactly as printed, do not calculate it."
        )
    buyer = extracted.buyer_name.strip().lower()

    # Buyer is not the same as vendor
    if not buyer or extracted.vendor_name.strip().lower() == buyer:
        problems.append(
            "buyerName and vendorName must be two different companies: the buyer "
            "receives the quote, the vendor issues it."
        )
    
    # Lines do not exceed the total
    if lines_exceed_total(extracted):
        lines_sum = sum(line.total_price for line in extracted.order_lines)
        problems.append(
            f"The order lines add up to {lines_sum:,.2f}, more than the quote's grand "
            f"total {extracted.total_cost:,.2f}. Item numbers are not quantities, and "
            'items marked "Alternative" or "(Alt.)" are not part of the order.'
        )
    if not problems:
        return None
    return " ".join(problems) + " Return the complete corrected JSON."


def _complete(client: OpenAI, messages: list[dict]) -> str:
    response = client.chat.completions.create(
        model=settings.openai_model,
        messages=messages,
        max_completion_tokens=4000,
        temperature=0,
        response_format={"type": "json_object"},
    )
    content = response.choices[0].message.content
    if not content:
        raise ValueError("Empty response from AI")
    return content


def _parse(content: str) -> ExtractedVendorData:
    extracted = ExtractedVendorData.model_validate(json.loads(content))
    extracted.order_lines = [line for line in extracted.order_lines if not line.is_alternative]
    return extracted


def extract_vendor_data(pdf_text: str, db: Session) -> ExtractionResponse:
    """Extract vendor data and classify commodity group in one AI call.

    Port of ``src/actions/extraction.ts`` — same prompt, model and validation.
    """
    if not pdf_text or not pdf_text.strip():
        return ExtractionResponse(success=False, error="No text provided for extraction")

    if not settings.openai_api_key:
        return ExtractionResponse(
            success=False,
            error="OPENAI_API_KEY is not configured on the server",
        )

    commodity_groups = list(
        db.scalars(select(CommodityGroup).order_by(CommodityGroup.id))
    )
    if not commodity_groups:
        return ExtractionResponse(
            success=False,
            error="Failed to load commodity groups for classification",
        )

    commodity_groups_list = "\n".join(
        f"{g.id} | {g.category} | {g.name}"
        for g in commodity_groups
    )

    try:
        client = OpenAI(api_key=settings.openai_api_key)
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": _build_prompt(pdf_text, commodity_groups_list)},
        ]
        content = _complete(client, messages)
        extracted = _parse(content)
        feedback = review_feedback(extracted, pdf_text)
        if feedback:
            messages += [
                {"role": "assistant", "content": content},
                {"role": "user", "content": feedback},
            ]
            extracted = _parse(_complete(client, messages))
    except Exception as exc:  # noqa: BLE001 — mirror the original catch-all
        logger.exception("Error extracting vendor data")
        return ExtractionResponse(success=False, error=str(exc))

    # Check which fields are missing or empty (same rules as the original).
    missing_fields: list[str] = []
    if not extracted.title.strip():
        missing_fields.append("Title/Short Description")
    if not extracted.vendor_name.strip():
        missing_fields.append("Vendor Name")
    if not extracted.vat_id.strip():
        missing_fields.append("Tax ID")
    if not extracted.department.strip():
        missing_fields.append("Department")
    if not extracted.order_lines:
        missing_fields.append("Order Lines")
    elif lines_exceed_total(extracted):
        missing_fields.append("Order Lines (they add up to more than the total)")
    if not extracted.total_cost:
        missing_fields.append("Total Cost")
    if not extracted.commodity_group_id or not extracted.commodity_group_name:
        missing_fields.append("Commodity Group")

    # Validate that the returned commodity group id actually exists.
    if extracted.commodity_group_id is not None:
        valid_ids = {g.id for g in commodity_groups}
        if extracted.commodity_group_id not in valid_ids:
            logger.warning(
                "Invalid commodity group ID returned: %s", extracted.commodity_group_id
            )
            extracted.commodity_group_id = None
            extracted.commodity_group_name = None
            if "Commodity Group" not in missing_fields:
                missing_fields.append("Commodity Group")

    return ExtractionResponse(
        success=True,
        data=extracted,
        missing_fields=missing_fields or None,
    )
