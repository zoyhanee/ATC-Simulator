import pytest

from knowledge.navigation import BaseNavigation


def test_base_navigation_is_abstract() -> None:
    with pytest.raises(TypeError):
        BaseNavigation()