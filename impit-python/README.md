# `impit` for Python

> This documents the `impit` Python package, which provides bindings for the `impit` library.
>
> See documentation for the JavaScript/TypeScript version of `impit` [here](https://apify.github.io/impit/js/).

`impit` is a Python package that provides bindings for the [`impit`](https://github.com/apify/impit) library.

It allows you to switch the TLS fingerprints and the HTTP headers of your requests, while still using the same API as `httpx` or `requests`.

## Installation

`impit` is published on [PyPI](https://pypi.org/project/impit/) and [conda-forge](https://anaconda.org/conda-forge/impit).

- From [PyPI](https://pypi.org/project/impit/), it can be installed with [pip](https://pip.pypa.io/):

    ```bash
    pip install impit
    ```

- From [conda-forge](https://anaconda.org/conda-forge/impit), it can be installed with [conda](https://docs.conda.io/en/latest/):

    ```bash
    conda install conda-forge::impit
    ```

### Compatibility

| Operating System | Architecture | libc implementation | Prebuilt wheels available on PyPI |
|--|--|--|--|
| Linux | x86_64 | glibc | ✅ |
| Linux | x86_64 | musl | ✅ |
| macOS | x86_64 | N/A | ✅ |
| Windows | x86_64 | N/A | ✅ |
| macOS | arm64 | N/A | ✅ |
| Windows | arm64 | N/A | ✅ |
| Linux | arm64 | musl | ✅ |
| Linux | arm64 | glibc | ❌* |

*The prebuilt binaries for Linux on arm64 with `glibc` are WIP and not available as prebuilt wheels on PyPI yet. You can build the package from sources in this repository.

## Usage

```python
import asyncio
from impit import AsyncClient

async def main():
    impit = AsyncClient(http3=True, browser='firefox')

    response = await impit.get(
        "https://example.com",
    );

    print(response.status_code)
    print(response.text)
    print(response.http_version)

asyncio.run(main())
```

Impit implements the HTTPX client interface, so you can use it as a drop-in replacement for `httpx.AsyncClient`.
Note that the implementation is partial and some features may not be supported yet.

### Browsers

`browser` takes a specific version, such as `'chrome142'`, or one of the aliases `'chrome'`, `'firefox'` and
`'okhttp'`. `list_browsers()` lists the versions, with the browser, version and operating system each one impersonates:

```python
from impit import list_browsers

for info in list_browsers():
    print(info['name'], info['browser'], info['version'], info['os'])  # chrome142 Chrome 142 macOS
```
