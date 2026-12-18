"""Prevent API-token controls from turning editorial actions into login forms."""
from html.parser import HTMLParser
from pathlib import Path


class Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def test_editorial_controls_have_no_login_or_implicit_submit_fields():
    markup = (Path(__file__).parents[1] / "mini_app/index.html").read_text()
    parser = Controls()
    parser.feed(markup)
    assert not any(tag == "form" for tag, _ in parser.tags)
    for tag, attrs in parser.tags:
        if tag == "button":
            assert attrs.get("type") == "button", attrs
        if tag in ("input", "textarea", "select"):
            assert attrs.get("type") != "password", attrs
            assert attrs.get("autocomplete") == "off", attrs
            assert "data-1p-ignore" in attrs, attrs
            assert attrs.get("data-lpignore") == "true", attrs
    tokens = [attrs for _, attrs in parser.tags if attrs.get("id") in ("keyInput", "patInput")]
    assert len(tokens) == 2
    assert all("token-input" in attrs.get("class", "") for attrs in tokens)
    assert "-webkit-text-security: disc" in markup


def test_saved_credentials_are_not_repopulated_in_dom():
    markup = (Path(__file__).parents[1] / "mini_app/index.html").read_text()
    assert ".value = getKey()" not in markup
    assert ".value = getPat()" not in markup
