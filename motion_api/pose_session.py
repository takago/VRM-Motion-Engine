"""Bounded, per-connection pose history. Only the owner socket writes."""
import asyncio
import hmac
import json
import logging
import time
import uuid
import httpx
from collections import deque
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from .pose import frame, BONES
from .capture import websocket_auth_mode
from .protocol import REC, MODELS
from .transport import close_response, read_limited
from .behavior import Behavior, VERIFY_WINDOW

progress=logging.getLogger("uvicorn.error")
FPS=20
PATH='/v1/motions/poses/realtime'
class Session:
    def __init__(self):
        self.id=uuid.uuid4().hex; self.frames=deque(maxlen=601); self.arrival=0.; self.changed=asyncio.Event(); self.ack=0.; self.epoch=0
    def add(self,value):
        p=frame(value)
        if self.frames and (p['seq']<=self.frames[-1]['seq'] or p['time']<=self.frames[-1]['time']): raise ValueError('Non-monotonic pose frame')
        now=time.monotonic()
        if self.frames and (now-self.arrival>1 or p['time']-self.frames[-1]['time']>1):
            progress.info('Pose history reset session=%s arrival_gap=%.3fs sample_gap=%.3fs', self.id[:8], now-self.arrival, p['time']-self.frames[-1]['time'])
            self.frames.clear();self.epoch+=1
        self.arrival=now; self.frames.append(p)
        while len(self.frames)>1 and p['time']-self.frames[0]['time']>10.1: self.frames.popleft()
        self.changed.set()
    def window(self, seconds):
        if time.monotonic()-self.arrival>1 or not self.frames: return None
        end=self.frames[-1]['time']; start=end-seconds
        if len(self.frames)<2 or self.frames[0]['time']>start+1e-8: return None
        frames=list(self.frames); i=0; result=[]
        for j in range(round(seconds*FPS)+1):
            t=start+j/FPS
            while i+1<len(frames)-1 and frames[i+1]['time']<t:i+=1
            a,b=frames[i],frames[i+1]; d=b['time']-a['time']
            if d>.5:return None
            w=max(0.,min(1.,(t-a['time'])/d))
            result.append([[x+(y-x)*w for x,y in zip(a['positions'][bone],b['positions'][bone])] for bone in BONES])
        return end,result

class PoseSessions:
    def __init__(self):self.sessions={}
    def open(self):
        if len(self.sessions)>=32:raise ValueError('Pose session capacity exceeded')
        s=Session(); self.sessions[s.id]=s; return s
    def latest(self, sid):
        s=self.sessions.get(sid)
        if not s or not s.frames or time.monotonic()-s.arrival>1:raise HTTPException(409,'Pose session absent or stale')
        p=s.frames[-1];return {k:p[k] for k in ('rotations','hipsOffset')}

async def recognize_loop(ws,s,backend,window,hop,model,output_language=None,behavior=None):
    # Display translation must not delay the original recognition used by the
    # planner. Only one display translation and one latest waiting caption.
    mailbox=asyncio.Queue(maxsize=1)
    async def publish():
        while True:
            epoch,event=await mailbox.get()
            from .settings import current
            target=output_language or current()['OUTPUT_LANGUAGE']
            if target!='en':
                try: event=await ws.app.state.languages.caption(event,target)
                except Exception as exc:
                    # Translation is a display feature; raw recognition must
                    # continue even when the display language service fails.
                    progress.warning('Pose caption translation failed session=%s error=%s', s.id[:8], type(exc).__name__)
            if s.epoch==epoch:await ws.send_json(event)
    publisher=asyncio.create_task(publish())
    last=-float('inf'); last_epoch=-1; last_log=0.; last_checkpoint=None
    try:
        while True:
            await s.changed.wait(); s.changed.clear()
            if publisher.done():await publisher
            if s.epoch!=last_epoch: last=-float('inf'); last_epoch=s.epoch
            # During a checkpoint use a real, shorter post-completion window.
            # Never count frames from the preceding motion as verification.
            checkpoint = None
            span_needed = window
            if behavior is not None and behavior.verification_prompt and behavior.verification_since is not None and behavior.idle_since is not None:
                checkpoint = (behavior.revision, behavior.verification_since)
                span_needed = min(window, VERIFY_WINDOW)
                if not s.frames or s.frames[-1]['time']-span_needed < (behavior.verification_since if behavior.version>=2 else max(behavior.verification_since, behavior.idle_since))-.001:
                    continue
            item=s.window(span_needed)
            if item is None:
                now=time.monotonic()
                if behavior is not None and behavior.mode!='off' and now-last_log>=5:
                    last_log=now
                    span=s.frames[-1]['time']-s.frames[0]['time'] if s.frames else 0.
                    progress.info('Pose recognition collecting session=%s frames=%d span=%.2fs required=%.2fs',s.id[:8],len(s.frames),span,window)
                continue
            if item[0]-last<hop-.001 and checkpoint==last_checkpoint:continue
            end,positions=item;last=end;epoch=s.epoch;last_checkpoint=checkpoint
            rev=behavior.revision if behavior else None
            seq_end=s.frames[-1]['seq']
            # Interpolation may use the preceding sample, so the provenance
            # includes the actual lower support frame, not just the next sample.
            seq_start=next((f['seq'] for f in reversed(s.frames) if f['time']<=end-span_needed+1e-8),s.frames[0]['seq'])
            if behavior and behavior.version>=2 and checkpoint and seq_start<=behavior.checkpoint_seq:continue
            try:
                started=time.monotonic()
                async with asyncio.timeout(30):
                    response=await backend.post('/v1/motions/describe-poses',json={'positions':positions,'detailed':MODELS[model]=='m2dt'})
                    try: result=json.loads(await read_limited(response,2*1024**2))
                    finally: await close_response(response)
                if s.epoch!=epoch:continue
                text=result['text']
                if not isinstance(text,str):raise ValueError('Invalid recognition response')
                if behavior is not None:
                    if behavior.version<2 or (rev==behavior.revision and text.strip()):
                        behavior.caption=(end,end-span_needed,text)
                        behavior.caption_revision=rev;behavior.caption_seq=(seq_start,seq_end);behavior.caption_id+=1
                        behavior.metrics['recognition_seconds']=round(time.monotonic()-started,3)
                    elif behavior.version>=2:
                        progress.info('Pose recognition not adopted session=%s captured_revision=%s current_revision=%s',s.id[:8],rev,behavior.revision)
                if behavior is not None and behavior.mode!='off':
                    progress.info('Pose recognition completed session=%s elapsed=%.3fs',s.id[:8],time.monotonic()-started)
                event={'type':'caption','start':end-span_needed,'end':end,'text':text,'model':model,'revision':rev,'pose_epoch':epoch,'start_seq':seq_start,'end_seq':seq_end}
                if mailbox.full():mailbox.get_nowait()
                mailbox.put_nowait((epoch,event))
            except (HTTPException,ValueError,KeyError,httpx.HTTPError,TimeoutError) as e:
                progress.warning('Pose recognition failed session=%s error=%s', s.id[:8], type(e).__name__)
                await ws.send_json({'type':'recognition_error','detail':getattr(e,'detail','Invalid recognition response')})
    finally:
        publisher.cancel();await asyncio.gather(publisher,return_exceptions=True)

router=APIRouter()
@router.websocket(PATH)
async def pose_socket(ws:WebSocket):
    mode=websocket_auth_mode(ws.headers,ws.app.state.auth)
    if mode is None: return await ws.close(1008)
    await ws.accept(); s=None; worker=None; behavior=None; behavior_task=None
    try:
        raw=await asyncio.wait_for(ws.receive_text(),5)
        if len(raw)>4096:raise ValueError('Handshake too large')
        hello=json.loads(raw)
        if not isinstance(hello,dict) or hello.get('type')!='start' or hello.get('version')!=1:raise ValueError('Expected pose protocol version 1')
        if mode=='browser' and not hmac.compare_digest(('Bearer '+str(hello.get('api_key',''))).encode(),ws.app.state.auth):raise ValueError('Invalid API key')
        from .settings import current, language
        config=current()
        try:output_language=language(hello['output_language'],output=True) if 'output_language' in hello else None
        except HTTPException:raise ValueError('Invalid output language') from None
        recognize=hello.get('recognize',False); window=hello.get('window',float(config['RECOGNITION_WINDOW']));hop=hello.get('hop',float(config['RECOGNITION_HOP']));model=hello.get('model','mg-motionllm-m2t')
        if not isinstance(model,str) or type(recognize) is not bool or type(window) not in (int,float) or type(hop) not in (int,float) or not .2<=hop<=window<=9.8 or abs(window*20-round(window*20))>1e-6 or model not in MODELS:raise ValueError('Invalid recognition settings')
        s=ws.app.state.poses.open()
        progress.info('Pose session=%s recognize=%s window=%s hop=%s', s.id[:8], recognize, window, hop)
        await ws.send_json({'type':'ready','version':1,'session_id':s.id,'bones':BONES,'features':['behavior-v1','behavior-prefetch-v1','behavior-v2']})
        if recognize:
            behavior=Behavior(ws,s,window,version=2 if hello.get('behavior_version')==2 else 1)
            behavior_task=asyncio.create_task(behavior.tick())
            worker=asyncio.create_task(recognize_loop(ws,s,ws.app.state.backends[REC],window,hop,model,output_language,behavior))
        while True:
            raw=await asyncio.wait_for(ws.receive_text(),5)
            if len(raw)>32768:raise ValueError('Pose frame too large')
            event=json.loads(raw)
            if isinstance(event,dict) and event.get('type') in ('behavior_state','behavior_ack'):
                if behavior is not None:
                    if event['type']=='behavior_state':behavior.state(event)
                    else:
                        behavior.ack(event)
                        if behavior.version>=2 and type(event.get('event_seq')) is int:
                            await ws.send_json({'type':'behavior_ack_received','event_seq':event['event_seq']})
                continue
            previous_epoch = s.epoch
            s.add(event)
            if behavior is not None: behavior.pose_received(reset=s.epoch!=previous_epoch)
            # First frame ACK: clients must not use a session before data arrived.
            if len(s.frames)==1 or time.monotonic()-s.ack>=.25:
                s.ack=time.monotonic();await ws.send_json({'type':'pose_ready','session_id':s.id,'seq':s.frames[-1]['seq'],'time':s.frames[-1]['time']})
    except WebSocketDisconnect as exc:
        progress.info('Pose connection disconnected session=%s code=%s', s.id[:8] if s else '-', exc.code)
    except (ValueError,TimeoutError,TypeError,KeyError) as exc:
        progress.info('Pose connection closed session=%s reason=%s', s.id[:8] if s else '-', type(exc).__name__)
        try:await ws.close(1008)
        except RuntimeError:pass
    finally:
        if behavior_task:
            behavior_task.cancel();await asyncio.gather(behavior_task,return_exceptions=True)
        if behavior:await behavior.close()
        if s:ws.app.state.poses.sessions.pop(s.id,None)
        if worker:
            worker.cancel();await asyncio.gather(worker,return_exceptions=True)
