from typing import get_args

import pytest

from impit import Browser, Client, list_browsers

ALIASES = {'chrome', 'firefox', 'okhttp'}


def test_browser_literal_matches_list_browsers() -> None:
    names = [info['name'] for info in list_browsers()]
    assert len(names) == len(set(names))
    assert set(get_args(Browser)) == set(names) | ALIASES


def test_list_browsers_describes_each_browser() -> None:
    for info in list_browsers():
        assert set(info) == {'name', 'browser', 'version', 'os'}
        assert info['browser'] in {'Chrome', 'Firefox', 'Safari', 'OkHttp'}
        assert info['os'] in {'Windows', 'macOS', 'Linux', 'iOS', 'Android'}
        assert info['version']


@pytest.mark.parametrize('browser', get_args(Browser))
def test_every_browser_is_accepted(browser: Browser) -> None:
    Client(browser=browser)


def test_unknown_browser_raises_value_error() -> None:
    with pytest.raises(ValueError, match='Unsupported browser: chrome_142'):
        Client(browser='chrome_142')  # type: ignore[arg-type]
