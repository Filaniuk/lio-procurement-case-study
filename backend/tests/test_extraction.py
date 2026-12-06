import json
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.base import Base
from app.schemas.extraction import ExtractedVendorData
from app.schemas.extraction import OrderLineData
from app.seed import seed_commodity_groups
from app.services import extraction
from app.services.extraction import lines_exceed_total, review_feedback

QUOTE_TEXT = "Greenmantle Moss Studio, LLC\nLio Technologies, Inc.\nGrand total $1,686.14"

FIRST_ANSWER = {
    "title": "Moss Art Panel",
    "buyerName": "Lio Technologies, Inc.",
    "vendorName": "Greenmantle Moss Studio, LLC",
    "vatId": "85-3252405",
    "department": None,
    "orderLines": [
        {"positionDescription": "Moss Art Panel", "unitPrice": 715.26, "amount": 2,
         "unit": "pieces", "totalPrice": 1430.52},
        {"positionDescription": "Logo horizontal", "unitPrice": 622.0, "amount": 1,
         "unit": "pieces", "totalPrice": 622.0},
    ],
    "totalCost": 1686.14,
    "commodityGroupId": 15,
    "commodityGroupName": "Office Equipment",
}

CORRECTED_ANSWER = dict(
    FIRST_ANSWER,
    orderLines=[
        dict(FIRST_ANSWER["orderLines"][0], amount=1, totalPrice=715.26),
        FIRST_ANSWER["orderLines"][1],
    ],
)


class FakeOpenAI:
    def __init__(self, answers: list[dict]):
        self.answers = answers
        self.requests: list[list[dict]] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def __call__(self, api_key: str) -> "FakeOpenAI":
        return self

    def _create(self, messages: list[dict], **_options) -> SimpleNamespace:
        self.requests.append(list(messages))
        content = json.dumps(self.answers[len(self.requests) - 1])
        message = SimpleNamespace(role="assistant", content=content)
        return SimpleNamespace(choices=[SimpleNamespace(index=0, message=message, finish_reason="stop")])


def _commodity_db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    seed_commodity_groups(db)
    db.commit()
    return db


def test_lines_above_the_grand_total_are_extracted_again_with_feedback(monkeypatch):
    fake = FakeOpenAI([FIRST_ANSWER, CORRECTED_ANSWER])
    monkeypatch.setattr(extraction, "OpenAI", fake)
    monkeypatch.setattr(settings, "openai_api_key", "test-key")

    response = extraction.extract_vendor_data(QUOTE_TEXT, _commodity_db())

    assert len(fake.requests) == 2
    assert "2,052.52" in fake.requests[1][-1]["content"]
    assert [line.total_price for line in response.data.order_lines] == [715.26, 622.0]


def test_a_consistent_answer_is_not_extracted_again(monkeypatch):
    fake = FakeOpenAI([CORRECTED_ANSWER])
    monkeypatch.setattr(extraction, "OpenAI", fake)
    monkeypatch.setattr(settings, "openai_api_key", "test-key")

    extraction.extract_vendor_data(QUOTE_TEXT, _commodity_db())

    assert len(fake.requests) == 1


def test_lines_flagged_as_alternative_are_dropped(monkeypatch):
    alternative = {"positionDescription": "Logo vertical (Alt.)", "unitPrice": 430.0, "amount": 1,
                   "unit": "pieces", "totalPrice": 430.0, "isAlternative": True}
    answer = dict(CORRECTED_ANSWER, orderLines=CORRECTED_ANSWER["orderLines"] + [alternative])
    monkeypatch.setattr(extraction, "OpenAI", FakeOpenAI([answer]))
    monkeypatch.setattr(settings, "openai_api_key", "test-key")

    response = extraction.extract_vendor_data(QUOTE_TEXT, _commodity_db())

    assert [line.total_price for line in response.data.order_lines] == [715.26, 622.0]


HOLLIS_TEXT = "Net total $1,880.00\nSales tax 8.625 % $162.15\nGrand total $2,042.15"


def _hollis(**changes) -> ExtractedVendorData:
    values = dict(
        buyer_name="Lio Technologies, Inc.",
        vendor_name="Hollis Greenscapes",
        order_lines=[OrderLineData(total_price=1880.00)],
        total_cost=2042.15,
    )
    return ExtractedVendorData(**(values | changes))


def test_feedback_when_the_buyer_is_missing():
    assert "buyerName" in review_feedback(_hollis(buyer_name=""), HOLLIS_TEXT)


def test_feedback_when_the_vendor_is_the_buyer():
    data = _hollis(vendor_name="Lio Technologies, Inc.")

    assert "buyerName" in review_feedback(data, HOLLIS_TEXT)


def test_feedback_when_the_total_is_not_printed_on_the_quote():
    assert "2,080.00" in review_feedback(_hollis(total_cost=2080.00), HOLLIS_TEXT)


def test_no_feedback_for_a_consistent_answer():
    assert review_feedback(_hollis(), HOLLIS_TEXT) is None


def test_a_total_printed_without_thousands_separator_is_accepted():
    assert review_feedback(_hollis(), "Grand total 2042.15") is None


def test_lines_summing_above_the_total_are_flagged():
    data = ExtractedVendorData(
        order_lines=[OrderLineData(total_price=1430.52), OrderLineData(total_price=622.00)],
        total_cost=1686.14,
    )

    assert lines_exceed_total(data)


def test_lines_below_the_total_are_not_flagged():
    data = ExtractedVendorData(
        order_lines=[OrderLineData(total_price=715.26), OrderLineData(total_price=622.00)],
        total_cost=1686.14,
    )

    assert not lines_exceed_total(data)


def test_null_fields_from_the_model_become_empty_values():
    data = ExtractedVendorData.model_validate(
        {
            "title": None,
            "vendorName": "Hartwell Industrial Tools, Inc.",
            "vatId": None,
            "department": None,
            "orderLines": [
                {
                    "positionDescription": "Grinding machine",
                    "unitPrice": None,
                    "amount": None,
                    "unit": None,
                    "totalPrice": 15000,
                }
            ],
            "totalCost": None,
            "commodityGroupId": None,
            "commodityGroupName": None,
        }
    )

    assert (data.title, data.vat_id, data.department, data.total_cost) == ("", "", "", 0)
    line = data.order_lines[0]
    assert (line.unit_price, line.amount, line.unit, line.total_price) == (0, 0, "", 15000)


def test_null_order_lines_become_an_empty_list():
    assert ExtractedVendorData.model_validate({"orderLines": None}).order_lines == []
