import gzip
import json
import socket
import threading
import time
import zlib
from collections.abc import Callable, Iterator
from http.cookiejar import Cookie, CookieJar, MozillaCookieJar
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import pytest

from impit import (
    USE_CLIENT_DEFAULT,
    Browser,
    Client,
    ConnectTimeout,
    Cookies,
    HTTPError,
    ReadTimeout,
    RemoteProtocolError,
    StreamClosed,
    StreamConsumed,
    TimeoutException,
    TooManyRedirects,
)

from .httpbin import get_httpbin_url
from .servers import compressed_server, echoing_server, set_cookie_server
from .setup_proxy import start_proxy_server


def sent_headers(impit: Client, headers: dict[str, str] | None = None) -> list[tuple[str, str]]:
    """Send a request to a local server and return the headers it received, in the order they were sent.

    `Host` and `Content-Length` are left out: the HTTP/1.1 stack adds them after the headers that impit passes on.
    """
    with echoing_server() as port:
        response = impit.post(f'http://localhost:{port}/', content='body', headers=headers, timeout=5)

    head = response.text.split('\r\n\r\n', 1)[0]
    pairs = (line.split(':', 1) for line in head.split('\r\n')[1:])
    return [(name.lower(), value.strip()) for name, value in pairs if name.lower() not in {'host', 'content-length'}]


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


@pytest.mark.parametrize(
    ('browser', 'ja4'),
    [
        ('chrome', 't13d1517h2_8daaf6152771_cb7bf5808d99'),
        ('firefox', 't13d1517h2_8daaf6152771_3cbfd9057e0d'),
    ],
)
def test_ja4_fingerprint(browser: Literal['chrome', 'firefox'] | None, ja4: str) -> None:
    impit = Client(browser=browser)
    response = impit.get('https://headers.superuser.one/')
    assert response.status_code == 200
    found_ja4 = False
    for line in response.text.split('\n'):
        if line.startswith('cf-ja4 => '):
            assert line == f'cf-ja4 => {ja4}'
            found_ja4 = True
            break
    assert found_ja4, "Expected 'cf-ja4' header line not found in response"


@pytest.mark.parametrize(
    ('browser'),
    [
        'chrome',
        'firefox',
        None,
    ],
)
class TestBasicRequests:
    @pytest.mark.parametrize(
        ('protocol'),
        ['http://', 'https://'],
    )
    def test_basic_requests(self, protocol: str, browser: Browser) -> None:
        impit = Client(browser=browser)

        resp = impit.get(f'{protocol}apify.com')
        assert resp.status_code == 200 if protocol == 'https://' else resp.status_code == 301

    def test_context_manager(self, browser: Browser) -> None:
        with Client(browser=browser) as impit:
            resp = impit.get(get_httpbin_url('/get'))
            assert resp.status_code == 200

    def test_boringssl_based_server(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        response = impit.get('https://www.google.com')
        assert response.status_code == 200
        assert response.text

    def test_content_encoding(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        resp = impit.get(get_httpbin_url('/encoding/utf8'))
        assert resp.status_code == 200
        assert resp.encoding == 'utf-8'

    def test_headers_work(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        response = impit.get(get_httpbin_url('/headers'), headers={'Impit-Test': 'foo'})
        assert response.status_code == 200
        assert response.json()['headers']['Impit-Test'] == 'foo'

    def test_client_wide_headers_work(self, browser: Browser) -> None:
        impit = Client(browser=browser, headers={'Impit-Test': 'foo'})

        response = impit.get(get_httpbin_url('/headers'))
        assert response.status_code == 200
        assert response.json()['headers']['Impit-Test'] == 'foo'

    def test_request_headers_over_client_headers(self, browser: Browser) -> None:
        impit = Client(browser=browser, headers={'Auth': '123', 'Exception': 'nope'})

        response = impit.get(get_httpbin_url('/headers'), headers={'Exception': 'yes'})
        assert response.status_code == 200
        assert response.json()['headers']['Auth'] == '123'
        assert response.json()['headers']['Exception'] == 'yes'

    def test_cookies_nonstandard(self, browser: Browser) -> None:
        cookies_jar = CookieJar()

        impit = Client(browser=browser, cookie_jar=cookies_jar, follow_redirects=True)

        impit.get(get_httpbin_url('/cookies/set', query={'set-by-server': '321'}))

        for cookie in cookies_jar:
            assert cookie.has_nonstandard_attr('HttpOnly') is not None

    def test_complex_cookies(self, browser: Browser) -> None:
        cookies_jar = CookieJar()

        impit = Client(browser=browser, cookie_jar=cookies_jar, follow_redirects=True)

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

        impit.get(url)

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

    def test_cookie_for_another_domain_is_not_stored(self, browser: Browser) -> None:
        cookies_jar = CookieJar()

        impit = Client(browser=browser, cookie_jar=cookies_jar, follow_redirects=True)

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

        response = impit.get(url)
        assert response.status_code == 200

        assert {'own', 'parent', 'empty'} == {cookie.name for cookie in cookies_jar}
        assert {'parent'} == {cookie.name for cookie in cookies_jar if cookie.domain_specified}

    def test_cookie_for_public_suffix_is_not_stored(self, browser: Browser) -> None:
        cookies_jar = CookieJar()

        set_cookies = [
            'own=1; Path=/',
            'site=2; Path=/; Domain=example.co.uk',
            'suffix=3; Path=/; Domain=co.uk',
            'private=4; Path=/; Domain=github.io',
        ]
        with set_cookie_server(set_cookies) as port:
            impit = Client(browser=browser, cookie_jar=cookies_jar, proxy=f'http://127.0.0.1:{port}')

            for url in ['http://shop.example.co.uk/', 'http://attacker.github.io/', 'http://github.io/']:
                response = impit.get(url)
                assert response.status_code == 200

        # `github.io` itself may set a cookie for its own name, which then stays host-only.
        assert {'own', 'site', 'private'} == {cookie.name for cookie in cookies_jar}
        assert {'site'} == {cookie.name for cookie in cookies_jar if cookie.domain_specified}
        assert {'github.io'} == {cookie.domain for cookie in cookies_jar if cookie.name == 'private'}

    def test_domain_cookie_survives_a_file_cookie_jar(self, browser: Browser, tmp_path: Path) -> None:
        cookies_jar = MozillaCookieJar(tmp_path / 'cookies.txt')

        with set_cookie_server(['own=1; Path=/', 'site=2; Path=/; Domain=example.co.uk']) as port:
            impit = Client(browser=browser, cookie_jar=cookies_jar, proxy=f'http://127.0.0.1:{port}')
            response = impit.get('http://shop.example.co.uk/')
            assert response.status_code == 200

        cookies_jar.save(ignore_discard=True)
        loaded_jar = MozillaCookieJar(tmp_path / 'cookies.txt')
        loaded_jar.load(ignore_discard=True)

        assert {'own', 'site'} == {cookie.name for cookie in loaded_jar}
        assert {'site'} == {cookie.name for cookie in loaded_jar if cookie.domain_specified}

    def test_host_only_cookie_is_not_sent_to_subdomains(self, browser: Browser) -> None:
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

        impit = Client(browser=browser, cookie_jar=cookies_jar)

        response = impit.get(get_httpbin_url('/cookies'))
        assert response.json()['cookies'] == {'domain': '1'}

    def test_cookie_path_matches_whole_segments(self, browser: Browser) -> None:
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

        impit = Client(browser=browser, cookie_jar=cookies_jar)

        response = impit.get(get_httpbin_url('/cookies'))
        assert response.json()['cookies'] == {'root': '1', 'exact': '1'}

    def test_cookie_storage_rules(self, browser: Browser) -> None:
        cookies_jar = CookieJar()

        impit = Client(browser=browser, cookie_jar=cookies_jar)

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

        response = impit.get(url)
        assert response.status_code == 200

        assert {'plain', '__Secure-ok', '__Host-ok'} == {cookie.name for cookie in cookies_jar}

    def test_cookie_max_age(self, browser: Browser) -> None:
        cookies_jar = CookieJar()

        impit = Client(browser=browser, cookie_jar=cookies_jar)

        url = get_httpbin_url(
            '/response-headers', query={'set-cookie': ['kept=1; Path=/; Max-Age=3600', 'removed=1; Path=/']}
        )
        response = impit.get(url)
        assert response.status_code == 200

        cookies = {cookie.name: cookie for cookie in cookies_jar}
        assert {'kept', 'removed'} == set(cookies)
        assert cookies['kept'].expires is not None
        assert 3500 < cookies['kept'].expires - time.time() <= 3600

        url = get_httpbin_url('/response-headers', query={'set-cookie': ['removed=; Path=/; Max-Age=0']})
        response = impit.get(url)
        assert response.status_code == 200

        assert {'kept'} == {cookie.name for cookie in cookies_jar}

    def test_secure_cookie_needs_secure_origin(self, browser: Browser) -> None:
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
            impit = Client(browser=browser, cookie_jar=cookies_jar, proxy=f'http://127.0.0.1:{port}')

            response = impit.get('http://insecure.test/')
            assert response.status_code == 200

        assert sorted((cookie.name, cookie.value) for cookie in cookies_jar) == [('plain', '1'), ('session', 'secret')]

    def test_rejected_cookie_is_skipped_not_crashing(self, browser: Browser) -> None:
        """Cookies rejected by the cookie jar are skipped instead of aborting the process."""

        class RejectingCookieJar(CookieJar):
            def set_cookie(self, cookie: Cookie) -> None:
                if cookie.name == 'bad':
                    raise ValueError('simulate parsing error')
                super().set_cookie(cookie)

        cookies_jar = RejectingCookieJar()

        impit = Client(browser=browser, cookie_jar=cookies_jar, follow_redirects=True)

        url = get_httpbin_url(
            '/response-headers',
            query={
                'set-cookie': [
                    'bad=1; Path=/',
                    'good=2; Path=/',
                ]
            },
        )

        response = impit.get(url)
        assert response.status_code == 200

        assert {'good'} == {cookie.name for cookie in cookies_jar}

    def test_cookie_jar_works(self, browser: Browser) -> None:
        cookies = Cookies({'preset-cookie': '123'})

        impit = Client(
            browser=browser,
            cookie_jar=cookies.jar,
        )

        response = impit.get(
            get_httpbin_url('/cookies'),
        ).json()

        assert response['cookies'] == {'preset-cookie': '123'}

        impit.get(
            get_httpbin_url('/cookies/set', query={'set-by-server': '321'}),
        )

        response = impit.get(
            get_httpbin_url('/cookies'),
        ).json()

        assert response['cookies'] == {
            'preset-cookie': '123',
            'set-by-server': '321',
        }

        assert len(cookies.jar) == 2

    def test_cookies_param_works(self, browser: Browser) -> None:
        cookies = Cookies({'preset-cookie': '123'})

        impit = Client(
            browser=browser,
            cookies=cookies,
        )

        response = impit.get(
            get_httpbin_url('/cookies'),
        ).json()

        assert response['cookies'] == {'preset-cookie': '123'}

        impit.get(
            get_httpbin_url('/cookies/set', query={'set-by-server': '321'}),
        )

        response = impit.get(
            get_httpbin_url('/cookies'),
        ).json()

        assert response['cookies'] == {
            'preset-cookie': '123',
            'set-by-server': '321',
        }

        assert len(cookies) == 2
        assert cookies.get('preset-cookie') == '123'
        assert cookies.get('set-by-server') == '321'

    def test_client_headers_override_impersonation_headers(self, browser: Browser) -> None:
        if browser is None:
            pytest.skip('No browser impersonation')

        impit = Client(browser=browser, headers={'user-agent': 'custom-client-ua'})

        response = impit.get(get_httpbin_url('/headers'))
        assert response.status_code == 200
        assert response.json()['headers']['User-Agent'] == 'custom-client-ua'

    def test_request_headers_override_all_case_insensitive(self, browser: Browser) -> None:
        if browser is None:
            pytest.skip('No browser impersonation')

        impit = Client(browser=browser, headers={'User-Agent': 'client-ua'})

        response = impit.get(get_httpbin_url('/headers'), headers={'user-agent': 'request-ua'})
        assert response.status_code == 200
        assert response.json()['headers']['User-Agent'] == 'request-ua'

    def test_impersonation_headers_present_without_overrides(self, browser: Browser) -> None:
        if browser is None:
            pytest.skip('No browser impersonation')

        impit = Client(browser=browser)

        response = impit.get(get_httpbin_url('/headers'))
        assert response.status_code == 200
        ua = response.json()['headers']['User-Agent']
        if browser == 'chrome':
            assert 'Chrome' in ua
        elif browser == 'firefox':
            assert 'Firefox' in ua

    def test_overwriting_headers_work(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        response = impit.get(get_httpbin_url('/headers'), headers={'User-Agent': 'this is impit!'})
        assert response.status_code == 200
        assert response.json()['headers']['User-Agent'] == 'this is impit!'

    def test_removing_impersonated_headers_with_empty_string(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        response = impit.get(get_httpbin_url('/headers'), headers={'Sec-Fetch-User': ''})
        assert response.status_code == 200
        assert 'Sec-Fetch-User' not in response.json()['headers']

    def test_headers_keep_dict_order(self, browser: Browser) -> None:
        client_headers = {f'X-Client-{i}': str(i) for i in reversed(range(8))}
        request_headers = {f'X-Request-{i}': str(i) for i in reversed(range(8))}
        impit = Client(browser=browser, headers=client_headers)

        with echoing_server() as port:
            response = impit.post(f'http://localhost:{port}/', content='body', headers=request_headers, timeout=5)

        sent = [line.split(':')[0].lower() for line in response.text.split('\r\n')[1:] if line]
        for headers in (client_headers, request_headers):
            names = [name.lower() for name in headers]
            assert [name for name in sent if name in names] == names

    def test_overridden_headers_keep_impersonated_position(self, browser: Browser) -> None:
        if browser is None:
            pytest.skip('No browser impersonation')

        impit = Client(browser=browser)
        impersonated = [name for name, _ in sent_headers(impit)]
        sent = sent_headers(impit, {'X-Custom': '1', 'Accept-Language': 'cs', 'User-Agent': 'impit'})

        assert [name for name, _ in sent] == [*impersonated, 'x-custom']
        assert ('user-agent', 'impit') in sent
        assert ('accept-language', 'cs') in sent

    def test_request_headers_override_client_headers_in_place(self, browser: Browser) -> None:
        if browser is None:
            pytest.skip('No browser impersonation')

        impersonated = [name for name, _ in sent_headers(Client(browser=browser))]
        impit = Client(browser=browser, headers={'X-Client': '1', 'User-Agent': 'client'})
        sent = sent_headers(impit, {'X-Request': '1', 'x-client': '2'})

        assert [name for name, _ in sent] == [*impersonated, 'x-client', 'x-request']
        assert ('user-agent', 'client') in sent
        assert ('x-client', '2') in sent

    @pytest.mark.skip(reason='Flaky under the CI environment')
    def test_http3_works(self, browser: Browser) -> None:
        impit = Client(browser=browser, http3=True)

        response = impit.get('https://curl.se', force_http3=True)
        assert response.status_code == 200
        assert 'curl' in response.text
        assert response.http_version == 'HTTP/3'

    @pytest.mark.parametrize(
        ('method'),
        ['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS'],
    )
    def test_methods_work(self, browser: Browser, method: str) -> None:
        impit = Client(browser=browser)

        m = getattr(impit, method.lower())

        m(get_httpbin_url('/anything'))

    def test_proxy(self, browser: Browser) -> None:
        stop_proxy = start_proxy_server(3002)
        impit = Client(browser=browser, proxy='http://127.0.0.1:3002')
        target_url = 'https://crawlee.dev/'

        resp = impit.get(target_url)
        assert resp.status_code == 200
        assert 'Crawlee' in resp.text

        stop_proxy()

    def test_default_no_redirect(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        target_url = 'https://crawlee.dev/'
        redirect_url = get_httpbin_url('/redirect-to', query={'url': target_url})

        response = impit.get(redirect_url)

        assert response.status_code == 302
        assert response.is_redirect

        assert response.url == redirect_url
        assert response.headers.get('location') == target_url

    def test_follow_redirects(self, browser: Browser) -> None:
        impit = Client(browser=browser, follow_redirects=True)

        target_url = 'https://crawlee.dev/'
        redirect_url = get_httpbin_url('/redirect-to', query={'url': target_url})

        response = impit.get(redirect_url)

        assert response.status_code == 200
        assert not response.is_redirect

        assert response.url == target_url

    def test_limit_redirects(self, browser: Browser) -> None:
        impit = Client(browser=browser, follow_redirects=True, max_redirects=1)

        redirect_url = get_httpbin_url('/absolute-redirect/3')

        with pytest.raises(TooManyRedirects):
            impit.get(redirect_url)

    def test_per_request_redirect_options(self, browser: Browser) -> None:
        redirect_url = get_httpbin_url('/absolute-redirect/3')

        impit = Client(browser=browser)
        assert impit.get(redirect_url).status_code == 302
        assert impit.get(redirect_url, follow_redirects=True).status_code == 200
        with impit.stream('GET', redirect_url, follow_redirects=True) as response:
            assert response.status_code == 200
        with pytest.raises(TooManyRedirects):
            impit.request('GET', redirect_url, follow_redirects=True, max_redirects=2)

        impit = Client(browser=browser, follow_redirects=True)
        assert impit.get(redirect_url, follow_redirects=False).status_code == 302

    def test_thread_server(self, browser: Browser) -> None:
        port_holder = [0]
        thread = threading.Thread(target=thread_server, args=(port_holder,))
        thread.start()
        time.sleep(0.1)

        impit = Client(browser=browser)

        response = impit.get(f'http://127.0.0.1:{port_holder[0]}/', timeout=5)
        assert response.status_code == 200
        thread.join()

    @pytest.mark.parametrize('addresses', [['127.0.0.1', '::ffff:127.0.0.1'], ['::1', '::1']])
    def test_local_address(self, browser: Browser, addresses: tuple[str, str]) -> None:
        port_holder = [0]
        thread = threading.Thread(target=thread_server, args=(port_holder,))
        thread.start()
        time.sleep(0.1)

        [local_address, remote_address] = addresses

        impit = Client(browser=browser, local_address=local_address)

        response = impit.get(f'http://localhost:{port_holder[0]}/', timeout=5)
        assert response.text == remote_address
        assert response.status_code == 200
        thread.join()


@pytest.mark.parametrize(
    ('browser'),
    [
        'chrome',
        'firefox',
        None,
    ],
)
class TestRequestBody:
    def test_passing_string_body(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        response = impit.post(
            get_httpbin_url('/post'),
            content=bytearray('{"Impit-Test":"foořžš"}', 'utf-8'),
            headers={'Content-Type': 'application/json'},
        )
        assert response.status_code == 200
        assert response.json()['data'] == '{"Impit-Test":"foořžš"}'

    def test_passing_iterator_body(self, browser: Browser) -> None:
        def chunks() -> Iterator[bytes]:
            yield b'{"Impit-Test":'
            yield b'"foo"}'

        impit = Client(browser=browser)

        with echoing_server() as port:
            response = impit.post(f'http://localhost:{port}/', content=chunks(), timeout=5)

        assert 'transfer-encoding: chunked' in response.text.lower()
        assert response.text.endswith('E\r\n{"Impit-Test":\r\n6\r\n"foo"}\r\n0\r\n\r\n')

    def test_iterator_body_is_not_buffered(self, browser: Browser) -> None:
        body_started = threading.Event()
        sent_before_next_chunk = []

        def chunks() -> Iterator[bytes]:
            yield b'first'
            sent_before_next_chunk.append(body_started.wait(5))
            yield b'second'

        impit = Client(browser=browser)

        with echoing_server(body_started) as port:
            response = impit.post(f'http://localhost:{port}/', content=chunks(), timeout=10)

        assert sent_before_next_chunk == [True], 'the whole body was read before the request was sent'
        assert response.text.endswith('5\r\nfirst\r\n6\r\nsecond\r\n0\r\n\r\n')

    def test_passing_str_body(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        with echoing_server() as port:
            response = impit.post(f'http://localhost:{port}/', content='Impit-Test: foořžš', timeout=5)

        assert 'content-length: 21' in response.text.lower()
        assert response.text.endswith('Impit-Test: foořžš')

    @pytest.mark.parametrize('body', [{'Impit-Test': 1}, 42])
    def test_unsupported_body_type(self, browser: Browser, body: object) -> None:
        impit = Client(browser=browser)

        with pytest.raises((TypeError, HTTPError), match='Unsupported data type'):
            impit.post('http://localhost:1/', content=body, timeout=5)  # type: ignore[arg-type]

    def test_passing_string_body_in_data(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        response = impit.post(
            get_httpbin_url('/post'),
            data=bytearray('{"Impit-Test":"foořžš"}', 'utf-8'),  # type: ignore[arg-type]
            headers={'Content-Type': 'application/json'},
        )
        assert response.status_code == 200
        assert response.json()['data'] == '{"Impit-Test":"foořžš"}'

    def test_form_non_ascii(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        response = impit.post(
            get_httpbin_url('/post'),
            data={'Impit-Test': '👾🕵🏻‍♂️🧑‍💻'},
        )
        assert response.status_code == 200
        assert response.json()['form']['Impit-Test'] == '👾🕵🏻‍♂️🧑‍💻'

    def test_form_keeps_custom_content_type(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        with echoing_server() as port:
            response = impit.post(
                f'http://localhost:{port}/',
                data={'Impit-Test': 'foo'},
                headers={'Content-Type': 'application/x-www-form-urlencoded; charset=utf-8'},
                timeout=5,
            )

        assert 'content-type: application/x-www-form-urlencoded; charset=utf-8\r\n' in response.text.lower()
        assert response.text.endswith('Impit-Test=foo')

    def test_passing_binary_body(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        response = impit.post(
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
        assert response.json()['data'] == 'Impit-Test:foořžš'

    @pytest.mark.parametrize(
        ('method'),
        ['POST', 'PUT', 'PATCH'],
    )
    def test_methods_accept_request_body(self, browser: Browser, method: str) -> None:
        impit = Client(browser=browser)

        m = getattr(impit, method.lower())

        response = m(get_httpbin_url(f'/{method.lower()}'), content=b'foo')
        assert response.status_code == 200
        assert response.json()['data'] == 'foo'

    def test_content(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        response = impit.get(get_httpbin_url('/'))

        assert response.status_code == 200
        assert isinstance(response.content, bytes)
        assert isinstance(response.text, str)
        assert response.content.decode('utf-8') == response.text

    def test_json(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        response = impit.get(get_httpbin_url('/get'))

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
    def test_read(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        with impit.stream('GET', get_httpbin_url('/')) as response:
            assert response.status_code == 200
            assert response.is_closed is False
            assert response.is_stream_consumed is False

            content = response.read()

            assert isinstance(content, bytes)
            assert content.decode('utf-8') == response.text
            assert response.content == content

            assert response.is_closed is True
            assert response.is_stream_consumed is True  # type: ignore[unreachable] # Mypy can't detect a change of state

    def test_iter_bytes(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        with impit.stream('GET', get_httpbin_url('/')) as response:
            assert response.status_code == 200
            assert response.is_closed is False
            assert response.is_stream_consumed is False

            content = b''.join(response.iter_bytes())

            assert isinstance(content, bytes)
            assert len(content) > 0

            # After `iter_bytes`` we should get an error since `content` and `text` are not cached
            with pytest.raises(StreamConsumed):
                _ = response.text

            with pytest.raises(StreamConsumed):
                _ = response.content

            assert response.is_closed is True
            assert response.is_stream_consumed is True  # type: ignore[unreachable] # Mypy can't detect a change of state

    def test_response_with_context_manager(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        with impit.stream('GET', get_httpbin_url('/')) as response:
            assert response.status_code == 200
            assert response.is_closed is False
            assert response.is_stream_consumed is False

        assert response.is_closed is True
        assert response.is_stream_consumed is False  # type: ignore[unreachable] # Mypy can't detect a change of state

    def test_read_after_close(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        with impit.stream('GET', get_httpbin_url('/')) as response:
            assert response.status_code == 200

        assert response.is_closed is True

        with pytest.raises(StreamClosed):
            _ = response.read()

    def test_two_read_calls(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        with impit.stream('GET', get_httpbin_url('/')) as response:
            assert response.status_code == 200

            content = response.read()
            assert isinstance(content, bytes)
            assert content == response.content

            # Return content from cache
            assert response.read() == response.content

    def test_two_iter_bytes_calls(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        with impit.stream('GET', get_httpbin_url('/')) as response:
            assert response.status_code == 200

            content = b''.join(response.iter_bytes())
            assert isinstance(content, bytes)
            assert len(content) > 0

            # `iter_bytes` don't cache content
            with pytest.raises(StreamConsumed):
                _ = b''.join(response.iter_bytes())

    def test_iter_bytes_without_consumed(self, browser: Browser) -> None:
        impit = Client(browser=browser)

        with impit.stream('GET', get_httpbin_url('/')) as response:
            assert response.status_code == 200

            iterator = response.iter_bytes()

            _ = next(iterator)

        assert response.is_closed is True
        assert response.is_stream_consumed is False

        with pytest.raises(StreamClosed):
            _ = response.text

        with pytest.raises(StreamClosed):
            _ = response.content

    def test_truncated_stream_raises(self, browser: Browser) -> None:
        port_holder = [0]
        thread = threading.Thread(target=truncating_server, args=(port_holder,))
        thread.start()
        time.sleep(0.1)

        impit = Client(browser=browser)

        with impit.stream('GET', f'http://localhost:{port_holder[0]}/', timeout=5) as response:
            assert response.status_code == 200

            with pytest.raises(RemoteProtocolError):
                _ = b''.join(response.iter_bytes())

        thread.join()

    def test_read_truncated_body_raises_remote_protocol_error(self, browser: Browser) -> None:
        port_holder = [0]
        thread = threading.Thread(target=truncating_server, args=(port_holder,))
        thread.start()
        time.sleep(0.1)

        impit = Client(browser=browser)

        with impit.stream('GET', f'http://localhost:{port_holder[0]}/', timeout=5) as response:
            assert response.status_code == 200
            with pytest.raises(RemoteProtocolError):
                response.read()

        thread.join()


def make_slow_server(port_holder: list[int], delay: float = 2.0) -> None:
    """Start a server in a daemon thread that waits `delay` seconds before responding."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(('127.0.0.1', 0))
    port_holder[0] = server.getsockname()[1]
    server.listen(1)

    def _serve() -> None:
        try:
            conn, _ = server.accept()
            conn.recv(1024)
            time.sleep(delay)
            conn.send(b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK')
            conn.close()
        finally:
            server.close()

    threading.Thread(target=_serve, daemon=True).start()


class TestTimeoutBehaviour:
    def test_timeout_none_disables_timeout(self) -> None:
        """timeout=None should disable the timeout entirely, not use the client default."""

        port_holder = [0]
        # Start a slow server (responds after 1.5s)
        make_slow_server(port_holder, delay=1.5)
        time.sleep(0.05)

        impit = Client(timeout=0.1)

        # Without explicit timeout override the client default (0.1s) should fire.
        with pytest.raises((TimeoutException, ConnectTimeout, ReadTimeout)):
            impit.get(f'http://127.0.0.1:{port_holder[0]}/')

        # Restart the slow server for the second request.
        port_holder2 = [0]
        make_slow_server(port_holder2, delay=1.5)
        time.sleep(0.05)

        # With timeout=None the timeout is disabled → request succeeds despite slow server.
        response = impit.get(f'http://127.0.0.1:{port_holder2[0]}/', timeout=None)
        assert response.status_code == 200

    def test_use_client_default_uses_client_timeout(self) -> None:
        """USE_CLIENT_DEFAULT should use the client-level timeout."""

        port_holder = [0]
        make_slow_server(port_holder, delay=1.5)
        time.sleep(0.05)

        impit = Client(timeout=0.1)

        # Explicitly passing USE_CLIENT_DEFAULT should behave the same as not passing timeout.
        with pytest.raises((TimeoutException, ConnectTimeout, ReadTimeout)):
            impit.get(f'http://127.0.0.1:{port_holder[0]}/', timeout=USE_CLIENT_DEFAULT)

    def test_client_timeout_none_disables_default_timeout(self) -> None:
        """Client(timeout=None) should disable the timeout for all requests by default."""

        port_holder = [0]
        make_slow_server(port_holder, delay=1.5)
        time.sleep(0.05)

        impit = Client(timeout=None)
        response = impit.get(f'http://127.0.0.1:{port_holder[0]}/')
        assert response.status_code == 200

    def test_client_timeout_none_overridden_by_per_request(self) -> None:
        """A per-request timeout should override Client(timeout=None)."""

        port_holder = [0]
        make_slow_server(port_holder, delay=1.5)
        time.sleep(0.05)

        impit = Client(timeout=None)
        with pytest.raises((TimeoutException, ConnectTimeout, ReadTimeout)):
            impit.get(f'http://127.0.0.1:{port_holder[0]}/', timeout=0.1)


@pytest.mark.parametrize('browser', ['chrome', 'firefox', None])
@pytest.mark.parametrize(
    ('content_encoding', 'compress'),
    [('gzip', gzip.compress), ('deflate', zlib.compress)],
)
class TestDecompression:
    body = b'impit ' * 1000

    def test_decompresses_by_default(
        self, browser: Browser, content_encoding: str, compress: Callable[[bytes], bytes]
    ) -> None:
        with compressed_server(compress(self.body), content_encoding) as port:
            response = Client(browser=browser).get(f'http://127.0.0.1:{port}/')

        assert response.content == self.body

    def test_decompress_false_returns_raw_body(
        self, browser: Browser, content_encoding: str, compress: Callable[[bytes], bytes]
    ) -> None:
        compressed = compress(self.body)

        with compressed_server(compressed, content_encoding) as port:
            response = Client(browser=browser, decompress=False).get(f'http://127.0.0.1:{port}/')

        assert response.content == compressed
        assert response.headers['content-encoding'] == content_encoding
        assert int(response.headers['content-length']) == len(compressed)

    def test_decompress_false_streams_raw_body(
        self, browser: Browser, content_encoding: str, compress: Callable[[bytes], bytes]
    ) -> None:
        compressed = compress(self.body)

        with (
            compressed_server(compressed, content_encoding) as port,
            Client(browser=browser, decompress=False) as impit,
            impit.stream('GET', f'http://127.0.0.1:{port}/') as response,
        ):
            assert b''.join(response.iter_bytes()) == compressed
