from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_membership
from app.db.session import get_db
from app.models import CommodityGroup, OrganizationMember
from app.schemas.extraction import ExtractionRequest, ExtractionResponse
from app.services.commodity_rules import organization_rules, rule_commodity_group
from app.services.extraction import extract_vendor_data

router = APIRouter(prefix="/extraction", tags=["extraction"])


@router.post("", response_model=ExtractionResponse, response_model_by_alias=True)
def extract(
    payload: ExtractionRequest,
    membership: OrganizationMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> ExtractionResponse:
    """Extract structured vendor data from PDF text via OpenAI.

    Returns ``{success, data?, error?, missingFields?}`` — the same envelope the
    original server action produced (errors are part of the payload, not HTTP
    errors, so the UI can show partial-extraction warnings). Commodity rules override the group.
    """
    result = extract_vendor_data(payload.text, db)
    if result.data is None:
        return result

    data = result.data
    group_id = rule_commodity_group(
        organization_rules(db, membership.organization_id),
        data.title,
        [(line.position_description, line.unit_price) for line in data.order_lines],
    )
    if group_id is not None:
        data.commodity_group_id = group_id
        data.commodity_group_name = db.get(CommodityGroup, group_id).name
        missing = [field for field in result.missing_fields or [] if field != "Commodity Group"]
        result.missing_fields = missing or None
    return result
