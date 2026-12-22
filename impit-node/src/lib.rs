use std::time::Duration;

use futures_util::future::OptionFuture;
use impit::{
  errors::ImpitError,
  impit::Impit,
  request::{ImpitBody, RequestOptions},
};
use napi::{
  bindgen_prelude::{Either, ObjectFinalize},
  Env,
};
use napi_derive::napi;

mod abortable_stream;
mod cookies;
mod impit_builder;
mod request;
mod response;

use self::response::ImpitResponse;
use abortable_stream::aborted_error;
use cookies::NodeCookieJar;
use impit_builder::ImpitOptions;
use request::{HttpMethod, RequestInit};

/// The main class of the `impit` package
///
/// This class is the primary interface for making HTTP requests.
/// It provides methods to configure the Impit instance and to perform requests.
///
/// @example
/// ```ts
/// import { Impit } from 'impit';
///
/// const impit = new Impit();
/// const response = await impit.fetch('https://example.com');
/// console.log(await response.text());
/// ```
///
/// One `Impit` instance represents a single (possibly impersonated) user agent.
///
/// Note that all the requests made by this instance will share the same configuration,
/// resources (e.g. cookie jar and connection pool), and other settings.
#[napi(js_name = "Impit", custom_finalize)]
pub struct ImpitWrapper {
  inner: Impit<NodeCookieJar>,
}

impl ObjectFinalize for ImpitWrapper {
  fn finalize(self, env: Env) -> napi::Result<()> {
    env.adjust_external_memory(-500 * 1024)?;
    Ok(())
  }
}

#[napi]
impl ImpitWrapper {
  /// Creates a new `Impit` instance with the given options.
  ///
  /// The `options` parameter allows you to customize the behavior of the Impit instance.
  /// If no options are provided, default settings will be used.
  ///
  /// @example
  /// ```ts
  /// import { Impit } from 'impit';
  ///
  /// const impit = new Impit({
  ///    timeout: 5e3, // Set a default timeout of 5000
  ///    headers: {
  ///       'Authorization: 'Bearer <token>',
  ///    },
  ///    browser: 'chrome',
  /// });
  /// ```
  #[napi(constructor)]
  pub fn new(env: &Env, options: Option<ImpitOptions>) -> Result<Self, napi::Error> {
    let config = options.unwrap_or_default().into_builder()?;

    let _ = env.adjust_external_memory(500 * 1024);

    // `quinn` for h3 requires existing async runtime.
    // This runs the `config.build` function in the napi-managed tokio runtime which remains available
    // throughout the lifetime of the `ImpitWrapper` instance.
    napi::bindgen_prelude::block_on(async {
      Ok(Self {
        inner: config.build().map_err(|e| {
          napi::Error::new(
            napi::Status::GenericFailure,
            format!("Failed to build Impit instance: {e}"),
          )
        })?,
      })
    })
  }

  #[napi(js_name = "getMultipartBoundary", skip_typescript)]
  pub fn get_multipart_boundary(&self) -> String {
    self.inner.generate_multipart_boundary()
  }

  #[napi(ts_args_type = "resource: string | URL | Request, init?: RequestInit")]
  /// Fetch a URL with the given options.
  ///
  /// This method performs an HTTP request to the specified URL using the provided options.
  /// It returns a promise that resolves to an {@link ImpitResponse} object containing the response data.
  ///
  /// This method is designed to be API-compatible with the {@link https://developer.mozilla.org/en-US/docs/Web/API/fetch | Fetch API `fetch`} global method.
  ///
  /// @example
  /// ```ts
  /// import { Impit } from 'impit';
  ///
  /// const impit = new Impit();
  /// const response = await impit.fetch('https://example.com', {
  ///     method: 'GET',
  ///     headers: {
  ///         'Accept': 'application/json'
  ///     },
  ///     timeout: 5e3,
  /// });
  /// ```
  pub async fn fetch(
    &self,
    url: String,
    request_init: Option<RequestInit>,
  ) -> Result<ImpitResponse, napi::Error> {
    let RequestInit {
      method,
      headers,
      body,
      body_stream,
      timeout,
      force_http3,
      aborted,
      ..
    } = request_init.unwrap_or_default();

    let request_options = Some(RequestOptions {
      headers: headers.unwrap_or_default(),
      timeout: timeout.map(|timeout| match timeout {
        Either::A(millis) => Some(Duration::from_millis(millis.into())),
        Either::B(_) => None,
      }),
      http3_prior_knowledge: force_http3.unwrap_or_default(),
      ..Default::default()
    });

    let method = method.unwrap_or_default();
    let body = match (body, body_stream) {
      (_, Some(stream)) => Some(ImpitBody::from_stream(stream.into_byte_stream())),
      (bytes, None) => bytes.map(|array| array.to_vec().into()),
    };

    let request = async {
      if matches!(method, HttpMethod::Get | HttpMethod::Head) && body.is_some() {
        Err(ImpitError::BindingPassthroughError(
          "GET/HEAD methods don't support passing a request body".to_string(),
        ))
      } else {
        // Match the HTTP method and execute the corresponding request
        match method {
          HttpMethod::Get => self.inner.get(url, body, request_options).await,
          HttpMethod::Head => self.inner.head(url, body, request_options).await,
          HttpMethod::Post => self.inner.post(url, body, request_options).await,
          HttpMethod::Put => self.inner.put(url, body, request_options).await,
          HttpMethod::Delete => self.inner.delete(url, body, request_options).await,
          HttpMethod::Patch => self.inner.patch(url, body, request_options).await,
          HttpMethod::Options => self.inner.options(url, body, request_options).await,
          HttpMethod::Trace => self.inner.trace(url, body, request_options).await,
        }
      }
    };

    let response = tokio::select! {
      // Dropping the request here closes the connection.
      Some(Ok(())) = OptionFuture::from(aborted) => return Err(aborted_error()),
      response = request => response,
    };

    match response {
      Ok(response) => ImpitResponse::try_from_response(response),
      Err(err) => {
        let status = match err {
          ImpitError::UrlMissingHostnameError(_) => napi::Status::InvalidArg,
          ImpitError::UrlProtocolError(_) => napi::Status::InvalidArg,
          ImpitError::UrlParsingError(_) => napi::Status::InvalidArg,
          ImpitError::InvalidMethod(_) => napi::Status::InvalidArg,
          _ => napi::Status::GenericFailure,
        };

        let error_code = match &err {
          ImpitError::HTTPError => "HTTPError",
          ImpitError::RequestError => "RequestError",
          ImpitError::TransportError => "TransportError",
          ImpitError::TimeoutException(_) => "TimeoutException",
          ImpitError::ConnectTimeout => "ConnectTimeout",
          ImpitError::ReadTimeout => "ReadTimeout",
          ImpitError::WriteTimeout => "WriteTimeout",
          ImpitError::PoolTimeout => "PoolTimeout",
          ImpitError::NetworkError => "NetworkError",
          ImpitError::ConnectError(_) => "ConnectError",
          ImpitError::ReadError => "ReadError",
          ImpitError::WriteError => "WriteError",
          ImpitError::CloseError => "CloseError",
          ImpitError::ProtocolError => "ProtocolError",
          ImpitError::LocalProtocolError => "LocalProtocolError",
          ImpitError::RemoteProtocolError => "RemoteProtocolError",
          ImpitError::ProxyError(_) => "ProxyError",
          ImpitError::ProxyTunnelError(_) => "ProxyTunnelError",
          ImpitError::ProxyAuthRequired => "ProxyAuthRequired",
          ImpitError::UnsupportedProtocol => "UnsupportedProtocol",
          ImpitError::DecodingError => "DecodingError",
          ImpitError::TooManyRedirects(_) => "TooManyRedirects",
          ImpitError::HTTPStatusError(_) => "HTTPStatusError",
          ImpitError::InvalidURL
          | ImpitError::UrlParsingError(_)
          | ImpitError::UrlMissingHostnameError(_)
          | ImpitError::UrlProtocolError(_) => "InvalidURL",
          ImpitError::CookieConflict => "CookieConflict",
          ImpitError::StreamError => "StreamError",
          ImpitError::StreamConsumed => "StreamConsumed",
          ImpitError::ResponseNotRead => "ResponseNotRead",
          ImpitError::RequestNotRead => "RequestNotRead",
          ImpitError::StreamClosed => "StreamClosed",
          ImpitError::InvalidHeaderName(_) | ImpitError::InvalidHeaderValue(_) => {
            "LocalProtocolError"
          }
          _ => "HTTPError",
        };

        let reason = format!("{error_code}: {err}");

        Err(napi::Error::new(status, reason))
      }
    }
  }
}
