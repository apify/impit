//! Pre-defined browser fingerprints
//!
//! This module contains fingerprint definitions for various browsers. [`profiles`] lists them
//! with what each one impersonates, and [`profile`] finds one by name.

mod chrome;
mod firefox;
mod okhttp;
mod safari;

use crate::fingerprint::BrowserFingerprint;

pub use chrome::{
    chrome_100, chrome_101, chrome_104, chrome_107, chrome_110, chrome_116, chrome_124, chrome_125,
    chrome_131, chrome_133, chrome_136, chrome_142, chrome_151, chrome_155, chrome_156, chrome_157,
};
pub use firefox::{firefox_128, firefox_133, firefox_135, firefox_144, firefox_158};
pub use okhttp::{okhttp3, okhttp4, okhttp5};
pub use safari::ios_18;

/// A built-in profile: the name to pick it by and what it impersonates.
///
/// `browser`, `version` and `os` are what the profile's `User-Agent` header claims. OkHttp's
/// `User-Agent` names no OS; its profiles are OkHttp on Android.
#[derive(Clone, Copy, Debug)]
pub struct Profile {
    /// The name to pick the profile by, e.g. `chrome142`.
    pub name: &'static str,
    /// The browser or HTTP client: `Chrome`, `Firefox`, `Safari` or `OkHttp`.
    pub browser: &'static str,
    /// Its major version, e.g. `142`; Safari's also has the minor version, e.g. `26.5`.
    pub version: &'static str,
    /// The operating system: `Windows`, `macOS`, `Linux`, `iOS` or `Android`.
    pub os: &'static str,
    fingerprint: fn() -> BrowserFingerprint,
}

impl Profile {
    /// The fingerprint of this profile.
    pub fn fingerprint(&self) -> BrowserFingerprint {
        (self.fingerprint)()
    }
}

const fn entry(
    name: &'static str,
    browser: &'static str,
    version: &'static str,
    os: &'static str,
    fingerprint: fn() -> BrowserFingerprint,
) -> Profile {
    Profile {
        name,
        browser,
        version,
        os,
        fingerprint,
    }
}

#[rustfmt::skip]
const PROFILES: &[Profile] = &[
    entry("chrome100", "Chrome", "100", "Windows", chrome_100::fingerprint),
    entry("chrome101", "Chrome", "101", "Windows", chrome_101::fingerprint),
    entry("chrome104", "Chrome", "104", "Windows", chrome_104::fingerprint),
    entry("chrome107", "Chrome", "107", "Windows", chrome_107::fingerprint),
    entry("chrome110", "Chrome", "110", "Windows", chrome_110::fingerprint),
    entry("chrome116", "Chrome", "116", "Windows", chrome_116::fingerprint),
    entry("chrome124", "Chrome", "124", "macOS", chrome_124::fingerprint),
    entry("chrome125", "Chrome", "125", "Linux", chrome_125::fingerprint),
    entry("chrome131", "Chrome", "131", "macOS", chrome_131::fingerprint),
    entry("chrome133", "Chrome", "133", "macOS", chrome_133::fingerprint),
    entry("chrome136", "Chrome", "136", "macOS", chrome_136::fingerprint),
    entry("chrome142", "Chrome", "142", "macOS", chrome_142::fingerprint),
    entry("chrome151", "Chrome", "151", "Windows", chrome_151::fingerprint),
    entry("chrome155", "Chrome", "155", "Windows", chrome_155::fingerprint),
    entry("chrome156", "Chrome", "156", "Windows", chrome_156::fingerprint),
    entry("chrome157", "Chrome", "157", "Windows", chrome_157::fingerprint),
    entry("firefox128", "Firefox", "128", "Linux", firefox_128::fingerprint),
    entry("firefox133", "Firefox", "133", "macOS", firefox_133::fingerprint),
    entry("firefox135", "Firefox", "135", "macOS", firefox_135::fingerprint),
    entry("firefox144", "Firefox", "144", "macOS", firefox_144::fingerprint),
    entry("firefox158", "Firefox", "158", "Windows", firefox_158::fingerprint),
    entry("okhttp3", "OkHttp", "3", "Android", okhttp3::fingerprint),
    entry("okhttp4", "OkHttp", "4", "Android", okhttp4::fingerprint),
    entry("okhttp5", "OkHttp", "5", "Android", okhttp5::fingerprint),
    entry("ios18", "Safari", "26.5", "iOS", ios_18::fingerprint),
];

/// Names that pick another profile.
const ALIASES: &[(&str, &str)] = &[
    ("chrome", "chrome157"),
    ("firefox", "firefox158"),
    ("okhttp", "okhttp4"),
];

/// Every built-in profile. Aliases such as `chrome` aren't listed.
pub fn profiles() -> &'static [Profile] {
    PROFILES
}

/// The built-in profile called `name`, ignoring case. The aliases `chrome`, `firefox` and `okhttp`
/// pick `chrome157`, `firefox158` and `okhttp4`.
pub fn profile(name: &str) -> Option<&'static Profile> {
    let name = ALIASES
        .iter()
        .find(|(alias, _)| alias.eq_ignore_ascii_case(name))
        .map_or(name, |(_, target)| target);
    PROFILES.iter().find(|p| p.name.eq_ignore_ascii_case(name))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::tls::TlsConfig;
    use std::sync::Arc;

    /// The ClientHello that impit sends for `fingerprint`: legacy version, cipher suites, and each extension's type
    /// and body in wire order.
    pub(super) fn client_hello(
        fingerprint: BrowserFingerprint,
    ) -> (u16, Vec<u16>, Vec<(u16, Vec<u8>)>) {
        let mut builder = TlsConfig::builder();
        builder.with_tls_fingerprint(fingerprint.tls);
        let server_name = rustls::pki_types::ServerName::try_from("example.com").unwrap();
        let mut conn =
            rustls::ClientConnection::new(Arc::new(builder.build()), server_name).unwrap();
        let mut record = Vec::new();
        conn.write_tls(&mut record).unwrap();

        // Skip the record (5) and handshake (4) headers.
        let hello = &record[9..];
        let u16_at = |i: usize| u16::from_be_bytes([hello[i], hello[i + 1]]);
        let version = u16_at(0);
        let mut i = 2 + 32; // legacy_version, random
        i += 1 + usize::from(hello[i]); // legacy_session_id
        let ciphers_end = i + 2 + usize::from(u16_at(i));
        let ciphers = (i + 2..ciphers_end).step_by(2).map(u16_at).collect();
        i = ciphers_end;
        i += 1 + usize::from(hello[i]); // legacy_compression_methods
        let end = i + 2 + usize::from(u16_at(i));
        i += 2;
        let mut extensions = Vec::new();
        while i < end {
            let body_end = i + 4 + usize::from(u16_at(i + 2));
            extensions.push((u16_at(i), hello[i + 4..body_end].to_vec()));
            i = body_end;
        }
        assert_eq!(i, end, "ClientHello extensions not parsed");
        assert!(
            extensions.iter().any(|(typ, _)| *typ == 0x0000),
            "no server_name, ClientHello not parsed"
        );
        (version, ciphers, extensions)
    }

    /// Extension types of the ClientHello that impit sends for `fingerprint`, in wire order.
    fn client_hello_extension_types(fingerprint: BrowserFingerprint) -> Vec<u16> {
        let (_, _, extensions) = client_hello(fingerprint);
        extensions.into_iter().map(|(typ, _)| typ).collect()
    }

    fn header<'a>(fingerprint: &'a BrowserFingerprint, name: &str) -> Option<&'a str> {
        fingerprint
            .headers
            .iter()
            .find(|(key, _)| key.eq_ignore_ascii_case(name))
            .map(|(_, value)| value.as_str())
    }

    #[test]
    fn profile_names_are_unique_lowercase_and_not_aliases() {
        for (i, p) in PROFILES.iter().enumerate() {
            assert_eq!(p.name, p.name.to_ascii_lowercase(), "{}", p.name);
            assert!(
                PROFILES[..i].iter().all(|q| q.name != p.name),
                "{} is listed twice",
                p.name
            );
            assert!(
                ALIASES.iter().all(|(alias, _)| *alias != p.name),
                "{} is also an alias",
                p.name
            );
        }
    }

    // `browser`, `version` and `os` are documented as what the User-Agent claims.
    #[test]
    fn profile_metadata_matches_the_user_agent() {
        let mut wrong = Vec::new();
        for p in PROFILES {
            let fingerprint = p.fingerprint();
            let ua = header(&fingerprint, "user-agent").unwrap_or_default();
            let product = match p.browser {
                "Chrome" => format!("Chrome/{}.", p.version),
                "Firefox" => format!("Firefox/{}.", p.version),
                "Safari" => format!("Version/{} ", p.version),
                "OkHttp" => format!("okhttp/{}.", p.version),
                other => panic!("{}: no check for browser {other}", p.name),
            };
            let os = match p.os {
                "Windows" => Some("Windows NT"),
                "macOS" => Some("Macintosh"),
                "Linux" => Some("Linux"),
                "iOS" => Some("iPhone"),
                // OkHttp's User-Agent names no OS.
                "Android" if p.browser == "OkHttp" => None,
                other => panic!("{}: no check for OS {other}", p.name),
            };
            if fingerprint.name != p.browser
                || !ua.contains(&product)
                || os.is_some_and(|os| !ua.contains(os))
            {
                wrong.push(format!("{}: {} {ua:?}", p.name, fingerprint.name));
            }
            if let Some(platform) = header(&fingerprint, "sec-ch-ua-platform") {
                if platform != format!("\"{}\"", p.os) {
                    wrong.push(format!("{}: sec-ch-ua-platform {platform}", p.name));
                }
            }
        }
        assert!(
            wrong.is_empty(),
            "metadata doesn't match the headers: {wrong:#?}"
        );
    }

    #[test]
    fn every_alias_picks_a_profile_of_its_browser() {
        for (alias, _) in ALIASES {
            let picked = profile(alias).unwrap_or_else(|| panic!("{alias} picks no profile"));
            assert!(
                picked.browser.eq_ignore_ascii_case(alias),
                "{alias}: {}",
                picked.name
            );
        }
    }

    #[test]
    fn profile_ignores_case() {
        assert_eq!(profile("Chrome142").unwrap().name, "chrome142");
        assert_eq!(
            profile("FIREFOX").unwrap().name,
            profile("firefox").unwrap().name
        );
        assert!(profile("chrome_142").is_none());
        assert!(profile("").is_none());
    }

    // TLS 1.3 forbids repeating an extension type, and BoringSSL-based servers (Google, Cloudflare)
    // reject such a ClientHello with `decode_error` (#575).
    #[test]
    fn no_profile_sends_an_extension_type_twice() {
        let mut duplicates = Vec::new();
        for p in PROFILES {
            let name = p.name;
            let types = client_hello_extension_types(p.fingerprint());
            assert!(
                types.contains(&0x0000),
                "{name}: no server_name, ClientHello not parsed"
            );
            for (i, typ) in types.iter().enumerate() {
                if types[..i].contains(typ) {
                    duplicates.push(format!("{name}: {typ:#06x}"));
                }
            }
        }
        assert!(
            duplicates.is_empty(),
            "repeated ClientHello extensions: {duplicates:?}"
        );
    }

    // Chrome leaves out MAX_FRAME_SIZE (5), Firefox MAX_HEADER_LIST_SIZE (6), and Firefox 128 also
    // ENABLE_PUSH (2) while adding setting 9 = 1. The values are measured on the real browsers
    // (chrome_116 on Chrome for Testing 116), except chrome_100-110's: only their leaving out 5
    // comes from Chromium's source, and their `2:0` contradicts that source for 100, 101 and 104.
    // ios_18 and okhttp aren't measured and send hyper's defaults, `5:16384` and `6:16384`.
    #[test]
    fn every_profile_has_the_expected_h2_settings() {
        // (max_frame_size, max_header_list_size,
        //  IMPIT_H2_OMIT_SETTINGS, IMPIT_H2_NO_RFC7540_PRIORITIES)
        let chrome = (None, Some(262_144), "5", "");
        let firefox = (Some(16_384), None, "6", "");
        let firefox128 = (Some(16_384), None, "2,6", "1");
        let hyper_defaults = (Some(16_384), Some(16_384), "", "");

        let mut wrong = Vec::new();
        for p in PROFILES {
            let name = p.name;
            let (max_frame_size, max_header_list_size, omit, no_rfc7540) = match (name, p.browser) {
                ("firefox128", _) => firefox128,
                (_, "Chrome") => chrome,
                (_, "Firefox") => firefox,
                _ => hyper_defaults,
            };
            let fingerprint = p.fingerprint();
            let http2 = &fingerprint.http2;
            let actual = (
                http2.max_frame_size,
                http2.max_header_list_size,
                http2.h2_settings_env(),
            );
            let expected = (
                max_frame_size,
                max_header_list_size,
                [
                    ("IMPIT_H2_OMIT_SETTINGS", omit.to_string()),
                    ("IMPIT_H2_NO_RFC7540_PRIORITIES", no_rfc7540.to_string()),
                ],
            );
            if actual != expected {
                wrong.push(format!("{name}: got {actual:?}, expected {expected:?}"));
            }
        }
        assert!(wrong.is_empty(), "wrong HTTP/2 SETTINGS: {wrong:#?}");
    }
}
