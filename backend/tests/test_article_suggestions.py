from types import SimpleNamespace

from app.services.article_suggestions import suggest_articles
from tests.test_smoke import _auth, _signin, client


def _article(description: str, unit_price: float = 100) -> SimpleNamespace:
    return SimpleNamespace(description=description, unit_price=unit_price)


def test_the_article_sharing_most_words_comes_first():
    i5 = _article('Business laptop 14" i5 / 16 GB / 512 GB SSD')
    i7 = _article('Business laptop 14" i7 / 32 GB / 1 TB SSD')

    suggestions = suggest_articles([i5, i7], "Business laptop 14 in, i7, 32 GB, 1 TB SSD")

    assert suggestions == [i7, i5]


def test_three_shared_words_are_a_match():
    chair = _article("Office chair ergonomic mesh")

    assert suggest_articles([chair], "Ergonomic office chair") == [chair]


def test_fewer_than_three_shared_words_is_no_match():
    chair = _article("Office chair ergonomic mesh")

    assert suggest_articles([chair], "Ergonomic office desk") == []


def test_a_short_article_matches_when_all_its_words_appear():
    cyan = _article("Toner cartridge cyan")

    assert suggest_articles([cyan], "HP 207A cyan toner cartridge") == [cyan]


def test_a_short_article_may_miss_one_word():
    cyan = _article("Toner cartridge cyan")

    assert suggest_articles([cyan], "Cyan toner for HP printer") == [cyan]


def test_one_shared_word_never_matches_a_short_article():
    gloves = _article("Safety gloves")

    assert suggest_articles([gloves], "Safety goggles") == []


def test_typed_word_starts_match_while_typing():
    toner = _article("Toner cartridge cyan")

    assert suggest_articles([toner], "ton") == [toner]


def test_a_single_letter_matches():
    toner = _article("Toner cartridge cyan")

    assert suggest_articles([toner], "t") == [toner]


def test_every_typed_word_must_start_an_article_word():
    cyan = _article("Toner cartridge cyan")
    yellow = _article("Toner cartridge yellow")

    assert suggest_articles([cyan, yellow], "cyan ton") == [cyan]


def test_an_empty_description_has_no_suggestions():
    assert suggest_articles([_article("Toner cartridge cyan")], " ") == []


def test_the_cheaper_of_equal_matches_comes_first():
    expensive = _article("Toner cartridge cyan", 177)
    cheap = _article("Toner cartridge cyan", 95)

    assert suggest_articles([expensive, cheap], "Cyan toner cartridge") == [cheap, expensive]


def test_at_most_five_suggestions():
    articles = [_article("Toner cartridge cyan", price) for price in (90, 100, 110, 120, 130, 140)]

    assert len(suggest_articles(articles, "Toner cartridge cyan")) == 5


def test_suggestions_come_from_the_organization_catalog():
    token = _signin("requester@acme.com")

    r = client.post(
        "/articles/suggestions",
        json={"descriptions": ["Cyan toner cartridge", "Moss wall installation"]},
        headers=_auth(token),
    )

    assert r.status_code == 200
    toner, moss = r.json()["suggestions"]
    assert [a["description"] for a in toner] == ["Toner cartridge cyan"] * 5
    assert toner[0]["supplier_name"]
    assert moss == []


def test_an_organization_without_a_catalog_gets_no_suggestions():
    token = client.post(
        "/auth/signup", json={"email": "admin@no-catalog.example", "password": "secret123"}
    ).json()["access_token"]
    client.post("/organizations", json={"name": "No catalog", "slug": "no-catalog"}, headers=_auth(token))

    r = client.post(
        "/articles/suggestions", json={"descriptions": ["Cyan toner cartridge"]}, headers=_auth(token)
    )

    assert r.json()["suggestions"] == [[]]


def test_more_than_100_descriptions_are_rejected():
    token = _signin("requester@acme.com")

    r = client.post(
        "/articles/suggestions", json={"descriptions": ["toner"] * 101}, headers=_auth(token)
    )

    assert r.status_code == 422
