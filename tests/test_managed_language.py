import asyncio, json, os, stat
from types import SimpleNamespace
import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from motion_api.settings import Settings, router, activate
from motion_api.access import Access
from motion_api.language import LanguageService
from motion_api import language as lm
from motion_api.pose_session import router as pose_router, PoseSessions, PATH
from motion_api.pose import BONES
from motion_api.protocol import REC

ADMIN={'Authorization':'Bearer administrator'}
USER={'Authorization':'Bearer user'}

def configured(tmp_path):
    return Settings(tmp_path/'settings.json',{'MOTION_ADMIN_KEY':'administrator','MOTION_API_KEY':'user','LLM_BASE_URL':'https://llm.test/v1','LLM_API_KEY':'never-echo','ASR_BASE_URL':'https://asr.test/v1','ASR_API_KEY':'asr-secret'})

def test_admin_settings_atomic_and_persistent(tmp_path):
    store=configured(tmp_path); app=FastAPI();app.state.settings=store;app.state.auth=b'Bearer user';app.state.store=SimpleNamespace(authorized_download=lambda scope:False);app.add_middleware(Access);app.include_router(router)
    with TestClient(app) as c:
        assert c.get('/v1/motions/settings',headers=USER).status_code==401
        r=c.get('/v1/motions/settings',headers=ADMIN); assert r.status_code==200 and 'never-echo' not in r.text and 'asr-secret' not in r.text
        rev=r.json()['revision']; assert r.json()['secrets']['LLM_API_KEY']
        def patch(changes,revision=rev):return c.patch('/v1/motions/settings',headers=ADMIN,json={'revision':revision,'changes':changes})
        assert patch({'LLM_BASE_URL':'https://other.test/v1'}).status_code==422
        assert patch({'OUTPUT_LANGUAGE':'auto'}).status_code==422
        assert patch({'MOTION_ADMIN_KEY':'evil'}).status_code==422
        assert patch({'CAPTURE_STRIDE':'0'}).status_code==422
        r=patch({'OUTPUT_LANGUAGE':'ja','CAPTURE_STRIDE':'5','LLM_MODEL':'new-model'});assert r.status_code==200 and r.json()['deployment_required']
        assert patch({'OUTPUT_LANGUAGE':'en'}).status_code==409
        assert stat.S_IMODE(store.path.stat().st_mode)==0o600
        new=configured(tmp_path);assert new.values()['OUTPUT_LANGUAGE']=='ja' and new.values()['LLM_MODEL']=='new-model'
        export=new.deployment(); assert export['services']['video-to-vrma']['environment']['CAPTURE_STRIDE']=='5'
        assert 'never-echo' not in json.dumps(export)
        assert 'LLM_API_KEY' not in json.dumps(export)

def test_translation_cache_and_failure(monkeypatch,tmp_path):
    cfg=configured(tmp_path).values(); calls=[]
    def handle(req):
        body=json.loads(req.content);calls.append(body)
        assert req.headers['Authorization']=='Bearer never-echo'
        content=json.loads(body['messages'][1]['content']);assert content['text']=='Wave right.'
        return httpx.Response(200,json={'choices':[{'message':{'content':'右手を振る'}}]})
    def client(config,service):return httpx.AsyncClient(transport=httpx.MockTransport(handle),headers={'Authorization':'Bearer '+config[service+'_API_KEY']})
    monkeypatch.setattr(lm,'client',client)
    async def run():
        svc=LanguageService()
        assert await svc.translate('Wave right.','en','en','prompt',cfg)=='Wave right.'
        assert await svc.translate('Wave right.','en','ja','caption',cfg)=='右手を振る'
        assert await svc.translate('Wave right.','en','ja','caption',cfg)=='右手を振る'
        assert len(calls)==1
        assert await svc.translate('Wave right.','en','ja','caption',{**cfg,'LLM_MODEL':'changed'})=='右手を振る'
        assert len(calls)==2
        with pytest.raises(HTTPException):await svc.translate('Bonjour','fr','en','prompt',{**cfg,'LLM_BASE_URL':''})
        monkeypatch.setattr(lm,'current',lambda:{**cfg,'LLM_BASE_URL':'','OUTPUT_LANGUAGE':'ja'})
        r=await svc.caption({'text':'Wave right.'});assert r['translation_error'] and r['text']=='Wave right.' and r['language']=='en'
    asyncio.run(run())

def test_live_caption_localization_and_explicit_language(tmp_path):
    class Backend:
        async def post(self,path,**kwargs):return httpx.Response(200,json={'text':'Moving'})
    class Localize:
        async def caption(self,data,target):return {**data,'original_text':data['text'],'text':'動いている','language':target}
    store=configured(tmp_path);store.update({'OUTPUT_LANGUAGE':'ja'},store.revision);activate(store)
    app=FastAPI();app.include_router(pose_router);app.state.auth=b'Bearer user';app.state.poses=PoseSessions();app.state.backends={REC:Backend()};app.state.languages=Localize()
    try:
        with TestClient(app) as c:
            for override,want in [({},'動いている'),({'output_language':'en'},'Moving')]:
                with c.websocket_connect(PATH,headers=USER) as ws:
                    ws.send_json(dict(type='start',version=1,recognize=True,window=.2,hop=.2,**override));assert ws.receive_json()['type']=='ready'
                    for i in range(5):
                        ws.send_json(dict(type='pose',seq=i,time=i/20,rotations={b:[0,0,0,1] for b in BONES},hipsOffset=[0,0,0],positions={b:[0,1,0] for b in BONES}))
                        if i==0:assert ws.receive_json()['type']=='pose_ready'
                    while True:
                        event=ws.receive_json()
                        if event['type']=='caption':break
                    assert event['text']==want
    finally:activate(None)

# Actual server integration needs the project's declared MCP dependency.
def test_real_gateway_multilingual_routes(monkeypatch,tmp_path):
    pytest.importorskip('mcp')
    from motion_api.server import app
    monkeypatch.setenv('MOTION_API_KEY','user');monkeypatch.setenv('MOTION_ADMIN_KEY','administrator');monkeypatch.setenv('MOTION_SETTINGS_FILE',str(tmp_path/'settings.json'))
    monkeypatch.setenv('LLM_BASE_URL','https://llm.test/v1')
    class Localize:
        async def translate(self,text,source,target,kind,config=None):return 'Wave right hand.'
        async def caption(self,data,target):return {**data,'text':'右手を振っている','original_text':data['text'],'language':target}
    with TestClient(app,headers=USER) as c:
        app.state.languages=Localize()
        def handle(req):
            if req.url.path=='/v1/motions':
                body=json.loads(req.content);assert body['prompt']=='Wave right hand.' and body['steps']==4;return httpx.Response(200,content=b'glTF')
            return httpx.Response(200,json={'mode':'m2t','text':'Wave right hand.'})
        for b in app.state.backends.values():b.client=httpx.AsyncClient(transport=httpx.MockTransport(handle))
        assert c.post('/v1/motions/generations',json={'input':'右手を振る','language':'ja'}).content==b'glTF'
        r=c.post('/v1/motions/descriptions',files={'file':('clip.vrma',b'glTF')},data={'output_language':'ja'});assert r.json()['text']=='右手を振っている'


@pytest.mark.parametrize('url', ['ftp://host','https://user@host','https://host:0','https://host:99999','https://host/path?x=1','https://host/#fragment','https://host/a b','https://host/a\\b'])
def test_common_url_validation_keeps_service_specific_errors(tmp_path,url):
    from motion_api.voice_env import read_voice_env
    from motion_api.video_env import read_video_env
    from motion_api.settings import validate
    values=configured(tmp_path).values()
    with pytest.raises(ValueError):validate({**values,'LLM_BASE_URL':url})
    with pytest.raises(ValueError,match='LLM_BASE_URL'):
        read_voice_env({**values,'VOICE_ENABLED':'1','LLM_BASE_URL':url})
    with pytest.raises(ValueError,match='VIDEO_TO_VRMA_URL'):
        read_video_env({'VIDEO_ENABLED':'1','VIDEO_TO_VRMA_URL':url})


def test_host_voice_check_without_backend_dependency():
    import subprocess,sys
    from pathlib import Path
    script=Path(__file__).resolve().parents[1]/'motion_api/voice_env.py'
    env={'VOICE_ENABLED':'yes','ASR_BASE_URL':'https://asr.test/v1/',
         'LLM_BASE_URL':'https://llm.test/v1','ASR_API_KEY':'secret-for-test'}
    for url,code in [('https://llm.test/v1',0),('https://user:secret@llm.test',1)]:
        proc=subprocess.run([sys.executable,str(script)],input=json.dumps({'services':{'motion-api':{'environment':{**env,'LLM_BASE_URL':url}}}}),capture_output=True,text=True)
        assert proc.returncode==code
        assert 'secret' not in proc.stdout+proc.stderr
