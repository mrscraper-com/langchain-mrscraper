# MrScraper LangChain Tools

![MrScraper](./mrscraper.jpeg)

LangChain tools backed by the seven-service MrScraper Python SDK.

## Overview

Seven services share the same descriptions, parameter meanings, and defaults across the CLI, SDKs, and integrations. Names, types, authentication, and code examples follow each surface's conventions. See the [API Reference](https://docs.mrscraper.com/docs/api/overview).

| Service                             | Public name                 | Description                                                                                                                      |
| ----------------------------------- | --------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| [Status](#status)                   | `mrscraper_status`          | Return the raw account status API response without summarizing, redacting body fields, or adding calculated fields.              |
| [Scrape HTML](#scrape-html)         | `mrscraper_scrape_html`     | Retrieve the raw HTML of a page. Browser rendering is optional.                                                                  |
| [Scrape Markdown](#scrape-markdown) | `mrscraper_scrape_markdown` | Retrieve a page as clean Markdown. Browser rendering is optional.                                                                |
| [Get screenshot](#get-screenshot)   | `mrscraper_get_screenshot`  | Capture a base64 PNG screenshot of the full page, the first viewport, or a custom viewport. Browser rendering is always enabled. |
| [Scrape brand](#scrape-brand)       | `mrscraper_scrape_brand`    | Extract a website's colors, typography, logos, and social links as JSON.                                                         |
| [Scrape JSON](#scrape-json)         | `mrscraper_scrape_json`     | Extract structured JSON from a page using a natural-language prompt.                                                             |
| [Web search](#web-search)           | `mrscraper_web_search`      | Search the web and return ranked results with titles, URLs, descriptions, and sources.                                           |

## Installation

Requires Python 3.9 or newer, LangChain Core, and `mrscraper-sdk>=0.13.0,<0.14.0` with the seven-service interface documented here.

```bash
python -m pip install --upgrade langchain-mrscraper
```

To install this checkout with its published SDK dependency:

```bash
python -m pip install -e '.[test]'
```

## Authentication

Obtain an API key from [the MrScraper app](https://app.mrscraper.com/api-tokens). API key used to authenticate the request.

```bash
export MRSCRAPER_API_TOKEN="YOUR_TOKEN"
```

Pass `token=`, `mrscraper_api_key=`, or an existing `client=MrScraper(...)` when constructing a tool or toolkit. Otherwise, credentials come from `MRSCRAPER_API_KEY`, then `MRSCRAPER_API_TOKEN`. Authentication is configured outside tool inputs.

## Quickstart

```python
import json
from langchain_mrscraper import MrScraperScrapeHTML

result = json.loads(MrScraperScrapeHTML().invoke({'url': 'https://example.com', 'browser_rendering': True, 'warm_start': True, 'wait_for_selector': 'body', 'timeout': 120, 'token_cap': 20, 'cookies': 'cookie_name=value'}))
print(result["data"])
```

Examples use `example.com` as the sample target. Replace it for your use case. Live scraping and search calls consume account quota.

Response examples show selected keys and types observed in live API responses. Values are placeholders; page content, base64 images, and arrays are abbreviated. Actual responses may contain additional fields.

## Shared parameters

### Page controls

HTML, Markdown, screenshots, and JSON extraction share `url`, `timeout`, `waitForSelector`, `geoCode`, `maxAge`, `maxRetries`, and `tokenCap` (using the naming style shown below). Defaults are a 300-second timeout (up to 330) and a `maxAge` of 0 milliseconds, which always scrapes fresh; `maxAge` accepts up to 604800000 (7 days). `geoCode`, `maxRetries`, and `tokenCap` are omitted unless set, so the API loads the page from the United States with no retry or token limit; when set, `tokenCap` must be an integer of at least 1. HTML, Markdown, and screenshots also accept `cookies`, which is omitted unless set. Its value is trimmed, must not be blank, and is sent as the last query field; requests with cookies skip the result cache. Treat cookie values as credentials: they travel in the request URL, so tools that log request URLs record them. Results are always saved to the dashboard (`saveResult=true`). Exact types, defaults, and standard descriptions appear in each service table.

### Loading controls

HTML, Markdown, and JSON extraction also accept `browserRendering`, `warmStart`, and `blockResources`. `browserRendering` is omitted unless set: the API loads the page without a browser first and switches to one if the request is blocked, while `true` enables the browser and `false` disables it unless required. Setting `waitForSelector` always sends `browserRendering=true`, even if `false` was selected, because a selector needs a rendered page. Screenshots always render in a browser: Get screenshot sends `browserRendering=true`, and so does Scrape HTML when `screenshot` is `true`.

### Fixed request fields

Each service adds its documented fixed fields automatically, so they are not service parameters: `html=true` and `markdown=false` for HTML (plus `browserRendering=true` when `screenshot=true`), `markdown=true`, `html=false`, and `screenshot=false` for Markdown, `browserRendering=true`, `html=false`, and `markdown=false` for screenshots, `action=brand-scraping` and `bundle=none` for brand, `agent=general` for JSON extraction, and `action=websearch` for search. HTML, Markdown, screenshots, and JSON extraction also always send `saveResult=true`; `tokenCap` is optional and sent only when set.

## Service reference

### Status

#### Description

Return the raw account status API response without summarizing, redacting body fields, or adding calculated fields.

#### Parameters

This service takes no service parameters. Authentication is configured separately.

The HTTP deadline is fixed at 600 seconds. It is not a service parameter.

#### Example

```python
import json
from langchain_mrscraper import MrScraperStatus

result = json.loads(MrScraperStatus().invoke({}))
print(result["data"])
```

#### Response

The API body contains message and data. Account details remain nested in data, including subscriptionItem and scraperAllowance. The response envelope therefore exposes account details at data.data. Sensitive response headers are removed.

Decoded response after `json.loads(tool.invoke(...))`:

**Success response**

```json
{
  "status_code": 200,
  "data": {
    "message": "Example response",
    "data": {
      "id": "ACCOUNT_ID",
      "tokenLimit": 100000,
      "tokenUsage": 2500,
      "stripeStatus": "active",
      "user": {
        "name": "Example user",
        "email": "user@example.com",
        "isVerified": true
      },
      "subscriptionItem": {
        "name": "Example plan",
        "tokenLimit": 100000
      },
      "scraperAllowance": {
        "remaining": 97500,
        "plans": [
          {
            "remaining": 97500
          }
        ]
      }
    }
  },
  "headers": {
    "content-type": "application/json; charset=utf-8"
  }
}
```

### Scrape HTML

#### Description

Retrieve the raw HTML of a page. Browser rendering is optional.

#### Parameters

| Parameter           | HTTP field         | Type | Default          | Description                                                                                                                                                                                                                                                                                                                                            |
| ------------------- | ------------------ | ---- | ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `url`               | `url`              | str  | Required         | Absolute HTTP or HTTPS URL of the page to process.                                                                                                                                                                                                                                                                                                     |
| `browser_rendering` | `browserRendering` | bool | `None` (omitted) | Whether to load the page in a browser: true enables it, false disables it unless required. Omit to try without a browser first and switch automatically if blocked. waitForSelector forces true.                                                                                                                                                       |
| `timeout`           | `timeout`          | int  | `300`            | Maximum seconds to wait for the page to fully load before the request times out. Increase for slow or complex pages.                                                                                                                                                                                                                                   |
| `warm_start`        | `warmStart`        | bool | `False`          | Warm up session before going directly to the target URL.                                                                                                                                                                                                                                                                                               |
| `block_resources`   | `blockResources`   | bool | `False`          | Block images, fonts, and stylesheets from loading. Speeds up scraping and reduces bandwidth usage.                                                                                                                                                                                                                                                     |
| `wait_for_selector` | `waitForSelector`  | str  | `None` (omitted) | Pause until a specific CSS selector or text appears on the page. Useful for content that loads asynchronously after the initial page load. Requires a rendered page. Setting this parameter automatically forces browserRendering to true.                                                                                                             |
| `geo_code`          | `geoCode`          | str  | `None` (omitted) | Two-letter country code to load the page from, sent in lowercase.                                                                                                                                                                                                                                                                                      |
| `max_age`           | `maxAge`           | int  | `0`              | Return a cached result of the same request when it is newer than the selected age. Set to 0 to always fetch fresh results. A cached result costs the same tokens as the original scrape.                                                                                                                                                               |
| `max_retries`       | `maxRetries`       | int  | `None` (omitted) | Maximum number of retries, as a nonnegative integer. Omit this parameter for no limit.                                                                                                                                                                                                                                                                 |
| `screenshot`        | `screenshot`       | bool | `False`          | Capture a screenshot too (forces browser rendering). Set to true to include a screenshot, or false (default) for none.                                                                                                                                                                                                                                 |
| `token_cap`         | `tokenCap`         | int  | `None` (omitted) | Maximum total tokens the scrape and its retries can use. Automatic retries are bounded by this cap, so the total tokens for a single run stay at or below the value you set. Omit for no limit.                                                                                                                                                        |
| `cookies`           | `cookies`          | str  | `None` (omitted) | Cookies to send to the target site, as name=value pairs separated by semicolons (URL-encoded), for pages behind a login session. The gateway sends them as the Cookie header and never forwards the parameter itself. A standard Cookie request header works too; this parameter wins when both are sent. Requests with cookies skip the result cache. |

The request uses `html=true`, `markdown=false`, and `saveResult=true`. `screenshot` defaults to `false`; setting it to `true` also sends `browserRendering=true`, because a screenshot needs a rendered page, and the response becomes JSON with `html` and `screenshot`. `tokenCap` and `cookies` are sent only when set.

#### Example

```python
import json
from langchain_mrscraper import MrScraperScrapeHTML

result = json.loads(MrScraperScrapeHTML().invoke({'url': 'https://example.com', 'browser_rendering': True, 'warm_start': True, 'wait_for_selector': 'body', 'timeout': 120, 'token_cap': 20, 'cookies': 'cookie_name=value'}))
print(result["data"])
```

#### Response

The response body is HTML text. With a screenshot, the API returns JSON containing html and a base64 screenshot.

Decoded response after `json.loads(tool.invoke(...))`:

**Default HTML text**

```json
{
  "status_code": 200,
  "data": "<html><body>Example page content...</body></html>",
  "headers": {
    "content-type": "text/html; charset=utf-8"
  }
}
```

**With a screenshot**

```json
{
  "status_code": 200,
  "data": {
    "html": "<html>...</html>",
    "screenshot": "BASE64_IMAGE_DATA"
  },
  "headers": {
    "content-type": "application/json; charset=utf-8"
  }
}
```

### Scrape Markdown

#### Description

Retrieve a page as clean Markdown. Browser rendering is optional.

#### Parameters

| Parameter           | HTTP field         | Type | Default          | Description                                                                                                                                                                                                                                                                                                                                            |
| ------------------- | ------------------ | ---- | ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `url`               | `url`              | str  | Required         | Absolute HTTP or HTTPS URL of the page to process.                                                                                                                                                                                                                                                                                                     |
| `browser_rendering` | `browserRendering` | bool | `None` (omitted) | Whether to load the page in a browser: true enables it, false disables it unless required. Omit to try without a browser first and switch automatically if blocked. waitForSelector forces true.                                                                                                                                                       |
| `timeout`           | `timeout`          | int  | `300`            | Maximum seconds to wait for the page to fully load before the request times out. Increase for slow or complex pages.                                                                                                                                                                                                                                   |
| `warm_start`        | `warmStart`        | bool | `False`          | Warm up session before going directly to the target URL.                                                                                                                                                                                                                                                                                               |
| `block_resources`   | `blockResources`   | bool | `False`          | Block images, fonts, and stylesheets from loading. Speeds up scraping and reduces bandwidth usage.                                                                                                                                                                                                                                                     |
| `wait_for_selector` | `waitForSelector`  | str  | `None` (omitted) | Pause until a specific CSS selector or text appears on the page. Useful for content that loads asynchronously after the initial page load. Requires a rendered page. Setting this parameter automatically forces browserRendering to true.                                                                                                             |
| `geo_code`          | `geoCode`          | str  | `None` (omitted) | Two-letter country code to load the page from, sent in lowercase.                                                                                                                                                                                                                                                                                      |
| `max_age`           | `maxAge`           | int  | `0`              | Return a cached result of the same request when it is newer than the selected age. Set to 0 to always fetch fresh results. A cached result costs the same tokens as the original scrape.                                                                                                                                                               |
| `max_retries`       | `maxRetries`       | int  | `None` (omitted) | Maximum number of retries, as a nonnegative integer. Omit this parameter for no limit.                                                                                                                                                                                                                                                                 |
| `token_cap`         | `tokenCap`         | int  | `None` (omitted) | Maximum total tokens the scrape and its retries can use. Automatic retries are bounded by this cap, so the total tokens for a single run stay at or below the value you set. Omit for no limit.                                                                                                                                                        |
| `cookies`           | `cookies`          | str  | `None` (omitted) | Cookies to send to the target site, as name=value pairs separated by semicolons (URL-encoded), for pages behind a login session. The gateway sends them as the Cookie header and never forwards the parameter itself. A standard Cookie request header works too; this parameter wins when both are sent. Requests with cookies skip the result cache. |

The request uses `markdown=true`, `html=false`, `screenshot=false`, and `saveResult=true`. `tokenCap` and `cookies` are sent only when set.

#### Example

```python
import json
from langchain_mrscraper import MrScraperScrapeMarkdown

result = json.loads(MrScraperScrapeMarkdown().invoke({'url': 'https://example.com', 'warm_start': True, 'max_age': 86400000, 'token_cap': 20, 'cookies': 'cookie_name=value'}))
print(result["data"])
```

#### Response

The response body is Markdown text.

Decoded response after `json.loads(tool.invoke(...))`:

**Default Markdown text**

```json
{
  "status_code": 200,
  "data": "# Example page\n\nExample Markdown content...",
  "headers": {
    "content-type": "text/markdown; charset=utf-8"
  }
}
```

### Get screenshot

#### Description

Capture a base64 PNG screenshot of the full page, the first viewport, or a custom viewport. Browser rendering is always enabled.

#### Parameters

| Parameter           | HTTP field        | Type | Default          | Description                                                                                                                                                                                                                                                                                                                                            |
| ------------------- | ----------------- | ---- | ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `url`               | `url`             | str  | Required         | Absolute HTTP or HTTPS URL of the page to process.                                                                                                                                                                                                                                                                                                     |
| `screenshot`        | `screenshot`      | str  | `"full"`         | full (default) captures the entire scroll height, top captures the first viewport, or a custom size WIDTHxHEIGHT with optional -ZOOM, e.g. 1280x800 or 1920x1080-75. Width/height 100 to 3840, zoom 25 to 300.                                                                                                                                         |
| `timeout`           | `timeout`         | int  | `300`            | Maximum seconds to wait for the page to fully load before the request times out. Increase for slow or complex pages.                                                                                                                                                                                                                                   |
| `wait_for_selector` | `waitForSelector` | str  | `None` (omitted) | Pause until a specific CSS selector or text appears on the page. Useful for content that loads asynchronously after the initial page load. Requires a rendered page. Setting this parameter automatically forces browserRendering to true.                                                                                                             |
| `geo_code`          | `geoCode`         | str  | `None` (omitted) | Two-letter country code to load the page from, sent in lowercase.                                                                                                                                                                                                                                                                                      |
| `max_age`           | `maxAge`          | int  | `0`              | Return a cached result of the same request when it is newer than the selected age. Set to 0 to always fetch fresh results. A cached result costs the same tokens as the original scrape.                                                                                                                                                               |
| `max_retries`       | `maxRetries`      | int  | `None` (omitted) | Maximum number of retries, as a nonnegative integer. Omit this parameter for no limit.                                                                                                                                                                                                                                                                 |
| `token_cap`         | `tokenCap`        | int  | `None` (omitted) | Maximum total tokens the scrape and its retries can use. Automatic retries are bounded by this cap, so the total tokens for a single run stay at or below the value you set. Omit for no limit.                                                                                                                                                        |
| `cookies`           | `cookies`         | str  | `None` (omitted) | Cookies to send to the target site, as name=value pairs separated by semicolons (URL-encoded), for pages behind a login session. The gateway sends them as the Cookie header and never forwards the parameter itself. A standard Cookie request header works too; this parameter wins when both are sent. Requests with cookies skip the result cache. |

The request uses `browserRendering=true`, `html=false`, `markdown=false`, and `saveResult=true`; these are not service parameters. `screenshot` defaults to `full` and also accepts `top` or a `WIDTHxHEIGHT[-ZOOM]` viewport. `tokenCap` and `cookies` are sent only when set. The API still includes the page HTML in the response.

#### Example

```python
import json
from langchain_mrscraper import MrScraperGetScreenshot

result = json.loads(MrScraperGetScreenshot().invoke({'url': 'https://example.com', 'screenshot': 'top', 'timeout': 120, 'token_cap': 20, 'cookies': 'cookie_name=value'}))
print(result["data"])
```

#### Response

The response body is JSON containing a base64 PNG screenshot and the page HTML, which the API includes even though html=false is sent.

Decoded response after `json.loads(tool.invoke(...))`:

**Success response**

```json
{
  "status_code": 200,
  "data": {
    "html": "<html>...</html>",
    "screenshot": "BASE64_PNG_DATA"
  },
  "headers": {
    "content-type": "application/json; charset=utf-8"
  }
}
```

### Scrape brand

#### Description

Extract a website's colors, typography, logos, and social links as JSON.

#### Parameters

| Parameter | HTTP field | Type | Default  | Description                                        |
| --------- | ---------- | ---- | -------- | -------------------------------------------------- |
| `url`     | `url`      | str  | Required | Absolute HTTP or HTTPS URL of the page to process. |

The HTTP deadline is fixed at 120 seconds. It is not a service parameter.

The request uses `action=brand-scraping` and `bundle=none`; page controls are not accepted.

#### Example

```python
import json
from langchain_mrscraper import MrScraperScrapeBrand

result = json.loads(MrScraperScrapeBrand().invoke({'url': 'https://example.com'}))
print(result["data"])
```

#### Response

The API body contains message and a data object with job_id, status, url, final_url, brand, and error. Brand details are available at data.data.brand in the response envelope.

Decoded response after `json.loads(tool.invoke(...))`:

**Success response**

```json
{
  "status_code": 200,
  "data": {
    "data": {
      "job_id": "JOB_ID",
      "status": "succeeded",
      "url": "https://example.com",
      "final_url": "https://example.com",
      "brand": {
        "name": "Example brand",
        "colors": {
          "background": "#ffffff",
          "text": "#222222"
        },
        "typography": {
          "body": {
            "font_family": "Example font"
          }
        }
      },
      "error": null,
      "bundle_url": null
    },
    "message": "Example response"
  },
  "headers": {
    "content-type": "application/json"
  }
}
```

### Scrape JSON

#### Description

Extract structured JSON from a page using a natural-language prompt.

#### Parameters

| Parameter           | HTTP field         | Type | Default                                       | Description                                                                                                                                                                                                                                |
| ------------------- | ------------------ | ---- | --------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `url`               | `url`              | str  | Required                                      | Absolute HTTP or HTTPS URL of the page to process.                                                                                                                                                                                         |
| `prompt`            | `prompt`           | str  | `"Extract all data as complete as possible."` | Describe the data shape you want back (e.g. fields like title, price, rating). This prompt only parses the scraped content. It cannot instruct the scraper flow itself.                                                                    |
| `html`              | `html`             | bool | `True`                                        | Whether to include the page HTML in the response.                                                                                                                                                                                          |
| `browser_rendering` | `browserRendering` | bool | `None` (omitted)                              | Whether to load the page in a browser: true enables it, false disables it unless required. Omit to try without a browser first and switch automatically if blocked. waitForSelector forces true.                                           |
| `timeout`           | `timeout`          | int  | `300`                                         | Maximum seconds to wait for the page to fully load before the request times out. Increase for slow or complex pages.                                                                                                                       |
| `warm_start`        | `warmStart`        | bool | `False`                                       | Warm up session before going directly to the target URL.                                                                                                                                                                                   |
| `block_resources`   | `blockResources`   | bool | `False`                                       | Block images, fonts, and stylesheets from loading. Speeds up scraping and reduces bandwidth usage.                                                                                                                                         |
| `wait_for_selector` | `waitForSelector`  | str  | `None` (omitted)                              | Pause until a specific CSS selector or text appears on the page. Useful for content that loads asynchronously after the initial page load. Requires a rendered page. Setting this parameter automatically forces browserRendering to true. |
| `geo_code`          | `geoCode`          | str  | `None` (omitted)                              | Two-letter country code to load the page from, sent in lowercase.                                                                                                                                                                          |
| `max_age`           | `maxAge`           | int  | `0`                                           | Return a cached result of the same request when it is newer than the selected age. Set to 0 to always fetch fresh results. A cached result costs the same tokens as the original scrape.                                                   |
| `max_retries`       | `maxRetries`       | int  | `None` (omitted)                              | Maximum number of retries, as a nonnegative integer. Omit this parameter for no limit.                                                                                                                                                     |
| `screenshot`        | `screenshot`       | bool | `False`                                       | Whether to include a base64 screenshot in the response.                                                                                                                                                                                    |
| `token_cap`         | `tokenCap`         | int  | `None` (omitted)                              | Maximum total tokens the scrape and its retries can use. Automatic retries are bounded by this cap, so the total tokens for a single run stay at or below the value you set. Omit for no limit.                                            |

The request uses `agent=general`, `saveResult=true`, and GET. `tokenCap` is sent only when set. If the encoded URL exceeds 8,000 characters, it switches to POST with `url`, `prompt`, and `agent` in the body; page controls remain in the query.

#### Example

```python
import json
from langchain_mrscraper import MrScraperScrapeJSON

result = json.loads(MrScraperScrapeJSON().invoke({'url': 'https://example.com', 'prompt': 'Extract the first 2 items with title and price. Json Schema: {"type":"array","items":{"type":"object","properties":{"title":{"type":"string"},"price":{"type":"string"}},"required":["title","price"]}}', 'browser_rendering': True, 'token_cap': 20}))
print(result["data"])
```

#### Response

Extraction results are in the API body's data field and follow the requested schema. Response metadata includes thread_id, token_usage, status, error, runtime, and cookies. html contains the page HTML unless disabled; markdown and screenshot can be empty strings.

Decoded response after `json.loads(tool.invoke(...))`:

**Success response**

```json
{
  "status_code": 200,
  "data": {
    "success": true,
    "data": [
      {
        "title": "Example item",
        "price": "10.00"
      }
    ],
    "thread_id": "THREAD_ID",
    "token_usage": 1,
    "html": "<html>...</html>",
    "markdown": "",
    "screenshot": "",
    "status": "Results ready",
    "error": "",
    "runtime": 1.23,
    "cookies": []
  },
  "headers": {
    "content-type": "application/json"
  }
}
```

### Web search

#### Description

Search the web and return ranked results with titles, URLs, descriptions, and sources.

#### Parameters

| Parameter     | HTTP field   | Type | Default          | Description                                                                                       |
| ------------- | ------------ | ---- | ---------------- | ------------------------------------------------------------------------------------------------- |
| `query`       | `query`      | str  | Required         | Search query text, trimmed before sending, containing 1 to 1000 characters.                       |
| `country`     | `country`    | str  | `None` (omitted) | Two-letter country code to search from, sent in lowercase.                                        |
| `num_results` | `numResults` | int  | `10`             | Number of search results to request, as an integer from 10 to 100. Fewer results may be returned. |

The HTTP deadline is fixed at 120 seconds. It is not a service parameter.

The request uses `action=websearch`. `country` is omitted unless set, so the API searches from the United States.

#### Example

```python
import json
from langchain_mrscraper import MrScraperWebSearch

result = json.loads(MrScraperWebSearch().invoke({'query': 'site:example.com documentation', 'country': 'id', 'num_results': 20}))
print(result["data"])
```

#### Response

The API body contains success, message, a data array, and tokenUsage. Each result includes rank, title, url, description, and source.

Decoded response after `json.loads(tool.invoke(...))`:

**Success response**

```json
{
  "status_code": 200,
  "data": {
    "success": true,
    "message": "Example response",
    "data": [
      {
        "rank": 1,
        "title": "Example result",
        "url": "https://example.com",
        "description": "Example result description.",
        "source": "example.com"
      }
    ],
    "tokenUsage": 1
  },
  "headers": {
    "content-type": "application/json; charset=utf-8"
  }
}
```

## Response format

Successful services use an envelope containing `status_code`, `data`, and `headers`. The `data` field contains the API response body; its field names are not converted to the SDK's naming style. Status preserves the complete body without adding summary fields.

```json
{
  "status_code": 200,
  "data": "<html><body>Example page content...</body></html>",
  "headers": {
    "content-type": "text/html; charset=utf-8"
  }
}
```

Tools return a JSON string; parse it with `json.loads`. Binary bodies are represented as `{ "encoding": "base64", "base64": "...", "size_bytes": 123 }`. The underlying SDK response envelope is preserved.

## Error handling

Invalid tool inputs raise Pydantic `ValidationError`. Authentication, HTTP, and transport failures propagate as the Python SDK's `AuthenticationError`, `APIError`, and `NetworkError`. `APIError.status_code` contains the HTTP status when available. Unsupported fields are rejected, including extra fields passed to status.

## Integration features

### Configuration

Each tool supports `invoke` and `ainvoke`. Synchronous calls are also supported inside notebooks with a running event loop. `MrScraperToolkit` and `load_mrscraper_tools` share one SDK client across their tools. Use `tool_names` to filter by exact tool names; an empty list returns none.

### Advanced usage

Use async invocation and select only the services your workflow needs:

```python
import asyncio
import json
from langchain_mrscraper import MrScraperToolkit

async def main():
    tools = MrScraperToolkit(tool_names=["mrscraper_scrape_markdown"]).get_tools()
    result = json.loads(await tools[0].ainvoke({"url": "https://example.com"}))
    print(result["data"])

asyncio.run(main())
```

Pass an existing `MrScraper(http_client=http_client)` as `client=` to reuse a connection pool. Manage the HTTP client's lifetime yourself. The public tool classes are `MrScraperStatus`, `MrScraperScrapeHTML`, `MrScraperScrapeMarkdown`, `MrScraperGetScreenshot`, `MrScraperScrapeBrand`, `MrScraperScrapeJSON`, and `MrScraperWebSearch`.

### Troubleshooting

Install this checkout with `python -m pip install -e '.[test]'` to resolve the matching SDK dependency before testing. Tool inputs use snake_case and reject unsupported fields. Parse the JSON string returned by a tool with `json.loads`; raw API nesting remains inside `data`. Cookie values travel in the request URL, so keep the `httpx` logger at WARNING when you pass `cookies`. LangChain callbacks and tracers such as LangSmith record tool inputs, including `cookies`; turn tracing off or hide inputs for runs that use session cookies.

## Development and testing

### Automated checks

The automated suite checks service behavior without production API calls.

```bash
python -m pip install -e '.[dev]'
python -m pytest -m 'not integration' -q
ruff check src tests
mypy src
```

### Manual checks

The following commands call the live API using your credentials and consume quota.

```bash
python manual_test.py status
python manual_test.py scrape_html --url https://example.com
python manual_check_tools.py --async --only mrscraper_web_search
```

## License

MIT. See [LICENSE](./LICENSE).
