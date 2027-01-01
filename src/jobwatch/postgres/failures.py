"""Why a collection failed, as a fixed set of codes. Provider text and URLs never leave this module."""
from urllib.error import HTTPError, URLError

from jobwatch import workday

# "not_asked" means that no request was made, because the same host had already refused in this scan.
REASONS = frozenset({'rate_limited', 'challenged', 'refused', 'not_found', 'server_error', 'http_error',
                     'timed_out', 'network_error', 'invalid_response', 'not_asked'})
HOSTS = {'greenhouse': 'boards-api.greenhouse.io', 'ashby': 'api.ashbyhq.com', 'workable': 'apply.workable.com',
         'smartrecruiters': 'api.smartrecruiters.com'}


def _status(status, challenge):
    if challenge:
        return 'challenged'
    if status == 429:
        return 'rate_limited'
    if status in (401, 403, 451):
        return 'refused'
    if status in (404, 410):
        return 'not_found'
    return 'server_error' if 500 <= status <= 599 else 'http_error'


def classify(exc):
    """Return one of REASONS, or None when the cause is not known."""
    status = exc.code if isinstance(exc, HTTPError) else getattr(exc, 'status', None)
    if type(status) is int and status != 200:
        challenge = getattr(exc, 'challenge', False)
        if isinstance(exc, HTTPError) and exc.headers:
            challenge = (exc.headers.get('Cf-Mitigated') or '').strip().lower() == 'challenge'
        return _status(status, challenge)
    cause = exc.reason if isinstance(exc, URLError) else exc
    if isinstance(cause, TimeoutError):
        return 'timed_out'
    if isinstance(exc, OSError):
        return 'network_error'
    if getattr(exc, 'transport', None) in ('time_limit', 'transport_failure'):
        return 'timed_out' if exc.transport == 'time_limit' else 'network_error'
    return 'invalid_response' if isinstance(exc, ValueError) else None


def host(source):
    """The host that a board's collection asks first. One Workday tenant serves several boards."""
    provider = source['provider']
    if provider == 'workday':
        try:
            return workday.parse_board(source['board']).host
        except ValueError:
            return None  # collection itself reports the invalid board
    if provider == 'lever':
        return 'api.eu.lever.co' if source['region'] == 'eu' else 'api.lever.co'
    if provider == 'successfactors':
        return source['board']
    return HOSTS.get(provider)


def provider_refused(provider, reason):
    """Whether to stop asking every board of this provider. Workday may limit one client across its tenants."""
    return provider == 'workday' and reason == 'rate_limited'


def host_refused(provider, reason):
    """Whether to stop asking this host for the rest of the scan.

    A rate limit or challenge covers the host. A plain refusal covers a Workday tenant, but on a
    shared provider API it concerns only that board.
    """
    return reason in ('rate_limited', 'challenged') or (reason == 'refused' and provider == 'workday')
