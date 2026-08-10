from scoring.score_policy import ScorePolicy


def test_score_policy_has_default_conflict_penalty() -> None:
    policy = ScorePolicy()

    assert policy.conflict_penalty == 10.0


def test_score_policy_can_customize_conflict_penalty() -> None:
    policy = ScorePolicy(
        conflict_penalty=25.0,
    )

    assert policy.conflict_penalty == 25.0


def test_score_policy_is_immutable() -> None:
    policy = ScorePolicy()

    try:
        policy.conflict_penalty = 20.0
    except AttributeError:
        pass
    else:
        raise AssertionError("ScorePolicy must be immutable")