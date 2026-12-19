import asyncio,time
from motion_api import behavior
from test_behavior import context
from test_pose_session import sample


def clip(b,**kw):
    return behavior.Clip('id',b'glTF','walk',0,b.pose(),None,None,6,b.revision,'walk',**kw)


def test_missing_ack_replans_without_claiming_completion():
    async def run():
        b,_,ws=context();now=time.monotonic()
        b.pending=clip(b,deadline=now+60,dispatched_at=now-5,observed_playing=True,absent_since=now-3)
        b.ready=clip(b);b.steps.append({'action':'move'});b.caption=(1,0,'old');b.plan='old'
        assert await b.recover_stalled(now)
        assert b.pending is None and b.ready is None and b.caption is None and b.plan=='' and not b.history
        assert ws.send_json.call_args.args[0]['detail']=='completion_ack_missing'
        b.ack({'id':'id','revision':1,'status':'finished'});assert not b.history
    asyncio.run(run())


def test_no_false_recovery_while_playing_or_starting():
    async def run():
        b,_,_=context();now=time.monotonic()
        b.pending=clip(b,deadline=now+60,dispatched_at=now-3,absent_since=now-3)
        assert not await b.recover_stalled(now)
        b.pending.observed_playing=True;b.busy=True;b.playing_id='id'
        assert not await b.recover_stalled(now)
        b.busy=False;b.playing_id=None;b.pending.absent_since=now-3
        assert await b.recover_stalled(now)
    asyncio.run(run())


def test_ready_expiry_preserves_planned_pause():
    async def run():
        b,_,_=context();now=time.monotonic();b.ready=clip(b,ready_at=now-60);b.next_at=now+10
        assert not await b.recover_stalled(now)
        b.next_at=now-31;assert await b.recover_stalled(now)
        assert b.ready is None
    asyncio.run(run())


def test_duplicate_ack_and_busy_reason():
    b,_,_=context();b.pending=clip(b)
    a={'id':'id','revision':1,'status':'finished'};b.ack(a);b.ack(a)
    assert list(b.history)==['walk']
    b.state({'mode':'autonomous','policy':'walk naturally','revision':1,'busy':True,'busy_reason':'music_playback'})
    assert b.idle_block()=='music_playback'
