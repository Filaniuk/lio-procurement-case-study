import re

from app.models import Article

MIN_SHARED_WORDS = 3
ARTICLES_LIMIT = 5


def suggest_articles(articles: list[Article], description: str) -> list[Article]:
    """Best matching catalog articles: most shared words first, then cheapest."""
    words = _words(description)
    matches = []
    for article in articles:
        article_words = _words(article.description)
        shared = len(words.intersection(article_words))
        if len(article_words) <= MIN_SHARED_WORDS:
            is_match = _short_article_matches(shared, len(article_words))
        else:
            is_match = shared >= MIN_SHARED_WORDS
        if is_match or _starts_article_words(words, article_words):
            matches.append((-shared, article.unit_price, article))
    matches.sort(key=lambda match: match[:2])
    return [article for *_, article in matches[:ARTICLES_LIMIT]]


def _short_article_matches(shared: int, article_word_count: int) -> bool:
    """Short articles may miss one word."""
    return shared >= max(2, article_word_count - 1)


def _starts_article_words(words: set[str], article_words: set[str]) -> bool:
    """Every typed word starts an article word."""
    if not words:
        return False
    return all(any(article_word.startswith(word) for article_word in article_words) for word in words)


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))
