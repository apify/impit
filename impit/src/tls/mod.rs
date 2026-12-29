mod statics;

use std::collections::HashMap;
use std::sync::{Arc, Mutex, OnceLock};

use crate::fingerprint::TlsFingerprint;
use reqwest::Version;
use rustls::client::danger::NoVerifier;
use rustls::client::{EchGreaseConfig, Resumption, Tls12Resumption};
use rustls::crypto::CryptoProvider;
use rustls::pki_types::CertificateDer;
use rustls_platform_verifier::Verifier;

static VANILLA_CRYPTO_PROVIDER: OnceLock<Arc<CryptoProvider>> = OnceLock::new();
static VANILLA_VERIFIER: OnceLock<Arc<Verifier>> = OnceLock::new();

type BrowserCacheValue = (Arc<CryptoProvider>, Arc<Verifier>);
static BROWSER_CACHE: OnceLock<Mutex<HashMap<TlsFingerprint, BrowserCacheValue>>> = OnceLock::new();

fn get_browser_cache() -> &'static Mutex<HashMap<TlsFingerprint, BrowserCacheValue>> {
    BROWSER_CACHE.get_or_init(|| Mutex::new(HashMap::new()))
}

fn get_vanilla_provider() -> Arc<CryptoProvider> {
    VANILLA_CRYPTO_PROVIDER
        .get_or_init(|| CryptoProvider::builder().build().into())
        .clone()
}

fn get_vanilla_verifier() -> Arc<Verifier> {
    let provider = get_vanilla_provider();
    VANILLA_VERIFIER
        .get_or_init(|| {
            Arc::new(
                Verifier::new_with_extra_roots(
                    webpki_root_certs::TLS_SERVER_ROOT_CERTS.iter().cloned(),
                    provider,
                )
                .expect("Failed to create certificate verifier with embedded CA roots"),
            )
        })
        .clone()
}

fn get_or_create_browser_provider_and_verifier(
    tls_fingerprint: TlsFingerprint,
) -> BrowserCacheValue {
    {
        let cache = get_browser_cache().lock().unwrap();
        if let Some(cached) = cache.get(&tls_fingerprint) {
            return cached.clone();
        }
    }

    let rustls_fp = tls_fingerprint.to_rustls_fingerprint();

    let provider: Arc<CryptoProvider> = CryptoProvider::builder()
        .with_tls_fingerprint(rustls_fp)
        .build()
        .into();

    let verifier = Arc::new(
        Verifier::new_with_extra_roots(
            webpki_root_certs::TLS_SERVER_ROOT_CERTS.iter().cloned(),
            provider.clone(),
        )
        .expect("Failed to create certificate verifier with embedded CA roots"),
    );

    {
        let mut cache = get_browser_cache().lock().unwrap();
        cache.insert(tls_fingerprint, (provider.clone(), verifier.clone()));
    }

    (provider, verifier)
}

pub struct TlsConfig {}

impl TlsConfig {
    pub fn builder() -> TlsConfigBuilder {
        TlsConfigBuilder::default()
    }
}

#[derive(Debug, Clone)]
pub struct TlsConfigBuilder {
    tls_fingerprint: Option<TlsFingerprint>,
    max_http_version: Version,
    ignore_tls_errors: bool,
    ca_certificates: Vec<CertificateDer<'static>>,
}

impl Default for TlsConfigBuilder {
    fn default() -> Self {
        TlsConfigBuilder {
            tls_fingerprint: None,
            max_http_version: Version::HTTP_2,
            ignore_tls_errors: false,
            ca_certificates: Vec::new(),
        }
    }
}

fn get_ech_mode() -> rustls::client::EchMode {
    let (public_key, _) = statics::GREASE_HPKE_SUITE.generate_key_pair().unwrap();
    EchGreaseConfig::new(statics::GREASE_HPKE_SUITE, public_key).into()
}

impl TlsConfigBuilder {
    pub fn with_tls_fingerprint(&mut self, fingerprint: TlsFingerprint) -> &mut Self {
        self.tls_fingerprint = Some(fingerprint);
        self
    }

    pub fn with_http3(&mut self) -> &mut Self {
        self.max_http_version = Version::HTTP_3;
        self
    }

    pub fn with_ignore_tls_errors(&mut self, ignore_tls_errors: bool) -> &mut Self {
        self.ignore_tls_errors = ignore_tls_errors;
        self
    }

    pub fn with_ca_certificates(
        &mut self,
        ca_certificates: Vec<CertificateDer<'static>>,
    ) -> &mut Self {
        self.ca_certificates = ca_certificates;
        self
    }

    pub fn build(self) -> Result<rustls::ClientConfig, rustls::Error> {
        let ignore_tls_errors = self.ignore_tls_errors;
        let max_http_version = self.max_http_version;

        let (fingerprint, cache_browser) = if let Some(fp) = self.tls_fingerprint {
            (Some(fp.clone()), Some(fp))
        } else {
            (None, None)
        };

        let mut config = if let Some(fp) = fingerprint {
            let rustls_fingerprint = fp.to_rustls_fingerprint();

            let alpn_protocols = fp.alpn_protocols.to_vec();
            let enable_session_ticket = fp.extensions.session_ticket;
            let ech_enabled = fp.ech_config.is_some();

            let (crypto_provider_arc, verifier) = if let Some(b) = cache_browser {
                get_or_create_browser_provider_and_verifier(b)
            } else {
                let provider: Arc<CryptoProvider> = CryptoProvider::builder()
                    .with_tls_fingerprint(rustls_fingerprint.clone())
                    .build()
                    .into();

                let verifier = Arc::new(
                    Verifier::new_with_extra_roots(
                        webpki_root_certs::TLS_SERVER_ROOT_CERTS.iter().cloned(),
                        provider.clone(),
                    )
                    .expect("Failed to create certificate verifier with embedded CA roots"),
                );

                (provider, verifier)
            };

            // Select protocol versions based on fingerprint
            let protocol_versions: &[&rustls::SupportedProtocolVersion] =
                if fp.extensions.supported_versions {
                    rustls::DEFAULT_VERSIONS
                } else {
                    &[&rustls::version::TLS12]
                };

            let mut config: rustls::ClientConfig = if ech_enabled {
                // ECH requires a different builder chain (no explicit protocol versions)
                rustls::ClientConfig::builder_with_provider(crypto_provider_arc)
                    .with_ech(get_ech_mode())
                    .unwrap()
                    .dangerous()
                    .with_custom_certificate_verifier(verifier)
                    .with_tls_fingerprint(rustls_fingerprint)
                    .with_no_client_auth()
            } else {
                rustls::ClientConfig::builder_with_provider(crypto_provider_arc)
                    .with_protocol_versions(protocol_versions)
                    .unwrap()
                    .dangerous()
                    .with_custom_certificate_verifier(verifier)
                    .with_tls_fingerprint(rustls_fingerprint)
                    .with_no_client_auth()
            };

            config.alpn_protocols = alpn_protocols;

            // Configure session resumption based on fingerprint
            if !enable_session_ticket {
                // Disable session tickets but keep session ID resumption
                config.resumption = Resumption::in_memory_sessions(256)
                    .tls12_resumption(Tls12Resumption::SessionIdOnly);
            }

            if ignore_tls_errors {
                // The ClientHello advertises the verifier's signature schemes, so keep the fingerprint's.
                let schemes = config
                    .crypto_provider()
                    .signature_verification_algorithms
                    .supported_schemes();
                config
                    .dangerous()
                    .set_certificate_verifier(Arc::new(NoVerifier::new(schemes)));
            }

            config
        } else {
            let crypto_provider = get_vanilla_provider();
            let verifier = get_vanilla_verifier();

            let mut config: rustls::ClientConfig =
                rustls::ClientConfig::builder_with_provider(crypto_provider)
                    .with_ech(get_ech_mode())
                    .unwrap()
                    .dangerous()
                    .with_custom_certificate_verifier(verifier)
                    .with_no_client_auth();

            if ignore_tls_errors {
                config
                    .dangerous()
                    .set_certificate_verifier(Arc::new(NoVerifier::with_default_schemes()));
            }

            config
        };

        if !ignore_tls_errors && !self.ca_certificates.is_empty() {
            let verifier = Verifier::new_with_extra_roots(
                webpki_root_certs::TLS_SERVER_ROOT_CERTS
                    .iter()
                    .cloned()
                    .chain(self.ca_certificates),
                config.crypto_provider().clone(),
            )?;
            config
                .dangerous()
                .set_certificate_verifier(Arc::new(verifier));
        }

        if max_http_version == Version::HTTP_3 {
            config.alpn_protocols = vec![b"h3".to_vec()];
        };

        Ok(config)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::fingerprint::database::firefox_144;

    /// Body of the `signature_algorithms` extension in the ClientHello that impit sends.
    fn signature_algorithms(ignore_tls_errors: bool) -> Vec<u8> {
        let mut builder = TlsConfig::builder();
        builder
            .with_tls_fingerprint(firefox_144::fingerprint().tls)
            .with_ignore_tls_errors(ignore_tls_errors);
        let server_name = rustls::pki_types::ServerName::try_from("example.com").unwrap();
        let mut conn =
            rustls::ClientConnection::new(Arc::new(builder.build().unwrap()), server_name).unwrap();
        let mut record = Vec::new();
        conn.write_tls(&mut record).unwrap();

        // Skip the record (5) and handshake (4) headers, legacy_version (2) and random (32).
        let hello = &record[9..];
        let u16_at = |i: usize| usize::from(u16::from_be_bytes([hello[i], hello[i + 1]]));
        let mut i = 2 + 32;
        i += 1 + usize::from(hello[i]); // legacy_session_id
        i += 2 + u16_at(i); // cipher_suites
        i += 1 + usize::from(hello[i]); // legacy_compression_methods
        i += 2; // extensions length
        while u16_at(i) != 0x000d {
            i += 4 + u16_at(i + 2);
        }
        hello[i + 4..i + 4 + u16_at(i + 2)].to_vec()
    }

    #[test]
    fn ignore_tls_errors_keeps_the_fingerprint_signature_algorithms() {
        assert_eq!(signature_algorithms(true), signature_algorithms(false));
    }
}
