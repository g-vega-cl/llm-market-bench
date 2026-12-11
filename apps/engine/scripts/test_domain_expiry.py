"""The domain watch must not report a bootstrap outage as a dead domain.

Hermetic: every fetch is a fake. No network, no sleeps.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from scripts import domain_expiry as dx


def _rdap(expiry: str | None = "2027-02-25T21:53:46Z"):
    events = [{"eventAction": "registration", "eventDate": "2026-02-25T21:53:46Z"}]
    if expiry:
        events.append({"eventAction": "expiration", "eventDate": expiry})
    return {"events": events, "ldhName": "clvg.uk"}


class Fetch:
    """Records the URLs asked for and answers per URL, like the two-hop RDAP lookup."""

    def __init__(self, answers: dict[str, object]):
        self.answers = answers
        self.urls: list[str] = []

    def __call__(self, url, **_kw):
        self.urls.append(url)
        answer = self.answers.get(url)
        if isinstance(answer, Exception):
            raise answer
        if answer is None:
            raise ConnectionError("no route")
        return SimpleNamespace(json=lambda: answer, raise_for_status=lambda: None)


def test_the_bootstrap_answer_is_used_when_it_has_an_expiry():
    fetch = Fetch({dx.BOOTSTRAP.format(domain="clvg.uk"): _rdap()})

    assert dx.expiry_of("clvg.uk", get=fetch) == "2027-02-25"
    assert len(fetch.urls) == 1


def test_a_bootstrap_outage_falls_back_to_the_registry():
    domain = "clvg.uk"
    fetch = Fetch(
        {
            dx.BOOTSTRAP.format(domain=domain): ConnectionError("rdap.org is down"),
            dx.REGISTRY["uk"].format(domain=domain): _rdap(),
        }
    )

    assert dx.expiry_of(domain, get=fetch) == "2027-02-25"
    assert fetch.urls == [dx.BOOTSTRAP.format(domain=domain), dx.REGISTRY["uk"].format(domain=domain)]


def test_a_bootstrap_answer_without_an_expiration_also_falls_back():
    """Nominet publishes `expiration`; a partial document is not an answer."""
    domain = "benchify.dev"
    fetch = Fetch(
        {
            dx.BOOTSTRAP.format(domain=domain): _rdap(expiry=None),
            dx.REGISTRY["dev"].format(domain=domain): _rdap("2027-06-01T00:00:00Z"),
        }
    )

    assert dx.expiry_of(domain, get=fetch) == "2027-06-01"


def test_both_hops_down_is_unknown_not_failed(capsys):
    domain = "clvg.uk"
    fetch = Fetch({})

    code = dx.main(domains=[domain], get=fetch, today=date(2026, 12, 11))

    out = capsys.readouterr().out
    assert code == 0
    assert "UNKNOWN" in out
    assert "FAILED" not in out


def test_a_domain_inside_the_threshold_is_reported(capsys):
    code = dx.main(
        domains=["clvg.uk"],
        get=Fetch({dx.BOOTSTRAP.format(domain="clvg.uk"): _rdap("2026-12-15T00:00:00Z")}),
        today=date(2026, 12, 11),
    )

    out = capsys.readouterr().out
    assert code == 0
    assert "clvg.uk expires 2026-12-15 (4 days)" in out


def test_a_far_away_expiry_prints_nothing(capsys):
    dx.main(
        domains=["clvg.uk"],
        get=Fetch({dx.BOOTSTRAP.format(domain="clvg.uk"): _rdap()}),
        today=date(2026, 12, 11),
    )

    assert capsys.readouterr().out == ""


def test_the_threshold_line_names_the_days_left(capsys):
    dx.main(
        domains=["clvg.uk"],
        get=Fetch({dx.BOOTSTRAP.format(domain="clvg.uk"): _rdap("2026-12-14T00:00:00Z")}),
        today=date(2026, 12, 11),
        threshold_days=7,
    )

    assert "expires 2026-12-14 (3 days)" in capsys.readouterr().out


def test_an_unknown_tld_has_no_registry_fallback():
    assert dx.registry_url("example.test") is None
    assert dx.registry_url("clvg.uk") == dx.REGISTRY["uk"].format(domain="clvg.uk")


def test_every_registry_endpoint_is_the_one_the_bootstrap_publishes():
    """A guessed fallback URL is worse than none: it turns one outage into two."""
    assert dx.registry_url("clvg.uk") == "https://rdap.nominet.uk/uk/domain/clvg.uk"
    assert dx.registry_url("benchify.dev") == "https://pubapi.registry.google/rdap/domain/benchify.dev"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2027-02-25T21:53:46Z", "2027-02-25"),
        ("2027-02-25T21:53:46.136528Z", "2027-02-25"),
        ("2027-02-25", "2027-02-25"),
    ],
)
def test_the_expiration_is_a_plain_date(raw, expected):
    assert dx.expiration_date({"events": [{"eventAction": "expiration", "eventDate": raw}]}) == expected
