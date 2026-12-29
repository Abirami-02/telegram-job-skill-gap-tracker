import asyncio
import ipaddress
import socket
from html.parser import HTMLParser

import httpx

from app.services.resume_parser import clean_text

MAX_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 3
MIN_JD_CHARS = 200
MAX_JD_CHARS = 20_000
BLOCKED = [ipaddress.ip_network(n) for n in ("64:ff9b::/96", "2002::/16")]


class JobError(Exception):
    """A problem we can safely explain to the user."""


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if any(ip in network for network in BLOCKED):
        return False
    return ip.is_global and not ip.is_multicast


async def _resolve(url: httpx.URL) -> str:
    if (url.scheme not in ("http", "https") or not url.host
            or url.userinfo or url.port not in (None, 80, 443)):
        raise JobError("That link isn't allowed.")
    infos = await asyncio.get_running_loop().getaddrinfo(
        url.raw_host.decode(), url.port or 443, type=socket.SOCK_STREAM
    )
    addresses = [info[4][0] for info in infos]
    if not addresses or not all(map(_is_public, addresses)):
        raise JobError("That link points to a private or reserved address.")
    return sorted(addresses, key=lambda a: ":" in a)[0]

async def _download(link: str) -> tuple[str, str]:
    url = httpx.URL(link)
    for _ in range(MAX_REDIRECTS + 1):
        ip = await _resolve(url)
        async with httpx.AsyncClient(trust_env=False, timeout=10) as client:
            async with client.stream(
                "GET",
                url.copy_with(host=ip),
                headers={"Host": url.netloc.decode(), "Accept-Encoding": "identity"},
                extensions={"sni_hostname": url.raw_host.decode()},
            ) as response:
                if response.has_redirect_location:
                    url = url.join(response.headers["location"])
                    continue
                if response.status_code != 200:
                    raise JobError(f"The site returned HTTP {response.status_code}.")
                kind = response.headers.get("content-type", "").split(";")[0].lower()
                if kind not in ("text/html", "text/plain"):
                    raise JobError("That link isn't a text web page.")
                if response.headers.get("content-encoding", "identity") != "identity":
                    raise JobError("The site sent compressed data I won't unpack.")
                body = bytearray()
                async for chunk in response.aiter_raw():
                    body.extend(chunk)
                    if len(body) > MAX_BYTES:
                        raise JobError("That page is too large.")
                charset = response.charset_encoding or "utf-8"
                return body.decode(charset, errors="replace"), kind
    raise JobError("That link redirects too many times.")

class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer"}
    BREAK = {"p", "div", "li", "br", "h1", "h2", "h3", "tr"}

    def __init__(self):
        super().__init__()
        self.parts, self.skipping = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skipping += 1
        elif tag in self.BREAK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skipping:
            self.skipping -= 1

    def handle_data(self, data):
        if not self.skipping:
            self.parts.append(data)


def validate_job_text(text: str) -> str:
    text = clean_text(text)
    if len(text) < MIN_JD_CHARS:
        raise JobError("I found too little job description text.")
    if len(text) > MAX_JD_CHARS:
        raise JobError("That text is too long.")
    return text


async def fetch_job_text(link: str) -> str:
    try:
        content, kind = await asyncio.wait_for(_download(link), timeout=20)
    except (httpx.HTTPError, httpx.InvalidURL, asyncio.TimeoutError,
            OSError, ValueError, LookupError) as error:
        raise JobError("I couldn't open that link.") from error
    if kind == "text/html":
        parser = _TextExtractor()
        parser.feed(content)
        content = "".join(parser.parts)
    return validate_job_text(content)