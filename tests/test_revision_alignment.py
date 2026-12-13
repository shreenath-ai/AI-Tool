import pytest

from writinglab.preservation import check


def categories(a, b):
    return {c["category"] for c in check(a, b)["changes"]}


@pytest.mark.parametrize("a, b, category", [
    ("Cold weather worsened symptoms.", "Symptoms worsened cold weather.", "possible_role_swap"),
    ("Fire causes smoke. We left.", "Smoke causes fire, and we left.", "possible_role_swap"),
    ("The cost increased and demand held.", "The cost fell. Demand held.", "direction"),
    ("Birds ate seeds. Light causes growth.", "Growth causes light. Birds ate seeds. We left.", "possible_role_swap"),
    ("In 2018 use 3 g and in 2021 use 5 g.", "In 2021 use 5 g and in 2018 use 3 g.", "quantity_order"),
    ("Patel published the work.", "Khan published the work.", "possible_name"),
    ("Group 2 may withdraw.", "Group 2 will withdraw.", "qualifiers"),
    ("Alice cannot attend. Bob can attend.", "Alice can attend. Bob is not able to attend.", "negations"),
    ("The dog cannot swim. The cat can swim.", "The dog can swim. The cat cannot swim.", "negations"),
    ("Samples were treated with zinc and dried.", "Samples were treated with copper. They dried.", "treatment"),
])
def test_changed_claims(a, b, category):
    assert category in categories(a, b)


@pytest.mark.parametrize("a, b", [
    ("Demand fell. Supply rose.", "Supply rose. Demand fell."),
    ("In 2015 we had 12 sites. In 2020 we had 16 sites.", "In 2020 we had 16 sites. In 2015 we had 12 sites."),
    ("Exercise improved sleep.", "Sleep improved with exercise."),
    ("We reviewed all in all 10 files.", "We reviewed 10 files overall."),
    ("Above all, the result matters.", "The result matters."),
    ("After all, it worked.", "It worked."),
    ("Every student signed.", "All students signed."),
])
def test_safe_edits(a, b):
    assert not categories(a, b)


def test_modal_and_name_are_not_months():
    assert "months" not in categories("Group 2 may withdraw.", "Group 2 will withdraw.")
    assert "months" not in categories("Ask May about the grant.", "Ask Claire about the grant.")
    assert "months" in categories("Due 12 May.", "Due 12 June.")


def test_year_only_reordering():
    assert categories("From 2012 to 2018.", "From 2018 to 2012.") == {"date_order"}
