import { test } from 'node:test';
import assert from 'node:assert/strict';
import { events } from '../api-client.js';
import { samplePose, BODY22 } from '../pose_wire.js';

test('SSE lines across chunks and completion',async()=>{
  const encoder=new TextEncoder();
  const body=new ReadableStream({start(c){for (const part of ['data: {"type":"me','ta"}\n\n','data: {"type":"final"}\r\n\r\ndata: [DONE]\n\n'])c.enqueue(encoder.encode(part));c.close();}});
  const seen=[]; await events(new Response(body), e=>seen.push(e.type)); assert.deepEqual(seen,['meta','final']);
});
test('SSE missing terminal and error',async()=>{
  await assert.rejects(events(new Response('data: {"type":"chunk"}\n\n'),()=>{}),/終了通知/);
  await assert.rejects(events(new Response('data: {"type":"error"}\n\n'),()=>{}),/中断/);
});
test('live PCM16 framing is little endian, clipped, exactly 1024 bytes', async()=>{
  const {pcm16}=await import('../voice-record.js');
  const frame=new Float32Array(512); frame.set([-2,-.5,0,.5,2]);
  const bytes=pcm16(frame), view=new DataView(bytes);
  assert.equal(bytes.byteLength,1024);
  assert.deepEqual([0,1,2,3,4].map(i=>view.getInt16(i*2,true)),[-32768,-16384,0,16383,32767]);
});

test('one microphone session accepts successive utterances and cleans up on OFF', async()=>{
  const {voiceListen}=await import('../voice-record.js');
  const globals=['navigator','window','location','WebSocket','AudioContext','AudioWorkletNode'];
  const saved=Object.fromEntries(globals.map(k=>[k,Object.getOwnPropertyDescriptor(globalThis,k)]));
  const define=(k,value)=>Object.defineProperty(globalThis,k,{configurable:true,writable:true,value});
  let socket, node, stopped=0, opened=0, closed=0;
  const connector=()=>({connect(){},disconnect(){}});
  class Audio {
    sampleRate=16000;state='running';audioWorklet={addModule:async()=>{}};destination={};
    createMediaStreamSource(){return connector();} createGain(){return {...connector(),gain:{value:1}};}
    async resume(){} async close(){this.state='closed';closed++;}
  }
  class Socket {
    static OPEN=1;readyState=1;bufferedAmount=0;sent=[];
    constructor(url){socket=this;assert.equal(url.protocol,'wss:');queueMicrotask(()=>this.onopen());}
    send(x){this.sent.push(x);if(typeof x==='string')queueMicrotask(()=>this.onmessage({data:'{"type":"ready"}'}));}
    close(){this.readyState=3;}
  }
  define('navigator',{mediaDevices:{getUserMedia:async()=>{opened++;return {getTracks:()=>[{stop(){stopped++;}}]};}}});
  define('window',{AudioContext:Audio});define('AudioContext',Audio);define('location',{href:'https://test.local/'});
  define('WebSocket',Socket);define('AudioWorkletNode',class {constructor(){node=this;this.port={};}connect(){}disconnect(){}});
  const abort=new AbortController(), utterances=[], states=[];
  try {
    const task=voiceListen({signal:abort.signal,threshold:0.5,authenticate:(s,o)=>s.send(JSON.stringify({...o,api_key:'test'})),onState:s=>states.push(s),onUtterance:f=>utterances.push(f)});
    for(let i=0;i<10&&!node;i++) await new Promise(r=>setImmediate(r));
    assert.ok(node); node.port.onmessage({data:new Float32Array(512)});
    assert.equal(socket.sent[1].byteLength,1024);
    socket.onmessage({data:'{"type":"speech"}'});socket.onmessage({data:new ArrayBuffer(44)});
    socket.onmessage({data:'{"type":"listening"}'});socket.onmessage({data:new ArrayBuffer(44)});
    assert.equal(utterances.length,2);assert.equal(opened,1);
    abort.abort();await task;
    assert.equal(stopped,1);assert.equal(closed,1);assert.equal(socket.readyState,3);assert.equal(node.port.onmessage,null);
  }finally{for(const k of globals){if(saved[k])Object.defineProperty(globalThis,k,saved[k]);else delete globalThis[k];}}
});


test('pose sampling reuses one vector without aliasing positions or changing fallback bones',()=>{
  let allocations=0,lookups=0;
  class Vector {
    constructor(){allocations++;this.set(0,0,0);}
    set(x,y,z){this.v=[x,y,z];return this;}
    multiplyScalar(s){this.v=this.v.map(x=>x*s);return this;}
    toArray(){return [...this.v];}
  }
  const omitted=new Set(['leftToes','rightToes','upperChest','leftShoulder','rightShoulder']);
  const nodes=Object.fromEntries(BODY22.filter(b=>!omitted.has(b)).map((b,i)=>[b,{
    getWorldPosition(v){return v.set(i,2,3);},
    localToWorld(v){return v.set(v.v[0]+i,v.v[1]+2,v.v[2]+3);}
  }]));
  const h={normalizedRestPose:{hips:{position:[0,.9,0]}},
    getNormalizedPose:()=>({hips:{rotation:[0,0,0,1],position:[4,.2,5]}}),
    getNormalizedBoneNode:b=>{lookups++;return nodes[b];}};
  const frame=samplePose(h,Vector,7,1.25);
  assert.equal(allocations,1);assert.equal(lookups,57); // 22 body + 33 optional + 2 missing toes
  assert.equal(frame.seq,7);assert.equal(frame.time,1.25);
  assert.equal(Object.keys(frame.positions).length,22);
  assert.equal(Object.keys(frame.rotations).length,22);
  assert.deepEqual(frame.hipsOffset,[0,.2,0]);
  assert.deepEqual(frame.positions.hips,[0,2,3]);
  assert.deepEqual(frame.positions.leftUpperLeg,[1,2,3]);
  assert.deepEqual(frame.rotations.leftToes,[0,0,0,1]);
  assert.equal(frame.positions.leftToes[1],1.945);
  assert.deepEqual(frame.positions.upperChest,frame.positions.chest.map((x,i)=>(x+frame.positions.neck[i])*.5));
});
