import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from motion_api import behavior
from motion_api.pose_session import Session
from test_pose_session import sample


def test_plan_validation():
    assert behavior.decision({'action':'wait'})['wait']==5
    for invalid in ({'action':'move'}, {'action':'jump'}, {'action':'wait','wait':float('nan')}, {'action':'move','prompt':'wave','duration':True}):
        with pytest.raises(ValueError):behavior.decision(invalid)


def spec(angle=0):
    return {'duration':3,'name':'test','tracks':{b:[{'t':0,'r':[0,0,0]},{'t':3,'r':[0,0,angle] if b=='rightUpperArm' else [0,0,0]}] for b in behavior.ARDY_BONES},'hips':[{'t':0,'p':[0,0,0]},{'t':3,'p':[1,0,2]}]}

async def generate(path,**kwargs):
    if path=='/v1/motions' and kwargs['json']['format']=='json':
        return httpx.Response(200,json={'spec':spec()})
    return httpx.Response(200,content=b'glTF test')


def state(b,event):
    b.state({**event,'state_seq':b.state_seq+1,'client_phase':'playing' if event.get('playing_id') else 'idle'})


def finish(b,event):
    frame=b.session.frames[-1]
    b.ack({**event,'pose_seq':frame['seq'],'pose_time':frame['time']})


def observe(b,caption,start_seq=None):
    b.caption=caption;b.caption_revision=b.revision;b.caption_id+=1
    b.caption_seq=(b.session.frames[-1]['seq'] if start_seq is None else start_seq,b.session.frames[-1]['seq'])


def context():
    s=Session();s.add(sample(0,1));s.add(sample(1,1.05))
    backend=SimpleNamespace(post=AsyncMock(side_effect=generate))
    ws=SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(backends={'generation':backend})),send_json=AsyncMock())
    b=behavior.Behavior(ws,s)
    state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':False})
    return b,backend,ws


def test_motion_with_current_pose_and_completion(monkeypatch):
    async def run():
        b,backend,ws=context()
        planner=AsyncMock(return_value=behavior.decision({'action':'move','goal':'walk','plan':'stop and look','prompt':'walk slowly','duration':3,'wait':4}))
        monkeypatch.setattr(behavior,'plan',planner)
        await b.run(1,'standing still')
        payload=backend.post.call_args_list[0].kwargs['json'];assert payload['prompt']=='walk slowly' and 'initialPose' in payload
        event=next(c.args[0] for c in ws.send_json.call_args_list if c.args[0]['type']=='behavior_motion');assert event['type']=='behavior_motion' and event['revision']==1
        state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':True})
        assert b.pending is not None
        finish(b,{'id':event['id'],'revision':1,'status':'finished'})
        assert list(b.history)==['walk slowly'] and b.pending is None and b.next_at>time.monotonic()+3
        assert b.plan=='stop and look'
    asyncio.run(run())


def test_interrupt_and_wait(monkeypatch):
    async def run():
        b,backend,ws=context()
        async def interrupted(*_):
            state(b,{'mode':'off','policy':'','revision':2,'busy':True})
            return behavior.decision({'action':'move','prompt':'wave'})
        monkeypatch.setattr(behavior,'plan',interrupted)
        await b.run(1,'standing');backend.post.assert_not_called();assert all(c.args[0]['type']!='behavior_motion' for c in ws.send_json.call_args_list)
        state(b,{'mode':'recovery','policy':'','revision':3,'busy':False})
        planner=AsyncMock(return_value=behavior.decision({'action':'wait','goal':'standing'}))
        monkeypatch.setattr(behavior,'plan',planner)
        await b.run(3,'standing');backend.post.assert_not_called()
        assert b.next_at>time.monotonic()
    asyncio.run(run())


def test_stale_and_busy_not_eligible():
    b,_,_=context();assert b.eligible(1)
    b.state_at-=2;assert not b.eligible(1)
    state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':True});assert not b.eligible(1)


def test_pose_socket_behavior_round_trip(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from motion_api.pose_session import PoseSessions, router, PATH
    app=FastAPI();app.include_router(router);app.state.auth=b'Bearer key';app.state.poses=PoseSessions()
    class Rec:
        async def post(self,*args,**kwargs):return httpx.Response(200,json={'text':'standing'})
    class Gen:
        async def post(self,*args,**kwargs):return await generate(*args,**kwargs)
    app.state.backends={'recognition':Rec(),'generation':Gen()}
    monkeypatch.setattr(behavior,'plan',AsyncMock(return_value=behavior.decision({'action':'move','goal':'greet','prompt':'wave','wait':2})))
    with TestClient(app) as client:
        with client.websocket_connect(PATH,headers={'Authorization':'Bearer key'}) as ws:
            ws.send_json({'type':'start','version':1,'recognize':True,'behavior_version':2,'window':.2,'hop':.2})
            assert ws.receive_json()['features']==['behavior-v2']
            ws.send_json(sample(0,0));assert ws.receive_json()['type']=='pose_ready'
            ws.send_json({'type':'behavior_state','mode':'autonomous','policy':'greet','revision':1,'busy':False,'state_seq':1,'client_phase':'idle'})
            for i in range(1,15):
                ws.send_json(sample(i,i/20));time.sleep(.03)
            for _ in range(20):
                e=ws.receive_json()
                if e['type']=='behavior_motion':break
            else:pytest.fail('No generated motion')
            assert e['prompt']=='wave' and e['revision']==1
            ws.send_json({'type':'behavior_ack','id':e['id'],'revision':1,'status':'finished','event_seq':1,'pose_seq':14,'pose_time':.7})


def test_slow_recognition_while_idle():
    b,_,_=context()
    b.idle_since=1.0
    b.session.frames[-1]['time']=15.0
    observe(b,(5.0,1.0,'standing still'))
    assert b.caption_status()[0] is None
    observe(b,(5.0,.5,'standing still'))
    assert b.caption_status()[0] is None  # v2 accepts recent observations across idle transitions
    observe(b,(5.0,1.0,'standing still'))
    b.session.frames[-1]['time']=36.0
    assert b.caption_status()[0]=='stale_recognition'

def test_planning_failure_reports_stage(monkeypatch):
    async def run():
        b,backend,ws=context()
        monkeypatch.setattr(behavior,'plan',AsyncMock(side_effect=ValueError('private detail')))
        await b.run(1,'standing')
        event=ws.send_json.call_args.args[0]
        assert event['type']=='behavior_error' and event['stage']=='planning'
        assert 'private detail' not in event['detail']
        backend.post.assert_not_called()
    asyncio.run(run())


def completion(content, finish_reason='stop'):
    return {'choices': [{'message': {'content': content}, 'finish_reason': finish_reason}]}


@pytest.mark.parametrize('content', [
    '{"action":"move","prompt":"wave","plan":["wave","rest"],"duration":"4","wait":0}',
    '```json\n{"action":"MOVE","prompt":"wave"}\n```',
    '<think>Reasoning with { braces }</think>\nHere is the plan: {"action":"move","prompt":"wave"}',
    [{'type':'text','text':'{"action":"move","prompt":"wave"}'}],
])
def test_real_completion_shapes(content):
    d=behavior.parse_plan_response(completion(content))
    assert d['action']=='move' and d['prompt']=='wave' and 0<=d['wait']<=60


@pytest.mark.parametrize('content,reason', [
    (None,'empty content'), ('plain text','no JSON object'),
    ('{"action":"move"}','Missing motion prompt'),
    ('{"action":"wait"} {"action":"move","prompt":"wave"}','multiple JSON objects'),
    ('{"action":"move","broken": {"action":"wait"}','malformed JSON'),
])
def test_completion_safe_errors(content,reason):
    with pytest.raises(behavior.PlanningError,match=reason):
        behavior.parse_plan_response(completion(content))


def test_plan_http_retry(monkeypatch):
    from motion_api.settings import DEFAULTS
    calls=[]
    def handler(request):
        import json
        calls.append(json.loads(request.content))
        return httpx.Response(200,json=completion('not JSON' if len(calls)==1 else '{"action":"move","prompt":"wave","plan":["wave","rest"],"wait":0}'))
    monkeypatch.setattr(behavior,'current',lambda:{**DEFAULTS,'LLM_BASE_URL':'http://test/v1'})
    monkeypatch.setattr(behavior,'client',lambda *_:httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    async def run():
        app=SimpleNamespace(state=SimpleNamespace(languages=SimpleNamespace(slots=asyncio.Semaphore(1))))
        d=await behavior.plan(app,{'policy':'wave'})
        assert d['prompt']=='wave' and d['plan']=='wave; rest' and d['wait']==0
    asyncio.run(run())
    assert len(calls)==2 and 'no JSON object' in calls[1]['messages'][-1]['content']


def test_planning_diagnostic_is_visible(monkeypatch):
    async def run():
        b,backend,ws=context()
        monkeypatch.setattr(behavior,'plan',AsyncMock(side_effect=behavior.PlanningError('Invalid action (expected move or wait)')))
        await b.run(1,'standing')
        assert ws.send_json.call_args.args[0]['detail']=='Invalid action (expected move or wait)'
        backend.post.assert_not_called()
    asyncio.run(run())


def test_endpoint_matches_xyz_and_removes_horizontal_travel():
    import math
    p=behavior.endpoint(spec(90))
    assert p['hipsOffset']==[0,0,0]
    assert p['rotations']['rightUpperArm']==pytest.approx([0,0,math.sqrt(.5),math.sqrt(.5)])
    assert not behavior.compatible(p,behavior.endpoint(spec(0)))


def test_bounded_plan_and_zero_wait():
    d=behavior.decision({'action':'move','prompt':'walk','steps':[{'action':'move','prompt':'turn','wait':0},{'action':'wait','wait':0}]})
    assert d['wait']==0 and [x['wait'] for x in d['steps']]==[0,2]
    assert behavior.decision({'action':'wait','steps':[{'action':'wait'}]*4})['steps']==[]
    assert behavior.decision({'action':'move','prompt':'walk','steps':[{'action':'bogus'}]})['steps']==[]


def test_prefetch_before_completion_and_no_extra_llm(monkeypatch):
    async def run():
        b,backend,ws=context()
        planner=AsyncMock(return_value=behavior.decision({'action':'move','prompt':'walk','steps':[{'action':'move','prompt':'turn'}]}))
        monkeypatch.setattr(behavior,'plan',planner)
        await b.run(1,'standing')
        first=b.pending;assert first and first.end
        state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':True,'playing_id':first.id})
        await b.run(1,'walking',first.id,first.end)
        assert b.ready and b.ready.origin==first.id and b.ready.prompt=='turn'
        assert b.pending is first and planner.await_count==1
        assert [c.args[0] for c in ws.send_json.call_args_list if c.args[0]['type']=='behavior_motion']==[next(c.args[0] for c in ws.send_json.call_args_list if c.args[0]['type']=='behavior_motion')]
        assert backend.post.call_args_list[2].kwargs['json']['initialPose']==first.end
        finish(b,{'id':first.id,'revision':1,'status':'finished'})
        state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':False})
        await b.dispatch();assert b.pending is None  # Need a new pose frame after ACK.
        b.session.add(sample(2,1.1));await b.dispatch()
        assert b.pending.prompt=='turn' and b.ready is None and b.metrics['gap_seconds']<1
    asyncio.run(run())


def test_boundary_mismatch_reconditions_and_interrupt_discards(monkeypatch):
    async def run():
        b,backend,ws=context();planner=AsyncMock(return_value=behavior.decision({'action':'move','prompt':'walk','steps':[{'action':'move','prompt':'turn'}]}));monkeypatch.setattr(behavior,'plan',planner)
        await b.run(1,'standing');first=b.pending
        state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':True,'playing_id':first.id})
        await b.run(1,'walk',first.id,first.end);assert b.ready
        finish(b,{'id':first.id,'revision':1,'status':'finished'});state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':False})
        p=sample(2,1.1);p['rotations']['rightUpperArm']=[0,0,1,0];b.session.add(p)
        await b.dispatch();assert b.pending is None and b.ready is None and b.steps[0]['prompt']=='turn'
        await b.run(1,'standing');assert b.pending and b.pending.prompt=='turn'
        assert backend.post.call_args_list[-2].kwargs['json']['initialPose']['rotations']['rightUpperArm']==[0,0,1,0]
        state(b,{'mode':'autonomous','policy':'walk naturally','revision':2,'busy':True})
        assert b.pending is None and not b.steps and b.ready is None
    asyncio.run(run())


def test_wait_after_clip_and_loading_gate(monkeypatch):
    async def run():
        b,backend,ws=context();monkeypatch.setattr(behavior,'plan',AsyncMock(return_value=behavior.decision({'action':'move','prompt':'walk','steps':[{'action':'wait','wait':8}]})))
        await b.run(1,'standing');first=b.pending
        state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':True})
        assert not b.valid_work(1,first.id)
        state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':True,'playing_id':first.id})
        await b.run(1,'walk',first.id,first.end)
        assert first.wait==8 and b.ready is None
        finish(b,{'id':first.id,'revision':1,'status':'finished'});assert b.next_at>time.monotonic()+7
    asyncio.run(run())


def test_inflight_prefetch_finishes_after_ack(monkeypatch):
    async def run():
        b,backend,ws=context();monkeypatch.setattr(behavior,'plan',AsyncMock(return_value=behavior.decision({'action':'move','prompt':'walk','steps':[{'action':'move','prompt':'turn'}]})))
        await b.run(1,'standing');first=b.pending
        state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':True,'playing_id':first.id})
        entered=asyncio.Event();release=asyncio.Event()
        async def slow(path,**kwargs):
            if path=='/v1/motions':entered.set();await release.wait()
            return await generate(path,**kwargs)
        backend.post.side_effect=slow
        task=asyncio.create_task(b.run(1,'walk',first.id,first.end));await entered.wait()
        finish(b,{'id':first.id,'revision':1,'status':'finished'});state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':False});b.session.add(sample(2,1.1))
        release.set();await task
        assert b.pending and b.pending.prompt=='turn'
    asyncio.run(run())


def test_tick_prefetch_and_revision_cancel(monkeypatch):
    async def run():
        b,backend,ws=context();observe(b,(1.05,1.0,'standing'))
        b.idle_since=1.0
        monkeypatch.setattr(behavior,'plan',AsyncMock(return_value=behavior.decision({'action':'move','prompt':'walk','steps':[{'action':'move','prompt':'turn'}]})))
        async def until(cond):
            async with asyncio.timeout(1):
                while not cond():await asyncio.sleep(.01)
        loop=asyncio.create_task(b.tick())
        try:
            await until(lambda:b.pending is not None)
            first=b.pending
            state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':True,'playing_id':first.id})
            await until(lambda:b.ready is not None)
            assert b.ready.prompt=='turn' and b.pending is first
            state(b,{'mode':'autonomous','policy':'walk naturally','revision':2,'busy':True})
            assert b.ready is None and b.pending is None and not b.steps
            finish(b,{'id':first.id,'revision':1,'status':'finished'})
            assert len([c for c in ws.send_json.call_args_list if c.args[0]['type']=='behavior_motion'])==1
        finally:
            loop.cancel();await asyncio.gather(loop,return_exceptions=True);await b.close()
    asyncio.run(run())


def test_recognition_does_not_wait_for_caption_translation(monkeypatch):
    from motion_api.pose_session import recognize_loop
    async def run():
        b,backend,ws=context()
        entered=asyncio.Event();release=asyncio.Event()
        async def translate(event,target):
            entered.set();await release.wait();return event
        ws.app.state.languages=SimpleNamespace(caption=translate)
        rec=SimpleNamespace(post=AsyncMock(side_effect=lambda *a,**k:httpx.Response(200,json={'text':'moving'})))
        task=asyncio.create_task(recognize_loop(ws,b.session,rec,.2,.2,'mg-motionllm-m2t','ja',b))
        try:
            for i in range(2,7):b.session.add(sample(i,1+i/20))
            await asyncio.wait_for(entered.wait(),1)
            end=b.caption[0]
            for i in range(7,12):b.session.add(sample(i,1+i/20))
            async with asyncio.timeout(1):
                while b.caption[0]<=end:await asyncio.sleep(.01)
            assert rec.post.await_count>=2 and not ws.send_json.called
        finally:
            release.set();task.cancel();await asyncio.gather(task,return_exceptions=True)
    asyncio.run(run())


def test_posture_decision_validation_and_barrier():
    d=behavior.decision({'action':'move','posture_status':'transition','prompt':'rise to standing',
                         'verify_after':False,'steps':[{'action':'move','prompt':'dance'}]})
    assert d['verify_after'] and not d['steps']
    d=behavior.decision({'action':'wait','posture_status':'uncertain','steps':[{'action':'move','prompt':'dance'}]})
    assert not d['steps']
    for invalid in ({'action':'move','prompt':'dance','posture_status':'uncertain'},
                    {'action':'wait','posture_status':'transition'},
                    {'action':'move','prompt':'dance','verify_after':'false'}):
        with pytest.raises(behavior.PlanningError):behavior.decision(invalid)


def test_get_up_requires_post_completion_recognition_and_replans(monkeypatch):
    async def run():
        b,backend,ws=context()
        b.policy='dance upright'
        planner=AsyncMock(side_effect=[
            behavior.decision({'action':'move','posture_status':'transition','prompt':'get up','steps':[{'action':'move','prompt':'dance'}]}),
            behavior.decision({'action':'move','posture_status':'transition','prompt':'rise from kneeling'}),
            behavior.decision({'action':'move','posture_status':'ready','prompt':'dance','steps':[{'action':'move','prompt':'dance again'}]})])
        monkeypatch.setattr(behavior,'plan',planner)
        await b.run(1,'lying on the floor');first=b.pending
        assert first.verify_after and not b.steps
        state(b,{'mode':'autonomous','policy':'dance upright','revision':1,'busy':True,'playing_id':first.id})
        await b.run(1,'lying',first.id,first.end)
        assert b.ready is None and planner.await_count==1
        finish(b,{'id':first.id,'revision':1,'status':'finished'})
        state(b,{'mode':'autonomous','policy':'dance upright','revision':1,'busy':False})
        b.session.add(sample(2,1.1));observe(b,(1.1,0.5,'standing'))
        await b.run(1,'standing');assert planner.await_count==1 and b.pending is None
        observe(b,(5.1,1.1,'still kneeling'))
        # Simulate a later frame without a discontinuity in the pose stream.
        b.session.frames[-1]['time']=5.1
        await b.run(1,'still kneeling');second=b.pending
        assert second.prompt=='rise from kneeling' and second.verify_after
        assert planner.call_args.args[1]['verification_required']=='get up'
        finish(b,{'id':second.id,'revision':1,'status':'finished'})
        b.session.add(sample(3,5.15));observe(b,(9.2,5.2,'standing upright'))
        b.session.frames[-1]['time']=9.2
        await b.run(1,'standing upright')
        assert b.pending.prompt=='dance' and not b.pending.verify_after and not b.verification_prompt
        assert b.steps[0]['prompt']=='dance again'
    asyncio.run(run())


def test_prefetched_prerequisite_is_replanned_from_actual_pose(monkeypatch):
    async def run():
        b,backend,ws=context()
        planner=AsyncMock(return_value=behavior.decision({'action':'move','posture_status':'ready','prompt':'sit down',
            'steps':[{'action':'move','prompt':'stand up','verify_after':True},{'action':'move','prompt':'walk'}]}))
        monkeypatch.setattr(behavior,'plan',planner)
        await b.run(1,'standing');first=b.pending
        state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':True,'playing_id':first.id})
        await b.run(1,'sitting down',first.id,first.end)
        assert first.verify_after and not b.ready and not b.steps and backend.post.await_count==2
        finish(b,{'id':first.id,'revision':1,'status':'finished'})
        assert b.verification_prompt=='sit down'
        state(b,{'mode':'autonomous','policy':'new policy','revision':2,'busy':False})
        assert not b.verification_prompt and b.verification_since is None
    asyncio.run(run())


def test_autonomous_plan_retries_missing_posture_assessment(monkeypatch):
    import json
    from motion_api.settings import DEFAULTS
    calls=[]
    def handler(request):
        calls.append(json.loads(request.content))
        reply={'action':'move','prompt':'dance'} if len(calls)==1 else {
            'action':'move','posture_status':'transition','prompt':'get up from the floor'}
        return httpx.Response(200,json=completion(json.dumps(reply)))
    monkeypatch.setattr(behavior,'current',lambda:{**DEFAULTS,'LLM_BASE_URL':'http://test/v1'})
    monkeypatch.setattr(behavior,'client',lambda *_:httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    async def run():
        app=SimpleNamespace(state=SimpleNamespace(languages=SimpleNamespace(slots=asyncio.Semaphore(1))))
        d=await behavior.plan(app,{'mode':'autonomous','policy':'dance','observation':'lying supine','verification_required':'roll to side'})
        assert d['verify_after'] and d['prompt']=='get up from the floor'
    asyncio.run(run())
    assert len(calls)==2 and 'Missing posture_status' in calls[1]['messages'][-1]['content']


def test_normal_plan_accepts_legacy_response(monkeypatch):
    from motion_api.settings import DEFAULTS
    calls=[]
    def handler(request):
        calls.append(request)
        return httpx.Response(200,json=completion('{"action":"move","prompt":"dance","wait":0}'))
    monkeypatch.setattr(behavior,'current',lambda:{**DEFAULTS,'LLM_BASE_URL':'http://test/v1'})
    monkeypatch.setattr(behavior,'client',lambda *_:httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    async def run():
        app=SimpleNamespace(state=SimpleNamespace(languages=SimpleNamespace(slots=asyncio.Semaphore(1))))
        d=await behavior.plan(app,{'mode':'autonomous','policy':'dance','observation':'swings arms'})
        assert d['action']=='move' and d['posture_status'] is None and not d['verify_after']
    asyncio.run(run())
    assert len(calls)==1


def test_uncertain_wait_short_intentional_wait_preserved():
    assert behavior.decision({'action':'wait','posture_status':'uncertain','wait':60})['wait']==3
    assert behavior.decision({'action':'wait','posture_status':'ready','wait':60})['wait']==60


def test_stage_logging_deduplicated(caplog):
    import logging
    async def run():
        b,_,_=context()
        with caplog.at_level(logging.INFO,logger='uvicorn.error'):
            await b.status('recognition')
            b.metrics['recognition_seconds']=1
            await b.status('recognition')
            await b.status('planning')
        assert sum('stage=recognition' in x.message for x in caplog.records)==1
        assert sum('stage=planning' in x.message for x in caplog.records)==1
    asyncio.run(run())


def test_pose_block_diagnostics_and_idle_marker_recovery():
    b,_,_=context()
    assert b.live_block(1) is None
    b.state_at-=2
    assert b.live_block(1)=='state_heartbeat_stale'
    b.state_at=time.monotonic();b.session.arrival-=2
    assert b.live_block(1)=='pose_stream_stale'
    b.session.add(sample(2,1.1));b.pose_received(reset=True)
    assert b.eligible(1) and b.idle_since==1.1
    assert b.caption is None
    b.busy=True
    assert b.idle_block()=='client_busy' and not b.eligible(1)
    b.busy=False;b.idle_since=None
    assert b.idle_block()=='idle_pose_not_received'
    b.pose_received();assert b.eligible(1)


def test_translation_failure_does_not_stop_recognition(monkeypatch):
    from motion_api.pose_session import recognize_loop
    async def run():
        b,_,ws=context()
        ws.app.state.languages=SimpleNamespace(caption=AsyncMock(side_effect=RuntimeError('translation error')))
        rec=SimpleNamespace(post=AsyncMock(side_effect=lambda *a,**k:httpx.Response(200,json={'text':'standing'})))
        task=asyncio.create_task(recognize_loop(ws,b.session,rec,.2,.2,'mg-motionllm-m2t','ja',b))
        try:
            for i in range(2,7):b.session.add(sample(i,1+i/20))
            async with asyncio.timeout(2):
                while not ws.send_json.called:await asyncio.sleep(.01)
            end=b.caption[0]
            for i in range(7,12):b.session.add(sample(i,1+i/20))
            async with asyncio.timeout(2):
                while b.caption[0]<=end or ws.send_json.await_count<2:await asyncio.sleep(.01)
            assert rec.post.await_count>=2
            assert ws.send_json.call_args.args[0]['text']=='standing'
        finally:
            task.cancel();await asyncio.gather(task,return_exceptions=True)
    asyncio.run(run())


def recovery_step(target='standing', prompt='get up smoothly', **kwargs):
    return {'action':'move','posture_status':'transition','transition_target':target,
            'prompt':prompt,'duration':3,'wait':20,**kwargs}


def test_complete_getup_is_initial_pose_only_and_zero_wait(monkeypatch):
    async def run():
        b,backend,_=context()
        monkeypatch.setattr(behavior,'plan',AsyncMock(return_value=behavior.decision(recovery_step())))
        await b.run(1,'lying on the floor')
        body=backend.post.call_args_list[0].kwargs['json']
        assert body['duration']==8 and 'targetPose' not in body
        assert body['initialPose']==b.pose()
        assert b.pending.wait==0 and b.pending.verify_after
        assert not b.steps
    asyncio.run(run())


@pytest.mark.parametrize('mode',['autonomous','recovery'])
def test_recovery_chain_prefetches_only_prerequisites(monkeypatch,mode):
    async def run():
        b,backend,_=context()
        state(b,{'mode':mode,'policy':'walk naturally','revision':1,'busy':False})
        planner=AsyncMock(return_value=behavior.decision(recovery_step('intermediate','roll to kneeling',
            steps=[recovery_step('standing','rise from kneeling')])))
        monkeypatch.setattr(behavior,'plan',planner)
        await b.run(1,'lying');first=b.pending
        assert first.transition_chain and not first.verify_after and first.wait==0
        assert 'targetPose' not in backend.post.call_args_list[0].kwargs['json']
        state(b,{'mode':mode,'policy':'walk naturally','revision':1,'busy':True,'playing_id':first.id})
        # Exercise scheduler, not only direct worker entry.
        loop=asyncio.create_task(b.tick())
        try:
            async with asyncio.timeout(2):
                while not b.ready: await asyncio.sleep(.01)
            assert b.ready.verify_after and b.ready.prompt=='rise from kneeling'
            assert planner.await_count==1
            assert 'targetPose' not in backend.post.call_args_list[2].kwargs['json']
            assert backend.post.call_args_list[2].kwargs['json']['initialPose']==first.end
            finish(b,{'id':first.id,'revision':1,'status':'finished'})
            state(b,{'mode':mode,'policy':'walk naturally','revision':1,'busy':False})
            b.session.add(sample(2,1.1))
            async with asyncio.timeout(2):
                while not b.pending: await asyncio.sleep(.01)
            last=b.pending;assert last.prompt=='rise from kneeling'
            finish(b,{'id':last.id,'revision':1,'status':'finished'})
            assert b.verification_prompt and b.verification_target=='standing'
            b.session.add(sample(3,1.15))
            observe(b,(1.15,0.5,'kneeling'))
            await asyncio.sleep(.1)
            assert planner.await_count==1 and b.pending is None
        finally:
            loop.cancel();await asyncio.gather(loop,return_exceptions=True);await b.close()
    asyncio.run(run())


def test_invalid_recovery_chain_keeps_verification_barrier():
    for steps in ([],[{'action':'move','prompt':'dance'}], [recovery_step('intermediate')]):
        d=behavior.decision(recovery_step('intermediate',steps=steps))
        assert d['verify_after'] and not d['transition_chain'] and not d['steps']
    normal=behavior.decision({'action':'move','prompt':'dance','duration':3,'wait':0})
    assert normal['duration']==3 and normal['transition_target'] is None


def test_short_checkpoint_recognition_uses_actual_post_finish_frames(monkeypatch):
    from motion_api.pose_session import recognize_loop
    async def run():
        b,_,ws=context();b.verification_prompt='get up';b.verification_since=1.05
        b.idle_since=1.05; b.verification_target='standing'
        rec=SimpleNamespace(post=AsyncMock(side_effect=lambda *a,**k:httpx.Response(200,json={'text':'standing'})))
        task=asyncio.create_task(recognize_loop(ws,b.session,rec,4,2,'mg-motionllm-m2t','en',b))
        try:
            for i in range(2,41): b.session.add(sample(i,1+i/20))
            await asyncio.sleep(.05);rec.post.assert_not_called()
            b.session.add(sample(41,3.05))
            async with asyncio.timeout(2):
                while b.caption is None: await asyncio.sleep(.01)
            payload=rec.post.call_args.kwargs['json']['positions']
            assert len(payload)==41 and payload[0][0][0]==pytest.approx(1.05)
            assert b.caption[1]==pytest.approx(1.05) and b.caption_status()[0] is None
        finally:
            task.cancel();await asyncio.gather(task,return_exceptions=True)
    asyncio.run(run())


def test_interruption_cancels_recovery_chain(monkeypatch):
    async def run():
        b,_,_=context()
        monkeypatch.setattr(behavior,'plan',AsyncMock(return_value=behavior.decision(recovery_step('intermediate',steps=[recovery_step()]))))
        await b.run(1,'lying');first=b.pending
        state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':True,'playing_id':first.id})
        await b.run(1,'lying',first.id,first.end);assert b.ready
        state(b,{'mode':'off','policy':'','revision':2,'busy':True})
        assert not b.ready and not b.pending and not b.steps and not b.verification_target
    asyncio.run(run())


def test_failed_recovery_prefetch_returns_to_verification(monkeypatch):
    async def run():
        b,backend,_=context()
        monkeypatch.setattr(behavior,'plan',AsyncMock(return_value=behavior.decision(recovery_step('intermediate',steps=[recovery_step()]))))
        await b.run(1,'lying');first=b.pending
        state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':True,'playing_id':first.id})
        backend.post.side_effect=RuntimeError('generation failed')
        await b.run(1,'lying',first.id,first.end)
        assert first.verify_after and not b.ready and not b.steps
        finish(b,{'id':first.id,'revision':1,'status':'finished'})
        assert b.verification_prompt
    asyncio.run(run())



def upright_sample(i,t):
    p = sample(i,t)
    p['positions'].update({'hips':[0,.9,0], 'head':[0,1.6,0],
        'leftUpperLeg':[.1,.9,0], 'leftLowerLeg':[.1,.5,0], 'leftFoot':[.1,.1,0],
        'rightUpperLeg':[-.1,.9,0], 'rightLowerLeg':[-.1,.5,0], 'rightFoot':[-.1,.1,0]})
    return p


def test_upright_veto_geometry():
    p = upright_sample(0,0)
    assert behavior.clearly_upright(p)
    for k,v in p['positions'].items(): p['positions'][k] = [v[0]+10, v[1]+2, v[2]-3]
    assert behavior.clearly_upright(p)
    p = upright_sample(0,0); p['positions']['head'] = [0,.9,.7]
    assert not behavior.clearly_upright(p)
    p = upright_sample(0,0); p['positions']['leftLowerLeg'] = [.1,.9,.4]
    assert not behavior.clearly_upright(p)
    assert not behavior.clearly_upright(sample(0,0))


def test_upright_recovery_skips_llm_and_generation(monkeypatch):
    async def run():
        b,backend,_ = context(); b.session.add(upright_sample(2,1.1))
        state(b,{'mode':'recovery','policy':'','revision':2,'busy':False})
        planner = AsyncMock(return_value=behavior.decision(recovery_step()))
        monkeypatch.setattr(behavior,'plan',planner)
        await b.run(2,'lying down')
        planner.assert_not_called(); backend.post.assert_not_called()
    asyncio.run(run())


def test_upright_autonomous_rejects_erroneous_getup_but_allows_dance(monkeypatch):
    async def run():
        b,backend,_ = context(); b.session.add(upright_sample(2,1.1))
        planner = AsyncMock(side_effect=[behavior.decision(recovery_step()), behavior.decision({'action':'move','prompt':'dance','posture_status':'ready'})])
        monkeypatch.setattr(behavior,'plan',planner)
        await b.run(1,'lying down')
        assert planner.call_args.args[1]['observed_upright'] is True
        backend.post.assert_not_called(); assert b.pending is None
        b.next_at=0
        await b.run(1,'standing')
        assert b.pending and b.pending.prompt=='dance'
    asyncio.run(run())


def test_upright_at_dispatch_drops_prefetched_recovery(monkeypatch):
    async def run():
        b,backend,_ = context()
        monkeypatch.setattr(behavior,'plan',AsyncMock(return_value=behavior.decision(recovery_step('intermediate',steps=[recovery_step()]))))
        await b.run(1,'lying'); first=b.pending
        state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':True,'playing_id':first.id})
        await b.run(1,'kneeling',first.id,first.end); assert b.ready
        finish(b,{'id':first.id,'revision':1,'status':'finished'})
        b.session.add(upright_sample(2,1.1))
        state(b,{'mode':'autonomous','policy':'walk naturally','revision':1,'busy':False})
        await b.dispatch()
        assert not b.ready and not b.pending and not b.steps
    asyncio.run(run())


def test_tick_does_not_convert_pose_while_waiting_for_caption(monkeypatch):
    from unittest.mock import Mock
    async def run():
        b,backend,ws=context()
        pose=Mock(wraps=b.pose)
        monkeypatch.setattr(b,'pose',pose)
        task=asyncio.create_task(b.tick())
        try:
            for _ in range(30):
                if ws.send_json.await_count: break
                await asyncio.sleep(.01)
            assert ws.send_json.await_count and ws.send_json.call_args.args[0]['stage']=='recognition'
            pose.assert_not_called()
            backend.post.assert_not_called()
        finally:
            task.cancel();await asyncio.gather(task,return_exceptions=True)
            await b.close()
    asyncio.run(run())
