"""Administrator-owned runtime settings; no client-supplied service credentials."""
import os, json, tempfile, hmac, threading, re
from pathlib import Path
from .env_values import TRUE_VALUES, FALSE_VALUES, validate_http_url
from fastapi import APIRouter, HTTPException, Request
from .voice_env import read_voice_env

# Defaults are intentionally compatible with existing API users.
DEFAULTS = dict(LANGUAGE='auto', OUTPUT_LANGUAGE='en', GENERATION_STEPS='4', GENERATION_DURATION='',
    BEHAVIOR_DEFAULT_POLICY='Spend time naturally with coherent, varied actions and pauses. Do not assume any objects or surroundings.', RECOGNITION_WINDOW='4', RECOGNITION_HOP='2', CAPTURE_FPS='30', CAPTURE_ROOT_MOTION='0',
    CAPTURE_CHUNK_DURATION='0.5', VOICE_ENABLED='0', VOICE_DURATION='4',
    ASR_BASE_URL='', ASR_MODEL='whisper', ASR_API_KEY='', ASR_LANGUAGE='auto', ASR_TIMEOUT='60', ASR_RETRIES='2',
    LLM_BASE_URL='', LLM_MODEL='gemma4', LLM_API_KEY='', LLM_TIMEOUT='60', LLM_RETRIES='2',
    LLM_REASONING_EFFORT='', LLM_COMMAND_ONLY='1', LLM_JSON_MODE='0',
    TEXT_TO_VRMA_URL='http://text-to-vrma:8787', TEXT_TO_MOTION_API_TOKEN='',
    VRMA_TO_TEXT_URL='http://vrma-to-text:28002', VRMA_TO_TEXT_API_KEY='',
    VIDEO_ENABLED='', VIDEO_TO_VRMA_URL='', CAPTURE_API_KEY='',
    CAPTURE_MODEL='medium-commercial', CAPTURE_DETECTOR='nano', CAPTURE_STRIDE='3',
    CAPTURE_DEVICE='cuda', CAPTURE_FIT='1', CAPTURE_MAX_PERSONS='4', CAPTURE_DEPTH_INTERVAL='0.5',
    CAPTURE_SWITCH_DELAY='1.0', CAPTURE_DEPTH_MARGIN='0.2', CAPTURE_LOST_TIMEOUT='1.0',
    VRMA_MODE='m2t', VRMA_OFFLINE='0')
DEPLOYMENT = {
    'video-to-vrma': ('CAPTURE_MODEL','CAPTURE_DETECTOR','CAPTURE_STRIDE','CAPTURE_DEVICE','CAPTURE_FIT','CAPTURE_MAX_PERSONS','CAPTURE_DEPTH_INTERVAL','CAPTURE_SWITCH_DELAY','CAPTURE_DEPTH_MARGIN','CAPTURE_LOST_TIMEOUT'),
    'vrma-to-text': ('VRMA_MODE','VRMA_OFFLINE'),
}
DEPLOY_KEYS = frozenset(k for keys in DEPLOYMENT.values() for k in keys)
STARTUP = frozenset(('TEXT_TO_VRMA_URL','TEXT_TO_MOTION_API_TOKEN','VRMA_TO_TEXT_URL','VRMA_TO_TEXT_API_KEY','VIDEO_ENABLED','VIDEO_TO_VRMA_URL','CAPTURE_API_KEY'))
SECRETS = frozenset(k for k in DEFAULTS if k.endswith(('_KEY','_TOKEN')))
LANGUAGES = ('auto','en','ja','zh','ko','fr','de','es','it','pt','ru','ar','hi','id','vi','th','tr','nl','pl','uk','sv','fi','da','no','cs','he','fa','bn','ms','tl','ro','hu','el')

def language(value, *, output=False):
    if not isinstance(value,str) or value not in LANGUAGES or (output and value=='auto'):
        raise HTTPException(422,'Unsupported language code')
    return value

def validate(values):
    for k,v in values.items():
        if k not in DEFAULTS or not isinstance(v,str) or len(v)>4096 or any(ord(c)<32 for c in v):
            raise ValueError('Invalid setting')
        if k in SECRETS and any(ord(c)>126 for c in v):raise ValueError('API keys must be printable ASCII')
        if k.endswith('_URL') and v:
            validate_http_url(v)
    language(values['LANGUAGE']); language(values['OUTPUT_LANGUAGE'],output=True); language(values['ASR_LANGUAGE'])
    def num(k,lo,hi,cast=float,empty=False):
        if empty and values[k]=='':return
        if not lo<=cast(values[k])<=hi:raise ValueError('Invalid numeric setting')
    num('GENERATION_STEPS',1,10,int,True);num('GENERATION_DURATION',1,60,float,True)
    if not 1<=len(values['BEHAVIOR_DEFAULT_POLICY'].strip())<=2000:raise ValueError('Invalid behavior policy')
    num('RECOGNITION_WINDOW',.2,9.8);num('RECOGNITION_HOP',.2,float(values['RECOGNITION_WINDOW']))
    if abs(float(values['RECOGNITION_WINDOW'])*20-round(float(values['RECOGNITION_WINDOW'])*20))>1e-6:raise ValueError('Window must align to 20 FPS')
    num('CAPTURE_FPS',5,60,int);num('CAPTURE_CHUNK_DURATION',.1,5)
    for k in ('VOICE_ENABLED','CAPTURE_ROOT_MOTION','LLM_COMMAND_ONLY','LLM_JSON_MODE'):
        if values[k] not in ('0','1'):raise ValueError('Expected 0 or 1')
    if values['VIDEO_ENABLED'] not in ('','0','1'):raise ValueError('Invalid video enabled flag')
    for prefix in ('LLM','ASR'):
        num(prefix+'_TIMEOUT',1,180);num(prefix+'_RETRIES',0,5,int)
        if not values[prefix+'_MODEL'].strip():raise ValueError('Model required')
    num('VOICE_DURATION',.1,60)
    if values['LLM_REASONING_EFFORT'] not in ('','none','minimal','low','medium','high','auto'):raise ValueError('Invalid reasoning effort')
    num('CAPTURE_STRIDE',1,60,int);num('CAPTURE_FIT',0,1,int);num('CAPTURE_MAX_PERSONS',1,32,int)
    num('CAPTURE_DEPTH_INTERVAL',.01,60);num('CAPTURE_SWITCH_DELAY',0,60);num('CAPTURE_DEPTH_MARGIN',0,100);num('CAPTURE_LOST_TIMEOUT',.1,60)
    if values['CAPTURE_DETECTOR'] not in ('nano','small','medium','large','xlarge'):raise ValueError('Invalid detector')
    if values['CAPTURE_DEVICE'] not in ('cpu','cuda'):raise ValueError('Invalid capture device')
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}',values['CAPTURE_MODEL']):raise ValueError('Invalid capture model')
    if values['VRMA_MODE'] not in ('m2t','m2dt','both') or values['VRMA_OFFLINE'] not in ('0','1'):raise ValueError('Invalid recognition configuration')
    read_voice_env(values)
    from .video_env import read_video_env
    read_video_env(values)

class Settings:
    def __init__(self,path=None,env=None):
        env=os.environ if env is None else env
        self.path=Path(path or env.get('MOTION_SETTINGS_FILE','/var/lib/motion-engine/settings.json'))
        self.admin=env.get('MOTION_ADMIN_KEY','').strip(); self.lock=threading.RLock()
        if self.admin and any(ord(c)<32 or ord(c)>126 for c in self.admin):raise RuntimeError("Invalid administrator key")
        self.defaults={k:str(env.get(k,v)) for k,v in DEFAULTS.items()}
        # Accept legacy Compose boolean spelling on migration.
        for k in ('VOICE_ENABLED','VIDEO_ENABLED','LLM_COMMAND_ONLY','LLM_JSON_MODE','CAPTURE_ROOT_MOTION'):
            value = self.defaults[k].lower()
            if value in TRUE_VALUES: self.defaults[k] = '1'
            elif value in FALSE_VALUES: self.defaults[k] = '0'
        self.overrides={}
        exists = self.path.exists()
        if exists:
            self.overrides=json.loads(self.path.read_text())
        self.startup=self.values()
        if exists:validate(self.startup)
        if self.admin and self.admin==env.get("MOTION_API_KEY","").strip():raise RuntimeError("MOTION_ADMIN_KEY must differ from MOTION_API_KEY")
        self.revision=os.urandom(8).hex()
    def values(self):return {**self.defaults,**self.overrides}
    def public(self):
        v=self.values()
        return {'values':{k:val for k,val in v.items() if k not in SECRETS},'secrets':{k:bool(v[k]) for k in SECRETS},'restart_required':any(v[k]!=self.startup[k] for k in STARTUP),'deployment_required':any(v[k]!=self.defaults[k] for k in DEPLOY_KEYS) or (v['CAPTURE_API_KEY']!=self.defaults['CAPTURE_API_KEY'] and v['VIDEO_TO_VRMA_URL'] in ('','http://video-to-vrma:28004')), 'revision':self.revision}
    def deployment(self):
        """Host-only export: no Docker socket and no arbitrary Compose keys."""
        from .video_env import read_video_env, DEFAULT_URL
        current=self.values(); services={}; api={}
        for service,keys in DEPLOYMENT.items():
            env={k:current[k] for k in keys if k in self.overrides}
            if service=="video-to-vrma" and read_video_env(current)==DEFAULT_URL and "CAPTURE_API_KEY" in self.overrides:
                if not current["CAPTURE_API_KEY"]:raise ValueError("Local capture key cannot be empty; supply explicit key")
                env["CAPTURE_API_KEY"]=current["CAPTURE_API_KEY"]
            if env:services[service]={"environment":env};api.update(env)
        # Mirror managed backend values to API container, so the UI can detect applied configuration.
        for key in STARTUP:
            if key in self.overrides:api[key]=current[key]
        if api:services["motion-api"]={"environment":api}
        # Compose interprets dollar expressions even in JSON strings. Escape literal dollars.
        for service in services.values():
            service["environment"]={k:v.replace("$","$$") for k,v in service["environment"].items()}
        return {"services":services}
    def update(self,changes,revision):
        with self.lock:
            if type(revision) is not str or revision!=self.revision:raise HTTPException(409,'Settings changed; reload')
            if not isinstance(changes,dict) or not changes.keys()<=DEFAULTS.keys():raise HTTPException(422,'Unknown setting')
            # Never forward an existing secret to a newly configured endpoint by accident.
            old=self.values()
            for url,secret in (("LLM_BASE_URL","LLM_API_KEY"),("ASR_BASE_URL","ASR_API_KEY"),("TEXT_TO_VRMA_URL","TEXT_TO_MOTION_API_TOKEN"),("VRMA_TO_TEXT_URL","VRMA_TO_TEXT_API_KEY"),("VIDEO_TO_VRMA_URL","CAPTURE_API_KEY")):
                if url in changes and changes[url]!=old[url] and secret not in changes and old[secret]:
                    raise HTTPException(422,"Changing a service URL requires explicitly setting or clearing its API key")
            merged={**self.overrides,**changes}
            values={**old,**changes}
            try:validate(values)
            except (ValueError,TypeError,OverflowError):raise HTTPException(422,'Invalid settings') from None
            if merged.get("CAPTURE_API_KEY")=="" and "CAPTURE_API_KEY" in merged:
                from .video_env import read_video_env, DEFAULT_URL
                if read_video_env(values)==DEFAULT_URL:raise HTTPException(422,"Local capture requires a nonempty key")
            self.path.parent.mkdir(parents=True,exist_ok=True)
            fd,name=tempfile.mkstemp(prefix='.settings-',dir=self.path.parent)
            try:
                with os.fdopen(fd,'w') as f:
                    json.dump(merged,f,ensure_ascii=False);f.flush();os.fsync(f.fileno())
                os.replace(name,self.path)
            finally:
                if os.path.exists(name):os.unlink(name)
            self.overrides=merged;self.revision=os.urandom(8).hex()
            return self.public()

_active=None
def activate(settings):
    global _active
    _active=settings

def current():
    return _active.values() if _active else {k:os.environ.get(k,v) for k,v in DEFAULTS.items()}

router=APIRouter(prefix='/v1/motions/settings')
def admin(request):
    store=request.app.state.settings
    if not store.admin:raise HTTPException(503,'Administration disabled; set MOTION_ADMIN_KEY')
    if not hmac.compare_digest(request.headers.get('authorization','').encode(),('Bearer '+store.admin).encode()):raise HTTPException(401,'Administrator key required')
    return store

@router.get('')
async def get_settings(request:Request):
    from fastapi.responses import JSONResponse
    return JSONResponse(admin(request).public(),headers={'Cache-Control':'no-store'})

@router.patch('')
async def patch_settings(request:Request):
    from fastapi.responses import JSONResponse
    store=admin(request)
    try:body=await request.json()
    except ValueError:raise HTTPException(422,'Invalid JSON') from None
    if not isinstance(body,dict) or set(body)!={'changes','revision'}:raise HTTPException(422,'Invalid settings request')
    return JSONResponse(store.update(body['changes'],body['revision']),headers={'Cache-Control':'no-store'})

@router.post('/test/{service}')
async def test_service(service:str,request:Request):
    from .language import service_models
    store=admin(request)
    if service not in ('LLM','ASR'):raise HTTPException(404,'Unknown service')
    return await service_models(store.values(),service)

@router.get('/status')
async def service_status(request:Request):
    import asyncio
    admin(request)
    backends=request.app.state.backends
    results=await asyncio.gather(*(b.probe() for b in backends.values()),request.app.state.capture.probe())
    from .voice import load_voice_config
    try:load_voice_config();voice='configured'
    except HTTPException:voice='disabled_or_invalid'
    return {'backends':{**dict(zip(backends,results[:-1])),'capture':results[-1]},'voice':voice}

if __name__=='__main__':
    # This is invoked ONLY by the trusted host via docker compose exec.
    import sys
    if sys.argv[1:]!=['export-compose']:raise SystemExit('Expected export-compose')
    try:print(json.dumps(Settings().deployment()))
    except (ValueError,TypeError,OSError,HTTPException):raise SystemExit('Cannot export managed configuration') from None
