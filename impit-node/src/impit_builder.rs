use std::time::Duration;

use impit::{
  fingerprint::database,
  impit::{ImpitBuilder, RedirectBehavior},
};

use napi::bindgen_prelude::{Either, Null, Object};
use napi_derive::napi;

use crate::cookies::NodeCookieJar;

/// Supported browsers for emulation.
///
/// **Warning:** `chrome100` to `chrome116`, `chrome125`, `firefox128` and the `okhttp` profiles don't offer
/// post-quantum key exchange. Use them only if you need to emulate these legacy clients.
///
/// See {@link ImpitOptions.browser} for more details and usage.
#[napi(string_enum = "lowercase")]
pub enum Browser {
  Chrome,
  Chrome100,
  Chrome101,
  Chrome104,
  Chrome107,
  Chrome110,
  Chrome116,
  Chrome124,
  Chrome125,
  Chrome131,
  Chrome133,
  Chrome136,
  Chrome142,
  Chrome151,
  Chrome155,
  Chrome156,
  Chrome157,
  Firefox,
  Firefox128,
  Firefox133,
  Firefox135,
  Firefox144,
  Firefox158,
  OkHttp,
  OkHttp3,
  OkHttp4,
  OkHttp5,
  Ios18,
}

/// Options for configuring an {@link Impit} instance.
///
/// These options allow you to customize the behavior of the Impit instance, including browser emulation, TLS settings, proxy configuration, timeouts, and more.
///
/// If no options are provided, default settings will be used.
///
/// See {@link Impit} for usage.
#[derive(Default)]
#[napi(object)]
pub struct ImpitOptions<'a> {
  /// What browser to emulate.
  ///
  /// @default `undefined` (no browser emulation)
  pub browser: Option<Browser>,
  /// Ignore TLS errors such as invalid certificates.
  ///
  /// @default `false`
  pub ignore_tls_errors: Option<bool>,
  /// Whether to fallback to a vanilla user-agent if the emulated browser
  /// is not supported by the target website.
  ///
  /// @default `false`
  pub vanilla_fallback: Option<bool>,
  /// Proxy URL to use for this Impit instance.
  ///
  /// Supports HTTP, HTTPS, SOCKS4 and SOCKS5 proxies.
  ///
  /// **Warning:** Not supported when HTTP/3 is enabled.
  ///
  /// @default `undefined` (no proxy)
  pub proxy_url: Option<String>,
  /// Default timeout for this Impit instance in milliseconds, or `null` to disable the timeout.
  pub timeout: Option<Either<u32, Null>>,
  /// Enable HTTP/3 support.
  ///
  /// **Warning:** Proxies are not supported when HTTP/3 is enabled.
  ///
  /// @default `false`
  pub http3: Option<bool>,
  /// Whether to follow redirects or not.
  ///
  /// @default `true`
  pub follow_redirects: Option<bool>,
  /// Maximum number of redirects to follow.
  ///
  /// If this number is exceeded, the request will be rejected with an error.
  ///
  /// @default `10`
  pub max_redirects: Option<u32>,
  /// Pass a {@link https://github.com/salesforce/tough-cookie | `ToughCookie`} instance to Impit.
  ///
  /// This `impit` instance will use the provided cookie jar for both storing and retrieving cookies.
  ///
  /// @default `undefined` (no cookie jar, i.e., cookies are not stored or sent across requests)
  #[napi(
    ts_type = "{ setCookie: (cookie: string, url: string, cb?: any) => Promise<void> | void, getCookieString: (url: string) => Promise<string> | string }"
  )]
  pub cookie_jar: Option<Object<'a>>,
  /// Additional headers to include in every request made by this Impit instance.
  ///
  /// Can be an object, a Map, or an array of tuples or an instance of the {@link https://developer.mozilla.org/en-US/docs/Web/API/Headers | Headers} class.
  ///
  /// These headers override any browser impersonation headers (set via the {@link ImpitOptions.browser} option)
  /// and are in turn overridden by request-specific headers (set via {@link RequestInit.headers}).
  /// Header matching is **case-insensitive** — for example, setting `user-agent` here will override
  /// the impersonation `User-Agent` header.
  ///
  /// A header that overrides an impersonation header is sent in its place, where the browser sends it.
  /// The other headers are sent after the impersonation headers, in the order given.
  ///
  /// To remove an impersonated header, pass an empty string as the value.
  ///
  /// @default `undefined` (no additional headers)
  #[napi(ts_type = "Headers | Record<string, string> | [string, string][]")]
  pub headers: Option<Vec<(String, String)>>,
  /// Local address to bind the client to. Useful for testing purposes or when you want to bind the client to a specific network interface.
  ///
  /// Can be an IP address in the format `xxx.xxx.xxx.xxx` (for IPv4) or `ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff` (for IPv6).
  ///
  /// @default `undefined` (the OS will choose the local address)
  pub local_address: Option<String>,
}

impl Browser {
  /// The name `impit::fingerprint::database::profile` looks this browser up by.
  fn name(&self) -> &'static str {
    match self {
      Browser::Chrome => "chrome",
      Browser::Chrome100 => "chrome100",
      Browser::Chrome101 => "chrome101",
      Browser::Chrome104 => "chrome104",
      Browser::Chrome107 => "chrome107",
      Browser::Chrome110 => "chrome110",
      Browser::Chrome116 => "chrome116",
      Browser::Chrome124 => "chrome124",
      Browser::Chrome125 => "chrome125",
      Browser::Chrome131 => "chrome131",
      Browser::Chrome133 => "chrome133",
      Browser::Chrome136 => "chrome136",
      Browser::Chrome142 => "chrome142",
      Browser::Chrome151 => "chrome151",
      Browser::Chrome155 => "chrome155",
      Browser::Chrome156 => "chrome156",
      Browser::Chrome157 => "chrome157",
      Browser::Firefox => "firefox",
      Browser::Firefox128 => "firefox128",
      Browser::Firefox133 => "firefox133",
      Browser::Firefox135 => "firefox135",
      Browser::Firefox144 => "firefox144",
      Browser::Firefox158 => "firefox158",
      Browser::OkHttp => "okhttp",
      Browser::OkHttp3 => "okhttp3",
      Browser::OkHttp4 => "okhttp4",
      Browser::OkHttp5 => "okhttp5",
      Browser::Ios18 => "ios18",
    }
  }
}

/// A browser that Impit can emulate, as listed by {@link listBrowsers}.
#[napi(object)]
pub struct BrowserInfo {
  /// The value to pass as {@link ImpitOptions.browser}, e.g. `chrome142`.
  #[napi(ts_type = "Browser")]
  pub name: String,
  /// The browser or HTTP client: `Chrome`, `Firefox`, `Safari` or `OkHttp`.
  pub browser: String,
  /// Its major version, e.g. `142`; Safari's also has the minor version, e.g. `26.5`.
  pub version: String,
  /// The operating system it impersonates: `Windows`, `macOS`, `Linux`, `iOS` or `Android`.
  pub os: String,
}

/// Lists the browsers that Impit can emulate.
///
/// Each one is passed by its `name` as {@link ImpitOptions.browser}. The aliases `chrome`, `firefox` and `okhttp`
/// aren't listed.
#[napi]
pub fn list_browsers() -> Vec<BrowserInfo> {
  database::profiles()
    .iter()
    .map(|profile| BrowserInfo {
      name: profile.name.to_string(),
      browser: profile.browser.to_string(),
      version: profile.version.to_string(),
      os: profile.os.to_string(),
    })
    .collect()
}

impl ImpitOptions<'_> {
  pub fn into_builder(self) -> Result<ImpitBuilder<NodeCookieJar>, napi::Error> {
    let mut config: ImpitBuilder<NodeCookieJar> = ImpitBuilder::default();

    if let Some(browser) = self.browser {
      let profile = database::profile(browser.name()).ok_or_else(|| {
        napi::Error::from_reason(format!("Unsupported browser: {}", browser.name()))
      })?;
      config = config.with_fingerprint(profile.fingerprint());
    }
    if let Some(ignore_tls_errors) = self.ignore_tls_errors {
      config = config.with_ignore_tls_errors(ignore_tls_errors);
    }
    if let Some(vanilla_fallback) = self.vanilla_fallback {
      config = config.with_fallback_to_vanilla(vanilla_fallback);
    }
    if let Some(proxy_url) = self.proxy_url {
      config = config.with_proxy(proxy_url);
    }
    if let Some(timeout) = self.timeout {
      config = config.with_default_timeout(match timeout {
        Either::A(millis) => Duration::from_millis(millis.into()),
        Either::B(_) => Duration::MAX,
      });
    }
    if let Some(http3) = self.http3 {
      if http3 {
        config = config.with_http3();
      }
    }
    if let Some(headers) = self.headers {
      config = config.with_headers(headers);
    }

    // Always use ManualRedirect - redirects are handled in the JS layer
    config = config.with_redirect(RedirectBehavior::ManualRedirect);

    if let Some(local_address) = self.local_address {
      config = config
        .with_local_address(local_address)
        .map_err(|e| napi::Error::from_reason(e.to_string()))?;
    }

    Ok(config)
  }
}
