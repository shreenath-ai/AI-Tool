"""Additional revision checks beyond the shared, synthetic development examples."""
import pytest

from writinglab.preservation import check


@pytest.mark.parametrize("before, after, category", [
    ("Fees stem from delays.", "Delays stem from fees.", "possible_role_swap"),
    ("Proceed if the plate is dry.", "Proceed if the plate is wet.", "conditions"),
    ("Traffic causes noise.", "Noise causes traffic.", "possible_role_swap"),
    ("Practice leads to fluency.", "Practice results from fluency.", "possible_role_swap"),
    ("Group X received saline while group Y received water.",
     "Group Y received saline while group X received water.", "possible_role_swap"),
    ("The cost rose in June.", "The cost fell in June.", "direction"),
    ("A permit is valid unless withdrawn.", "A permit is valid.", "conditions"),
    ("The study included some adults.", "The study included all adults.", "scope"),
    ("We tested in May.", "We tested in July.", "months"),
    ("From 2012 to 2016.", "From 2016 to 2012.", "date_order"),
    ("Mix 10 g salt and 20 g sugar.", "Mix 20 g salt and 10 g sugar.", "quantity_order"),
    ("Samples were exposed to nitrogen.", "Samples were exposed to oxygen.", "treatment"),
    ("Data came from Dublin.", "Data came from Oslo.", "possible_name"),
    ("Patel published the work.", "Khan published the work.", "possible_name"),
    ("This approach suits Patel.", "This approach suits Khan.", "possible_name"),
    ("Group A received the drug.", "Group B received the drug.", "possible_label"),
    ("Patients in arm C improved.", "Patients in arm D improved.", "possible_label"),
])
def test_specific_review_reason(before, after, category):
    changes = check(before, after)["changes"]
    warning = next(c for c in changes if c["category"] == category)
    if warning["action"] == "review":
        assert warning["original"] and warning["revised"] and warning["value"]


@pytest.mark.parametrize("before, after", [
    ("Rain caused flooding.", "Flooding was caused by rain."),
    ("Noise results from traffic.", "Traffic causes noise."),
    ("The device cannot connect.", "The device is not able to connect."),
    ("In May, we checked all pumps.", "We checked all pumps in May."),
    ("Two teams worked together.", "We saw two teams working together."),
    ("After testing, we left.", "We left after testing."),
    ("However, the sample was small.", "Moreover, the sample was small."),
    ("This study used surveys.", "Our study used surveys."),
    ("The pumps failed. Then the team left.", "The pumps failed. Next the team left."),
])
def test_equivalent_forms(before, after):
    result = check(before, after)
    assert result["changes"] == []
    assert result["needs_review"] and not result["automatic_acceptance_allowed"]


def test_context_and_protected_text_are_independent():
    result = check("Results may vary in May.", "Results vary in May.", ["may"])
    assert {c["category"] for c in result["changes"]} == {"qualifiers", "protected_text"}


def test_warning_includes_only_affected_sentence():
    changes = check("We measured both. Fire causes smoke.",
                    "We measured both. Smoke causes fire.")["changes"]
    assert changes[0]["original"] == "Fire causes smoke."
    assert changes[0]["revised"] == "Smoke causes fire."
