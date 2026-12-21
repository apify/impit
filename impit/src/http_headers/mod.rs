use crate::{errors::ImpitError, fingerprint::BrowserFingerprint};
use reqwest::header::{HeaderMap, HeaderName, HeaderValue};
use std::str::FromStr;

/// Merges the impersonated fingerprint headers with the caller-supplied ones into a [`HeaderMap`].
///
/// Header names are matched case-insensitively. The fingerprint headers come first, then each
/// [`with_custom_headers`](HttpHeadersBuilder::with_custom_headers) source in registration order,
/// and a later source overrides the earlier ones (within one source, the first occurrence wins).
/// An override keeps the position of the header it replaces, new headers follow in the given order.
/// An empty value drops the header instead of sending it.
#[derive(Default)]
pub struct HttpHeadersBuilder<'a> {
    fingerprint: Option<&'a BrowserFingerprint>,
    custom_headers: Vec<&'a [(String, String)]>,
}

impl<'a> HttpHeadersBuilder<'a> {
    pub fn with_fingerprint(mut self, fingerprint: Option<&'a BrowserFingerprint>) -> Self {
        self.fingerprint = fingerprint;
        self
    }

    pub fn with_custom_headers(mut self, custom_headers: &'a [(String, String)]) -> Self {
        self.custom_headers.push(custom_headers);
        self
    }

    pub fn build(self) -> Result<HeaderMap, ImpitError> {
        let fingerprint_headers = self
            .fingerprint
            .map(|fingerprint| fingerprint.headers.as_slice())
            .unwrap_or_default();

        // The value of each header and the index of its source. Inserting a present name keeps its position.
        let mut merged: HeaderMap<(usize, &String)> =
            HeaderMap::with_capacity(fingerprint_headers.len());

        for (source, headers) in std::iter::once(fingerprint_headers)
            .chain(self.custom_headers)
            .enumerate()
        {
            for (name, value) in headers {
                let name = match HeaderName::from_str(name) {
                    Ok(name) => name,
                    Err(_) if value.is_empty() => continue,
                    Err(_) => return Err(ImpitError::InvalidHeaderName(name.clone())),
                };

                if merged
                    .get(&name)
                    .is_none_or(|(set_by, _)| *set_by != source)
                {
                    merged.insert(name, (source, value));
                }
            }
        }

        let mut headers = HeaderMap::with_capacity(merged.len());

        for (name, (_, value)) in &merged {
            // An empty value removes the header, but still overrides the earlier sources.
            if value.is_empty() {
                continue;
            }

            let value = HeaderValue::from_str(value)
                .map_err(|_| ImpitError::InvalidHeaderValue(value.to_string()))?;

            headers.insert(name.clone(), value);
        }

        Ok(headers)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::fingerprint::database::chrome_157;

    fn owned(headers: &[(&str, &str)]) -> Vec<(String, String)> {
        headers
            .iter()
            .map(|(name, value)| (name.to_string(), value.to_string()))
            .collect()
    }

    const BROWSER: &[(&str, &str)] = &[("a", "1"), ("b", "2"), ("c", "3")];

    /// Merges `sources` over a fingerprint with the `browser` headers, returning `name: value` lines in order.
    fn merge(
        browser: Option<&[(&str, &str)]>,
        sources: &[&[(&str, &str)]],
    ) -> Result<Vec<String>, ImpitError> {
        let fingerprint = browser.map(|headers| BrowserFingerprint {
            headers: owned(headers),
            ..chrome_157::fingerprint()
        });
        let sources: Vec<_> = sources.iter().map(|source| owned(source)).collect();

        let builder = HttpHeadersBuilder::default().with_fingerprint(fingerprint.as_ref());
        let headers = sources
            .iter()
            .fold(builder, |builder, source| {
                builder.with_custom_headers(source)
            })
            .build()?;

        Ok(headers
            .iter()
            .map(|(name, value)| format!("{name}: {}", value.to_str().unwrap()))
            .collect())
    }

    #[test]
    fn override_keeps_the_fingerprint_position() {
        let request: &[_] = &[("x", "1"), ("B", "request")];

        assert_eq!(
            merge(Some(BROWSER), &[request]).unwrap(),
            ["a: 1", "b: request", "c: 3", "x: 1"]
        );
    }

    #[test]
    fn request_header_takes_the_position_of_the_client_header() {
        let client: &[_] = &[("x", "client"), ("c", "client")];
        let request: &[_] = &[("y", "request"), ("x", "request")];

        assert_eq!(
            merge(Some(BROWSER), &[client, request]).unwrap(),
            ["a: 1", "b: 2", "c: client", "x: request", "y: request"]
        );
    }

    #[test]
    fn first_occurrence_wins_and_empty_value_drops_the_header() {
        let request: &[_] = &[("x", "1"), ("X", "2"), ("b", "")];

        assert_eq!(
            merge(Some(BROWSER), &[request]).unwrap(),
            ["a: 1", "c: 3", "x: 1"]
        );
    }

    #[test]
    fn dropped_header_can_be_set_again_by_a_later_source() {
        let client: &[_] = &[("b", "")];
        let request: &[_] = &[("b", "request")];

        assert_eq!(
            merge(Some(BROWSER), &[client, request]).unwrap(),
            ["a: 1", "b: request", "c: 3"]
        );
    }

    #[test]
    fn without_fingerprint_custom_headers_are_sent_in_order() {
        let request: &[_] = &[("z", "1"), ("a", "2")];

        assert_eq!(merge(None, &[request]).unwrap(), ["z: 1", "a: 2"]);
    }

    #[test]
    fn invalid_name_is_an_error_unless_the_value_is_empty() {
        let invalid: &[_] = &[("bad name", "1")];
        let dropped: &[_] = &[("bad name", "")];

        assert!(matches!(
            merge(None, &[invalid]),
            Err(ImpitError::InvalidHeaderName(_))
        ));
        assert!(merge(None, &[dropped]).unwrap().is_empty());
    }

    #[test]
    fn only_sent_values_are_validated() {
        let client: &[_] = &[("x", "bad\nvalue")];
        let request: &[_] = &[("x", "good")];

        assert!(matches!(
            merge(None, &[client]),
            Err(ImpitError::InvalidHeaderValue(_))
        ));
        assert_eq!(merge(None, &[client, request]).unwrap(), ["x: good"]);
    }
}
