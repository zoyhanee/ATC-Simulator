from uuid import uuid4

from commands.authority import ControlAuthority


def test_aircraft_is_not_controlled_by_default() -> None:
    aircraft_id = uuid4()

    authority = ControlAuthority(
        aircraft_ids=set(),
    )

    assert not authority.has_control(aircraft_id)


def test_grant_control() -> None:
    aircraft_id = uuid4()

    authority = ControlAuthority(
        aircraft_ids=set(),
    )

    authority.grant(aircraft_id)

    assert authority.has_control(aircraft_id)


def test_revoke_control() -> None:
    aircraft_id = uuid4()

    authority = ControlAuthority(
        aircraft_ids={aircraft_id},
    )

    authority.revoke(aircraft_id)

    assert not authority.has_control(aircraft_id)