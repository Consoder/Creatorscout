"""Reads one page of an author's own public website, if robots.txt allows it."""
import html
import re
from urllib.parse import unquote, urljoin
from urllib.robotparser import RobotFileParser

import httpx

from ..config import get_settings
from . import http

EMAIL = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$")


def read(url: str) -> dict:
    """{'url', 'description', 'email'}. Only an address the site itself links with mailto: counts as public contact."""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    with http.client(timeout=12) as c:
        try:
            robots = RobotFileParser()
            _, text, status = http.get_public_page(c, urljoin(url, "/robots.txt"))
            robots.parse(text.splitlines() if status == 200 else [])
            if status in (401, 403) or not robots.can_fetch(get_settings().http_user_agent, url):
                raise http.SourceError("The site's robots.txt does not allow automated reading")
            final, page, status = http.get_public_page(c, url)
        except httpx.HTTPError as e:
            raise http.SourceError(f"The author's website could not be read ({type(e).__name__})")
    if status != 200:
        raise http.SourceError(f"The author's website returned HTTP {status}")
    desc = re.search(r"""<meta[^>]+name=["']description["'][^>]*content=(["'])(.*?)\1""", page, re.I | re.S)
    mails = [unquote(html.unescape(m)).strip() for m in re.findall(r"""href=["']mailto:([^"'?]+)""", page, re.I)]
    return {"url": final, "description": html.unescape(desc.group(2)).strip()[:600] if desc else None,
            "email": next((m.lower() for m in mails if EMAIL.match(m)), None)}
