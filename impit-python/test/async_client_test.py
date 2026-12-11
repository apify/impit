import asyncio
import gzip
import json
import socket
import threading
import time
import zlib
from collections.abc import AsyncIterator, Callable
from http.cookiejar import Cookie, CookieJar, MozillaCookieJar
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import pytest

from impit import (
    AsyncClient,
    Browser,
    Cookies,
    HTTPError,
    RemoteProtocolError,
    StreamClosed,
    StreamConsumed,
    TooManyRedirects,
)

from .httpbin import get_httpbin_url
from .servers import compressed_server, echoing_server, set_cookie_server
from .setup_proxy import start_proxy_server


def thread_server(port_holder: list[int]) -> None:
    server = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)  # allow IPv4/IPv6 in Windows
    server.bind(('::', 0))
    port_holder[0] = server.getsockname()[1]
    server.listen(1)

    conn, addr = server.accept()
    conn.recv(1024)
    client_ip, *_ = addr
    response = f'HTTP/1.1 200 OK\r\nContent-Length: {len(client_ip)}\r\n\r\n{client_ip}'.encode()
    conn.send(response)
    conn.close()
    server.close()


def truncating_server(port_holder: list[int]) -> None:
    """Announce a `Content-Length` larger than the body actually sent, then close the socket mid-body."""
    server = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
    server.bind(('::', 0))
    port_holder[0] = server.getsockname()[1]
    server.listen(1)

    conn, _ = server.accept()
    conn.recv(1024)
    conn.send(b'HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n0123456789')
    conn.close()
    server.close()


def header_encoding_server(port_holder: list[int]) -> None:
    """Send a response carrying a UTF-8 header value on the wire."""
    server = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
    server.bind(('::', 0))
    port_holder[0] = server.getsockname()[1]
    server.listen(1)

    conn, _ = server.accept()
    conn.recv(1024)
    body = b'ok'
    response = b''.join(
        [
            b'HTTP/1.1 200 OK\r\n',
            b'Content-Type: text/plain\r\n',
            b'X-Utf8: ',
            'attachment; filename="naïve.pdf"'.encode(),
            b'\r\n',
            b'Content-Length: ',
            str(len(body)).encode(),
            b'\r\n\r\n',
            body,
        ]
    )
    conn.send(response)
    conn.close()
    server.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('browser', 'ja4'),
    [
        ('chrome', 't13d1516h2_8daaf6152771_02713d6af862'),
        ('firefox', 't13d1715h2_5b57614c22b0_5c2c66f702b0'),
    ],
)
async def test_ja4_fingerprint(browser: Literal['chrome', 'firefox'] | None, ja4: str) -> None:
    impit = AsyncClient(browser=browser)
    response = await impit.get('https://headers.superuser.one/')
    assert response.status_code == 200
    found = False
    for line in response.text.split('\n'):
        if line.startswith('cf-ja4 => '):
            found = True
            assert line == f'cf-ja4 => {ja4}'
            break
    assert found, "Expected 'cf-ja4' header line not found in response"


@pytest.mark.parametrize(
    ('browser'),
    [
        'chrome',
        'firefox',
        None,
    ],
)
class TestBasicRequests:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ('protocol'),
        ['http://', 'https://'],
    )
    async def test_basic_requests(self, protocol: str, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        resp = await impit.get(f'{protocol}apify.com')
        assert resp.status_code == 200 if protocol == 'https://' else resp.status_code == 301

    @pytest.mark.asyncio
    async def test_context_manager(self, browser: Browser) -> None:
        async with AsyncClient(browser=browser) as impit:
            resp = await impit.get(get_httpbin_url('/get'))
            assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_boringssl_based_server(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        response = await impit.get('https://www.google.com')
        assert response.status_code == 200
        assert response.text

    @pytest.mark.asyncio
    async def test_headers_work(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        response = await impit.get(get_httpbin_url('/headers'), headers={'Impit-Test': 'foo'})
        assert response.status_code == 200
        assert json.loads(response.text)['headers']['Impit-Test'] == 'foo'

    @pytest.mark.asyncio
    async def test_client_wide_headers_work(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser, headers={'Impit-Test': 'foo'})

        response = await impit.get(get_httpbin_url('/headers'))
        assert response.status_code == 200
        assert json.loads(response.text)['headers']['Impit-Test'] == 'foo'

    @pytest.mark.asyncio
    async def test_request_headers_over_client_headers(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser, headers={'Auth': '123', 'Exception': 'nope'})

        response = await impit.get(get_httpbin_url('/headers'), headers={'Exception': 'yes'})
        assert response.status_code == 200
        assert json.loads(response.text)['headers']['Auth'] == '123'
        assert json.loads(response.text)['headers']['Exception'] == 'yes'

    @pytest.mark.asyncio
    async def test_cookies_nonstandard(self, browser: Browser) -> None:
        cookies_jar = CookieJar()

        impit = AsyncClient(browser=browser, cookie_jar=cookies_jar, follow_redirects=True)

        await impit.get(get_httpbin_url('/cookies/set', query={'set-by-server': '321'}))

        for cookie in cookies_jar:
            assert cookie.has_nonstandard_attr('HttpOnly') is not None

    async def test_complex_cookies(self, browser: Browser) -> None:
        cookies_jar = CookieJar()

        impit = AsyncClient(browser=browser, cookie_jar=cookies_jar, follow_redirects=True)

        url = get_httpbin_url(
            '/response-headers',
            query={
                'set-cookie': [
                    'basic=1; Path=/; HttpOnly; SameSite=Lax',
                    'withpath=2; Path=/html; SameSite=None',
                    'strict=3; Path=/; SameSite=Strict',
                    'secure=4; Path=/; HttpOnly; Secure; SameSite=Strict',
                    'short=5; Path=/;',
                    'domain=6; Path=/; Domain=.httpbin.apify.actor;',
                ]
            },
        )

        await impit.get(url)

        assert len(cookies_jar) == 6
        for cookie in cookies_jar:
            if cookie.name == 'basic':
                assert cookie.value == '1'
                assert cookie.secure is False
                assert cookie.has_nonstandard_attr('HttpOnly') is True
                assert cookie.get_nonstandard_attr('SameSite') == 'Lax'
            elif cookie.name == 'withpath':
                assert cookie.value == '2'
                assert cookie.secure is False
                assert cookie.get_nonstandard_attr('SameSite') == 'None'
                assert cookie.has_nonstandard_attr('HttpOnly') is False
                assert cookie.path == '/html'
            elif cookie.name == 'strict':
                assert cookie.value == '3'
                assert cookie.secure is False
                assert cookie.has_nonstandard_attr('HttpOnly') is False
                assert cookie.get_nonstandard_attr('SameSite') == 'Strict'
            elif cookie.name == 'secure':
                assert cookie.value == '4'
                assert cookie.secure is True
                assert cookie.has_nonstandard_attr('HttpOnly') is True
                assert cookie.get_nonstandard_attr('SameSite') == 'Strict'
            elif cookie.name == 'short':
                assert cookie.value == '5'
                assert cookie.secure is False
                assert cookie.has_nonstandard_attr('SameSite') is False
            elif cookie.name == 'domain':
                assert cookie.value == '6'
                assert cookie.secure is False
                # Stored with a leading dot, like `http.cookiejar` does for a cookie with a `Domain`.
                assert cookie.domain == '.httpbin.apify.actor'

    @pytest.mark.asyncio
    async def test_cookie_for_another_domain_is_not_stored(self, browser: Browser) -> None:
        cookies_jar = CookieJar()

        impit = AsyncClient(browser=browser, cookie_jar=cookies_jar, follow_redirects=True)

        url = get_httpbin_url(
            '/response-headers',
            query={
                'set-cookie': [
                    'own=1; Path=/',
                    'parent=2; Path=/; Domain=apify.actor',
                    'other=3; Path=/; Domain=example.com',
                    'empty=4; Path=/; Domain=.',
                    'dots=5; Path=/; Domain=..',
                    'suffix=6; Path=/; Domain=actor',
                ]
            },
        )

        response = await impit.get(url)
        assert response.status_code == 200

        assert {'own', 'parent', 'empty'} == {cookie.name for cookie in cookies_jar}
        assert {'parent'} == {cookie.name for cookie in cookies_jar if cookie.domain_specified}

    @pytest.mark.asyncio
    async def test_cookie_for_public_suffix_is_not_stored(self, browser: Browser) -> None:
        cookies_jar = CookieJar()

        set_cookies = [
            'own=1; Path=/',
            'site=2; Path=/; Domain=example.co.uk',
            'suffix=3; Path=/; Domain=co.uk',
            'private=4; Path=/; Domain=github.io',
        ]
        with set_cookie_server(set_cookies) as port:
            impit = AsyncClient(browser=browser, cookie_jar=cookies_jar, proxy=f'http://127.0.0.1:{port}')

            for url in ['http://shop.example.co.uk/', 'http://attacker.github.io/', 'http://github.io/']:
                response = await impit.get(url)
                assert response.status_code == 200

        # `github.io` itself may set a cookie for its own name, which then stays host-only.
        assert {'own', 'site', 'private'} == {cookie.name for cookie in cookies_jar}
        assert {'site'} == {cookie.name for cookie in cookies_jar if cookie.domain_specified}
        assert {'github.io'} == {cookie.domain for cookie in cookies_jar if cookie.name == 'private'}

    @pytest.mark.asyncio
    async def test_domain_cookie_survives_a_file_cookie_jar(self, browser: Browser, tmp_path: Path) -> None:
        cookies_jar = MozillaCookieJar(tmp_path / 'cookies.txt')

        with set_cookie_server(['own=1; Path=/', 'site=2; Path=/; Domain=example.co.uk']) as port:
            impit = AsyncClient(browser=browser, cookie_jar=cookies_jar, proxy=f'http://127.0.0.1:{port}')
            response = await impit.get('http://shop.example.co.uk/')
            assert response.status_code == 200

        cookies_jar.save(ignore_discard=True)
        loaded_jar = MozillaCookieJar(tmp_path / 'cookies.txt')
        loaded_jar.load(ignore_discard=True)

        assert {'own', 'site'} == {cookie.name for cookie in loaded_jar}
        assert {'site'} == {cookie.name for cookie in loaded_jar if cookie.domain_specified}

    @pytest.mark.asyncio
    async def test_host_only_cookie_is_not_sent_to_subdomains(self, browser: Browser) -> None:
        cookies_jar = CookieJar()
        for name, domain_specified in [('host_only', False), ('domain', True)]:
            cookies_jar.set_cookie(
                Cookie(
                    version=0,
                    name=name,
                    value='1',
                    port=None,
                    port_specified=False,
                    domain='apify.actor',
                    domain_specified=domain_specified,
                    domain_initial_dot=False,
                    path='/',
                    path_specified=True,
                    secure=False,
                    expires=None,
                    discard=True,
                    comment=None,
                    comment_url=None,
                    rest={},
                )
            )

        impit = AsyncClient(browser=browser, cookie_jar=cookies_jar)

        response = await impit.get(get_httpbin_url('/cookies'))
        assert response.json()['cookies'] == {'domain': '1'}

    @pytest.mark.asyncio
    async def test_cookie_path_matches_whole_segments(self, browser: Browser) -> None:
        cookies_jar = CookieJar()
        host = urlparse(get_httpbin_url('/')).hostname or ''
        for name, path in [('root', '/'), ('exact', '/cookies'), ('partial', '/cook'), ('other', '/cookies/set')]:
            cookies_jar.set_cookie(
                Cookie(
                    version=0,
                    name=name,
                    value='1',
                    port=None,
                    port_specified=False,
                    domain=host,
                    domain_specified=False,
                    domain_initial_dot=False,
                    path=path,
                    path_specified=True,
                    secure=False,
                    expires=None,
                    discard=True,
                    comment=None,
                    comment_url=None,
                    rest={},
                )
            )

        impit = AsyncClient(browser=browser, cookie_jar=cookies_jar)

        response = await impit.get(get_httpbin_url('/cookies'))
        assert response.json()['cookies'] == {'root': '1', 'exact': '1'}

    @pytest.mark.asyncio
    async def test_cookie_storage_rules(self, browser: Browser) -> None:
        cookies_jar = CookieJar()

        impit = AsyncClient(browser=browser, cookie_jar=cookies_jar)

        url = get_httpbin_url(
            '/response-headers',
            query={
                'set-cookie': [
                    'plain=1; Path=/',
                    'malformed',
                    '__Secure-plain=1; Path=/',
                    '__Secure-ok=1; Path=/; Secure',
                    '__Host-ok=1; Path=/; Secure',
                    '__Host-domain=1; Path=/; Secure; Domain=httpbin.apify.actor',
                    '__Host-path=1; Path=/cookies; Secure',
                ]
            },
        )

        response = await impit.get(url)
        assert response.status_code == 200

        assert {'plain', '__Secure-ok', '__Host-ok'} == {cookie.name for cookie in cookies_jar}

    @pytest.mark.asyncio
    async def test_cookie_max_age(self, browser: Browser) -> None:
        cookies_jar = CookieJar()

        impit = AsyncClient(browser=browser, cookie_jar=cookies_jar)

        url = get_httpbin_url(
            '/response-headers', query={'set-cookie': ['kept=1; Path=/; Max-Age=3600', 'removed=1; Path=/']}
        )
        response = await impit.get(url)
        assert response.status_code == 200

        cookies = {cookie.name: cookie for cookie in cookies_jar}
        assert {'kept', 'removed'} == set(cookies)
        assert cookies['kept'].expires is not None
        assert 3500 < cookies['kept'].expires - time.time() <= 3600

        url = get_httpbin_url('/response-headers', query={'set-cookie': ['removed=; Path=/; Max-Age=0']})
        response = await impit.get(url)
        assert response.status_code == 200

        assert {'kept'} == {cookie.name for cookie in cookies_jar}

    @pytest.mark.asyncio
    async def test_secure_cookie_needs_secure_origin(self, browser: Browser) -> None:
        cookies_jar = CookieJar()
        cookies_jar.set_cookie(
            Cookie(
                version=0,
                name='session',
                value='secret',
                port=None,
                port_specified=False,
                domain='insecure.test',
                domain_specified=False,
                domain_initial_dot=False,
                path='/',
                path_specified=True,
                secure=True,
                expires=None,
                discard=True,
                comment=None,
                comment_url=None,
                rest={},
            )
        )

        set_cookies = [
            'plain=1; Path=/',
            'secure=1; Path=/; Secure',
            'session=replaced; Path=/',
            'session=no-path',
            'session=deeper; Path=/account',
            'session=parent; Path=/; Domain=insecure.test',
        ]
        with set_cookie_server(set_cookies) as port:
            impit = AsyncClient(browser=browser, cookie_jar=cookies_jar, proxy=f'http://127.0.0.1:{port}')

            response = await impit.get('http://insecure.test/')
            assert response.status_code == 200

        assert sorted((cookie.name, cookie.value) for cookie in cookies_jar) == [('plain', '1'), ('session', 'secret')]

    @pytest.mark.asyncio
    async def test_rejected_cookie_is_skipped_not_crashing(self, browser: Browser) -> None:
        """Cookies rejected by the cookie jar are skipped instead of aborting the process."""

        class RejectingCookieJar(CookieJar):
            def set_cookie(self, cookie: Cookie) -> None:
                if cookie.name == 'bad':
                    raise ValueError('simulate parsing error')
                super().set_cookie(cookie)

        cookies_jar = RejectingCookieJar()

        impit = AsyncClient(browser=browser, cookie_jar=cookies_jar, follow_redirects=True)

        url = get_httpbin_url(
            '/response-headers',
            query={
                'set-cookie': [
                    'bad=1; Path=/',
                    'good=2; Path=/',
                ]
            },
        )

        response = await impit.get(url)
        assert response.status_code == 200

        assert {'good'} == {cookie.name for cookie in cookies_jar}

    @pytest.mark.asyncio
    async def test_cookie_jar_works(self, browser: Browser) -> None:
        cookies = Cookies({'preset-cookie': '123'})

        impit = AsyncClient(
            browser=browser,
            cookie_jar=cookies.jar,
        )

        response = json.loads(
            (
                await impit.get(
                    get_httpbin_url('/cookies'),
                )
            ).text
        )

        assert response['cookies'] == {'preset-cookie': '123'}

        await impit.get(
            get_httpbin_url('/cookies/set', query={'set-by-server': '321'}),
        )

        response = json.loads(
            (
                await impit.get(
                    get_httpbin_url('/cookies'),
                )
            ).text
        )

        assert response['cookies'] == {
            'preset-cookie': '123',
            'set-by-server': '321',
        }

        assert len(cookies.jar) == 2

    @pytest.mark.asyncio
    async def test_cookies_param_works(self, browser: Browser) -> None:
        cookies = Cookies({'preset-cookie': '123'})

        impit = AsyncClient(
            browser=browser,
            cookies=cookies,
        )

        response = json.loads(
            (
                await impit.get(
                    get_httpbin_url('/cookies'),
                )
            ).text
        )

        assert response['cookies'] == {'preset-cookie': '123'}

        await impit.get(
            get_httpbin_url('/cookies/set', query={'set-by-server': '321'}),
        )

        response = json.loads(
            (
                await impit.get(
                    get_httpbin_url('/cookies'),
                )
            ).text
        )

        assert response['cookies'] == {
            'preset-cookie': '123',
            'set-by-server': '321',
        }

        assert len(cookies) == 2
        assert cookies.get('preset-cookie') == '123'
        assert cookies.get('set-by-server') == '321'

    @pytest.mark.asyncio
    async def test_client_headers_override_impersonation_headers(self, browser: Browser) -> None:
        if browser is None:
            pytest.skip('No browser impersonation')

        impit = AsyncClient(browser=browser, headers={'user-agent': 'custom-client-ua'})

        response = await impit.get(get_httpbin_url('/headers'))
        assert response.status_code == 200
        assert json.loads(response.text)['headers']['User-Agent'] == 'custom-client-ua'

    @pytest.mark.asyncio
    async def test_request_headers_override_all_case_insensitive(self, browser: Browser) -> None:
        if browser is None:
            pytest.skip('No browser impersonation')

        impit = AsyncClient(browser=browser, headers={'User-Agent': 'client-ua'})

        response = await impit.get(get_httpbin_url('/headers'), headers={'user-agent': 'request-ua'})
        assert response.status_code == 200
        assert json.loads(response.text)['headers']['User-Agent'] == 'request-ua'

    @pytest.mark.asyncio
    async def test_impersonation_headers_present_without_overrides(self, browser: Browser) -> None:
        if browser is None:
            pytest.skip('No browser impersonation')

        impit = AsyncClient(browser=browser)

        response = await impit.get(get_httpbin_url('/headers'))
        assert response.status_code == 200
        ua = json.loads(response.text)['headers']['User-Agent']
        if browser == 'chrome':
            assert 'Chrome' in ua
        elif browser == 'firefox':
            assert 'Firefox' in ua

    @pytest.mark.asyncio
    async def test_overwriting_headers_work(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        response = await impit.get(get_httpbin_url('/headers'), headers={'User-Agent': 'this is impit!'})
        assert response.status_code == 200
        assert json.loads(response.text)['headers']['User-Agent'] == 'this is impit!'

    @pytest.mark.asyncio
    async def test_removing_impersonated_headers_with_empty_string(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        response = await impit.get(get_httpbin_url('/headers'), headers={'Sec-Fetch-User': ''})
        assert response.status_code == 200
        assert 'Sec-Fetch-User' not in json.loads(response.text)['headers']

    @pytest.mark.skip(reason='Flaky under the CI environment')
    @pytest.mark.asyncio
    async def test_http3_works(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser, http3=True)

        response = await impit.get('https://curl.se', force_http3=True)
        assert response.status_code == 200
        assert 'curl' in response.text
        assert response.http_version == 'HTTP/3'

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ('method'),
        ['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS'],
    )
    async def test_methods_work(self, browser: Browser, method: str) -> None:
        impit = AsyncClient(browser=browser)

        m = getattr(impit, method.lower())

        await m(get_httpbin_url('/anything'))

    @pytest.mark.asyncio
    async def test_proxy(self, browser: Browser) -> None:
        stop_proxy = start_proxy_server(3002)
        impit = AsyncClient(browser=browser, proxy='http://127.0.0.1:3002')
        target_url = 'https://crawlee.dev/'

        resp = await impit.get(target_url)
        assert resp.status_code == 200
        assert 'Crawlee' in resp.text

        stop_proxy()

    @pytest.mark.asyncio
    async def test_default_no_redirect(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        target_url = 'https://crawlee.dev/'
        redirect_url = get_httpbin_url('/redirect-to', query={'url': target_url})

        response = await impit.get(redirect_url)

        assert response.status_code == 302
        assert response.is_redirect

        assert response.url == redirect_url
        assert response.headers.get('location') == target_url

    @pytest.mark.asyncio
    async def test_follow_redirects(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser, follow_redirects=True)

        target_url = 'https://crawlee.dev/'
        redirect_url = get_httpbin_url('/redirect-to', query={'url': target_url})

        response = await impit.get(redirect_url)

        assert response.status_code == 200
        assert not response.is_redirect

        assert response.url == target_url

    @pytest.mark.asyncio
    async def test_limit_redirects(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser, follow_redirects=True, max_redirects=1)

        redirect_url = get_httpbin_url('/absolute-redirect/3')

        with pytest.raises(TooManyRedirects):
            await impit.get(redirect_url)

    @pytest.mark.asyncio
    async def test_per_request_redirect_options(self, browser: Browser) -> None:
        redirect_url = get_httpbin_url('/absolute-redirect/3')

        impit = AsyncClient(browser=browser)
        assert (await impit.get(redirect_url)).status_code == 302
        assert (await impit.get(redirect_url, follow_redirects=True)).status_code == 200
        async with impit.stream('GET', redirect_url, follow_redirects=True) as response:
            assert response.status_code == 200
        with pytest.raises(TooManyRedirects):
            await impit.request('GET', redirect_url, follow_redirects=True, max_redirects=2)

        impit = AsyncClient(browser=browser, follow_redirects=True)
        assert (await impit.get(redirect_url, follow_redirects=False)).status_code == 302

    @pytest.mark.asyncio
    async def test_async_socket_server(self, browser: Browser) -> None:
        port_holder = [0]
        thread = threading.Thread(target=thread_server, args=(port_holder,))
        thread.start()
        await asyncio.sleep(0.1)

        impit = AsyncClient(browser=browser)

        response = await impit.get(f'http://127.0.0.1:{port_holder[0]}/', timeout=5)
        assert response.status_code == 200
        thread.join()

    @pytest.mark.asyncio
    @pytest.mark.parametrize('addresses', [['127.0.0.1', '::ffff:127.0.0.1'], ['::1', '::1']])
    async def test_local_address(self, browser: Browser, addresses: tuple[str, str]) -> None:
        port_holder = [0]
        thread = threading.Thread(target=thread_server, args=(port_holder,))
        thread.start()
        await asyncio.sleep(0.1)

        [local_address, remote_address] = addresses

        impit = AsyncClient(browser=browser, local_address=local_address)

        response = await impit.get(f'http://localhost:{port_holder[0]}/', timeout=5)
        assert response.text == remote_address
        assert response.status_code == 200
        thread.join()

    @pytest.mark.asyncio
    async def test_header_value_decoding_and_raw_bytes(self, browser: Browser) -> None:
        port_holder = [0]
        thread = threading.Thread(target=header_encoding_server, args=(port_holder,))
        thread.start()
        await asyncio.sleep(0.1)

        impit = AsyncClient(browser=browser)
        response = await impit.get(f'http://127.0.0.1:{port_holder[0]}/', timeout=5)
        thread.join()

        utf8_value = 'attachment; filename="naïve.pdf"'

        # httpx semantics: with only ASCII/UTF-8 headers present, the chosen encoding is utf-8, so
        # the UTF-8 header value decodes correctly as str.
        assert response.headers.encoding == 'utf-8'
        assert response.headers['x-utf8'] == utf8_value
        # Headers.raw exposes the exact wire bytes.
        assert dict(response.headers.raw)[b'x-utf8'] == utf8_value.encode('utf-8')


@pytest.mark.parametrize(
    ('browser'),
    [
        'chrome',
        'firefox',
        None,
    ],
)
class TestRequestBody:
    @pytest.mark.asyncio
    async def test_passing_string_body(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        response = await impit.post(
            get_httpbin_url('/post'),
            content=bytearray('{"Impit-Test":"foořžš"}', 'utf-8'),
            headers={'Content-Type': 'application/json'},
        )
        assert response.status_code == 200
        assert json.loads(response.text)['data'] == '{"Impit-Test":"foořžš"}'

    @pytest.mark.asyncio
    async def test_passing_async_iterator_body(self, browser: Browser) -> None:
        async def chunks() -> AsyncIterator[bytes]:
            yield b'{"Impit-Test":'
            yield b'"foo"}'

        impit = AsyncClient(browser=browser)

        with echoing_server() as port:
            response = await impit.post(f'http://localhost:{port}/', content=chunks(), timeout=5)

        assert 'transfer-encoding: chunked' in response.text.lower()
        assert response.text.endswith('E\r\n{"Impit-Test":\r\n6\r\n"foo"}\r\n0\r\n\r\n')

    @pytest.mark.asyncio
    async def test_async_iterator_body_is_not_buffered(self, browser: Browser) -> None:
        body_started = threading.Event()
        sent_before_next_chunk = []

        async def chunks() -> AsyncIterator[bytes]:
            yield b'first'
            sent_before_next_chunk.append(await asyncio.to_thread(body_started.wait, 5))
            yield b'second'

        impit = AsyncClient(browser=browser)

        with echoing_server(body_started) as port:
            response = await impit.post(f'http://localhost:{port}/', content=chunks(), timeout=10)

        assert sent_before_next_chunk == [True], 'the whole body was read before the request was sent'
        assert response.text.endswith('5\r\nfirst\r\n6\r\nsecond\r\n0\r\n\r\n')

    @pytest.mark.asyncio
    async def test_passing_str_body(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        with echoing_server() as port:
            response = await impit.post(f'http://localhost:{port}/', content='Impit-Test: foořžš', timeout=5)

        assert 'content-length: 21' in response.text.lower()
        assert response.text.endswith('Impit-Test: foořžš')

    @pytest.mark.asyncio
    @pytest.mark.parametrize('body', [{'Impit-Test': 1}, 42])
    async def test_unsupported_body_type(self, browser: Browser, body: object) -> None:
        impit = AsyncClient(browser=browser)

        with pytest.raises((TypeError, HTTPError), match='Unsupported data type'):
            await impit.post('http://localhost:1/', content=body, timeout=5)  # type: ignore[arg-type]

    @pytest.mark.asyncio
    async def test_passing_string_body_in_data(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        response = await impit.post(
            get_httpbin_url('/post'),
            data=bytearray('{"Impit-Test":"foořžš"}', 'utf-8'),  # type: ignore[arg-type]
            headers={'Content-Type': 'application/json'},
        )
        assert response.status_code == 200
        assert json.loads(response.text)['data'] == '{"Impit-Test":"foořžš"}'

    @pytest.mark.asyncio
    async def test_form_non_ascii(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        response = await impit.post(
            get_httpbin_url('/post'),
            data={'Impit-Test': '👾🕵🏻‍♂️🧑‍💻'},
        )
        assert response.status_code == 200
        assert json.loads(response.text)['form']['Impit-Test'] == '👾🕵🏻‍♂️🧑‍💻'

    @pytest.mark.asyncio
    async def test_form_keeps_custom_content_type(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        with echoing_server() as port:
            response = await impit.post(
                f'http://localhost:{port}/',
                data={'Impit-Test': 'foo'},
                headers={'Content-Type': 'application/x-www-form-urlencoded; charset=utf-8'},
                timeout=5,
            )

        assert 'content-type: application/x-www-form-urlencoded; charset=utf-8\r\n' in response.text.lower()
        assert response.text.endswith('Impit-Test=foo')

    @pytest.mark.asyncio
    async def test_passing_binary_body(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        response = await impit.post(
            get_httpbin_url('/post'),
            content=[
                0x49,
                0x6D,
                0x70,
                0x69,
                0x74,
                0x2D,
                0x54,
                0x65,
                0x73,
                0x74,
                0x3A,
                0x66,
                0x6F,
                0x6F,
                0xC5,
                0x99,
                0xC5,
                0xBE,
                0xC5,
                0xA1,
            ],
            headers={'Content-Type': 'application/json'},
        )
        assert response.status_code == 200
        assert json.loads(response.text)['data'] == 'Impit-Test:foořžš'

    @pytest.mark.parametrize(
        ('method'),
        ['POST', 'PUT', 'PATCH'],
    )
    @pytest.mark.asyncio
    async def test_methods_accept_request_body(self, browser: Browser, method: str) -> None:
        impit = AsyncClient(browser=browser)

        m = getattr(impit, method.lower())

        response = await m(get_httpbin_url(f'/{method.lower()}'), content=b'foo')
        assert response.status_code == 200
        assert json.loads(response.text)['data'] == 'foo'

    @pytest.mark.asyncio
    async def test_content(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        response = await impit.get(get_httpbin_url('/'))

        assert response.status_code == 200
        assert isinstance(response.content, bytes)
        assert isinstance(response.text, str)
        assert response.content.decode('utf-8') == response.text

    @pytest.mark.asyncio
    async def test_json(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        response = await impit.get(get_httpbin_url('/get'))

        assert response.status_code == 200
        assert response.json() == json.loads(response.text)


@pytest.mark.parametrize(
    ('browser'),
    [
        'chrome',
        'firefox',
        None,
    ],
)
class TestStreamRequest:
    async def test_read(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        async with impit.stream('GET', get_httpbin_url('/')) as response:
            assert response.status_code == 200
            assert response.is_closed is False
            assert response.is_stream_consumed is False

            content = await response.aread()

            assert isinstance(content, bytes)
            assert content.decode('utf-8') == response.text
            assert response.content == content

            assert response.is_closed is True
            assert response.is_stream_consumed is True  # type: ignore[unreachable] # Mypy can't detect a change of state

    async def test_iter_bytes(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        async with impit.stream('GET', get_httpbin_url('/')) as response:
            assert response.status_code == 200
            assert response.is_closed is False
            assert response.is_stream_consumed is False

            content = b''.join([item async for item in response.aiter_bytes()])

            assert isinstance(content, bytes)
            assert len(content) > 0

            # After `iter_bytes`` we should get an error since `content` and `text` are not cached
            with pytest.raises(StreamConsumed):
                _ = response.text

            with pytest.raises(StreamConsumed):
                _ = response.content

            assert response.is_closed is True
            assert response.is_stream_consumed is True  # type: ignore[unreachable] # Mypy can't detect a change of state

    async def test_response_with_context_manager(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        async with impit.stream('GET', get_httpbin_url('/')) as response:
            assert response.status_code == 200
            assert response.is_closed is False
            assert response.is_stream_consumed is False

        assert response.is_closed is True
        assert response.is_stream_consumed is False  # type: ignore[unreachable] # Mypy can't detect a change of state

    async def test_read_after_close(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        async with impit.stream('GET', get_httpbin_url('/')) as response:
            assert response.status_code == 200

        assert response.is_closed is True

        with pytest.raises(StreamClosed):
            response.read()

    async def test_two_read_calls(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        async with impit.stream('GET', get_httpbin_url('/')) as response:
            assert response.status_code == 200

            content = response.read()
            assert isinstance(content, bytes)
            assert content == response.content

            # Return content from cache
            assert response.read() == response.content

    async def test_two_iter_bytes_calls(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        async with impit.stream('GET', get_httpbin_url('/')) as response:
            assert response.status_code == 200

            content = b''.join([item async for item in response.aiter_bytes()])
            assert isinstance(content, bytes)
            assert len(content) > 0

            # `iter_bytes` don't cache content
            with pytest.raises(StreamConsumed):
                b''.join([item async for item in response.aiter_bytes()])

    async def test_iter_bytes_without_consumed(self, browser: Browser) -> None:
        impit = AsyncClient(browser=browser)

        async with impit.stream('GET', get_httpbin_url('/')) as response:
            assert response.status_code == 200

            iterator = response.aiter_bytes()

            await iterator.__anext__()

        assert response.is_closed is True
        assert response.is_stream_consumed is False

        with pytest.raises(StreamClosed):
            _ = response.text

        with pytest.raises(StreamClosed):
            _ = response.content

    async def test_read_truncated_body_raises_remote_protocol_error(self, browser: Browser) -> None:
        port_holder = [0]
        thread = threading.Thread(target=truncating_server, args=(port_holder,))
        thread.start()
        await asyncio.sleep(0.1)

        impit = AsyncClient(browser=browser)

        async with impit.stream('GET', f'http://localhost:{port_holder[0]}/', timeout=5) as response:
            assert response.status_code == 200
            with pytest.raises(RemoteProtocolError):
                await response.aread()

        thread.join()

    async def test_truncated_stream_raises(self, browser: Browser) -> None:
        port_holder = [0]
        thread = threading.Thread(target=truncating_server, args=(port_holder,))
        thread.start()
        await asyncio.sleep(0.1)

        impit = AsyncClient(browser=browser)

        async with impit.stream('GET', f'http://localhost:{port_holder[0]}/', timeout=5) as response:
            assert response.status_code == 200

            with pytest.raises(RemoteProtocolError):
                _ = b''.join([item async for item in response.aiter_bytes()])

        thread.join()


@pytest.mark.parametrize('browser', ['chrome', 'firefox', None])
@pytest.mark.parametrize(
    ('content_encoding', 'compress'),
    [('gzip', gzip.compress), ('deflate', zlib.compress)],
)
class TestDecompression:
    body = b'impit ' * 1000

    @pytest.mark.asyncio
    async def test_decompresses_by_default(
        self, browser: Browser, content_encoding: str, compress: Callable[[bytes], bytes]
    ) -> None:
        with compressed_server(compress(self.body), content_encoding) as port:
            response = await AsyncClient(browser=browser).get(f'http://127.0.0.1:{port}/')

        assert response.content == self.body

    @pytest.mark.asyncio
    async def test_decompress_false_returns_raw_body(
        self, browser: Browser, content_encoding: str, compress: Callable[[bytes], bytes]
    ) -> None:
        compressed = compress(self.body)

        with compressed_server(compressed, content_encoding) as port:
            response = await AsyncClient(browser=browser, decompress=False).get(f'http://127.0.0.1:{port}/')

        assert response.content == compressed
        assert response.headers['content-encoding'] == content_encoding
        assert int(response.headers['content-length']) == len(compressed)

    @pytest.mark.asyncio
    async def test_decompress_false_streams_raw_body(
        self, browser: Browser, content_encoding: str, compress: Callable[[bytes], bytes]
    ) -> None:
        compressed = compress(self.body)

        with compressed_server(compressed, content_encoding) as port:
            async with (
                AsyncClient(browser=browser, decompress=False) as impit,
                impit.stream('GET', f'http://127.0.0.1:{port}/') as response,
            ):
                assert b''.join([chunk async for chunk in response.aiter_bytes()]) == compressed
