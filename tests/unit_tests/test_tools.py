"""Contract and delegation checks for all seven tools."""

import base64
import inspect
import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from pydantic import ValidationError

import langchain_mrscraper as package
from langchain_mrscraper import MrScraperToolkit, load_mrscraper_tools
from langchain_mrscraper.tools import TOOL_CLASSES
from mrscraper import APIError, AuthenticationError, MrScraper

URL = "https://example.com"
COOKIES = "cookie_name=value"
# token_cap is accepted by these four page tools; cookies by the first three.
PAGE_TOOLS = (
    package.MrScraperScrapeHTML,
    package.MrScraperScrapeMarkdown,
    package.MrScraperGetScreenshot,
    package.MrScraperScrapeJSON,
)
COOKIE_TOOLS = PAGE_TOOLS[:3]
LOADING_TOOLS = (
    package.MrScraperScrapeHTML,
    package.MrScraperScrapeMarkdown,
    package.MrScraperScrapeJSON,
)


def payload(cls):
    return (
        {}
        if cls.sdk_method == "status"
        else {"query": "web scraping"}
        if cls.sdk_method == "web_search"
        else {"url": URL}
    )


@pytest.fixture
def client():
    obj = MagicMock(spec=MrScraper)
    for cls in TOOL_CLASSES:
        setattr(
            obj,
            cls.sdk_method,
            AsyncMock(
                return_value={"status_code": 200, "data": {"ok": True}, "headers": {}}
            ),
        )
    return obj


def test_seven_services():
    public = {
        name
        for name, fn in inspect.getmembers(MrScraper, inspect.iscoroutinefunction)
        if not name.startswith("_")
    }
    assert public == {
        "status",
        "scrape_html",
        "scrape_markdown",
        "get_screenshot",
        "scrape_brand",
        "scrape_json",
        "web_search",
    }
    assert {cls.sdk_method for cls in TOOL_CLASSES} == public


@pytest.mark.parametrize("cls", TOOL_CLASSES)
def test_schema_matches_sdk(cls):
    tool = cls()
    params = dict(inspect.signature(getattr(MrScraper, tool.sdk_method)).parameters)
    params.pop("self")
    # Same inputs in the same (reference table) order as the SDK method.
    assert list(tool.args_schema.model_fields) == list(params)
    for name, field in tool.args_schema.model_fields.items():
        default = params[name].default
        if default is inspect.Parameter.empty:
            assert field.is_required()
        else:
            assert field.default == default
    assert tool.name == f"mrscraper_{tool.sdk_method}"


@pytest.mark.parametrize("cls", TOOL_CLASSES)
def test_sync_invocation(cls, client):
    tool = cls(client=client)
    assert json.loads(tool.invoke(payload(cls)))["data"] == {"ok": True}
    getattr(client, cls.sdk_method).assert_awaited_once()


@pytest.mark.parametrize("cls", TOOL_CLASSES)
async def test_async_invocation(cls, client):
    tool = cls(client=client)
    assert json.loads(await tool.ainvoke(payload(cls)))["status_code"] == 200
    getattr(client, cls.sdk_method).assert_awaited_once()


@pytest.mark.parametrize(
    "cls", [cls for cls in TOOL_CLASSES if cls.sdk_method != "status"]
)
def test_plain_string(cls, client):
    tool = cls(client=client)
    value = next(iter(payload(cls).values()))
    assert json.loads(tool.invoke(value))["status_code"] == 200


async def test_sync_in_running_loop(client):
    assert (
        json.loads(package.MrScraperScrapeHTML(client=client).invoke({"url": URL}))[
            "status_code"
        ]
        == 200
    )


@pytest.mark.parametrize("cls", TOOL_CLASSES)
async def test_real_sdk_request_mapping(cls):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"data": {"tokenLimit": 100, "tokenUsage": 20}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        tool = cls(client=MrScraper("test", http_client=http))
        result = json.loads(await tool.ainvoke(payload(cls)))
    assert result["status_code"] == 200
    assert calls[0].method == "GET"
    if cls.sdk_method == "web_search":
        assert calls[0].url.params["action"] == "websearch"
    elif cls.sdk_method != "status":
        assert calls[0].url.params["url"] == URL


@pytest.mark.parametrize(
    "cls,extra",
    [
        (package.MrScraperScrapeHTML, {"timeout": 331}),
        (package.MrScraperScrapeHTML, {"timeout": 0}),
        (package.MrScraperScrapeHTML, {"url": "file:///tmp/a"}),
        # The Scrape HTML screenshot is a boolean; capture areas are rejected.
        (package.MrScraperScrapeHTML, {"screenshot": "full"}),
        (package.MrScraperScrapeHTML, {"screenshot": "top"}),
        (package.MrScraperScrapeHTML, {"screenshot": "1280x800"}),
        (package.MrScraperScrapeHTML, {"screenshot": "1920x1080-75"}),
        (package.MrScraperScrapeHTML, {"screenshot": "1280x800\n"}),
        (package.MrScraperScrapeHTML, {"screenshot": None}),
        (package.MrScraperScrapeHTML, {"geo_code": "usa"}),
        (package.MrScraperScrapeHTML, {"max_age": -1}),
        (package.MrScraperScrapeHTML, {"max_age": 604800001}),
        (package.MrScraperScrapeHTML, {"save_result": False}),
        (package.MrScraperScrapeJSON, {"save_result": True}),
        (package.MrScraperScrapeJSON, {"cookies": COOKIES}),
        (package.MrScraperScrapeHTML, {"wait_for_selector": " "}),
        (package.MrScraperScrapeHTML, {"wait_for_selector": "a" * 501}),
        (package.MrScraperScrapeHTML, {"wait_for_selector": f" {'a' * 501} "}),
        (package.MrScraperScrapeMarkdown, {"max_retries": -1}),
        (package.MrScraperScrapeMarkdown, {"html": True}),
        (package.MrScraperGetScreenshot, {"screenshot": True}),
        (package.MrScraperGetScreenshot, {"screenshot": False}),
        (package.MrScraperGetScreenshot, {"screenshot": "FULL"}),
        (package.MrScraperGetScreenshot, {"screenshot": "99x800"}),
        (package.MrScraperGetScreenshot, {"screenshot": "1280x800-301"}),
        (package.MrScraperGetScreenshot, {"browser_rendering": True}),
        (package.MrScraperGetScreenshot, {"action": "x"}),
        (package.MrScraperScrapeJSON, {"prompt": " "}),
        (package.MrScraperScrapeJSON, {"return_cookie": True}),
        (package.MrScraperScrapeJSON, {"action": "x"}),
        (package.MrScraperScrapeBrand, {"save_result": True}),
        (package.MrScraperScrapeBrand, {"max_age": 0}),
        (package.MrScraperScrapeBrand, {"bundle": "full"}),
        (package.MrScraperScrapeBrand, {"timeout": 120}),
        (package.MrScraperScrapeBrand, {"warm_start": False}),
        (package.MrScraperScrapeBrand, {"geo_code": "us"}),
        (package.MrScraperScrapeBrand, {"token_cap": 20}),
        (package.MrScraperScrapeBrand, {"cookies": COOKIES}),
        (package.MrScraperWebSearch, {"query": " "}),
        (package.MrScraperWebSearch, {"country": "usa"}),
        (package.MrScraperWebSearch, {"num_results": 9}),
        (package.MrScraperWebSearch, {"token_cap": 20}),
        (package.MrScraperWebSearch, {"cookies": COOKIES}),
        (package.MrScraperStatus, {"timeout": 30}),
        (package.MrScraperStatus, {"token_cap": 20}),
        (package.MrScraperStatus, {"cookies": COOKIES}),
    ],
)
def test_invalid_inputs(cls, extra, client):
    with pytest.raises(ValidationError):
        cls(client=client).invoke({**payload(cls), **extra})
    getattr(client, cls.sdk_method).assert_not_awaited()


@pytest.mark.parametrize("cls", PAGE_TOOLS)
@pytest.mark.parametrize("token_cap", [0, -1, 2**53, True, False, 1.5, 20.0, "20"])
def test_token_cap_must_be_a_positive_integer(cls, token_cap, client):
    with pytest.raises(ValidationError):
        cls(client=client).invoke({"url": URL, "token_cap": token_cap})
    getattr(client, cls.sdk_method).assert_not_awaited()


@pytest.mark.parametrize("cls", PAGE_TOOLS)
@pytest.mark.parametrize(
    "name,field", [("token_cap", "tokenCap"), ("max_retries", "maxRetries")]
)
async def test_integers_stop_at_the_sdk_maximum(cls, name, field):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"ok": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        tool = cls(client=MrScraper("test", http_client=http))
        await tool.ainvoke({"url": URL, name: 2**53 - 1})
        # A larger value fails as a ValidationError before the SDK sees it.
        with pytest.raises(ValidationError):
            await tool.ainvoke({"url": URL, name: 2**53})
    (call,) = calls
    assert call.url.params[field] == str(2**53 - 1)


@pytest.mark.parametrize("cls", COOKIE_TOOLS)
@pytest.mark.parametrize("cookies", ["", " ", "\t\n", 1, True, [COOKIES]])
def test_invalid_cookies_are_rejected(cls, cookies, client):
    with pytest.raises(ValidationError):
        cls(client=client).invoke({"url": URL, "cookies": cookies})
    getattr(client, cls.sdk_method).assert_not_awaited()


def test_output_preserves_combined_and_binary(client):
    value = {
        "html": "<html>test</html>",
        "markdown": "# Test",
        "screenshot": "aGVsbG8=",
    }
    client.get_screenshot.return_value = {
        "status_code": 200,
        "data": value,
        "headers": {},
    }
    assert (
        json.loads(package.MrScraperGetScreenshot(client=client).invoke({"url": URL}))[
            "data"
        ]
        == value
    )
    client.get_screenshot.return_value = {
        "status_code": 200,
        "data": b"\x00\xffPNG",
        "headers": {},
    }
    data = json.loads(
        package.MrScraperGetScreenshot(client=client).invoke({"url": URL})
    )["data"]
    assert base64.b64decode(data["base64"]) == b"\x00\xffPNG"


def test_toolkit_filter_and_exports(client):
    tools = MrScraperToolkit(client=client).get_tools()
    assert len(tools) == 7 and all(tool.client is client for tool in tools)
    assert [
        t.name
        for t in load_mrscraper_tools(
            client=client, tool_names=["mrscraper_web_search"]
        )
    ] == ["mrscraper_web_search"]
    assert load_mrscraper_tools(client=client, tool_names=[]) == []
    for cls in TOOL_CLASSES:
        assert getattr(package, cls.__name__) is cls


@pytest.mark.parametrize("key", ["MRSCRAPER_API_KEY", "MRSCRAPER_API_TOKEN"])
def test_env_auth(key, client):
    with (
        patch.dict("os.environ", {key: "env-token"}, clear=True),
        patch("langchain_mrscraper.tools.MrScraper", return_value=client) as factory,
    ):
        tools = load_mrscraper_tools()
    factory.assert_called_once_with(token="env-token")
    assert len(tools) == 7


def test_missing_auth():
    with (
        patch.dict("os.environ", {}, clear=True),
        pytest.raises(ValueError, match="Either client"),
    ):
        load_mrscraper_tools()


def test_shared_client_created_once(client):
    with patch("langchain_mrscraper.tools.MrScraper", return_value=client) as factory:
        tools = load_mrscraper_tools(token="explicit")
    factory.assert_called_once_with(token="explicit")
    assert all(t.client is client for t in tools)


@pytest.mark.parametrize("cls", LOADING_TOOLS)
async def test_warm_start_reaches_the_sdk_request(cls):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"ok": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        tool = cls(client=MrScraper("test", http_client=http))
        for value in [False, True]:
            await tool.ainvoke({"url": URL, "warm_start": value})
            assert calls[-1].url.params["warmStart"] == str(value).lower()
        # warm_start is the one strict boolean: it accepts only true or false.
        for value in ["true", "false", 1, 0, None]:
            with pytest.raises(ValidationError):
                await tool.ainvoke({"url": URL, "warm_start": value})
    assert len(calls) == 2


@pytest.mark.parametrize(
    "cls,name,field",
    [
        (cls, name, field)
        for cls in LOADING_TOOLS
        for name, field in (
            ("browser_rendering", "browserRendering"),
            ("block_resources", "blockResources"),
        )
    ]
    + [
        (package.MrScraperScrapeHTML, "screenshot", "screenshot"),
        (package.MrScraperScrapeJSON, "html", "html"),
        (package.MrScraperScrapeJSON, "screenshot", "screenshot"),
    ],
)
async def test_lax_booleans_reach_the_sdk_as_booleans(cls, name, field):
    # Tool calls may send booleans as strings or numbers; the SDK gets a bool.
    values = [True, False, "true", "false", 1, 0]
    requests = await _requests(cls, *({"url": URL, name: value} for value in values))
    assert [dict(params)[field] for params in requests] == ["true", "false"] * 3


def test_warm_start_rejected_for_screenshots(client):
    with pytest.raises(ValidationError):
        package.MrScraperGetScreenshot(client=client).invoke(
            {"url": URL, "warm_start": True}
        )
    client.get_screenshot.assert_not_awaited()


@pytest.mark.parametrize(
    "cls,option",
    [
        (cls, option)
        for cls in PAGE_TOOLS
        for option in (
            "super",
            "wait_until",
            "proxy_country",
            "proxy",
            "return_cookie",
            "save_result",
            "action",
            "tokenCap",
        )
    ]
    + [
        (package.MrScraperGetScreenshot, "html"),
        (package.MrScraperGetScreenshot, "markdown"),
        (package.MrScraperScrapeMarkdown, "screenshot"),
        (package.MrScraperScrapeJSON, "cookies"),
    ],
)
def test_undocumented_inputs_are_rejected(cls, option, client):
    with pytest.raises(ValidationError):
        cls(client=client).invoke({"url": URL, option: "value"})
    getattr(client, cls.sdk_method).assert_not_awaited()


async def _calls(cls, *inputs):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"ok": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        tool = cls(client=MrScraper("test", http_client=http))
        for value in inputs:
            await tool.ainvoke(value)
    return calls


async def _requests(cls, *inputs):
    return [list(call.url.params.multi_items()) for call in await _calls(cls, *inputs)]


async def test_defaults_reach_the_sdk_request():
    loading = [("timeout", "300"), ("warmStart", "false"), ("blockResources", "false")]
    saving = [("saveResult", "true"), ("maxAge", "0")]
    assert await _requests(package.MrScraperScrapeHTML, {"url": URL}) == [
        [
            ("url", URL),
            ("html", "true"),
            ("markdown", "false"),
            *loading,
            *saving,
            ("screenshot", "false"),
        ]
    ]
    assert await _requests(package.MrScraperScrapeMarkdown, {"url": URL}) == [
        [
            ("url", URL),
            ("markdown", "true"),
            ("html", "false"),
            ("screenshot", "false"),
            *loading,
            *saving,
        ]
    ]
    assert await _requests(package.MrScraperGetScreenshot, {"url": URL}) == [
        [
            ("url", URL),
            ("screenshot", "full"),
            ("html", "false"),
            ("markdown", "false"),
            ("browserRendering", "true"),
            ("timeout", "300"),
            *saving,
        ]
    ]
    assert await _requests(package.MrScraperScrapeJSON, {"url": URL}) == [
        [
            ("url", URL),
            ("prompt", "Extract all data as complete as possible."),
            ("agent", "general"),
            ("html", "true"),
            *loading,
            *saving,
            ("screenshot", "false"),
        ]
    ]
    assert await _requests(package.MrScraperWebSearch, {"query": " shoes "}) == [
        [("action", "websearch"), ("query", "shoes"), ("numResults", "10")]
    ]


async def test_options_reach_the_sdk_request():
    shared = {
        "timeout": 330,
        "wait_for_selector": " .ready ",
        "geo_code": "ID",
        "max_age": 604800000,
        "max_retries": 0,
        "token_cap": 20,
    }
    # The selector is trimmed and forces browserRendering=true, even though
    # browser_rendering is False.
    loading = {"browser_rendering": False, "warm_start": True, "block_resources": True}
    wire_loading = [
        ("browserRendering", "true"),
        ("timeout", "330"),
        ("warmStart", "true"),
        ("blockResources", "true"),
    ]
    # saveResult is always true; tokenCap follows it when set.
    wire_tail = [
        ("waitForSelector", ".ready"),
        ("geoCode", "id"),
        ("saveResult", "true"),
        ("tokenCap", "20"),
        ("maxAge", "604800000"),
        ("maxRetries", "0"),
    ]
    cookies = {"cookies": f" {COOKIES} "}
    (html,) = await _requests(
        package.MrScraperScrapeHTML,
        {"url": URL, **shared, **loading, "screenshot": True, **cookies},
    )
    assert html == [
        ("url", URL),
        ("html", "true"),
        ("markdown", "false"),
        *wire_loading,
        *wire_tail,
        ("screenshot", "true"),
        ("cookies", COOKIES),
    ]
    (markdown,) = await _requests(
        package.MrScraperScrapeMarkdown,
        {"url": URL, **shared, **loading, **cookies},
    )
    assert markdown == [
        ("url", URL),
        ("markdown", "true"),
        ("html", "false"),
        ("screenshot", "false"),
        *wire_loading,
        *wire_tail,
        ("cookies", COOKIES),
    ]
    (screenshot,) = await _requests(
        package.MrScraperGetScreenshot,
        {"url": URL, "screenshot": "1920x1080-75", **shared, **cookies},
    )
    assert screenshot == [
        ("url", URL),
        ("screenshot", "1920x1080-75"),
        ("html", "false"),
        ("markdown", "false"),
        ("browserRendering", "true"),
        ("timeout", "330"),
        *wire_tail,
        ("cookies", COOKIES),
    ]
    (json_request,) = await _requests(
        package.MrScraperScrapeJSON,
        {"url": URL, **shared, **loading, "html": False, "screenshot": True},
    )
    assert json_request == [
        ("url", URL),
        ("prompt", "Extract all data as complete as possible."),
        ("agent", "general"),
        ("html", "false"),
        *wire_loading,
        *wire_tail,
        ("screenshot", "true"),
    ]
    (search,) = await _requests(
        package.MrScraperWebSearch,
        {"query": "shoes", "country": "ID", "num_results": 100},
    )
    assert search == [
        ("action", "websearch"),
        ("query", "shoes"),
        ("country", "id"),
        ("numResults", "100"),
    ]


@pytest.mark.parametrize("browser_rendering", [None, True, False])
async def test_html_screenshot_sends_browser_rendering(browser_rendering):
    value = {"url": URL, "screenshot": True}
    if browser_rendering is not None:
        value["browser_rendering"] = browser_rendering
    (params,) = await _requests(package.MrScraperScrapeHTML, value)
    assert params == [
        ("url", URL),
        ("html", "true"),
        ("markdown", "false"),
        ("browserRendering", "true"),
        ("timeout", "300"),
        ("warmStart", "false"),
        ("blockResources", "false"),
        ("saveResult", "true"),
        ("maxAge", "0"),
        ("screenshot", "true"),
    ]


@pytest.mark.parametrize("screenshot", [None, False])
@pytest.mark.parametrize("browser_rendering", [None, True, False])
async def test_html_without_screenshot_keeps_browser_rendering(
    screenshot, browser_rendering
):
    value = {"url": URL}
    if screenshot is not None:
        value["screenshot"] = screenshot
    if browser_rendering is not None:
        value["browser_rendering"] = browser_rendering
    (params,) = await _requests(package.MrScraperScrapeHTML, value)
    assert dict(params).get("browserRendering") == (
        None if browser_rendering is None else str(browser_rendering).lower()
    )
    # The screenshot field is always sent, after maxAge.
    assert params[-1] == ("screenshot", "false")


@pytest.mark.parametrize("cls", LOADING_TOOLS)
@pytest.mark.parametrize("browser_rendering", [None, True, False])
async def test_wait_for_selector_forces_browser_rendering(cls, browser_rendering):
    value = {"url": URL, "wait_for_selector": "body"}
    if browser_rendering is not None:
        value["browser_rendering"] = browser_rendering
    (call,) = await _calls(cls, value)
    keys = list(call.url.params)
    assert call.url.params.get_list("browserRendering") == ["true"]
    assert call.url.params["waitForSelector"] == "body"
    # browserRendering keeps its documented slot, right before timeout.
    assert keys[keys.index("browserRendering") + 1] == "timeout"


@pytest.mark.parametrize("cls", PAGE_TOOLS)
async def test_wait_for_selector_length_is_checked_after_trimming(cls):
    # As in the SDK, surrounding whitespace does not count toward 500 characters.
    selector = "a" * 500
    (params,) = await _requests(
        cls, {"url": URL, "wait_for_selector": f" {selector}\n"}
    )
    assert dict(params)["waitForSelector"] == selector


async def test_json_screenshot_does_not_force_browser_rendering():
    (params,) = await _requests(
        package.MrScraperScrapeJSON, {"url": URL, "html": False, "screenshot": True}
    )
    assert "browserRendering" not in dict(params)
    assert dict(params)["html"] == "false"
    assert params[-1] == ("screenshot", "true")


@pytest.mark.parametrize(
    "cls,tool_input,query",
    [
        (
            package.MrScraperScrapeHTML,
            {
                "url": URL,
                "browser_rendering": True,
                "warm_start": True,
                "wait_for_selector": "body",
                "timeout": 120,
                "token_cap": 20,
                "cookies": COOKIES,
            },
            (
                "url=https%3A%2F%2Fexample.com&html=true&markdown=false&browserRendering=true"
                "&timeout=120&warmStart=true&blockResources=false&waitForSelector=body"
                "&saveResult=true&tokenCap=20&maxAge=0&screenshot=false"
                "&cookies=cookie_name%3Dvalue"
            ),
        ),
        (
            package.MrScraperScrapeMarkdown,
            {
                "url": URL,
                "warm_start": True,
                "max_age": 86400000,
                "token_cap": 20,
                "cookies": COOKIES,
            },
            (
                "url=https%3A%2F%2Fexample.com&markdown=true&html=false&screenshot=false"
                "&timeout=300&warmStart=true&blockResources=false&saveResult=true&tokenCap=20"
                "&maxAge=86400000&cookies=cookie_name%3Dvalue"
            ),
        ),
        (
            package.MrScraperGetScreenshot,
            {
                "url": URL,
                "screenshot": "top",
                "timeout": 120,
                "token_cap": 20,
                "cookies": COOKIES,
            },
            (
                "url=https%3A%2F%2Fexample.com&screenshot=top&html=false&markdown=false"
                "&browserRendering=true&timeout=120&saveResult=true&tokenCap=20&maxAge=0"
                "&cookies=cookie_name%3Dvalue"
            ),
        ),
        (
            package.MrScraperScrapeJSON,
            {
                "url": URL,
                "prompt": "Extract titles",
                "browser_rendering": True,
                "token_cap": 20,
            },
            (
                "url=https%3A%2F%2Fexample.com&prompt=Extract+titles&agent=general&html=true"
                "&browserRendering=true&timeout=300&warmStart=false&blockResources=false"
                "&saveResult=true&tokenCap=20&maxAge=0&screenshot=false"
            ),
        ),
    ],
)
async def test_reference_example_requests(cls, tool_input, query):
    (call,) = await _calls(cls, tool_input)
    assert call.method == "GET"
    assert call.url.query.decode() == query


async def test_long_json_request_switches_to_post():
    prompt = "x" * 9000
    (call,) = await _calls(
        package.MrScraperScrapeJSON, {"url": URL, "prompt": prompt, "token_cap": 7}
    )
    # Over 8,000 characters, url, prompt, and agent move to a JSON body. Every
    # other field, tokenCap included, stays in the query in the same order.
    assert call.method == "POST"
    assert call.headers["content-type"] == "application/json"
    assert list(json.loads(call.content).items()) == [
        ("url", URL),
        ("prompt", prompt),
        ("agent", "general"),
    ]
    assert call.url.query.decode() == (
        "html=true&timeout=300&warmStart=false&blockResources=false"
        "&saveResult=true&tokenCap=7&maxAge=0&screenshot=false"
    )


@pytest.mark.parametrize("cls", PAGE_TOOLS)
@pytest.mark.parametrize("token_cap", [1, 20, 2**53 - 1])
async def test_token_cap_follows_save_result(cls, token_cap):
    (params,) = await _requests(cls, {"url": URL, "token_cap": token_cap})
    keys = [key for key, _ in params]
    index = keys.index("saveResult")
    assert params[index : index + 3] == [
        ("saveResult", "true"),
        ("tokenCap", str(token_cap)),
        ("maxAge", "0"),
    ]


@pytest.mark.parametrize("cls", COOKIE_TOOLS)
async def test_cookies_are_trimmed_encoded_and_sent_last(cls):
    (call,) = await _calls(
        cls,
        {"url": URL, "cookies": f"  {COOKIES}  ", "token_cap": 20, "max_retries": 0},
    )
    params = list(call.url.params.multi_items())
    assert params[-1] == ("cookies", COOKIES)
    assert [key for key, _ in params].count("cookies") == 1
    assert str(call.url).endswith("&cookies=cookie_name%3Dvalue")


@pytest.mark.parametrize("cls", PAGE_TOOLS)
async def test_token_cap_and_cookies_are_omitted_unless_set(cls):
    (params,) = await _requests(cls, {"url": URL})
    assert "tokenCap" not in dict(params)
    assert "cookies" not in dict(params)


@pytest.mark.parametrize("cls", COOKIE_TOOLS)
@pytest.mark.parametrize("status,error", [(401, AuthenticationError), (500, APIError)])
async def test_errors_never_show_cookies(cls, status, error):
    def handler(request):
        return httpx.Response(status, json={"error": "failed"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        tool = cls(client=MrScraper("test", http_client=http))
        with pytest.raises(error) as caught:
            await tool.ainvoke({"url": URL, "cookies": COOKIES})
    # The SDK redacts the cookies value, including in the chained httpx error.
    for exception in (caught.value, caught.value.__cause__):
        assert "cookie_name" not in str(exception)


@pytest.mark.parametrize(
    "cls,extra",
    [(cls, {"cookies": [COOKIES]}) for cls in COOKIE_TOOLS]
    + [
        (cls, {"cookies": COOKIES})
        for cls in (
            package.MrScraperScrapeJSON,
            package.MrScraperScrapeBrand,
            package.MrScraperWebSearch,
            package.MrScraperStatus,
        )
    ],
)
async def test_validation_errors_never_show_input_values(cls, extra, client):
    with pytest.raises(ValidationError) as caught:
        await cls(client=client).ainvoke({**payload(cls), **extra})
    for text in (str(caught.value), repr(caught.value)):
        assert "cookie_name" not in text
        assert "input_value" not in text
    getattr(client, cls.sdk_method).assert_not_awaited()


async def test_brand_sends_only_the_url():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"ok": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        tool = package.MrScraperScrapeBrand(client=MrScraper("test", http_client=http))
        await tool.ainvoke({"url": URL})
    assert list(calls[0].url.params.multi_items()) == [
        ("action", "brand-scraping"),
        ("url", URL),
        ("bundle", "none"),
    ]
    # Brand keeps the fixed 120-second deadline.
    assert calls[0].extensions["timeout"]["read"] == 120


@pytest.mark.parametrize("area", ["full", "top", "1280x800", "1920x1080-75"])
async def test_screenshot_area_reaches_the_sdk_request(area):
    (params,) = await _requests(
        package.MrScraperGetScreenshot, {"url": URL, "screenshot": area}
    )
    assert params == [
        ("url", URL),
        ("screenshot", area),
        ("html", "false"),
        ("markdown", "false"),
        ("browserRendering", "true"),
        ("timeout", "300"),
        ("saveResult", "true"),
        ("maxAge", "0"),
    ]


@pytest.mark.parametrize("cls", LOADING_TOOLS)
@pytest.mark.parametrize("value", [None, True, False])
async def test_browser_rendering_stays_tri_state(cls, value):
    tool_input = {"url": URL}
    if value is not None:
        tool_input["browser_rendering"] = value
    (params,) = await _requests(cls, tool_input)
    assert dict(params).get("browserRendering") == (
        None if value is None else str(value).lower()
    )
