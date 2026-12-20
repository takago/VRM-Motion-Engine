import asyncio,time
from unittest.mock import AsyncMock
from motion_api import behavior
from test_behavior import context
from test_pose_session import sample


def setup():
    b,backend,ws=context()
    state(b,2,False);b.caption=(1.,.5,'standing');b.caption_revision=b.revision;b.caption_seq=(0,1);b.caption_id=1
    return b,backend,ws


def state(b,seq,busy,**kw):
    b.state(dict(mode='autonomous',policy='walk naturally',revision=1,busy=busy,state_seq=seq,**kw))


def clip(b,**kw):
    return behavior.Clip('clip',b'glTF','wave',0,b.pose(),b.pose(),None,4,b.revision,'wave',**kw)


def test_transient_busy_preserves_plan_and_recognition():
    b,_,_=setup();b.ready=clip(b);b.steps.append({'action':'move'})
    state(b,3,True,busy_reason='ui_busy');assert b.ready and b.steps and not b.eligible(1)
    state(b,4,False);assert b.ready and b.eligible(1) and b.caption_status()[0] is None
    state(b,3,True);assert not b.busy # stale state must not undo a later state


def test_loading_is_not_playback_and_snapshot_recovers_start():
    b,_,_=setup();b.pending=clip(b)
    state(b,3,True,loading_id='clip',client_phase='loading')
    assert not b.pending.observed_playing and not b.valid_work(1,'clip')
    state(b,4,True,playing_id='clip',client_phase='playing')
    assert b.pending.observed_playing and b.valid_work(1,'clip')


def test_exact_completion_boundary_and_duplicate_snapshot():
    b,_,_=setup();b.pending=clip(b,verify_after=True)
    state(b,4,True,playing_id='clip',client_phase='playing')
    b.session.add(sample(2,1.1));b.session.add(sample(3,1.2))
    terminal=dict(id='clip',revision=1,status='finished',session_id=b.session.id,pose_seq=2,pose_time=1.1)
    state(b,5,False,last_terminal=terminal)
    assert b.pending is None and b.finish_seq==2 and b.eligible(1)
    assert b.verification_since==1.1 and b.checkpoint_seq==2
    state(b,6,False,last_terminal=terminal);assert list(b.history)==['wave']
    b.caption=(3.2,1.2,'standing');b.caption_seq=(2,3);assert b.caption_status()[0]=='recognition'
    b.caption_seq=(3,40);assert b.caption_status()[0] is None


def test_revision_and_uncertain_require_fresh_observation(monkeypatch):
    async def run():
        b,_,_=setup();p=AsyncMock(return_value=behavior.decision({'action':'wait','posture_status':'uncertain','wait':2}));monkeypatch.setattr(behavior,'plan',p)
        await b.run(1,'standing');assert b.wait_caption_id==1 and b.wait_kind=='posture_uncertain'
        assert b.caption_status()[0]=='recognition' and b.caption_status()[1]=='awaiting_new_recognition'
        b.caption_id+=1;assert b.caption_status()[0] is None
        b.state(dict(mode='autonomous',policy='other',revision=2,busy=False,state_seq=3));assert b.caption is None
    asyncio.run(run())


def test_missing_ack_never_claims_completion_or_resets_v2():
    async def run():
        b,_,_=setup();now=time.monotonic();b.pending=clip(b,deadline=now+60,observed_playing=True)
        assert not await b.recover_stalled(now) and b.pending
        assert await b.recover_stalled(now+61) and b.pending and not b.history
    asyncio.run(run())


def test_duplicate_terminal_and_busy_reason():
    b,_,_=setup();b.pending=clip(b)
    ack={'id':'clip','revision':1,'status':'finished','pose_seq':1,'pose_time':1.05}
    b.ack(ack);b.ack(ack)
    assert list(b.history)==['wave']
    state(b,3,True,busy_reason='music_playback')
    assert b.idle_block()=='music_playback'


def test_legacy_state_and_missing_boundary_rejected():
    import pytest
    b,_,_=setup();b.pending=clip(b)
    with pytest.raises(ValueError,match='state sequence'):
        b.state(dict(mode='autonomous',policy='walk naturally',revision=1,busy=False))
    b.ack(dict(id='clip',revision=1,status='finished'))
    assert b.pending and not b.history


def test_status_snapshot_tracks_metric_changes():
    async def run():
        b,_,ws=setup()
        await b.status('waiting','planned_pause')
        await b.status('waiting','planned_pause')
        assert ws.send_json.await_count==1
        b.metrics['recognition_seconds']=.25
        await b.status('waiting','planned_pause')
        await b.status('waiting','planned_pause')
        assert ws.send_json.await_count==2
        assert ws.send_json.call_args.args[0]['metrics']=={'recognition_seconds':.25}
    asyncio.run(run())


def test_caption_acceptance_preserves_revision_and_counter():
    b,_,_=setup()
    previous=b.caption
    assert not b.accept_caption(0,2.,1.,'old',1,2,.1)
    assert not b.accept_caption(1,2.,1.,' ',1,2,.1)
    assert b.caption==previous and b.caption_id==1
    assert b.accept_caption(1,2.,1.,'new',1,2,.12345)
    assert b.caption==(2.,1.,'new') and b.caption_seq==(1,2)
    assert b.caption_id==2 and b.metrics['recognition_seconds']==.123
