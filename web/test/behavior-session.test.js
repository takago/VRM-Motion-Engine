import {test} from 'node:test';
import assert from 'node:assert/strict';
import {BehaviorSession} from '../behavior-session.js';
import {PoseSession} from '../pose-session.js';

function fixture(){
  const events=[],presented=[],pending=[],errors=[];
  let playing=false,blocked='',sid='one',fresh=true;
  const transport={connectedId:()=>sid,sessionId:()=>fresh?sid:null,ackBehavior:(e,status,session)=>events.push([e.id,status,session])};
  const behavior=new BehaviorSession({transport,blocked:()=>blocked||(playing?'motion_playback':''),
    decode:e=>new Promise((resolve,reject)=>pending.push({e,resolve,reject})),
    present:x=>{presented.push(x);playing=true;},pause:()=>{playing=false;},onError:e=>errors.push(e.message)});
  behavior.setMode('autonomous','walk');
  const clip=id=>({id,revision:behavior.revision});
  return {behavior,events,presented,pending,errors,clip,block:x=>blocked=x,session:x=>sid=x,fresh:x=>fresh=x,finish:()=>{playing=false;return behavior.ended();}};
}
test('loading, actual start, natural completion, duplicate dispatch and finish',async()=>{
  const f=fixture(),b=f.behavior,e=f.clip('a');
  const task=b.receive(e);await b.receive(e);
  assert.equal(b.state().loading_id,'a');assert.equal(b.state().playing_id,null);assert.equal(b.state().client_phase,'loading');
  f.pending[0].resolve('motion A');await task;
  assert.equal(b.state().playing_id,'a');assert.equal(b.state().loading_id,null);
  assert.deepEqual(f.events,[['a','started','one']]);
  assert.equal(f.finish(),true);assert.equal(f.finish(),false);await b.receive(e);
  assert.deepEqual(f.events,[['a','started','one'],['a','finished','one']]);assert.equal(b.state().busy,false);
});
test('old decode cannot clear a replacement or start playback after revision change',async()=>{
  const f=fixture(),b=f.behavior;const old=b.receive(f.clip('old'));
  b.setMode('autonomous','new policy');const next=b.receive(f.clip('new'));
  f.pending[0].resolve('old motion');await old;
  assert.equal(b.state().loading_id,'new');assert.deepEqual(f.presented,[]);
  f.pending[1].resolve('new motion');await next;
  b.setMode('off');assert.equal(b.ended(),false);
  assert.deepEqual(f.events,[['old','stopped','one'],['new','started','one'],['new','stopped','one']]);
});
test('blocked, stale, failed decode, and disconnect cannot claim playback',async()=>{
  const f=fixture(),b=f.behavior;
  f.block('direct_control');await b.receive(f.clip('blocked'));assert.equal(b.state().busy_reason,'direct_control');
  f.block('');f.fresh(false);await b.receive(f.clip('stale'));f.fresh(true);
  const bad=b.receive(f.clip('bad'));f.pending[0].reject(Error('invalid'));await bad;
  const old=b.receive(f.clip('old'));f.session(null);b.reset();f.session('two');
  f.pending[1].resolve('obsolete');await old;
  assert.deepEqual(f.presented,[]);assert.deepEqual(f.errors,['invalid']);assert.equal(b.state().busy,false);
  assert.deepEqual(f.events.slice(0,3),[['blocked','rejected','one'],['stale','rejected','one'],['bad','rejected','one']]);
});

function wireFixture(){
  const globals=['WebSocket','location','performance'];
  const saved=Object.fromEntries(globals.map(k=>[k,Object.getOwnPropertyDescriptor(globalThis,k)]));
  const define=(k,value)=>Object.defineProperty(globalThis,k,{configurable:true,writable:true,value});
  let now=1000,ws,recognized=true,authorized=true,disconnected=0;
  const captions=[],status=[],motions=[];
  class Socket{
    static OPEN=1;readyState=1;bufferedAmount=0;sent=[];
    constructor(){ws=this;}
    send(raw){this.sent.push(JSON.parse(raw));}
    close(){this.readyState=3;}
    message(e){this.onmessage({data:JSON.stringify(e)});}
  }
  define('WebSocket',Socket);define('location',{protocol:'https:',host:'test.local'});define('performance',{now:()=>now});
  let state={type:'behavior_state',mode:'autonomous',policy:'walk',revision:1,busy:false,client_phase:'idle',loading_id:null,playing_id:null};
  const session=new PoseSession({authenticated:()=>authorized,authenticate:(s,o)=>s.send(JSON.stringify(o)),sample:(seq,time)=>({type:'pose',seq,time}),onCaption:x=>captions.push(x),onStatus:x=>status.push(x),recognize:()=>recognized,behaviorState:()=>state,onBehavior:e=>motions.push(e),onDisconnect:()=>disconnected++});
  clearInterval(session.timer);
  const tick=(dt=50)=>{now+=dt;session.tick();};
  const ready=(id='s1',features=['behavior-v2'])=>{ws.onopen();ws.message({type:'ready',version:1,session_id:id,features});};
  const ack=(id='s1')=>{const p=ws.sent.filter(x=>x.type==='pose').at(-1);ws.message({type:'pose_ready',session_id:id,seq:p.seq,time:p.time});};
  return {session,tick,ready,ack,captions,status,motions,ws:()=>ws,state:x=>state={...state,...x},recognized:x=>recognized=x,authorized:x=>authorized=x,disconnected:()=>disconnected,cleanup:()=>{session.dispose();for(const k of globals){if(saved[k])Object.defineProperty(globalThis,k,saved[k]);else delete globalThis[k];}}};
}
test('v2 handshake, state heartbeat sequence, reliable terminal event and exact boundary',()=>{
  const f=wireFixture(),s=f.session;
  try{
    f.tick();f.ready();assert.equal(f.ws().sent[0].behavior_version,2);f.tick();f.ack();assert.equal(s.sessionId(),'s1');
    const states=()=>f.ws().sent.filter(e=>e.type==='behavior_state');
    assert.equal(states()[0].state_seq,1);f.tick(450);assert.equal(states().at(-1).state_seq,1);
    f.ack();f.state({busy:true,client_phase:'playing',playing_id:'a'});f.tick();assert.equal(states().at(-1).state_seq,2);
    const seq=s.seq;s.ackBehavior({id:'a',revision:1},'finished');f.state({busy:false,client_phase:'idle',playing_id:null});f.tick();
    const sent=f.ws().sent,terminal=sent.find(e=>e.type==='behavior_ack');
    assert.equal(terminal.pose_seq,seq);assert.equal(terminal.status,'finished');assert.equal(terminal.session_id,'s1');
    assert.equal(states().at(-1).state_seq,3);assert.deepEqual(states().at(-1).last_terminal,terminal);
    const index=sent.indexOf(terminal);assert.equal(sent[index-1].type,'pose');assert.ok(sent[index-1].seq>terminal.pose_seq);assert.ok(sent[index-1].time>terminal.pose_time);
    f.tick(450);assert.equal(sent.filter(e=>e.event_seq===terminal.event_seq).length,2);
    f.ws().message({type:'behavior_ack_received',event_seq:terminal.event_seq});f.tick(450);assert.equal(sent.filter(e=>e.event_seq===terminal.event_seq).length,2);
    assert.equal(states().at(-1).state_seq,3);assert.equal(s.events.size,0);
  }finally{f.cleanup();}
});
test('wrong, duplicate, and stale pose ACKs never renew freshness; caption revision filtered',()=>{
  const f=wireFixture(),s=f.session;
  try{
    f.tick();f.ready();f.tick();const p=f.ws().sent.find(e=>e.type==='pose');
    f.ws().message({type:'pose_ready',session_id:'other',seq:p.seq,time:p.time});assert.equal(s.sessionId(),null);
    f.ws().message({type:'pose_ready',session_id:'s1',seq:p.seq+999,time:p.time});assert.equal(s.sessionId(),null);
    f.ack();assert.equal(s.sessionId(),'s1');f.tick(800);
    f.ws().message({type:'pose_ready',session_id:'s1',seq:p.seq,time:p.time});assert.equal(s.sessionId(),null);
    f.ws().message({type:'caption',revision:0,text:'old'});f.ws().message({type:'caption',revision:1,text:'current'});assert.deepEqual(f.captions,['current']);
  }finally{f.cleanup();}
});
test('reconnect drops old events, rejects old session and does not use v1 fallback',()=>{
  const f=wireFixture(),s=f.session;
  try{
    f.tick();f.ready();f.tick();f.ack();const old=f.ws();s.ackBehavior({id:'a',revision:1},'started');
    old.onclose();assert.equal(s.events.size,0);assert.equal(f.disconnected(),1);
    f.tick(2100);f.ready('s2',['behavior-v1']);f.tick();f.ack('s2');
    old.message({type:'behavior_motion',id:'obsolete'});f.ws().message({type:'behavior_motion',id:'legacy'});
    assert.deepEqual(f.motions,[]);assert.equal(s.ackBehavior({id:'a',revision:1},'finished','s1'),false);
    assert.equal(f.ws().sent.filter(e=>e.type==='behavior_state').length,0);assert.equal(s.supportsBehavior(),false);
  }finally{f.cleanup();}
});


test('repeated off mode is idempotent but real changes invalidate work',()=>{
  const {behavior:b}=fixture();
  b.setMode('off');const revision=b.revision;
  for(let i=0;i<20;i++)b.setMode('off');
  assert.equal(b.revision,revision);
  b.setMode('autonomous','walk');assert.equal(b.revision,revision+1);
  b.setMode('autonomous','walk');assert.equal(b.revision,revision+2);
});

test('disconnected ticks do not recreate wire state or sample during retry',()=>{
  const f=wireFixture(),s=f.session;
  try{
    const sent=s.sent,events=s.events;let samples=0;
    const sample=s.sample;s.sample=(...args)=>{samples++;return sample(...args);};
    f.authorized(false);for(let i=0;i<20;i++)f.tick();
    assert.equal(s.sent,sent);assert.equal(s.events,events);assert.equal(samples,0);
    f.authorized(true);f.tick();f.ready();f.tick();f.ack();
    f.ws().onclose();const before=samples;
    for(let i=0;i<20;i++)f.tick();
    assert.equal(samples,before);assert.equal(s.socket,null);
    f.tick(1100);assert.equal(samples,before+1);f.ready('s2');f.tick();f.ack('s2');
    assert.equal(s.sessionId(),'s2');
  }finally{f.cleanup();}
});


test('missing avatar does not repeatedly reset an already closed pose session',()=>{
  const f=wireFixture(),s=f.session;
  try{
    const sample=s.sample;
    s.sample=()=>null;
    const sent=s.sent,events=s.events;
    for(let i=0;i<20;i++)f.tick();
    assert.equal(s.socket,null);assert.equal(s.sent,sent);assert.equal(s.events,events);
    s.sample=sample;f.tick();f.ready();f.tick();f.ack();
    assert.equal(s.sessionId(),'s1');
    s.sample=()=>null;f.tick();assert.equal(s.socket,null);assert.equal(f.disconnected(),1);
    const closed=s.sent;f.tick();assert.equal(s.sent,closed);
  }finally{f.cleanup();}
});
