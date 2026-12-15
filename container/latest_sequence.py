"""Select the highest published numeric tag, excluding older tag conventions."""

import base64
import json
import os
import re
import sys
from itertools import chain
from urllib.error import URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

HOST = "ghcr.io"
NUMBER = re.compile(r"0[1-9]|[1-9][0-9]+")
NEXT = re.compile(r'<([^>]+)>\s*;\s*rel="?next"?')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def published_tags(repo, get):
    path = f"/v2/{repo}/tags/list"
    url = f"https://{HOST}{path}?n=100"
    visited = set()
    while url:
        target = urlsplit(url)
        if target.scheme != "https" or target.netloc != HOST or target.path != path or url in visited:
            raise ValueError("paginação inesperada do registry")
        visited.add(url)
        body, link = get(url)
        yield from body.get("tags") or ()
        match = NEXT.search(link or "")
        url = urljoin(url, match.group(1)) if match else ""


def newest_tag(tags, just_published):
    if not NUMBER.fullmatch(just_published):
        raise ValueError("tag recém-publicada inválida")
    numeric = (tag for tag in tags if NUMBER.fullmatch(tag))
    return max(chain(numeric, (just_published,)), key=int)


def main():
    try:
        repo = os.environ["GITHUB_REPOSITORY"].lower()
        actor = os.environ["GITHUB_ACTOR"]
        token = os.environ["GHCR_TOKEN"]
        just_published = os.environ["IMAGE_VERSION"]
        opener = build_opener(NoRedirect())

        def read(url, authorization):
            request = Request(url, headers={"Authorization": authorization, "Accept": "application/json"})
            with opener.open(request, timeout=15) as response:
                return json.load(response), response.headers.get("Link")

        auth = base64.b64encode(f"{actor}:{token}".encode()).decode()
        query = urlencode({"service": HOST, "scope": f"repository:{repo}:pull"})
        response, _ = read(f"https://{HOST}/token?{query}", f"Basic {auth}")
        bearer = response.get("token") or response["access_token"]
        print(newest_tag(published_tags(repo, lambda url: read(url, f"Bearer {bearer}")), just_published))
    except (KeyError, OSError, URLError, ValueError) as error:
        print(f"Não foi possível identificar a versão mais nova no GHCR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
