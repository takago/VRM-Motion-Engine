"""Shared, standard-library-only validation for host and server settings."""
from urllib.parse import urlsplit

TRUE_VALUES = frozenset(('1', 'true', 'yes', 'on'))
FALSE_VALUES = frozenset(('0', 'false', 'no', 'off'))


def validate_http_url(url):
    p = urlsplit(url)
    if (p.scheme not in ('http', 'https') or not p.hostname
            or p.username is not None or p.query or p.fragment
            or any(c.isspace() for c in url) or '\\' in url or p.port == 0):
        raise ValueError('Invalid URL')
