"""Opt-in bounded, public-HTTPS crawler transport. No browser, proxy or auto redirects."""
from contextlib import contextmanager
from dataclasses import dataclass
import ipaddress
import re
import socket
import threading
import time
from urllib.parse import urlsplit, urlunsplit

from .employer_seeds import site
from jobwatch.postgres.acquisition_http import Response, safe_headers, single, CaptureError

USER_AGENT = 'PersonalGradJobWatch/0.2 (public recruitment discovery)'
ROBOTS_AGENT = 'PersonalGradJobWatch'
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}\Z")
UNSAFE = re.compile(r'[\x00-\x20\x7f\\]|%0[0-9a-f]|%1[0-9a-f]|%7f|%5c', re.I)
SECRET_QUERY = re.compile(r'(?:^|[&;])(?:token|access_token|key|api_key|password|auth|session|code|signature)=',re.I)


def url_identity(url):
    """Conservative public URL shape. Real public-address validation is on dispatch."""
    if not isinstance(url,str) or len(url)>2048 or UNSAFE.search(url):
        return None
    try:
        u=urlsplit(url)
        host=u.hostname
        if u.scheme!='https' or not host or not HOST.fullmatch(host) or u.username is not None or u.password is not None or u.port not in (None,443):
            return None
        if '%' in u.netloc or SECRET_QUERY.search(u.query):
            return None
        # Reject path ambiguity, including dot segments/double-encoded traversal.
        if any(x in ('.','..') for x in u.path.split('/')) or re.search(r'%(?:2e|2f|25)',u.path,re.I):
            return None
        return urlunsplit(('https',host,u.path or '/',u.query,''))
    except ValueError:
        return None


class HostPacer:
    """One transport for every run in a process: one request at a time per host, `delay` seconds after the last one ended.

    Job-board hosts serve many employers, so a delay kept inside each run would not limit them. A host that refuses is not asked again.
    When OFFLINE_AFTER different sites in a row do not answer, our own connection is the likely cause and nothing more is sent.
    """
    OFFLINE_AFTER=5

    def __init__(self,inner,delay=1.0,*,clock=time.monotonic,sleep=time.sleep):
        self.inner,self.delay,self.clock,self.sleep=inner,delay,clock,sleep
        self.guard,self.hosts,self.refused=threading.Lock(),{},set()
        self.silent,self.offline,self.last_answer,self.slower=set(),False,clock(),{}  # slower: host -> seconds its robots.txt asks for

    @contextmanager
    def turn(self,url,deadline):
        """Hold the host until its delay has passed; yields the reason when it may not be asked. A receipt opened inside has the true send time."""
        host=urlsplit(url).hostname
        with self.guard:
            slot=self.hosts.setdefault(host,[threading.RLock(),float('-inf')])
        with slot[0]:
            wait=max(0,max(self.delay,self.slower.get(host,0))-(self.clock()-slot[1]))
            reason='connection_lost' if self.offline else 'host_refused' if host in self.refused else 'time_limit' if self.clock()+wait>=deadline else None
            if reason is None and wait:
                self.sleep(wait)
            try:
                yield reason
            finally:
                if reason is None:
                    slot[1]=self.clock()

    def fetch(self,url,*,byte_limit,deadline):
        with self.turn(url,deadline) as reason:
            if reason:
                return Response(None,{'headers':[],'omitted_names':[]},None,False,reason)
            result=self.inner.fetch(url,byte_limit=byte_limit,deadline=deadline)
            if result.status in (401,403,429,503):
                self.refused.add(urlsplit(url).hostname)
            with self.guard:
                if result.status is not None:
                    self.silent.clear()
                    self.last_answer=self.clock()
                elif result.reason=='transport_failure':
                    self.silent.add(site(url))
                    self.offline|=len(self.silent)>=self.OFFLINE_AFTER
            return result


NAT64=ipaddress.ip_network('64:ff9b::/96')  # RFC 6052: how IPv6-only networks reach an IPv4 address, which is the last 32 bits


def resolve_public(host, resolver=socket.getaddrinfo):
    results=resolver(host,443,type=socket.SOCK_STREAM)
    addresses=[]
    for item in results:
        ip=ipaddress.ip_address(item[4][0])
        real=ipaddress.IPv4Address(int(ip)&0xffffffff) if ip.version==6 and ip in NAT64 else ip
        if not real.is_global or real.is_multicast or real.is_reserved or getattr(real,'ipv4_mapped',None):
            raise CaptureError('non_public_address')
        addresses.append(ip)
    if not addresses:
        raise CaptureError('no_public_address')
    return addresses[0]


@dataclass
class PublicTransport:
    """Fresh connection to the vetted IP; Host/SNI authenticate the intended hostname.

    No DNS re-resolution by HTTPX, no cookie forwarding, no automatic redirects.
    The injected resolver/client transport are for synthetic qualification only.
    DNS and socket timeout are not a hard wall-clock interrupt.
    """
    resolver: object=socket.getaddrinfo
    transport: object=None

    def fetch(self, url, *, byte_limit, deadline):
        import httpx
        status, data, received=None,bytearray(),0
        meta={'headers':[],'omitted_names':[]}
        try:
            if url_identity(url)!=url or time.monotonic()>=deadline:
                raise CaptureError('invalid_or_expired_request')
            u=urlsplit(url)
            ip=resolve_public(u.hostname,self.resolver)
            host=f'[{ip}]' if ip.version==6 else str(ip)
            pinned=urlunsplit(('https',host,u.path,u.query,''))
            remaining=deadline-time.monotonic()
            if remaining<=0:
                raise CaptureError('time_limit')
            with httpx.Client(transport=self.transport,trust_env=False,follow_redirects=False,
                              timeout=min(10.0,remaining),http2=False) as client:
                with client.stream('GET',pinned,headers={'Host':u.hostname,'User-Agent':USER_AGENT,
                        'Accept':'text/html,text/plain,application/xhtml+xml','Accept-Encoding':'identity'},
                        extensions={'sni_hostname':u.hostname}) as response:
                    status=response.status_code
                    meta=safe_headers(response.headers.multi_items())
                    locations=response.headers.get_list('location')
                    if len(locations)==1 and len(locations[0])<=2048 and not UNSAFE.search(locations[0]):
                        # Raw location may contain a token; persist only safe absolute
                        # targets in the application receipt, not raw Location headers.
                        from urllib.parse import urljoin
                        redirect=url_identity(urljoin(url,locations[0]))
                        if redirect is not None:
                            meta['redirect']=redirect
                    for chunk in response.iter_raw(chunk_size=4096):
                        received+=len(chunk)
                        room=byte_limit-len(data)
                        data.extend(chunk[:room])
                        if len(chunk)>room:
                            return Response(status,meta,bytes(data),False,'byte_limit',received)
                        if time.monotonic()>=deadline:
                            return Response(status,meta,bytes(data),False,'time_limit',received)
                    length=single(meta,'content-length')
                    if length is not None and (not length.isascii() or not length.isdecimal() or int(length)!=len(data)):
                        return Response(status,meta,bytes(data),False,'length_mismatch',received)
                    return Response(status,meta,bytes(data),True,None,received)
        except CaptureError as exc:
            return Response(status,meta,bytes(data) if status is not None else None,False,str(exc),received)
        except Exception:
            return Response(status,meta,bytes(data) if status is not None else None,False,'transport_failure',received)
