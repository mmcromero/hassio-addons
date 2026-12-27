"""Private fixed-origin Tailscale transport for a trusted operator only.

No API registration, key creation, generic HTTP method or MCP route. Provide a
short-lived service access token through a protected callback after explicit
owner authorization of the policy_file scope. Never give the token to agents.
"""
import re
from urllib.parse import quote
import httpx
from owner_operations import DecisionError,require
from tailnet_policy import MAX_POLICY,decode

TAILNET=re.compile(r'[A-Za-z0-9][A-Za-z0-9_.@-]{0,253}\Z')
ETAG=re.compile(r'"[A-Za-z0-9:._/-]{1,128}"\Z')
TOKEN=re.compile(r'[A-Za-z0-9._~+/-]{16,2048}={0,2}\Z')

class TailnetAPI:
    def __init__(self,tailnet,token_provider,*,transport=None):
        # An explicit tenant; do not use '-' default account when writing.
        require(isinstance(tailnet,str) and TAILNET.fullmatch(tailnet),'tailnet_invalid')
        require(callable(token_provider),'token_provider_invalid')
        self._url='https://api.tailscale.com/api/v2/tailnet/'+quote(tailnet,safe='')+'/acl'
        self._token_provider=token_provider
        self._client=httpx.Client(verify=True,follow_redirects=False,trust_env=False,timeout=httpx.Timeout(20,connect=5),transport=transport)
    def close(self):self._client.close()
    def _request(self,operation,raw=None,etag=None):
        require(operation in ('get','validate','apply'),'operation_invalid')
        if operation=='get':
            require(raw is None and etag is None,'arguments_invalid')
            method='GET';suffix='';body=None
        else:
            require(isinstance(raw,str) and 0<len(raw.encode('utf-8'))<=MAX_POLICY,'policy_invalid')
            decode(raw);method='POST';body=raw.encode('utf-8');suffix='/validate' if operation=='validate' else ''
            require((operation=='apply' and isinstance(etag,str) and ETAG.fullmatch(etag)) or (operation=='validate' and etag is None),'etag_invalid')
        try:
            token=self._token_provider();require(isinstance(token,str) and TOKEN.fullmatch(token),'token_invalid')
            headers={'Authorization':'Bearer '+token,'Accept':'application/hujson' if operation!='validate' else 'application/json'}
            if body is not None:headers['Content-Type']='application/hujson'
            if operation=='apply':headers['If-Match']=etag
            with self._client.stream(method,self._url+suffix,headers=headers,content=body) as response:
                code=response.status_code;etag_out=response.headers.get('etag');ctype=response.headers.get('content-type','').split(';')[0].strip().casefold()
                # On rejection return only a generic result, never provider body.
                if code!=200:return code,None,None,None
                data=bytearray()
                for chunk in response.iter_bytes():
                    require(len(data)+len(chunk)<=MAX_POLICY,'response_too_large');data.extend(chunk)
                return code,etag_out,ctype,bytes(data)
        except Exception:raise DecisionError('tailnet_request_unconfirmed') from None
    def get(self):
        code,etag,ctype,data=self._request('get')
        require(code==200 and isinstance(etag,str) and ETAG.fullmatch(etag) and ctype in ('application/hujson','application/json'),'policy_read_unconfirmed')
        try:raw=data.decode('utf-8');decode(raw);return raw,etag
        except Exception:raise DecisionError('policy_read_unconfirmed') from None
    def validate(self,raw):
        code,_,_,data=self._request('validate',raw)
        # Official SDK explicitly documents HTTP200 empty body as successful;
        # HTTP200 can also carry validation errors. Fail closed if not empty.
        return code==200 and data==b''
    def compare_and_set(self,raw,etag):
        code,_,_,_=self._request('apply',raw,etag)
        # No retry on 412/429/timeouts; coordinator requires fresh native GET.
        return code==200
