from importlib import metadata
from typing import Literal, TypedDict

from .cookies import Cookies
from .headers import Headers
from .impit import (
    USE_CLIENT_DEFAULT,
    AsyncClient,
    Client,
    CloseError,
    ConnectError,
    ConnectTimeout,
    CookieConflict,
    DecodingError,
    HTTPError,
    HTTPStatusError,
    InvalidURL,
    LocalProtocolError,
    NetworkError,
    PoolTimeout,
    ProtocolError,
    ProxyError,
    ReadError,
    ReadTimeout,
    RemoteProtocolError,
    RequestError,
    RequestNotRead,
    Response,
    ResponseNotRead,
    StreamClosed,
    StreamConsumed,
    StreamError,
    TimeoutException,
    TooManyRedirects,
    TransportError,
    UnsupportedProtocol,
    WriteError,
    WriteTimeout,
    delete,
    get,
    head,
    list_browsers,
    options,
    patch,
    post,
    put,
    stream,
    trace,
)

__version__ = metadata.version('impit')

__all__ = [
    'USE_CLIENT_DEFAULT',
    'AsyncClient',
    'Browser',
    'BrowserInfo',
    'Client',
    'CloseError',
    'ConnectError',
    'ConnectTimeout',
    'CookieConflict',
    'Cookies',
    'DecodingError',
    'HTTPError',
    'HTTPStatusError',
    'Headers',
    'InvalidURL',
    'LocalProtocolError',
    'NetworkError',
    'PoolTimeout',
    'ProtocolError',
    'ProxyError',
    'ReadError',
    'ReadTimeout',
    'RemoteProtocolError',
    'RequestError',
    'RequestNotRead',
    'Response',
    'ResponseNotRead',
    'StreamClosed',
    'StreamConsumed',
    'StreamError',
    'TimeoutException',
    'TooManyRedirects',
    'TransportError',
    'UnsupportedProtocol',
    'WriteError',
    'WriteTimeout',
    'delete',
    'get',
    'head',
    'list_browsers',
    'options',
    'patch',
    'post',
    'put',
    'stream',
    'trace',
]


# The names from `list_browsers()` and the aliases 'chrome', 'firefox' and 'okhttp'.
#
# chrome100 to chrome116, chrome125, firefox128 and the okhttp profiles don't offer post-quantum key exchange.
# Use them only if you need to emulate these legacy clients.
Browser = Literal[
    'chrome',
    'chrome100',
    'chrome101',
    'chrome104',
    'chrome107',
    'chrome110',
    'chrome116',
    'chrome124',
    'chrome125',
    'chrome131',
    'chrome133',
    'chrome136',
    'chrome142',
    'chrome151',
    'chrome155',
    'chrome156',
    'chrome157',
    'firefox',
    'firefox128',
    'firefox133',
    'firefox135',
    'firefox144',
    'firefox158',
    'okhttp',
    'okhttp3',
    'okhttp4',
    'okhttp5',
    'ios18',
]


class BrowserInfo(TypedDict):
    """A browser that `impit` can impersonate, as listed by `list_browsers()`."""

    name: Browser
    """The value to pass as `browser`, e.g. `'chrome142'`."""

    browser: str
    """The browser or HTTP client: `'Chrome'`, `'Firefox'`, `'Safari'` or `'OkHttp'`."""

    version: str
    """Its major version, e.g. `'142'`; Safari's also has the minor version, e.g. `'26.5'`."""

    os: str
    """The operating system it impersonates: `'Windows'`, `'macOS'`, `'Linux'`, `'iOS'` or `'Android'`."""
