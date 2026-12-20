import pytest
from fastapi import HTTPException, FastAPI
from fastapi.testclient import TestClient
from motion_api.pose import BONES,ARDY_BONES,ardy_pose,frame,resolve
from motion_api.pose_session import PoseSessions, router,PATH

def sample(i,t):
    return dict(type='pose',seq=i,time=t,rotations={b:[0,0,0,1] for b in BONES},hipsOffset=[0,0,0],positions={b:[t,1,0] for b in BONES})

def test_mapping_and_validation():
    p=frame(sample(0,0));assert len(p['rotations'])==22
    a=ardy_pose({k:p[k] for k in ('rotations','hipsOffset')});assert set(a['rotations'])==set(ARDY_BONES)
    broken=sample(1,1);broken['rotations']['hips']=[0,0,0,0]
    with pytest.raises(ValueError):frame(broken)

def test_history_and_isolation():
    st=PoseSessions();s=st.open();other=st.open()
    for i in range(241):s.add(sample(i,i/20))
    assert len(s.frames)<=203
    end,window=s.window(4);assert end==12 and len(window)==81
    assert window[0][0][0]==pytest.approx(8)
    assert resolve(st,None,s.id)['hipsOffset']==[0,0,0]
    with pytest.raises(HTTPException):resolve(st,None,other.id)
    with pytest.raises(ValueError):s.add(sample(240,12))
    s.arrival-=2
    with pytest.raises(HTTPException):st.latest(s.id)
    assert s.window(4) is None

def test_socket_cleanup_and_auth():
    app=FastAPI();app.include_router(router);app.state.auth=b'Bearer key';app.state.poses=PoseSessions()
    with TestClient(app) as c:
        with c.websocket_connect(PATH,headers={'Authorization':'Bearer key'}) as ws:
            ws.send_json(dict(type='start',version=1));sid=ws.receive_json()['session_id'];ws.send_json(sample(0,0));assert ws.receive_json()['type']=='pose_ready'
            assert app.state.poses.latest(sid)['hipsOffset']==[0,0,0]
        assert sid not in app.state.poses.sessions

def test_continuous_caption_without_vrma():
    import httpx
    from types import SimpleNamespace
    from motion_api.protocol import REC
    class Recognition:
        async def post(self,path,**kwargs):
            assert path=='/v1/motions/describe-poses'
            assert len(kwargs['json']['positions'])==5
            return httpx.Response(200,json={'text':'moving'})
    app=FastAPI();app.include_router(router);app.state.auth=b'Bearer key';app.state.poses=PoseSessions();app.state.backends={REC:Recognition()}
    with TestClient(app) as c:
        with c.websocket_connect(PATH,headers={'Authorization':'Bearer key'}) as ws:
            ws.send_json(dict(type='start',version=1,recognize=True,window=.2,hop=.2));ws.receive_json()
            ws.send_json(sample(0,0));ws.receive_json()
            for i in range(1,5):ws.send_json(sample(i,i/20))
            message=ws.receive_json()
            assert message['type']=='caption' and message['text']=='moving'


def test_pose_only_client_cannot_send_old_behavior_controls():
    from starlette.websockets import WebSocketDisconnect
    app=FastAPI();app.include_router(router);app.state.auth=b'Bearer key';app.state.poses=PoseSessions()
    with TestClient(app) as c:
        with c.websocket_connect(PATH,headers={'Authorization':'Bearer key'}) as ws:
            ws.send_json(dict(type='start',version=1));assert ws.receive_json()['features']==[]
            ws.send_json(sample(0,0));assert ws.receive_json()['type']=='pose_ready'
            ws.send_json(dict(type='behavior_state',mode='autonomous',policy='',revision=1,busy=False))
            with pytest.raises(WebSocketDisconnect) as exc:ws.receive_json()
            assert exc.value.code==1008
