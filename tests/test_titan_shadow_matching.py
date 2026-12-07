from scripts.titan_workflow_readiness import matching


def test_public_matching_allowlist_and_legacy_behavior():
    good = dict(matched=2, future_valid=1, awaiting_awos=3,
                before_awos_archive=0, missing_awos_hour=1,
                invalid_or_unavailable_observation=1, no_awos_archive=0,
                total=8, elapsed=7)
    assert matching({'matching': {**good, 'private': 'never expose'}}) == good
    assert matching({}) is None
    assert matching({'matching': {**good, 'total': 9}}) is None
    assert matching({'matching': {**good, 'elapsed': 8}}) is None
    assert matching({'matching': {**good, 'future_valid': True}}) is None
    assert matching({'matching': {**good, 'matched': -1}}) is None
