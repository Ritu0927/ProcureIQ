from procureiq.api import project_findings


def test_risk_and_event_distinction():
    # Synthetic classification examples.
    classify = project_findings.classify
    assert classify("Potential procurement delays may affect the schedule.", False) == "Anticipated risk"
    assert classify("The project experienced procurement delays.", False) == "Reported problem"
    assert classify("The team provided training on procurement.", False) == "Reported intervention"
    assert classify("The works contract was completed.", False) == "Documented outcome"
    assert classify("The works contract will be completed.", True) is None
    assert classify("The project experienced no procurement delays.", False) is None
