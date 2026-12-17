use impit::fingerprint::{database, BrowserFingerprint};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyDict;

/// Resolves a browser identifier string to its [`BrowserFingerprint`].
///
/// Shared by the sync and async clients so the two bindings cannot drift apart.
pub(crate) fn fingerprint_by_name(browser: &str) -> PyResult<BrowserFingerprint> {
    database::profile(browser)
        .map(database::Profile::fingerprint)
        .ok_or_else(|| {
            PyValueError::new_err(format!("Unsupported browser: {}", browser.to_lowercase()))
        })
}

/// Lists the browsers that `impit` can impersonate.
#[pyfunction]
pub(crate) fn list_browsers(py: Python<'_>) -> PyResult<Vec<Bound<'_, PyDict>>> {
    database::profiles()
        .iter()
        .map(|profile| {
            let info = PyDict::new(py);
            info.set_item("name", profile.name)?;
            info.set_item("browser", profile.browser)?;
            info.set_item("version", profile.version)?;
            info.set_item("os", profile.os)?;
            Ok(info)
        })
        .collect()
}
