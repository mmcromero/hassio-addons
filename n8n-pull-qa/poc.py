#!/usr/bin/env python3
"""Disposable proof; all endpoints loopback, no live services or imported data."""
import hashlib, http.client, json, os, pathlib, secrets, signal, socket, ssl, subprocess, sys, tempfile, threading, time, urllib.request, urllib.error, http.cookiejar
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HERE=pathlib.Path(__file__).resolve().parent
REAL='--real' in sys.argv
STAGE='START'
def gate(x,stage):
    global STAGE
    STAGE=stage
    if not x: raise RuntimeError(stage)
def mark(s): print('PULL_POC '+s,flush=True)
def cmd(args,**kw):return subprocess.run(args,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30,**kw).stdout
def digest(x):return hashlib.sha256(x.encode('ascii')).hexdigest()
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**k):return None
browser=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
base='http://127.0.0.1:45678'
def api(path,body=None,method=None,key=None,expected=(200,201)):
    hdr={'Content-Type':'application/json'}
    if path.startswith('/rest/'):hdr['Origin']=base
    if key:hdr['X-N8N-API-KEY']=key
    req=urllib.request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers=hdr,method=method)
    try:
        with browser.open(req,timeout=30) as r: status=r.status; raw=r.read(1048576)
    except urllib.error.HTTPError as e:status=e.code;raw=e.read(1048576)
    if status not in expected and REAL and not path.startswith('/healthz'):
        # Only fixed categorical hints; never output response bodies or secrets.
        lower=raw.lower()
        hints=[name for name,term in [('UNKNOWN_NODE',b'unknown node'),('UNRECOGNIZED_NODE',b'unrecognized node'),('CREDENTIAL',b'credential'),('VALIDATION',b'validation'),('PUBLISH',b'publish'),('INTERNAL_ERROR',b'internal server error'),('NOT_FOUND',b'not found'),('PERMISSION',b'permission'),('UNAUTHORIZED',b'unauthorized')] if term in lower]
        route='WORKFLOW_PUBLISH' if path.endswith('/publish') else 'WORKFLOW_CREATE' if path=='/api/v1/workflows' else 'WEBHOOK' if path.startswith('/webhook/') else 'OTHER'
        mark('API_DIAGNOSTIC route='+route+' status='+str(status)+' hints='+','.join(hints))
    gate(status in expected,'API_STATUS_'+str(status));return json.loads(raw or b'{}')
class Server(ThreadingHTTPServer):
    daemon_threads=True
    def get_request(self):
        s,a=super().get_request();s.settimeout(8)
        try:return (self.ctx.wrap_socket(s,server_side=True) if self.ctx else s),a
        except BaseException:s.close();raise

def start_server(port,fn,ctx=None):
    class H(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def dispatch(self):
            try:
                size=int(self.headers.get('Content-Length','0'));assert 0<=size<=262144
                body=json.loads(self.rfile.read(size)) if size else None
                status,data=fn(self,body)
            except Exception:status,data=409,{'error':'rejected'}
            raw=json.dumps(data).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
        do_GET=do_POST=do_DELETE=dispatch
    s=Server(('127.0.0.1',port),H);s.ctx=ctx;threading.Thread(target=s.serve_forever,daemon=True).start();return s

def certs(root):
    def run(*a):cmd(['openssl',*a],cwd=root)
    run('req','-x509','-newkey','rsa:2048','-nodes','-days','2','-subj','/CN=Disposable QA CA','-addext','basicConstraints=critical,CA:TRUE','-keyout','ca.key','-out','ca.pem')
    for role,purpose in [('server','serverAuth'),('client','clientAuth'),('other','clientAuth')]:
        run('req','-newkey','rsa:2048','-nodes','-subj','/CN='+('localhost' if role=='server' else role),'-keyout',role+'.key','-out',role+'.csr')
        (root/(role+'.ext')).write_text('basicConstraints=critical,CA:FALSE\nextendedKeyUsage='+purpose+'\n'+('subjectAltName=DNS:localhost,IP:127.0.0.1\n' if role=='server' else ''))
        run('x509','-req','-in',role+'.csr','-CA','ca.pem','-CAkey','ca.key','-CAcreateserial','-days','2','-extfile',role+'.ext','-out',role+'.pem')
    return {x:(root/x).read_text() for x in ['ca.pem','client.pem','client.key','other.pem','other.key']}

def main():
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix='pull-poc-',dir='/tmp') as t:
        root=pathlib.Path(t); cert=certs(root); job={'action':'idle'}; grants=set(); db={}; posted=0; authkey=secrets.token_hex(24); workflows=[]; p=None; servers=[]; samples=[]; cpu_samples=[]; log=None; monstop=threading.Event()
        def pull(h,b):
            fp=hashlib.sha256(h.connection.getpeercert(binary_form=True)).hexdigest()
            if h.path!='/pull' or h.command!='POST' or b!={} or fp!=hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert['client.pem'])).hexdigest():return 403,{}
            return 200,job
        def use(h,b):
            v=h.headers.get('Authorization','');return (200 if v in grants else 401),{'proof':'accepted' if v in grants else 'denied'}
        def context(mutual):
            c=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);c.minimum_version=ssl.TLSVersion.TLSv1_2;c.load_cert_chain(root/'server.pem',root/'server.key')
            if mutual:c.load_verify_locations(root/'ca.pem');c.verify_mode=ssl.CERT_REQUIRED
            return c
        def mock(h,b):
            nonlocal posted
            if h.headers.get('X-N8N-API-KEY')!=authkey:return 401,{}
            path=h.path
            if path=='/api/v1/credentials/schema/httpHeaderAuth':return 200,{'properties':{'name':{},'value':{}}}
            if path=='/api/v1/credentials' and h.command=='POST':
                posted+=1;cid=b['id'];db[cid]=dict(id=cid,name=b['name'],type=b['type'],isManaged=False,isGlobal=False,data=b['data']);return 200,{k:v for k,v in db[cid].items() if k!='data'}
            cid=path.rsplit('/',1)[-1]
            if cid not in db:return 404,{}
            res={k:v for k,v in db[cid].items() if k!='data'}
            if h.command=='DELETE':del db[cid]
            return 200,res
        def identity(key):return {'apiKey':key,'ca':cert['ca.pem'],'cert':cert['client.pem'],'key':cert['client.key']}
        def local_node(ident):
            script="const fs=require('fs');const C=require('./PullQa.node.js').PullQa;new C().execute.call({getCredentials:async()=>JSON.parse(fs.readFileSync(0,'utf8'))}).then(x=>process.stdout.write(JSON.stringify(x[0][0].json)));"
            return json.loads(cmd(['node','-e',script],cwd=HERE,input=json.dumps(ident).encode()))
        try:
            servers += [start_server(18447,pull,context(True)),start_server(18448,use,context(False))]
            if REAL:
                gate(os.uname().machine=='aarch64','ARM64');gate(cmd(['/opt/node_modules/.bin/n8n','--version']).decode().strip().splitlines()[-1]=='2.47.3','N8N_VERSION');mark('EXACT_ARM64_VERSION=PASS')
                nroot=root/'n8n';nroot.mkdir();extensions=root/'extensions';extensions.mkdir()
                for name in ('PullQa.node.js','PullQaApi.credentials.js'):(extensions/name).write_bytes((HERE/name).read_bytes())
                # QA only: no imported HA options, volumes, community packages or keys.
                env={'PATH':os.environ['PATH'],'HOME':str(nroot),'N8N_USER_FOLDER':str(nroot),'N8N_HOST':'127.0.0.1','N8N_LISTEN_ADDRESS':'127.0.0.1','N8N_PORT':'45678','N8N_PROTOCOL':'http','N8N_SECURE_COOKIE':'false','N8N_CUSTOM_EXTENSIONS':str(extensions),'N8N_ENCRYPTION_KEY':secrets.token_hex(32),'NODE_ENV':'production','NODE_EXTRA_CA_CERTS':str(root/'ca.pem'),'N8N_DIAGNOSTICS_ENABLED':'false','N8N_VERSION_NOTIFICATIONS_ENABLED':'false','N8N_TEMPLATES_ENABLED':'false','N8N_PERSONALIZATION_ENABLED':'false','N8N_COMMUNITY_PACKAGES_ENABLED':'false','N8N_LOG_LEVEL':'warn','N8N_LOG_OUTPUT':'console','N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS':'true','N8N_RUNNERS_ENABLED':'false','EXECUTIONS_DATA_SAVE_ON_ERROR':'all','EXECUTIONS_DATA_SAVE_ON_SUCCESS':'all','EXECUTIONS_DATA_SAVE_ON_PROGRESS':'true','EXECUTIONS_DATA_SAVE_MANUAL_EXECUTIONS':'true','NODE_OPTIONS':'--max-old-space-size=768'}
                # Public cert and synthetic data accessible only inside this temporary fixture.
                uid=int(cmd(['id','-u','qa']).decode());gid=int(cmd(['id','-g','qa']).decode());os.chown(root,uid,gid)
                for path in [nroot,extensions,*extensions.iterdir(),root/'ca.pem']:os.chown(path,uid,gid)
                log=root/'runtime.log'
                def start_n8n():
                    nonlocal p
                    with log.open('ab') as stream:p=subprocess.Popen(['su-exec','qa:qa','/opt/node_modules/.bin/n8n','start'],env=env,stdout=stream,stderr=stream,start_new_session=True)
                    for _ in range(120):
                        gate(p.poll() is None,'N8N_PROCESS_EXIT')
                        try:api('/healthz/readiness');return
                        except Exception:time.sleep(1)
                    raise RuntimeError('N8N_STARTUP_TIMEOUT')
                def stop_n8n():
                    if p and p.poll() is None:
                        os.killpg(p.pid,signal.SIGTERM)
                        try:p.wait(timeout=20)
                        except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=5)
                start_n8n()
                def monitor():
                    prev=None
                    while not monstop.wait(.5):
                        try:
                            proc=pathlib.Path('/proc')/str(p.pid)
                            s=(proc/'status').read_text();samples.append(int(next(x.split()[1] for x in s.splitlines() if x.startswith('VmRSS:'))))
                            fields=(proc/'stat').read_text().rsplit(')',1)[1].split()
                            now=time.monotonic();ticks=int(fields[11])+int(fields[12])
                            if prev and prev[0]==p.pid and ticks>=prev[2] and now>prev[1]:
                                cpu_samples.append(100*(ticks-prev[2])/os.sysconf('SC_CLK_TCK')/(now-prev[1]))
                            prev=(p.pid,now,ticks)
                        except Exception:pass
                threading.Thread(target=monitor,daemon=True).start()
                api('/rest/owner/setup',{'email':'qa@example.invalid','firstName':'QA','lastName':'Disposable','password':secrets.token_urlsafe(24)+'Z9a'})
                def key(label,scopes):return api('/rest/api-keys',{'label':label,'scopes':scopes,'expiresAt':int(time.time())+3600})['data']['rawApiKey']
                authkey=key('synthetic management',['credential:create','credential:read','credential:delete']);wk=key('synthetic workflows',['workflow:create','workflow:activate','workflow:deactivate','execution:list','execution:read']);ident=identity(authkey)
                identmeta=api('/api/v1/credentials',{'name':'Disposable pull identity','type':'pullQaApi','data':ident},key=authkey);gate(bool(identmeta['id']),'CUSTOM_CREDENTIAL_LOAD');mark('CUSTOM_CREDENTIAL_LOAD=PASS')
                def workflow(node,credentials):
                    name='Disposable '+secrets.token_hex(8)
                    graph={'name':name,'nodes':[{'parameters':{'rule':{'interval':[{'field':'seconds','secondsInterval':5}]}},'id':'trigger','name':'Trigger','type':'n8n-nodes-base.scheduleTrigger','typeVersion':1.2,'position':[0,0]},dict(node,id='test',name='Test',position=[200,0],credentials=credentials)],'connections':{'Trigger':{'main':[[{'node':'Test','type':'main','index':0}]]}},'settings':{}}
                    created=api('/api/v1/workflows',graph,key=wk);wid=created['id'];mark('WORKFLOW_CREATE=PASS')
                    return wid
                def once(wid):
                    url='/api/v1/executions?limit=5&workflowId='+wid
                    before={x['id'] for x in api(url,key=wk)['data']}
                    published=api('/api/v1/workflows/'+wid+'/publish',{},key=wk);gate(bool(published.get('activeVersionId')),'WORKFLOW_PUBLISH');mark('WORKFLOW_PUBLISH=PASS')
                    try:
                        until=time.monotonic()+45
                        while time.monotonic()<until:
                            rows=api(url,key=wk)['data']
                            for row in rows:
                                if row['id'] not in before and row['status'] not in ('new','running','waiting','unknown'):
                                    ex=api('/api/v1/executions/'+row['id']+'?includeData=true',key=wk)
                                    if row['status']!='success':
                                        e=ex.get('data',{}).get('resultData',{}).get('error',{})
                                        raw=json.dumps(e).lower()
                                        terms=[('REFUSED','econnrefused'),('CERT','certificate'),('TLS','tls'),('CREDENTIAL','credential'),('HOST','hostname'),('SSRF','ssrf'),('BLOCKED','blocked'),('TIMEOUT','timeout'),('MISSING','missing'),('UNDEFINED','undefined'),('PERMISSION','permission'),('AUTH','authorization'),('NODE','node'),('UNTRUSTED','self signed')]
                                        mark('SCHEDULE_FAILURE status='+row['status']+' hints='+','.join(name for name,term in terms if term in raw))
                                    gate(row['status']=='success','SCHEDULE_EXECUTION_'+row['status'])
                                    return ex['data']['resultData']['runData']['Test'][0]['data']['main'][0][0]['json']
                            time.sleep(.5)
                        raise RuntimeError('SCHEDULE_EXECUTION_TIMEOUT')
                    finally:
                        saved=STAGE
                        api('/api/v1/workflows/'+wid+'/unpublish',{},key=wk)
                        globals()['STAGE']=saved
                baseline=workflow({'parameters':{},'type':'n8n-nodes-base.noOp','typeVersion':1},{})
                once(baseline);mark('STANDARD_SCHEDULE=PASS')
                hook=workflow({'parameters':{},'type':'CUSTOM.pullQa','typeVersion':1},{'pullQaApi':{'id':identmeta['id'],'name':identmeta['name']}})
                def node(ident_unused=None):return once(hook)
                for bad in [dict(ident,cert=cert['other.pem'],key=cert['other.key']),dict(ident,ca=cert['other.pem'])]:
                    badmeta=api('/api/v1/credentials',{'name':'Disposable negative identity '+secrets.token_hex(4),'type':'pullQaApi','data':bad},key=authkey)
                    badhook=workflow({'parameters':{},'type':'CUSTOM.pullQa','typeVersion':1},{'pullQaApi':{'id':badmeta['id'],'name':badmeta['name']}})
                    gate(once(badhook)=={'state':'rejected'},'REAL_TLS_NEGATIVE')
                mark('REAL_TLS_NEGATIVE=PASS')
            else:
                servers.append(start_server(45678,mock));ident=identity(authkey);node=local_node
            gate(node(ident)=={'state':'idle'},'CUSTOM_NODE_IDLE');mark('CUSTOM_NODE_IDLE=PASS')
            def create():
                nonlocal job
                token=secrets.token_hex(32);lease=secrets.token_hex(16);job={'action':'issue','lease_id':lease,'expires_at':int(time.time()*1000)+600000,'token':token,'token_hash':digest(token)};grants.add('Bearer '+token);return token,lease[:16],lease
            token,cid,lease=create();before=time.monotonic();gate(node(ident)=={'state':'created_unproven','credential_id':cid},'CREATE');mark('CREATE=PASS duration_ms='+str(round((time.monotonic()-before)*1000)))
            gate(node(ident)=={'state':'existing_unproven','credential_id':cid},'RECONCILE');mark('RECONCILE_NO_DUPLICATE=PASS')
            if REAL:
                bad=dict(ident,apiKey='synthetic-invalid')
                badmeta=api('/api/v1/credentials',{'name':'Disposable invalid key','type':'pullQaApi','data':bad},key=authkey)
                badhook=workflow({'parameters':{},'type':'CUSTOM.pullQa','typeVersion':1},{'pullQaApi':{'id':badmeta['id'],'name':badmeta['name']}})
                gate(once(badhook)=={'state':'rejected'},'REAL_INVALID_API_KEY');mark('REAL_INVALID_API_KEY=PASS')
            if not REAL:
                gate(posted==1,'ONE_POST');gate(db[cid]['data']['value']=='Bearer '+token,'MOCK_USE')
                for bad in [dict(ident,cert=cert['other.pem'],key=cert['other.key']),dict(ident,ca=cert['other.pem']),dict(ident,apiKey='wrong')]:gate(node(bad)=={'state':'rejected'},'NEGATIVE_IDENTITY')
                mark('NEGATIVE_IDENTITY=PASS')
            def probe(credential_id,token,expected):
                if REAL:
                    meta=api('/api/v1/credentials/'+credential_id,key=authkey)
                    h=workflow({'type':'n8n-nodes-base.httpRequest','typeVersion':4.2,'parameters':{'url':'https://127.0.0.1:18448/use','authentication':'genericCredentialType','genericAuthType':'httpHeaderAuth','options':{'response':{'response':{'neverError':True,'fullResponse':True}}}}},{'httpHeaderAuth':{'id':credential_id,'name':meta['name']}})
                    gate(once(h)['statusCode']==expected,'REAL_USE_STATUS');return h
                gate(('Bearer '+token in grants)==(expected==200),'MOCK_USE_STATUS');return None
            probe(cid,token,200);mark('USE=PASS')
            if REAL:
                stop_n8n();start_n8n();gate(node()=={'state':'existing_unproven','credential_id':cid},'RESTART_RECONCILE');probe(cid,token,200);mark('RESTART_PERSISTENCE=PASS')
            old=job.copy();job=dict(old,token_hash='0'*64);gate(node(ident)=={'state':'rejected'},'HASH_REJECT');job=dict(old,expires_at=0);gate(node(ident)=={'state':'rejected'},'EXPIRED_REJECT');job=old
            token2,cid2,lease2=create();gate(node(ident)=={'state':'created_unproven','credential_id':cid2},'ROTATE_CREATE');probe(cid2,token2,200);mark('ROTATION_NEW_USE=PASS')
            job={'action':'remove','lease_id':lease,'destination_denied':False};gate(node(ident)=={'state':'rejected'},'REVOKE_ORDER');grants.remove('Bearer '+token);probe(cid,token,401)
            job['destination_denied']=True;gate(node(ident)=={'state':'removed','credential_id':cid},'REMOVE');gate(node(ident)=={'state':'absent','credential_id':cid},'REMOVE_RETRY');mark('DENIAL_BEFORE_DELETE=PASS')
            grants.remove('Bearer '+token2);probe(cid2,token2,401);job={'action':'remove','lease_id':lease2,'destination_denied':True};gate(node(ident)=={'state':'removed','credential_id':cid2},'FINAL_REMOVE')
            servers[0].shutdown();servers[0].server_close();gate(node(ident)=={'state':'rejected'},'PEER_OFFLINE');mark('PEER_OFFLINE_FAIL_CLOSED=PASS')
            if REAL:
                stop_n8n();monstop.set()
                import sqlite3
                # Report actual raw matches by category only, never the bytes.
                # The server's own API key table is checked separately, not confused
                # with the managed credential store or execution/workflow/log data.
                values={'LEASE_1':token,'LEASE_2':token2,'MANAGEMENT_KEY':authkey,'WORKFLOW_KEY':wk,'CLIENT_PRIVATE_KEY':cert['client.key'],'OTHER_PRIVATE_KEY':cert['other.key']}
                needles={name:{val.encode(),json.dumps(val)[1:-1].encode()} for name,val in values.items()}
                def matches(data):return [name for name,variants in needles.items() if any(x in data for x in variants)]
                dbpath=nroot/'.n8n'/'database.sqlite'
                gate(dbpath.is_file(),'DATABASE_PATH')
                con=sqlite3.connect('file:'+str(dbpath)+'?mode=ro',uri=True)
                tables=[x[0] for x in con.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
                known=[];leaks=[]
                for table in tables:
                    q='"'+table.replace('"','""')+'"'
                    for row in con.execute('select * from '+q):
                        for value in row:
                            if not isinstance(value,(str,bytes)):continue
                            hit=matches(value.encode() if isinstance(value,str) else value)
                            if table=='user_api_keys':
                                known.extend(x for x in hit if x in ('MANAGEMENT_KEY','WORKFLOW_KEY'))
                                leaks.extend((table,x) for x in hit if x not in ('MANAGEMENT_KEY','WORKFLOW_KEY'))
                            else:leaks.extend((table,x) for x in hit)
                con.close()
                mark('NATIVE_API_KEY_TABLE_MATCH='+','.join(sorted(set(known))))
                raw_db=dbpath.read_bytes();raw_hits=matches(raw_db)
                mark('DATABASE_RAW_MATCH='+','.join(raw_hits))
                for path in [log,*nroot.rglob('*')]:
                    if path.is_file() and not path.is_symlink() and path not in (dbpath,dbpath.with_name(dbpath.name+'-wal'),dbpath.with_name(dbpath.name+'-shm')):
                        leaks.extend(('runtime_log' if path==log else 'runtime_file',x) for x in matches(path.read_bytes()))
                # Native DB raw API keys are a documented product property. Any other
                # raw marker is still a failure even if it was in a deleted DB page.
                leaks.extend(('database_raw',x) for x in raw_hits if x not in ('MANAGEMENT_KEY','WORKFLOW_KEY'))
                mark('LEAK_CATEGORIES='+','.join(sorted(set(t+':'+x for t,x in leaks))))
                mark('RSS_SAMPLE_MAX_KIB='+str(max(samples,default=0)))
                mark('CPU_SAMPLE_MAX_ONE_CORE_PCT='+str(round(max(cpu_samples,default=0),1)))
                gate(not leaks,'UNEXPECTED_PLAINTEXT')
                mark('LOGS_WORKFLOWS_EXECUTION_AND_MANAGED_SECRETS_SCAN=PASS')
                if known:mark('NATIVE_API_KEY_AT_REST=PLAINTEXT_LIMITATION')

            mark('RESULT=PASS scope='+('real_n8n_arm64_synthetic_tls_peer' if REAL else 'mock_api_synthetic_tls_peer'))
        finally:
            monstop.set()
            if REAL and log and log.exists():
                raw=log.read_bytes().lower()
                hints=[name for name,term in [('CUSTOM_NODE_SKIPPED',b'skipping custom node'),('UNKNOWN_NODE',b'unknown node'),('UNRECOGNIZED_NODE',b'unrecognized node'),('SQLITE_LOCKED',b'database is locked'),('ORIGIN',b'origin'),('CREDENTIAL',b'credential'),('WORKFLOW',b'workflow'),('TYPEERROR',b'typeerror'),('REFERENCEERROR',b'referenceerror'),('TLS_ERROR',b'certificate'),('CORS',b'cors'),('WEBHOOK_ERROR',b'error in handling webhook request'),('EXECUTION_ERROR',b'error with webhook-response'),('RUNNER',b'runner'),('SHARING',b'shared'),('WORKFLOW_NOT_ACTIVE',b'not active'),('UNEXPECTED_ERROR',b'unexpectederror'),('UNDEFINED',b'undefined')] if term in raw]
                mark('RUNTIME_DIAGNOSTIC hints='+','.join(hints))
                # Synthetic test errors only: map common errors to fixed categories, no raw dump.
                import sqlite3
                dbpath=nroot/'.n8n'/'database.sqlite'
                try:
                    con=sqlite3.connect('file:'+str(dbpath)+'?mode=ro',uri=True)
                    names=[x[0] for x in con.execute("select name from sqlite_master where type='table' and name like '%execution%'")]
                    mark('EXECUTION_TABLES='+str(len(names)))
                    if 'execution_entity' in names:
                        mark('EXECUTIONS='+str(con.execute('select count(*) from execution_entity').fetchone()[0]))
                    if 'execution_data' in names:
                        raw2=b' '.join(str(x).encode() for x in con.execute('select data from execution_data limit 20')).lower()
                        cats=[name for name,term in [('UNKNOWN_NODE',b'unknown node'),('UNRECOGNIZED_NODE',b'unrecognized node'),('CREDENTIAL',b'credential'),('ERROR',b'error'),('TYPEERROR',b'typeerror'),('UNDEFINED',b'undefined'),('PERMISSION',b'permission'),('WEBHOOK',b'webhook'),('NOT_FOUND',b'not found')] if term in raw2]
                        mark('EXECUTION_DIAGNOSTIC hints='+','.join(cats))
                    con.close()
                except Exception:mark('EXECUTION_DIAGNOSTIC=UNAVAILABLE')
            if p and p.poll() is None:os.killpg(p.pid,signal.SIGTERM);p.wait(timeout=30)
            for s in servers:
                try:s.shutdown();s.server_close()
                except Exception:pass
if __name__=='__main__':
    try:main()
    except Exception as exc:
        mark('RESULT=FAIL stage='+STAGE+' class='+type(exc).__name__);sys.exit(1)
