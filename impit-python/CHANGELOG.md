# Changelog

All notable changes to this project will be documented in this file.


## py-0.15.4 - 2026-12-02

#### Bug Fixes

- Follow RFC 6265 domain and path rules in the custom cookie jar (#636)
  - The custom cookie jar in the Python bindings stored every `Set-Cookie` as it came in. It now follows the RFC 6265 domain rules: a cookie with a `Domain` is only stored when that domain matches the host that sent it, an empty `Domain` is ignored, and a cookie without `Domain` is only sent back to the host that set it, not to its subdomains.  A `Domain` made only of dots is ignored too. Public suffixes (`com`, `co.uk`, `github.io`) are handled the way browsers do it, using both sections of the Public Suffix List through the `psl` crate: such a cookie is dropped, unless it comes from the host of that exact name, where it is stored as host-only.  Cookie paths were compared as a plain string prefix, so a cookie for `/foo` was also sent to `/foobar`. They now have to match up to a segment boundary.  `test_complex_cookies` used `Domain=.127.0.0.1` against httpbin, which is no longer stored, so it uses the httpbin host now.  A cookie with a `Domain` is stored with a leading dot, like `http.cookiejar` does it. File cookie jars such as `MozillaCookieJar` only keep `domain_specified` for those, so without the dot the cookie became host-only after a save and load.


- Honor Max-Age and apply the Secure and prefix rules when storing cookies (#633)
  - Brings the custom cookie jar of the Python bindings closer to RFC 6265 and its current draft update when storing cookies:  - `Max-Age` was ignored, so such cookies never expired and `Max-Age=0` did not remove a cookie. It now takes precedence over `Expires`, and an already expired cookie removes the stored one, the same way `CookieJar.extract_cookies` does. - A `Set-Cookie` header that fails to parse was stored as a `<cookie-name>` placeholder cookie. It is skipped now. - A `Secure` cookie is only stored from HTTPS or a loopback host, and a response from anywhere else can't replace an existing one. - The `__Secure-` and `__Host-` name prefixes are checked.


#### Features

- Add chrome155, chrome156 and chrome157 browser fingerprints (#616)

#### Security

- Update dependency soupsieve to v4 [security] (#621)
  - This PR contains the following updates:  | Package | Change | [Age](https://docs.renovatebot.com/merge-confidence/) | [Confidence](https://docs.renovatebot.com/merge-confidence/) | |---|---|---|---| | [soupsieve](https://redirect.github.com/facelessuser/soupsieve) | `2.10` → `4.0` | ![age](https://developer.mend.io/api/mc/badges/age/pypi/soupsieve/4.0?slim=true) | ![confidence](https://developer.mend.io/api/mc/badges/confidence/pypi/soupsieve/2.10/4.0?slim=true) |  ---  > [!WARNING] > Some dependencies could not be looked up. Check the warning logs for more information.  ---  ### Soup Sieve: Polynomial-time denial of service in the descendant combinator [CVE-2026-126190](https://nvd.nist.gov/vuln/detail/CVE-2026-126190) / [GHSA-mmhr-3c5m-f64f](https://redirect.github.com/advisories/GHSA-mmhr-3c5m-f64f)  <details> <summary>More information</summary>  #### Details ##### Summary  Matching a selector that uses the descendant combinator (`a b`) takes time that grows polynomially with how deeply the document is nested, and each extra descendant combinator in the selector raises the degree by one. A selector with `k` descendant combinators takes `O(n^(k+1))` time on a chain of `n` nested elements.  An attacker who controls the HTML or XML that an application passes to Soup Sieve (directly, or through Beautiful Soup's `select()`, `select_one()`, `css.select()`, etc.) can send a very small, deeply nested document that keeps a CPU busy for seconds to minutes against an ordinary selector such as `section div div`.  ##### Details  To match `a b`, Soup Sieve checks each element against `b` and then walks up through its ancestors looking for one that matches `a`. When the selector has more descendant combinators, the rest of the selector is tried again from each ancestor on that walk, and so on for every combinator. Nothing was reused between walks, so the same ancestors were matched against the same part of the selector over and over.  The worst case is when the leftmost part of the selector never matches, as in `section div div` against a document of nested `<div>` with no `<section>`: every walk goes all the way to the root and no search can stop early.  ##### Timings  Example timings with `html.parser` on Soup Sieve 3.0.4 and 4.0, using a document of nested `<div>` (5 bytes each) and no matches:  | Nesting depth | Input size | Selector | 3.0.4 | 4.0 | | --- | --- | --- | --- | --- | | 2,000 | 10 KB | `section div` | 1.6 s | 0.05 s | | 4,000 | 20 KB | `section div` | 5.1 s | 0.01 s | | 400 | 2 KB | `section div div` | 6.7 s | < 0.01 s | | 800 | 4 KB | `section div div` | 53.0 s | < 0.01 s | | 100 | 0.5 KB | `section div div div` | 2.5 s | < 0.01 s | | 200 | 1 KB | `section div div div` | 40.9 s | < 0.01 s |  None of these selectors use unusual syntax.  ##### Proof of concept  ```py import time import bs4 import soupsieve as sv  soup = bs4.BeautifulSoup('<div>' * 200, 'html.parser') t = time.process_time() sv.select('section div div div', soup) print(time.process_time() - t) ```  On affected versions, doubling the nesting depth multiplies the time by about 2^(k+1), where `k` is the number of descendant combinators: about 4x for `section div`, 8x for `section div div`, and 16x for `section div div div`.  ##### Impact  Applications are affected if they run selectors with descendant combinators against documents that untrusted users can influence, such as scrapers, HTML sanitizers or filters, and services that process uploaded or fetched markup. Descendant combinators are among the most common parts of CSS selectors, and a document of about 1 KB is enough to tie up a worker for close to a minute. Applications that only run selectors against trusted documents are not affected.  ##### Patches  Fixed in 4.0 by [facelessuser/soupsieve#351](https://redirect.github.com/facelessuser/soupsieve/pull/351). Whether an element is, or has an ancestor that is, a match for part of a selector depends only on its parent, so Soup Sieve now caches that result per element and relation for every element visited on the walk. Each descendant combinator is then linear in the size of the document. Results are unchanged, and ordinary documents are no slower.  Caching is enabled by default, so no changes are needed beyond upgrading. The `NOCACHE` flag is a temporary fallback for users who run into problems with caching, and it is planned for removal. It uses the old uncached matching, so selectors compiled with `NOCACHE` are still subject to polynomial time and shouldn't be used with descendant combinators on untrusted input.  ##### Workarounds  If users can't upgrade:  - Use as few descendant combinators as they can in selectors that run on untrusted documents. Where the structure of the document is known, the child combinator (`a > b`) only looks at the parent and is not affected. - Limit the size and nesting depth of untrusted documents before selecting on them. - Run selection on untrusted input with a time limit, for example in a worker process that can be stopped.  #### Severity - CVSS Score: 7.5 / 10 (High) - Vector String: `CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:H`  #### References - [https://github.com/facelessuser/soupsieve/security/advisories/GHSA-mmhr-3c5m-f64f](https://redirect.github.com/facelessuser/soupsieve/security/advisories/GHSA-mmhr-3c5m-f64f) - [https://nvd.nist.gov/vuln/detail/CVE-2026-126190](https://nvd.nist.gov/vuln/detail/CVE-2026-126190) - [https://github.com/facelessuser/soupsieve/pull/351](https://redirect.github.com/facelessuser/soupsieve/pull/351) - [https://github.com/facelessuser/soupsieve/commit/ff1a5ce7e5addc31626d7b6053511fecdb4f6320](https://redirect.github.com/facelessuser/soupsieve/commit/ff1a5ce7e5addc31626d7b6053511fecdb4f6320) - [https://github.com/facelessuser/soupsieve/releases/tag/4.0](https://redirect.github.com/facelessuser/soupsieve/releases/tag/4.0) - [https://github.com/advisories/GHSA-mmhr-3c5m-f64f](https://redirect.github.com/advisories/GHSA-mmhr-3c5m-f64f)  This data is provided by the [GitHub Advisory Database](https://redirect.github.com/advisories/GHSA-mmhr-3c5m-f64f) ([CC-BY 4.0](https://redirect.github.com/github/advisory-database/blob/main/LICENSE.md)). </details>  ---  ### Release Notes  <details> <summary>facelessuser/soupsieve (soupsieve)</summary>  ### [`v4.0`](https://redirect.github.com/facelessuser/soupsieve/releases/tag/4.0)  [Compare Source](https://redirect.github.com/facelessuser/soupsieve/compare/3.0.4...4.0)  #### 4.0  - **BREAK**: The contents of an HTML `template` are no longer treated as part of the document. Selectors do not descend into a `template`, and elements inside one can't see beyond it, which also applies to pseudo-classes such as `:lang()`, `:disabled`, and `:default`. `select` and `filter` will still reach the contents of a `template` when they are called on the `template` itself, for example `soup.template.select('p')`. See the   [FAQ](../faq.md#how-does-template-handling-work) for more information. - **BREAK**: The contents of an `iframe` are no longer treated as a separate document, as they are not one in a browser. Elements in an `iframe` are normal children, so `:root` does not match them, and `:default`, `:indeterminate`, `:checked`, `:dir()`, `:lang()`, and `:read-write` treat them like any other element. Recent versions of `html.parser`, `lxml`, and `html5lib` all escape the contents of an `iframe` like a browser does, so this mostly affects XHTML, Python versions that still don't escape such content in their specific `html.parser`, and elements added to an `iframe` by hand. `:-soup-contains()` now also includes the escaped text in an `iframe`. See the [FAQ](../faq.md#how-does-iframe-handling-work) for more information. - **NEW**: Update `:disabled` and `:enabled` to treat `option` and `optgroup` elements inside a disabled `select` as   disabled, following a recent HTML specification update. - **FIX**: Fix the subsequent-sibling combinator and `:has(~ ...)` never matching top level elements of a fragment   that has no root element, unless caching was disabled. - **FIX**: `:indeterminate` now treats a radio button group without a form as extending across the whole document instead of the top level element that contains it, and it no longer ignores radio buttons at the top level. - **FIX**: Fix `:default` to treat a `button` with a missing or invalid `type`, and an `input` with `type="image"`,   as submit buttons. - **FIX**: Fix `:in-range` and `:out-of-range` raising `TypeError` when the document contains an `input` without a   `type` attribute. - **FIX**: `:read-write` (and `:read-only`) now treat `contenteditable="plaintext-only"` elements as editing hosts and match the editable elements inside an editing host, following the nearest `contenteditable` state. - **FIX**: `:read-write` (and `:read-only`) now ignore `contenteditable` on non-HTML elements, such as an SVG `foreignObject`, as the attribute only applies to HTML elements. Such elements inherit the state of their parent. - **FIX**: `:checked` now only matches the last radio button with a `checked` attribute in a radio button group, as in a browser, where a group is the radio buttons with the same `name` and form, including the `form` attribute. `:default` still matches all of them, and the contents of a `template` are unaffected as they are not connected. - **FIX**: `:dir()` and `:defined` no longer affect the rest of the selector list they are in. Previously, a selector list that used either of them could not have its combinators cross an `iframe`, ignored the specified namespaces, and matched nothing in XML, not even the parts that didn't use them. They still do not match in XML, but   `:not(:dir(ltr))` and `:not(:defined)` now do. - **FIX**: `:default` and `:indeterminate` now honor the `form` attribute, which can associate a submit button or radio button with a form it is not in, or leave it without a form. It is ignored in a `template`, as in the HTML specification. Submit buttons outside of a form can now be its default button. - **FIX**: `:default`, `:checked`, and `:indeterminate` now handle a form inside a form like a browser. In HTML, a browser ignores the nested form and takes its end tag for that of the parent, which matters for parsers that keep the nested form, such as `html.parser`. In XHTML and in a `template`, nested forms are real forms. - **FIX**: `:checked` now matches the `option` that a browser would select. Without `multiple`, that is only the last `option` with a `selected` attribute in a `select`, and if there are none and the `select` shows a single option, the first `option` that is not disabled. `:default` still only considers the `selected` attribute. - **FIX**: Fix `[attribute!=value]` excluding values that only start with the specified value, and in XML documents,   `type` values that contain a newline. - **FIX**: Match the values of every attribute that the HTML specification lists as ASCII case insensitive (`rel`, `method`, `lang`, `dir`, ...) without ASCII case sensitivity on HTML elements in HTML documents, not just `type`.   Non-HTML elements are matched case sensitively. - **FIX**: `:dir()` now matches non-HTML elements, such as SVG and MathML, by the direction they inherit from their parent (the `dir` attribute only applies to HTML elements), and HTML elements inside them, such as in an SVG   `foreignObject`, by the direction of their ancestors. - **FIX**: Fix `:dir()` ignoring the value of an `input` with `dir="auto"` and a missing or empty `type`. - **FIX**: `:dir()` now uses a table generated from Unicode 18 instead of `unicodedata`, so results no longer depend on the Unicode version of the Python in use, and unassigned code points use their default direction. - **FIX**: `:dir()` now uses the value of an `input` with `dir="auto"` when `type` is `hidden`, `password`, `submit`,   `reset`, or `button`, as the HTML specification does. - **FIX**: `dir="auto"` and `bdi` now analyze the text of non-HTML elements, such as SVG and MathML, and only ignore HTML elements such as `script`, `style`, and `bdi`. The text directly in an `iframe` is analyzed as well, and the   contents of a `template`, which are not part of the document, are not. - **FIX**: `:dir()` no longer lets the contents of a `template` inherit direction from the `template` or its ancestors, as they are not part of the document. They are left to right unless they specify otherwise. - **FIX**: `:dir()` now matches a `bdi` element that is the root by its text instead of assuming left to right. - **FIX**: `:dir()` now treats any element without a parent element as left to right, not just the root. Before, all but the first top level element of a fragment parsed with `html.parser` never matched. - **FIX**: `:dir()` now accepts any identifier, as CSS requires, including escaped ones. Values other than `ltr` and   `rtl` do not match anything. - **FIX**: Respect namespaces provided by the parser when the root is not an HTML element, such as an `svg` element extracted from an `html5lib` document. Previously every element in such a tree was treated as an HTML element, which affected namespace selectors, namespaced attributes, and HTML specific pseudo-classes. - **FIX**: Fix `:lang()` treating an element with an empty `lang` or `xml:lang` attribute as having the language of   a tagged ancestor. - **FIX**: Cache forms without a default button when matching `:default` to avoid quadratic time on forms with   many non-default submit candidates. - **FIX**: Fix `:in-range` and `:out-of-range` matching elements whose value, `min`, or `max` has a trailing newline; per HTML, such values are not valid, so they are treated like a missing value and cannot be out of range. - **FIX**: Fix `:in-range` and `:out-of-range` raising `ValueError` when a date, month, week, or local date and time `input` has a year with more digits than Python will convert; such a year is now treated as invalid. - **FIX**: Fix `:in-range` and `:out-of-range` not recognizing a `datetime-local` value, `min`, or `max` that uses a   single space instead of `T` to separate the date and time. - **FIX**: Search a form only once for checked radio buttons when matching `:indeterminate` to avoid quadratic time   on forms with many radio button groups. - **FIX**: `:lang()` now uses the `lang` attribute of SVG elements, as the HTML specification does (with `xml:lang` taking precedence). Previously only `xml:lang` was considered for elements outside the HTML namespace. - **FIX**: `:defined` no longer matches HTML elements with an `is` attribute (customized built-in elements), which,   like custom elements, are undefined until they are registered. - **FIX**: Cache the index of each child when matching the general sibling combinator (`a ~ b` and `:has(~ b)`) to avoid quadratic time when the first matching sibling is far into a long list of siblings. - **FIX**: Match attribute values with the `i` modifier using ASCII case insensitivity. - **FIX**: Treat an `input` with an unknown `type`, such as `type="foo"`, as a text input in `:placeholder-shown`, `:read-write`, `:read-only` and `:dir()`, as an invalid `type` is in the Text state in the HTML specification. - **FIX**: Fix `:enabled` and `:disabled` never matching `input` elements with `type="hidden"`. - **FIX**: `:required` no longer matches `input` elements of types the `required` attribute does not apply to (`hidden`, `range`, `color`, `submit`, `image`, `reset` and `button`). Like in browsers, they match `:optional`. - **FIX**: Cache whether an element is or has a matching ancestor when matching the descendant combinator (`a b`) to avoid time that grows with the depth of the document to the power of the number of combinators.  ### [`v3.0.4`](https://redirect.github.com/facelessuser/soupsieve/releases/tag/3.0.4)  [Compare Source](https://redirect.github.com/facelessuser/soupsieve/compare/3.0.3...3.0.4)  #### 3.0.4  - **FIX**: Keep own and descendant text separate when combining `:-soup-contains()` and `:-soup-contains-own()`. - **FIX**: Cache resolved directionality when matching `:dir()` to avoid quadratic time on deeply nested   `dir="auto"` elements. - **FIX**: Fix `auto` handling in regard to `:dir()` selector. When an element with `dir="auto"` (or a `<bdi>`) contains no strong direction characters, it should be assumed as left-to-right and not assume the direction of the   parent. - **FIX**: Match numeric input ranges correctly when values or bounds use scientific notation. - **FIX**: Fix `:in-range` and `:out-of-range` raising `ValueError` for `week` inputs whose week-year is 10000 or   greater. - **FIX**: Fix `:nth-last-child(an+b of S)` matching the wrong elements when the first sibling tested does not   match `S`. - **FIX**: `escape()` now only leaves non-ASCII identifier code points unescaped, as defined by the CSS specification.   All other non-ASCII characters are escaped. - **FIX**: Allow unescaped U+0080 - U+009F characters in identifiers to match browser behavior. - **FIX**: Fix `:in-range` and `:out-of-range` treating `time` and `datetime-local` values with seconds as   invalid.  ### [`v3.0.3`](https://redirect.github.com/facelessuser/soupsieve/releases/tag/3.0.3)  [Compare Source](https://redirect.github.com/facelessuser/soupsieve/compare/3.0.2...3.0.3)  #### 3.0.3  - **FIX**: When matching with `>`, the `BeautifulSoup` object should not count as a parent. - **FIX**: Fix case where relative sibling matching under `:has(~)` would incorrectly match a sibling that came before   the target element.  ### [`v3.0.2`](https://redirect.github.com/facelessuser/soupsieve/releases/tag/3.0.2)  [Compare Source](https://redirect.github.com/facelessuser/soupsieve/compare/3.0.1...3.0.2)  #### 3.0.2  - **FIX**: Python versions less than 3.11.5 have broken possessive quantifiers, so require at least 3.11.5 for Soup Sieve 3.0+. 3.0 and 3.0.1 will be yanked from PyPI to avoid having the 3.0 series installed on Python < 3.11.5   which will cause the library to be broken.  ### [`v3.0.1`](https://redirect.github.com/facelessuser/soupsieve/releases/tag/3.0.1)  [Compare Source](https://redirect.github.com/facelessuser/soupsieve/compare/3.0...3.0.1)  #### 3.0.1  - **FIX**: Fix regression related to `[attribute!=value]` where previously it would match if the attribute was not present and recent changes broke that. Essentially, `[attribute!=value]` should be the same as   `:not([attribute=value])`.  ### [`v3.0`](https://redirect.github.com/facelessuser/soupsieve/releases/tag/3.0)  [Compare Source](https://redirect.github.com/facelessuser/soupsieve/compare/2.10...3.0)  #### 3.0  - **BREAK**: `:has()`, by default, now behaves according to CSS more strictly, disallowing complex selectors that use combinators and prevents nesting `:has()` within `:has()`. This gives a safer, more performant default for Soup Sieve. If in a safe environment, these restrictions can be lifted by passing the new `NOSTRICT` flag restoring   behavior to before 3.0. - **BREAK**: Custom selectors must be provided in order. If one custom selector depends on another custom selector, the custom selector dependency must be defined first in the dictionary. This eliminates recursive processing of custom selectors. Users are encouraged to pre-compile custom selectors via   `my_selectors = soupsive.CustomSelectors({custm: selector, ...})`. - **NEW**: Drop Python 3.10. - **NEW**: Aggressively use possessive quantifiers and atomic groups in CSS pattern parsing to reduce backtracking. - **NEW**: Eliminate recursion within the parser and the matcher. - **NEW**: Expose new parameter `max_selectors` that can be used to control the maximum allowed selectors in a given   input. - **FIX**: A CSS escape that is a surrogate, or past the Unicode range, is `U+FFFD`. ([#&#8203;307](https://redirect.github.com/facelessuser/soupsieve/issues/307))  </details>  ---  ### Configuration  📅 **Schedule**: (UTC)  - Branch creation   - At any time (no schedule defined) - Automerge   - At any time (no schedule defined)  🚦 **Automerge**: Disabled by config. Please merge this manually once you are satisfied.  ♻ **Rebasing**: Whenever PR becomes conflicted, or you tick the rebase/retry checkbox.  🔕 **Ignore**: Close this PR and you won't be reminded about this update again.  ---  - [ ] <!-- rebase-check -->If you want to rebase/retry this PR, check this box  ---  This PR was generated by [Mend Renovate](https://mend.io/renovate/). View the [repository job log](https://developer.mend.io/github/apify/impit).  <!--renovate-debug:eyJjcmVhdGVkSW5WZXIiOiI0NC4yMjguMCIsInVwZGF0ZWRJblZlciI6IjQ0LjIyOC4wIiwidGFyZ2V0QnJhbmNoIjoibWFzdGVyIiwibGFiZWxzIjpbXX0=-->  ---------


- Dependency sweep (#624)
  - ## Summary Dependency sweep — in-range freshening (no security floor reached a clean in-range fix this run; see flags below): - `tough-cookie` 6.0.2 → 6.1.0 (impit-node) - `es-toolkit` 1.53.1 → 1.53.2 (impit-node, transitive) - `coverage`, `mypy`, `mypy-extensions`, `pytest`, `pytest-asyncio`, `ruff` — dev/docs-group bumps (impit-python)  ## ✅ Dismissed (don't apply to our usage) - `soupsieve` (high) — not_used: transitive via `furo`'s `docs` dependency group. Every test job runs `uv sync --no-group docs`, so this group is never installed there; the one job that *does* install it (`docs.yaml` → Sphinx build) uses `actions/setup-python` with `python-version: 3.x`, which resolves to the newest CPython (≥3.11.5) — so it always gets the already-patched `soupsieve` 4.0.1, never the locked `2.10` copy. ([alert #140](https://github.com/apify/impit/security/dependabot/140)) - `soupsieve` (medium) — same rationale as above. ([alert #139](https://github.com/apify/impit/security/dependabot/139)) - `soupsieve` (high) — same rationale as above. ([alert #138](https://github.com/apify/impit/security/dependabot/138))  ## 🚩 Flagged — needs review - `minimatch` 10.2.6 → 11.0.1 (medium) — CAPPED by `typedoc@0.28.20` (its latest published release), which still declares `minimatch: ^10.2.5`. No newer `typedoc` exists yet with a `minimatch@11` dependency, and forcing an override would cross a major `typedoc` itself hasn't adopted. Dev-only (`typedoc`/`typedoc-plugin-mdn-links` doc generation), but the docs workflow runs on every PR (including forks) with no path filter, so a malicious PR touching typedoc's include/exclude globs is a plausible (if narrow) reach. No tracking PR found. ([alert #137](https://github.com/apify/impit/security/dependabot/137)) - `rustls` < 0.23.46 (low) — **not actually reached by the automated floor check**: `Cargo.lock` pins `rustls` to a `git` source (`github.com/apify/rustls`, rev `2b5779e2…`), not a crates.io version, so the registry-based floor comparison silently reported `locked=(not,in,lockfile)`. Manually confirmed the pinned rev is apify's fork of `rustls` v0.23.45 (`git log` on the fork shows no `Prepare 0.23.46` commit and doesn't contain upstream's fix commits `8fa0dc5d…`/`f04804fa…`), so **the vulnerable code is still present**. Both advisories are client-reachable here: `impit/Cargo.toml` builds `rustls` with a custom `impit` feature (`features=["impit"]` → `aws_lc_rs, ring, brotli, zlib`), i.e. Brotli certificate decompression is compiled in and impit is an HTTP client that talks to arbitrary/untrusted servers. Fixing this needs a new commit in the **`apify/rustls`** fork that merges upstream `v0.23.46`+ on top of `impit-main`, then bumping the `rev=` in this repo's `Cargo.toml`/`Cargo.lock` — out of scope for this repo-only sweep. ([alert #135](https://github.com/apify/impit/security/dependabot/135)) - `rustls` < 0.23.46 (low) — same root cause and same fix as above (Brotli cert-decompression memory-exhaustion advisory). ([alert #133](https://github.com/apify/impit/security/dependabot/133))  🤖 Generated with [Claude Code](https://claude.com/claude-code)


- Lower the dependency cooldown back to 1 day (#626)
  - Puts the dependency cooldown back to 1 day, for both pnpm and Renovate.  With 7 days here and 1 day in the repos that publish our shared packages, a fresh `@apify/*` release can require a dependency version this repo isn't allowed to install yet. That's what broke the docs deploy in apify-cli: the theme asked for `algoliasearch@^5.64.0` when no version in that range was a week old. A week also eats most of the time we have to ship security bumps.



## py-0.15.3 - 2026-11-11

#### Features

- Add per-request redirect options (#614)
  - Redirects are now followed by impit instead of reqwest, so every request method takes `follow_redirects` and `max_redirects` (closes #603).



## py-0.15.2 - 2026-11-09

#### Bug Fixes

- Never send HTTP/3 requests past the proxy (#598)
  - My agent got freaked by the weird http3 + proxy behavior. This is an attempt to clean it up so it returns an error and doesn't silently change behavior.  ## AI Summary  HTTP/3 through a proxy isn't supported, and the docs say so. That was decided in #246 and #364, documented in #373, and reqwest tracks it upstream as seanmonstar/reqwest#2833. This PR doesn't try to add that support. It makes the unsupported combination fail safe instead of quietly sending traffic from the machine's own IP address.  The change only matters when **HTTP/3 is enabled and a proxy is set**, whether through `with_proxy` / `proxyUrl` or through `HTTPS_PROXY` / `ALL_PROXY`. Everything else behaves as before, including the default, where HTTP/3 is off.  ## What `master` does with HTTP/3 and a proxy  | Request | On `master` | |---|---| | `http3_prior_knowledge` | Every request goes straight to the target over QUIC from the real IP. The proxy is never used. | | Not forced, and the host advertises h3 in its DNS HTTPS record | `H3Engine` looks the record up directly at `8.8.8.8`, which already exposes the hostname from the real IP. The request then goes out over QUIC from the real IP too. | | Not forced, and the host advertises h3 only through `Alt-Svc` | The first request goes through the proxy. impit then caches the host as h3-capable, and every later request to it leaks. A quick one-request test looks fine. |  None of these cases logs anything or returns an error.  I reproduced this on `master` with a local logging CONNECT proxy and `https://www.google.com/`. The forced request never reached the proxy. strace showed QUIC packets going directly to `142.251.153.119:443`, and the DNS lookups going to `8.8.8.8` / `8.8.4.4`.  ## With this PR  - When the client is built with a proxy, HTTP/3 is disabled and a warning is logged. All traffic goes through the proxy over TCP (HTTP/2 or HTTP/1.1), and no lookups go directly to `8.8.8.8`. - A request with `http3_prior_knowledge` fails with `Http3Disabled`, whose message now mentions the proxy. It no longer goes out directly. - A proxy that comes only from `HTTPS_PROXY` / `ALL_PROXY` is covered too. On `master` it leaks the same way, and the docs don't mention it.  The PR also removes `.with_http3()` from the `ImpitBuilder` doc example, which combined it with a proxy.  ## Not changed  - HTTP/3 still can't go through a proxy. That's blocked in reqwest. - `NO_PROXY` isn't considered. If any proxy is set, HTTP/3 is off for all hosts. That's a deliberately conservative choice. - I disable HTTP/3 rather than fail at build time, so existing `http3: true` + proxy setups keep working over HTTP/2. That's easy to flip to an error if you'd prefer. - The unused QUIC endpoint that reqwest sets up whenever the `http3` feature is compiled in is handled separately in #595.  🤖 Generated with [Claude Code](https://claude.com/claude-code)


- Don't crash when the interpreter exits during a result delivery (#607)
  - Waits for in-flight async results in an atexit hook so tokio threads don't get killed by interpreter finalization on Python < 3.13.8 (closes #606).


#### Features

- Make HTTP/3 opt-in in the Rust crate (#595)
  - Found out about this during profiling my Rust Actors based on [crawlee-rs](https://github.com/apify/crawlee-rs). The feature in cargo.toml is [causing this in reqwest](https://github.com/seanmonstar/reqwest/blob/8e1c8061e5dd936762dcef08a64ef2cff584b295/src/async_impl/client.rs#L653)  ``` TlsBackend::BuiltRustls(conn) => {     #[cfg(feature = "http3")]     {         let mut h3_tls = conn.clone();         h3_tls.alpn_protocols = vec!["h3".into()];         h3_connector = build_h3_connector(resolver.clone(), h3_tls, ...)?;     } ```  ## AI Summary  reqwest's `http3` feature makes every client that uses `use_preconfigured_tls` build an HTTP/3 connector, even when HTTP/3 is never used. That means a quinn endpoint per client: a UDP socket, a driver task, and a zeroed receive buffer of at least 2 MB.  In a CPU profile of a Rust Instagram scraper that builds one impit client per proxy session, this endpoint setup took **~6% of all CPU**, for a protocol it never uses.  HTTP/3 support is now behind a new `http3` feature of the `impit` crate: - With the feature off, clients skip the QUIC setup, and `hickory-*` and `tokio` aren't needed. - The crate builds without `--cfg reqwest_unstable`. - `impit-node` and `impit-python` enable the feature, so their `http3` option behaves as before. - For Rust users, `with_http3()` now needs `features = ["http3"]`. It's removed from the README and doc examples.  CI now also runs `cargo test -p impit --features http3`, and the docs are built with the feature on.  The proxy fix that used to be part of this PR is now #598. Whichever of the two lands second needs `#[cfg(feature = "http3")]` on #598's test, which calls `with_http3()`.  🤖 Generated with [Claude Code](https://claude.com/claude-code)


- Add firefox158 browser fingerprint (#587)

#### Security

- Dependency sweep — security bumps + lockfile refresh (#600)
  - ## Summary Dependency sweep — security bumps + in-range freshening (all within existing ranges): - `certifi` 2026.2.25 → 2026.10.23 (critical — was within the vulnerable range `>= 2019.03.09, < 2026.10.19`) - `setuptools` 83.0.0 → 84.2.1 (low — was within the vulnerable range `>= 38.2.2, < 84.1.0`) - Plus in-range freshening of the rest of `impit-python/uv.lock` (dev/docs tooling: pytest, ruff, mypy, sphinx, etc.) — lockfile-only, no `pyproject.toml` range changes.  🤖 Generated with [Claude Code](https://claude.com/claude-code)



## py-0.15.1 - 2026-10-22

#### Bug Fixes

- Bump apify/rustls to verify ML-DSA signatures (#574)
  - Bumps apify/rustls to `5ce0417` (apify/rustls#26), which checks ML-DSA signatures with rustls-webpki's real verifiers instead of an Ed25519 placeholder. Servers with ML-DSA certificates now connect, as they do in Chrome, and the ClientHello is unchanged.  Also updates the `types.rs` comment that said these handshakes fail.  fmt, clippy and `cargo test -p impit` pass locally.


- Send the GREASE extension once in chrome100–116 and ios18 (#577)

- Match real Firefox's ClientHello in the firefox profiles (#578)
  - Part of #576.  - The Firefox profiles' `extension_order` left out five extensions, so they were shuffled on every connection and JA3 changed per request. This adds `DelegatedCredentials` and `RecordSizeLimit` to `ExtensionType` and completes the lists from real Firefox 128/133/135/144 captures. The order is now fixed and JA3 matches real Firefox; JA4 is unchanged. - `record_size_limit` is 16385 in firefox133/135/144 (was 4001). - firefox128: real Firefox 128's cipher order, and P-521 in `supported_groups`.  A new test builds each Firefox profile's ClientHello and checks it against real Firefox's JA3.


- Preserve response read error types (#580)
  - ## Summary  - Preserve the `reqwest` error classification when sync and async Python response reads buffer a body, matching the existing classifier used by other read paths. - Add regression tests for truncated responses in both `read()` and `aread()`.


- Keep a custom `Content-Type` when sending form data (#583)
  - When you pass a `dict` to `data=`, the Python client sets `Content-Type: application/x-www-form-urlencoded` on the request. It does this unconditionally, so a `Content-Type` header you pass in `headers=` gets replaced, for example `application/x-www-form-urlencoded; charset=utf-8`. If your header key uses a different case, such as `content-type`, both entries end up in the request header map, and which one is sent depends on the hash map iteration order.  This change adds the default `Content-Type` only when the request headers don't already contain one (compared case-insensitively). This matches `httpx`, where an explicit `Content-Type` takes precedence over the one derived from `data=`.  ### Changes  - `impit-python/src/request.rs`: in `to_body`, skip the default form `Content-Type` if the caller already set the header. - `impit-python/test/basic_client_test.py`, `impit-python/test/async_client_test.py`: add `test_form_keeps_custom_content_type`. The tests send a form with a custom `Content-Type` to the local echoing server and check the header that arrives.  ### Testing  - Without the fix, both new tests fail: the echoed request contains `content-type: application/x-www-form-urlencoded` without the `charset` parameter. - With the fix, both new tests pass.


- Keep the browser's signature algorithms when ignoring TLS errors (#589)
  - With `ignoreTlsErrors` / `ignore_tls_errors` on, the ClientHello advertised `NoVerifier`'s default signature algorithms instead of the browser profile's, so its JA4 no longer matched the impersonated browser.


- Bump rustls-webpki and webpki-root-certs after emSign CA incident (#591)
  - - Bump `rustls-webpki` 0.103.15 → 0.103.16 (rejects the compromised emSign intermediates) - Bump `webpki-root-certs` 1.0.6 → 1.0.10 (drops the emSign ECC Root CA - G3 root)



## py-0.15.0 - 2026-10-13

#### Features

- Send HTTP/2 `HEADER_TABLE_SIZE` and `MAX_CONCURRENT_STREAMS` from browser fingerprints (#560)
  - Uses the new reqwest HTTP/2 settings (pinned to git until released) and fixes the WINDOW_UPDATE of older Chrome and Firefox profiles.


- Add support for Python 3.15 (#569)
  - Builds `impit-python` wheels for CPython 3.15 and 3.15t, runs the Python code checks on 3.15, and adds the 3.15 classifier.


#### Security

- Security bump — urllib3 2.8.0 (impit-python) (#558)
  - ## Summary Dependency sweep — security bumps (within existing ranges): - `urllib3` 2.7.0 → 2.8.0 (high) — fixes [alert #124](https://github.com/apify/impit/security/dependabot/124), [alert #125](https://github.com/apify/impit/security/dependabot/125), [alert #126](https://github.com/apify/impit/security/dependabot/126)  🤖 Generated with [Claude Code](https://claude.com/claude-code)



## py-0.14.1 - 2026-09-07

#### Bug Fixes

- Update cached Alt-Svc support (#536)
  - ## Why  Alt-Svc `h3` discovery first records a host as not h3-capable, then needs to upgrade that cached value when the response advertises HTTP/3.  ## Verification  - Before: `cargo test -p impit http3::tests::alt_svc_discovery_updates_cached_h3_support -- --exact` failed because the cached `false` value was retained. - After: `cargo test -p impit` passes, including the cache-upgrade regression test. - `cargo fmt --check` - `cargo clippy -p impit --all-targets -- -D warnings`


#### Performance

- Remove redundant allocations and copies from the request and response hot paths (#538)
  - Cuts per-request work across the Rust core and both bindings: the browser fingerprint is no longer cloned twice per request during header assembly, response bodies are no longer copied repeatedly in the Python bindings, the HTML prescan is skipped for responses that cannot contain a meta tag, and the Node JS wrapper stops marshalling the response headers across the napi boundary twice.



## py-0.14.0 - 2026-08-25

#### Features

- Add `chrome151` browser fingerprint (#510)
  - Adds a `chrome151` fingerprint. Closes #508.  Relative to `chrome142` the only wire-level TLS difference is that Chrome now leads its `signature_algorithms` list with the three ML-DSA codepoints `0x0904`/`0x0905`/`0x0906`, which is the entire reason `chrome142` produces a different JA4 from current Chrome. Ciphers, extensions, key exchange groups, ALPN, ALPS, ECH and the HTTP/2 settings are unchanged.


- Support streaming request bodies (#514)
  - Adds `ImpitBody`, letting the core crate stream request bodies into reqwest instead of always buffering them; bindings support comes in follow-ups.


- Stream iterator request bodies (#515)
  - Lets `content=` take a sync or async iterable of byte chunks and streams it into the request instead of buffering it; stacked on #514.



## py-0.13.2 - 2026-08-05

#### Bug Fixes

- Fix panic on a malformed server cookie (#491)
  - Malformed cookies are silently ignored like in JS version.


- Decode header values per-ecosystem (Python/JS), expose httpx-style Response.headers (#492)

- Add `raise_for_status` to type stub (#501)
  - The method is implemented and works at runtime, but was missing from the type stub, so type checkers were complaining.


- Align `Browser` literal with the fingerprints actually supported at runtime (#509)


## py-0.13.1 - 2026-06-25

#### Bug Fixes

- Cookie domain matching (#488)
  - Replace substring match by matching according to [RFC 6265, §5.1.3](https://www.rfc-editor.org/rfc/rfc6265#section-5.1.3). Add test.  # Issues: Closes: #473  ---------



## py-0.13.0 - 2026-06-19

#### Bug Fixes

- Decode non-ASCII response header values as ISO-8859-1 (#434)

- Use browser-matching multipart boundary format (#435)
  - Moves multipart boundary generation from JS to Rust where the browser fingerprint is available. Each browser profile now produces boundaries matching the real browser format:  - Chrome: `----WebKitFormBoundary` + 16 alphanumeric chars - Firefox: `----geckoformboundary` + two random uint64 hex values - OkHttp: UUID v4 (`xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx`) - No fingerprint: `----formdata-impit-*` (default, unchanged)  The boundary is generated lazily — the NAPI call only happens when the body is actually a `FormData` instance. The method is not exposed in public types.


- Migrate `http3` DNS lookup from `hickory-client` to `hickory-resolver` (#454)
  - `impit/src/http3.rs` only used hickory to fire a single HTTPS-record DNS query against a hard-coded `8.8.8.8:53` for h3 discovery. Migrated that to `hickory-resolver 0.26.1`, which: - pulls in the patched `hickory-proto 0.26.1`, - uses the system DNS config instead of hard-coding Google's resolver, - drops the manual background-task plumbing and `Drop` impl since the resolver manages its own connections.  API shifts handled along the way: `Record::data()` → `Record.data` (now a public field), `SVCB::svc_params()` → `SVCB.svc_params` (public field).


- Share browser-string resolution across sync and async clients (#481)
  - The sync and async Python clients each hand-maintained their own `browser` string → fingerprint match, and the two had drifted. The async client mapped `chrome124` to the `chrome_125` fingerprint (mislabeled, even though a real `chrome_124` fingerprint exists in the core database), while the sync client didn't recognize `chrome124` at all and fell back to `panic!("Unsupported browser")`, aborting across the FFI boundary instead of raising a catchable Python exception.  The bare `chrome` alias is intentionally left at `chrome_125` in both clients to preserve current behavior and the pinned JA4 test.


- Raise on mid-stream body errors instead of silent EOF (#482)
  - Mid-stream body errors (connection reset, truncated chunked transfer) were mapped to `StopIteration`/`StopAsyncIteration`, which signal normal end-of-iteration — so `for`/`async for` ended silently and callers processed partial bodies as complete (a silent data-integrity bug, [#475](https://github.com/apify/impit/issues/475)). Both sync and async iterators now propagate the classified `ImpitError` as a real exception and set the consumed/closed flags consistently with the clean-EOF branch.  Streamed truncation surfaces in reqwest as a `Decode`-kinded error rather than `Body`, so the existing unexpected-EOF classification missed it and fell through to the catch-all `HTTPError`. The guard is widened to cover `is_decode()`, so truncated streams now raise `RemoteProtocolError`, matching httpx.  Verified against a vanilla server that truncates the body mid-response; added sync + async regression tests.


#### Features

- Better errors for Node.JS bindings (#406)
  - Closes https://github.com/apify/impit/issues/397.


- Add new OkHTTP fingerprints  (#416)
  - Adds profiles for emulating the fingerprints of the OkHTTP library (JVM / Android HTTP client).


- Return the `vanillaFallback` option as an alternative for failing requests (#441)
  - The `vanillaFallback` option has been noop in a few of the latest versions of `impit`. The changes from this PR return this feature to support, e.g., servers with old TLS stacks that uncover some of the emulation discrepancies and cause the requests to fail.


- Add iOS 18 system TLS fingerprint (#465)
  - Adds an iOS 18 system TLS fingerprint as `Browser::Ios18` (string: `"ios18"`).



## py-0.12.0 - 2026-03-06

#### Features

- Add HTTP/2 SETTINGS fingerprinting (#386)
  - Adds custom HTTP2 profiles to the emulated browser fingerprints.  ---------


- Support `timeout=None` to disable timeout (#402)
  - Updates the timeout handling in Python. The default behaviour stays the same, but passing timeout=None now disables the timeout (either client-wide or for the current request). This aligns impit with how httpx handles timeouts.  ---------


#### Refactor

- Replace scraper with lol_html for HTML charset prescanning (#398)
  - Replaces `scraper` dependency with a more lightweight HTML parser from `lol_html`. Adds regression tests to ensure the behaviour stays the same.  ---------



## py-0.10.0 - 2026-02-10

#### Bug Fixes

- Proxy authenticates with empty password (#327)

- Authenticate with HTTPS proxy and HTTP target (#333)
  - Propagates upstream fixes from `reqwest`.


- Do not panic on missing attributes for encoding-related `meta` elements (#346)
  - Ignores encoding-related `meta` elements with missing `content` or `charset` attributes.  Related to #344


- Use the `rustls` `Verifier` / `CryptoProvider` cache with custom fingerprints (#371)
  - Speeds up repeated client instantiation and lowers the memory footprint if the custom fingerprints are used.  Related to #370


- Allow removing impersonated headers by passing empty string (#382)
  - Users can now remove impersonated headers (like `Sec-Fetch-User`) from requests by passing an empty string as the header value. When an empty string is provided, the header is filtered out before the request is sent.  This enables users, e.g., to manually control which `Sec-Fetch-*` headers should be included in their requests, addressing use cases where the default impersonated headers don't match the actual request context.


#### Features

- Enable `TRACE` method in the bindings (#328)
  - Unifies all clients by enabling the `trace` method in all of them. Required for type parity (`HttpMethod`) in downstream repositories - Crawlee et al.


- Use rustls-platform-verifier for system CA support (#357)
  - Replaces the static `webpki-roots` dependency with `rustls-platform-verifier` to enable `impit` to rely on the operating system's trust store.  ---------


- Custom fingerprint support (#366)
  - Extracts all fingerprinting logic (from e.g. the `rustls` patch) to `impit`. Prepares the codebase for new, non-hardcoded browser fingerprints.  Related to #99


- Add more Chrome and Firefox fingerprints (#367)
  - Adds more browser fingerprints and passes these to the Node.JS and Python bindings.



## py-0.9.2 - 2025-11-13

#### Bug Fixes

- Treat unexpected EOF error as `RemoteProtocolError` (#314)
  - Related to https://github.com/apify/apify-sdk-python/issues/672



## py-0.9.1 - 2025-11-13

#### Bug Fixes

- Raise Python exception on response body read error (#313)
  - Originally, Python Impit bindings would return a response with an empty body on a body read error. This didn't make much sense and caused issues in the downstream dependencies. Now we rethrow the error so it can be properly handled.  Closes https://github.com/apify/apify-sdk-python/issues/672



## py-0.9.0 - 2025-11-11

#### Bug Fixes

- Align anonymous client API with httpx (#310)

#### Refactor

- Introduce `ImpitRequest` struct for storing all request-related data (#307)
  - Refactors the `impit.make_request` method by splitting it into `build_request` and `send`.  Prerequisite for the solution to #227 proposed in https://github.com/apify/impit/issues/227#issuecomment-3184109259



## py-0.8.0 - 2025-10-22

#### Features

- Add support for Python 3.14, drop support for Python 3.9 and PyPy (#289)


## py-0.7.3 - 2025-10-17

#### Bug Fixes

- Do not panic on constructor param errors (#285)
  - Introduces better error handling for constructor parameter errors.


#### Features

- Add `json()` method for `Response` object (#277)
  - Adds a `Response.json()` method that parses `Response.text` using the native `json` module.



## py-0.6.1 - 2025-09-03

#### Features

- Include error message in `ConnectError` (#258)
  - Injects `cause` to the `ConnectError` display string. This allows for better error introspection in dependent packages.  Unblocks https://github.com/apify/crawlee-python/pull/1389/



## py-0.6.0 - 2025-09-02

#### Bug Fixes

- Fallback to HTTP/2 on HTTP3 DNS error (#255)
  - Makes DNS client in HTTP/3 record resolution optional. If the initial connection fails with `Error`, impit will return `false` for every call to `host_supports_h3` (unless, e.g. `alt-svc` header has been registered for this domain).


#### Features

- Add `local_address` option to `Impit` constructor (#225)
  - Adds a `local_address` option to the Impit HTTP client constructor across all language bindings (Rust, Python, and Node.js), allowing users to bind the client to a specific network interface. This feature is useful for testing purposes or when working with multiple network interfaces.



## py-0.5.4 - 2025-08-26

#### Features

- Improve error typing for certain HTTP errors (#250)
  - Improves error typing (mostly for Python version) on HTTP (network / server) errors and aligns the behaviour with HTTPX.



## py-0.5.3 - 2025-08-13

#### Bug Fixes

- Allow passing request body in all HTTP methods except `TRACE` (#238)


## py-0.5.2 - 2025-08-11

#### Bug Fixes

- Resolve blocking behavior in synchronous `Client` while reading response (#234)
  - - Resolve blocking behavior for read stream `Response` for `impit.Client`


#### Features

- Add constructor for `Response` (#233)
  - - Add constructor for `Response`. This can be useful when creating tests and mocks. - Allow to set custom attributes in `Response`  ---------



## py-0.5.1 - 2025-08-05

#### Bug Fixes

- Resolve blocking behavior in `impit.Client` during multithreaded operations (#230)


## py-0.5.0 - 2025-07-30

#### Bug Fixes

- Log correct timeout duration on `TimeoutException` (#222)
  - Logs the default `Impit`-instance-wide timeout if the request-specific timeout is missing.



## py-0.4.1 - 2025-07-22

#### Bug Fixes

- Exception class types are inheriting from `Exception` (#207)

- Fix cookies with attributes 'SameSite' and `domain` (#213)

#### Refactor

- Improve thread safety, make `Impit` `Sync` (#212)


## py-0.4.0 - 2025-07-07

#### Bug Fixes

- Fix the data types for `rest` and `version` with which the `Cookie` object is created. (#202)
  - Fix the data types with which a `Cookie` object is created, such as `rest` and `version`.


#### Features

- Add `(Async)Client.stream()` method for Python (#201)
  - Adds `stream` support for `Client` and `AsyncClient`. Implements for `Response` support for the `read` and `iter_bytes` methods, and their counterparts `aread` and `aiter_bytes` according to the `httpx` API  closes https://github.com/apify/impit/issues/142



## py-0.3.0 - 2025-06-25

#### Features

- Add support for custom cookie store implementations (#179)
  - Allows to pass custom cookie store implementations to the `ImpitBuilder` struct (using the new `with_cookie_store` builder method). Without passing the store implementation, `impit` client in both bindings is by default stateless (doesn't store cookies).  Enables implementing custom support for language-specific cookie stores (in JS and Python).


- Show the underlying `reqwest` error on unrecognized error type (#183)
  - Improve error logs in bindings by tunneling the lower-level `reqwest` errors through to binding users.


- Support `socks` proxy (#197)
  - Enables support for `socks` proxies to `impit-node`. This theoretically enables `socks` proxies for CLI and the Python binding as well, but this behaviour is untested due to a lack of working socks proxy server implementations in Python.


- Support for custom cookie stores for Python (#182)
  - Adds `cookie_jar` constructor parameter for `Client` and `AsyncClient` classes, accepting `http.cookiejar`'s `CookieJar` (or a custom implementation thereof, implementing at least `setCookie(cookie: http.cookiejar.Cookie)` and `iter(): Cookie[]`.  impit will write to and read from this custom cookie store.  Related to #123


- Client-scoped `headers` option (#200)
  - Adds `headers` setting to `Impit` constructor to set headers to be included in every request made by the built [`Impit`] instance.  This can be used to add e.g. custom user-agent or authorization headers that should be included in every request. These headers override the "impersonation" headers set by the `with_browser` method. In turn, these are overridden by request-specific `headers` setting.



## py-0.2.3 - 2025-05-09

#### Features

- Add context manager interface for `Client` and `AsyncClient` (#176)
  - Enables using `AsyncClient` and `Client` constructors as context managers inside the `with statements`. Closes #174



## py-0.2.2 - 2025-05-07

#### Bug Fixes

- Reenable HTTP/3 features in JS bindings (#57)
  - Recent package updates might have broken the `http3` feature in Node.JS bindings. This PR solves the underlying problems by building the reqwest's `Client` from within the `napi-rs`-managed `tokio` runtime.  Adds tests for `http3` usage from Node bindings.  Removes problematic Firefox header (`Connection` is not allowed in HTTP2 and HTTP3 requests or responses and together with `forceHttp3` was causing panics inside the Rust code).


- `response.encoding` contains the actual encoding (#119)
  - Parses the `content-type` header for the `charset` parameter.


- Case-insensitive request header deduplication (#127)
  - Refactors and simplifies the custom header logic. Custom headers now override "impersonated" browser headers regardless on the (upper|lower)case.


#### Features

- Add `ReadableStream` in `Response.body` (#28)
  - Accessing `Response.body` now returns an instance of JS `ReadableStream`. This API design matches the (browser) Fetch API spec. In order to correctly manage the `Response` consumption, the current codebase has been slightly refactored.  Note that the implementation relies on a prerelease version of the `napi-rs` tooling.


- Add Python bindings for `impit` (#49)
  - Adds Python bindings for `impit`. The interface is inspired by the `httpx` library (in the same way the JS bindings' interface is inspired by `fetch`, i.e. the end goal is to provide an almost drop-in replacement with extra features).


- Use `thiserror` for better error handling DX (#90)
  - Adds `std::error::Error` implementation with `thiserror`. This should improve the developer experience and error messages across the monorepo.


- Allow passing binary body to the `data` parameter (#103)
  - Following the discussion under #97 , this PR widens the type accepted by the `data` parameter.  `data` now accepts both a `dict[str,str]` and a binary representation of the request body. This PR intentionally doesn't update the recently added typings in the `impit.pyi` file, as this behaviour (accepting the binary body) is considered deprecated in the `httpx` library we use as the design master.


- Make `ImpitPyResponse` public for Python with the name `Response` (#110)
  - - Make `ImpitPyResponse` public for Python with the name `Response`. This will improve type handling and code navigation in the IDE  ---------


- Add `url` and `content` property for `Response`, smart `.text` decoding, options for redirects  (#122)
  - Adds `url`, `encoding` and `content` properties for `Response`. Decodes the response using the automatic encoding-determining algorithm. Adds redirect-related options.  ---------


- `response.headers` is a `Headers` object (#137)
  - Turns the `response.headers` from a `Record<string, string>` into a `Headers` object, matching the original `fetch` API.


- Better errors (#150)
  - Improves the error handling in `impit` and both the language bindings. Improves error messages.  For Python bindings, this PR adds the same exception types as in `httpx`.


- Switch to `Vec<(String, String)>` for request headers (#156)
  - Allows sending multiple request headers of the same name across all bindings / tools.  Broadens the `RequestInit.headers` type in the `impit-node` bindings. Closes #151



## 0.1.5 - 2025-01-23

#### Bug Fixes

- Use replacement character on invalid decode (#25)
  - When decoding incorrectly encoded content, the binding now panics and takes down the entire JS script. This change replaces the incorrect sequence with the U+FFFD replacement character (�) in the content. This is most often the desired behaviour.



<!-- generated by git-cliff -->

