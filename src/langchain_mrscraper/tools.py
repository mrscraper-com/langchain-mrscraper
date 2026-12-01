"""LangChain tools backed by the public MrScraper Python SDK services."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated, Any, ClassVar, Optional
from urllib.parse import urlparse

from langchain_core.tools import BaseTool
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
)

from mrscraper import MrScraper


def _encode_binary(value: Any) -> dict[str, Any]:
    """Preserve binary responses (e.g. images) in JSON without decoding as text."""
    if isinstance(value, (bytes, bytearray)):
        return {
            "encoding": "base64",
            "base64": base64.b64encode(value).decode("ascii"),
            "size_bytes": len(value),
        }
    raise TypeError(f"Cannot serialize {type(value).__name__} as JSON")


def _serialize_response(result: dict[str, Any]) -> str:
    return json.dumps(result, indent=2, default=_encode_binary)


def _run_coro_sync(coro: Any) -> Any:
    """Support synchronous tool calls inside notebooks with a running event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(asyncio.run, coro).result()


class _ToolInput(BaseModel):
    # Input models use comments, not docstrings, because a docstring would
    # become the schema description. Validation errors leave out input values,
    # so cookie values never appear in them.
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


def _nonblank(name: str) -> AfterValidator:
    """Reject optional text that is blank after trimming, as the SDK does."""

    def check(value: Optional[str]) -> Optional[str]:
        if value is not None and not value.strip():
            raise ValueError(f"{name} must be non-empty")
        return value

    return AfterValidator(check)


def _trim(value: Any) -> Any:
    """Trim text so its length checks apply to the value the SDK sends."""
    return value.strip() if isinstance(value, str) else value


# The largest integer the SDK accepts.
_MAX_SDK_INTEGER = 2**53 - 1

# Page controls shared by HTML, Markdown, screenshots, and JSON extraction.
# Each schema lists its fields in the reference table order, so the tool
# schema shows them in that order. Integers are strict, as in the SDK: they
# reject booleans, floats, and strings. warm_start accepts only true or false.
# The other booleans also accept Pydantic's lax forms, such as "true" or 1, and
# pass a real boolean to the SDK.
_BrowserRendering = Annotated[
    Optional[bool],
    Field(
        description="Whether to load the page in a browser: true enables it, false disables it unless required. Omit to try without a browser first and switch automatically if blocked. waitForSelector forces true.",
    ),
]
_Timeout = Annotated[
    int,
    Field(
        ge=1,
        le=330,
        strict=True,
        description="Maximum seconds to wait for the page to fully load before the request times out. Increase for slow or complex pages.",
    ),
]
_WarmStart = Annotated[
    bool,
    Field(
        strict=True,
        description="Warm up session before going directly to the target URL.",
    ),
]
_BlockResources = Annotated[
    bool,
    Field(
        description="Block images, fonts, and stylesheets from loading. Speeds up scraping and reduces bandwidth usage.",
    ),
]
_WaitForSelector = Annotated[
    Optional[str],
    Field(
        min_length=1,
        max_length=500,
        description="Pause until a specific CSS selector or text appears on the page. Useful for content that loads asynchronously after the initial page load. Requires a rendered page. Setting this parameter automatically forces browserRendering to true.",
    ),
    # Listed after Field, so the selector is trimmed before the length checks,
    # as in the SDK. The schema keeps showing the 1 to 500 character range.
    BeforeValidator(_trim),
]
_GeoCode = Annotated[
    Optional[str],
    Field(
        pattern="^[A-Za-z]{2}$",
        description="Two-letter country code to load the page from, sent in lowercase.",
    ),
]
_MaxAge = Annotated[
    int,
    Field(
        ge=0,
        le=604800000,
        strict=True,
        description="Return a cached result of the same request when it is newer than the selected age. Set to 0 to always fetch fresh results. A cached result costs the same tokens as the original scrape.",
    ),
]
_MaxRetries = Annotated[
    Optional[int],
    Field(
        ge=0,
        le=_MAX_SDK_INTEGER,
        strict=True,
        description="Maximum number of retries, as a non-negative integer. Omit this parameter for no limit.",
    ),
]
_TokenCap = Annotated[
    Optional[int],
    Field(
        ge=1,
        le=_MAX_SDK_INTEGER,
        strict=True,
        description="Maximum total tokens the scrape and its retries can use. Automatic retries are bounded by this cap, so the total tokens for a single run stay at or below the value you set. Omit for no limit.",
    ),
]
_Cookies = Annotated[
    Optional[str],
    Field(
        min_length=1,
        description="Cookies to send to the target site, as name=value pairs separated by semicolons (URL-encoded), for pages behind a login session. The gateway sends them as the Cookie header and never forwards the parameter itself. A standard Cookie request header works too; this parameter wins when both are sent. Requests with cookies skip the result cache.",
    ),
    _nonblank("cookies"),
]

_SCREENSHOT_VIEWPORT = re.compile(r"([0-9]{3,4})x([0-9]{3,4})(?:-([0-9]{2,3}))?")
_SCREENSHOT_AREA_HINT = (
    "WIDTHxHEIGHT from 100 to 3840 pixels with an optional -ZOOM from 25 to 300, "
    "such as 1280x800 or 1920x1080-75"
)


def _is_screenshot_area(value: Any) -> bool:
    """Return whether value is full, top, or a WIDTHxHEIGHT viewport with an optional -ZOOM."""
    if not isinstance(value, str):
        return False
    if value in ("full", "top"):
        return True
    match = _SCREENSHOT_VIEWPORT.fullmatch(value)
    if not match:
        return False
    width, height = int(match[1]), int(match[2])
    zoom = 100 if match[3] is None else int(match[3])
    return 100 <= width <= 3840 and 100 <= height <= 3840 and 25 <= zoom <= 300


class UrlInput(_ToolInput):
    url: str = Field(description="Absolute HTTP or HTTPS URL of the page to process.")

    @field_validator("url")
    @classmethod
    def _http_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            raise ValueError("url must be an HTTP or HTTPS URL")
        return value


class ScrapeHtmlInput(UrlInput):
    # The SDK sends browserRendering=true with a screenshot or a selector. The
    # screenshot is a boolean, so capture areas such as "full" or "1280x800"
    # fail validation.
    browser_rendering: _BrowserRendering = None
    timeout: _Timeout = 300
    warm_start: _WarmStart = False
    block_resources: _BlockResources = False
    wait_for_selector: _WaitForSelector = None
    geo_code: _GeoCode = None
    max_age: _MaxAge = 0
    max_retries: _MaxRetries = None
    screenshot: bool = Field(
        default=False,
        description="Capture a screenshot too (forces browser rendering). Set to true to include a screenshot, or false (default) for none.",
    )
    token_cap: _TokenCap = None
    cookies: _Cookies = None


class ScrapeMarkdownInput(UrlInput):
    # Markdown accepts the HTML controls without a screenshot.
    browser_rendering: _BrowserRendering = None
    timeout: _Timeout = 300
    warm_start: _WarmStart = False
    block_resources: _BlockResources = False
    wait_for_selector: _WaitForSelector = None
    geo_code: _GeoCode = None
    max_age: _MaxAge = 0
    max_retries: _MaxRetries = None
    token_cap: _TokenCap = None
    cookies: _Cookies = None


class GetScreenshotInput(UrlInput):
    # Screenshots always render in a browser; the area defaults to the full page.
    screenshot: str = Field(
        default="full",
        description="full (default) captures the entire scroll height, top captures the first viewport, or a custom size WIDTHxHEIGHT with optional -ZOOM, e.g. 1280x800 or 1920x1080-75. Width/height 100 to 3840, zoom 25 to 300.",
    )
    timeout: _Timeout = 300
    wait_for_selector: _WaitForSelector = None
    geo_code: _GeoCode = None
    max_age: _MaxAge = 0
    max_retries: _MaxRetries = None
    token_cap: _TokenCap = None
    cookies: _Cookies = None

    @field_validator("screenshot", mode="before")
    @classmethod
    def _area(cls, value: Any) -> Any:
        if _is_screenshot_area(value):
            return value
        raise ValueError(f"screenshot must be full, top, or {_SCREENSHOT_AREA_HINT}")


class ScrapeJsonInput(UrlInput):
    # JSON extraction accepts no cookies. Its screenshot does not force a
    # browser; a selector does.
    prompt: str = Field(
        default="Extract all data as complete as possible.",
        min_length=1,
        description="Describe the data shape you want back (e.g. fields like title, price, rating). This prompt only parses the scraped content. It cannot instruct the scraper flow itself.",
    )
    html: bool = Field(
        default=True,
        description="Whether to include the page HTML in the response.",
    )
    browser_rendering: _BrowserRendering = None
    timeout: _Timeout = 300
    warm_start: _WarmStart = False
    block_resources: _BlockResources = False
    wait_for_selector: _WaitForSelector = None
    geo_code: _GeoCode = None
    max_age: _MaxAge = 0
    max_retries: _MaxRetries = None
    screenshot: bool = Field(
        default=False,
        description="Whether to include a base64 screenshot in the response.",
    )
    token_cap: _TokenCap = None

    @field_validator("prompt")
    @classmethod
    def _prompt(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("prompt must be non-empty")
        return value


class WebSearchInput(_ToolInput):
    query: str = Field(
        min_length=1,
        max_length=1000,
        description="Search query text, trimmed before sending, containing 1 to 1000 characters.",
    )
    country: Optional[str] = Field(
        default=None,
        pattern="^[A-Za-z]{2}$",
        description="Two-letter country code to search from, sent in lowercase.",
    )
    num_results: int = Field(
        default=10,
        ge=10,
        le=100,
        strict=True,
        description="Number of search results to request, as an integer from 10 to 100. Fewer results may be returned.",
    )

    @field_validator("query", mode="before")
    @classmethod
    def _query(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("query must be non-empty")
        return value.strip()


class StatusInput(_ToolInput):
    # Status takes no service parameters, matching the CLI.
    pass


class MrScraperBaseTool(BaseTool):
    """Resolve authentication and delegate both invocation styles to the SDK."""

    name: str = "mrscraper"
    description: str = "Base MrScraper SDK service wrapper."
    client: Any = Field(default=None, exclude=True, repr=False)
    token: Optional[str] = Field(
        default=None,
        exclude=True,
        repr=False,
        description="API key used to authenticate the request.",
    )
    mrscraper_api_key: Optional[str] = Field(
        default=None,
        exclude=True,
        repr=False,
        description="API key used to authenticate the request.",
    )
    sdk_method: ClassVar[str]

    def _resolve_token(self) -> str:
        token = (
            self.token
            or self.mrscraper_api_key
            or os.getenv("MRSCRAPER_API_KEY")
            or os.getenv("MRSCRAPER_API_TOKEN")
        )
        if not token:
            raise ValueError(
                "Missing MrScraper API key. Pass `token` or `mrscraper_api_key` when "
                "initializing the tool, or set MRSCRAPER_API_KEY / MRSCRAPER_API_TOKEN."
            )
        return token

    def _get_client(self) -> MrScraper:
        if self.client is None:
            self.client = MrScraper(token=self._resolve_token())
        return self.client

    def _run(self, *args: Any, **kwargs: Any) -> str:
        return _run_coro_sync(self._arun(*args, **kwargs))

    async def _arun(self, *args: Any, **kwargs: Any) -> str:
        schema = self.args_schema
        if not isinstance(schema, type) or not issubclass(schema, BaseModel):
            raise TypeError("Tool must define a Pydantic input schema")
        if args:
            if len(args) != 1:
                raise TypeError("Pass one tool input string or dictionary")
            if isinstance(args[0], dict):
                kwargs = {**kwargs, **args[0]}
            elif isinstance(args[0], str):
                # BaseTool forwards a plain string as the first positional input.
                first_field = next(iter(schema.model_fields))
                kwargs = {**kwargs, first_field: args[0]}
            else:
                raise TypeError("Tool input must be a string or dictionary")
        # The SDK omits None values from the request, so pass every field through.
        params = schema.model_validate(kwargs).model_dump()
        result = await getattr(self._get_client(), self.sdk_method)(**params)
        return _serialize_response(result)


class MrScraperStatus(MrScraperBaseTool):
    name: str = "mrscraper_status"
    description: str = "Return the raw account status API response without summarizing, redacting body fields, or adding calculated fields."
    args_schema: type[BaseModel] = StatusInput
    sdk_method: ClassVar[str] = "status"

    def _to_args_and_kwargs(
        self, tool_input: str | dict[str, Any], tool_call_id: str | None
    ) -> tuple[tuple[Any, ...], dict[str, Any]]:
        # BaseTool bypasses validation for schemas with no fields.
        StatusInput.model_validate(tool_input)
        return (), {}


class MrScraperScrapeHTML(MrScraperBaseTool):
    name: str = "mrscraper_scrape_html"
    description: str = "Retrieve the raw HTML of a page. Browser rendering is optional."
    args_schema: type[BaseModel] = ScrapeHtmlInput
    sdk_method: ClassVar[str] = "scrape_html"


class MrScraperScrapeMarkdown(MrScraperBaseTool):
    name: str = "mrscraper_scrape_markdown"
    description: str = (
        "Retrieve a page as clean Markdown. Browser rendering is optional."
    )
    args_schema: type[BaseModel] = ScrapeMarkdownInput
    sdk_method: ClassVar[str] = "scrape_markdown"


class MrScraperGetScreenshot(MrScraperBaseTool):
    name: str = "mrscraper_get_screenshot"
    description: str = "Capture a base64 PNG screenshot of the full page, the first viewport, or a custom viewport. Browser rendering is always enabled."
    args_schema: type[BaseModel] = GetScreenshotInput
    sdk_method: ClassVar[str] = "get_screenshot"


class MrScraperScrapeBrand(MrScraperBaseTool):
    name: str = "mrscraper_scrape_brand"
    description: str = (
        "Extract a website's colors, typography, logos, and social links as JSON."
    )
    args_schema: type[BaseModel] = UrlInput
    sdk_method: ClassVar[str] = "scrape_brand"


class MrScraperScrapeJSON(MrScraperBaseTool):
    name: str = "mrscraper_scrape_json"
    description: str = (
        "Extract structured JSON from a page using a natural-language prompt."
    )
    args_schema: type[BaseModel] = ScrapeJsonInput
    sdk_method: ClassVar[str] = "scrape_json"


class MrScraperWebSearch(MrScraperBaseTool):
    name: str = "mrscraper_web_search"
    description: str = "Search the web and return ranked results with titles, URLs, descriptions, and sources."
    args_schema: type[BaseModel] = WebSearchInput
    sdk_method: ClassVar[str] = "web_search"


TOOL_CLASSES: tuple[type[MrScraperBaseTool], ...] = (
    MrScraperStatus,
    MrScraperScrapeHTML,
    MrScraperScrapeMarkdown,
    MrScraperGetScreenshot,
    MrScraperScrapeBrand,
    MrScraperScrapeJSON,
    MrScraperWebSearch,
)


def load_mrscraper_tools(
    *,
    token: Optional[str] = None,
    mrscraper_api_key: Optional[str] = None,
    client: MrScraper | None = None,
    tool_names: Sequence[str] | None = None,
) -> list[BaseTool]:
    """Construct tools with one shared SDK client and optional exact-name filtering."""
    resolved_client = client
    resolved_token = (
        token
        or mrscraper_api_key
        or os.getenv("MRSCRAPER_API_KEY")
        or os.getenv("MRSCRAPER_API_TOKEN")
    )
    if resolved_client is None:
        if not resolved_token:
            raise ValueError(
                "Either client, token, or mrscraper_api_key must be provided "
                "(or set MRSCRAPER_API_KEY / MRSCRAPER_API_TOKEN)."
            )
        resolved_client = MrScraper(token=resolved_token)

    tools: list[BaseTool] = [
        tool_cls(client=resolved_client) for tool_cls in TOOL_CLASSES
    ]
    if tool_names is None:
        return tools
    requested = set(tool_names)
    return [tool for tool in tools if tool.name in requested]


class MrScraperToolkit:
    """Factory object that returns the seven public SDK services as LangChain tools."""

    def __init__(
        self,
        *,
        token: Optional[str] = None,
        mrscraper_api_key: Optional[str] = None,
        client: MrScraper | None = None,
        tool_names: Sequence[str] | None = None,
    ) -> None:
        self._token = token
        self._mrscraper_api_key = mrscraper_api_key
        self._client = client
        self._tool_names = tool_names

    def get_tools(self) -> list[BaseTool]:
        return load_mrscraper_tools(
            token=self._token,
            mrscraper_api_key=self._mrscraper_api_key,
            client=self._client,
            tool_names=self._tool_names,
        )
