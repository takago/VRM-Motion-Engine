// One socket, one current sample, bounded reliable behavior events per connection.
export class PoseSession {
  constructor({authenticated,authenticate,sample,onCaption,onStatus,recognize,behaviorState,onBehavior,onBehaviorStatus,onDisconnect}){
    Object.assign(this,{authenticated,authenticate,sample,onCaption,onStatus,recognize,behaviorState,onBehavior,onBehaviorStatus,onDisconnect});
    this.socket=null;this.id=null;this.retry=0;this.mode=null;this.resetWire();
    this.timer=setInterval(()=>this.tick(),50);
  }
  resetWire(){
    this.ready=false;this.features=[];this.seq=0;this.at=-Infinity;this.ackSample=-Infinity;this.ackSeq=-1;
    this.sent=new Map();this.stateSeq=0;this.eventSeq=0;this.events=new Map();
    this.lastBehavior=null;this.lastBehaviorAt=-Infinity;this.lastTerminal=null;
  }
  close(){
    const ws=this.socket;this.socket=null;this.id=null;this.resetWire();
    if(ws){ws.close();this.onDisconnect?.();}
  }
  dispose(){clearInterval(this.timer);this.close();}
  connectedId(){return this.ready&&this.socket?.readyState===WebSocket.OPEN?this.id:null;}
  sessionId(){return this.connectedId()&&performance.now()-this.at<750&&performance.now()/1000-this.ackSample<.75?this.id:null;}
  supportsBehavior(){return this.features.includes('behavior-v2');}
  ackBehavior(e,status,session=this.connectedId()){
    if(!session||session!==this.connectedId()||!this.supportsBehavior())return false;
    if(this.events.size>=128){this.fail('行動イベントの受信確認がありません');return false;}
    const event={type:'behavior_ack',session_id:session,id:e.id,revision:e.revision,status,
      event_seq:++this.eventSeq,pose_seq:this.seq,pose_time:performance.now()/1000};
    if(status!=='started')this.lastTerminal=event;
    this.events.set(event.event_seq,{event,at:-Infinity});
    return true;
  }
  fields(){const id=this.sessionId();if(id)return {session_id:id};const p=this.sample(++this.seq,performance.now()/1000);return p?{initialPose:{rotations:p.rotations,hipsOffset:p.hipsOffset}}:{};}
  fail(detail){this.close();this.retry=performance.now()+2000;this.onStatus(detail);}
  receive(ws,e){
    if(this.socket!==ws)return;
    if(e.type==='ready'){
      if(this.ready||e.version!==1||typeof e.session_id!=='string'||!e.session_id)throw Error('姿勢接続の応答が不正です');
      this.id=e.session_id;this.ready=true;this.features=Array.isArray(e.features)?e.features:[];
      if(this.mode&&!this.supportsBehavior())this.onStatus('Engineはbehavior-v2に対応していません');
      return;
    }
    if(!this.ready)return;
    if(e.type==='pose_ready'){
      const sample=this.sent.get(e.seq),now=performance.now();
      if(e.session_id===this.id&&e.seq>this.ackSeq&&sample!==undefined&&Number.isFinite(e.time)&&Math.abs(sample-e.time)<.000001&&now/1000-sample<.75){
        this.ackSeq=e.seq;this.at=now;this.ackSample=sample;
        if(!this.mode||this.supportsBehavior())this.onStatus('姿勢送信中');
      }
    }else if(e.type==='behavior_ack_received'){
      this.events.delete(e.event_seq);
    }else if(e.type==='caption'){
      const revision=this.behaviorState?.().revision;
      if(e.revision==null||e.revision===revision)this.onCaption(e.text);
    }else if(e.type==='behavior_motion'&&this.mode&&this.supportsBehavior())this.onBehavior?.(e);
    else if(['behavior_status','behavior_error','recognition_error'].includes(e.type))this.onBehaviorStatus?.(e);
  }
  tick(){
    if(!this.authenticated()){if(this.socket)this.close();return;}
    const mode=!!this.recognize();
    if(this.socket&&this.mode!==mode)this.close();
    if(!this.socket&&performance.now()<this.retry)return;
    let p;try{p=this.sample(++this.seq,performance.now()/1000);}catch{return;}
    if(!p){if(this.socket)this.close();return;}
    if(!this.socket){
      this.mode=mode;this.resetWire();
      const ws=new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/v1/motions/poses/realtime`);this.socket=ws;
      ws.onopen=()=>{if(this.socket===ws)this.authenticate(ws,{type:'start',version:1,recognize:mode,behavior_version:2});};
      ws.onmessage=({data})=>{if(this.socket!==ws)return;try{this.receive(ws,JSON.parse(data));}catch{this.fail('姿勢接続の応答エラー');}};
      ws.onclose=()=>{if(this.socket===ws)this.fail('姿勢接続待ち');};
      ws.onerror=()=>{if(this.socket===ws)this.fail('姿勢接続エラー');};
      return;
    }
    if(!this.connectedId()||this.socket.bufferedAmount>=32768)return;
    try{
      const now=performance.now();
      this.socket.send(JSON.stringify(p));this.sent.set(p.seq,p.time);
      for(const [seq,time] of this.sent){if(this.sent.size>128||now/1000-time>5)this.sent.delete(seq);else break;}
      if(mode&&this.supportsBehavior()&&this.behaviorState){
        // Send the actual pose before its lifecycle boundary. ACKs precede state,
        // which can change revision and invalidate the prior motion.
        for(const item of this.events.values()){
          if(this.socket.bufferedAmount>=32768)break;
          if(now-item.at>=400){this.socket.send(JSON.stringify(item.event));item.at=now;}
        }
        const state={...this.behaviorState(),last_terminal:this.lastTerminal};
        const fingerprint=JSON.stringify(state);
        if(fingerprint!==this.lastBehavior||now-this.lastBehaviorAt>400){
          if(fingerprint!==this.lastBehavior)this.stateSeq++;
          this.socket.send(JSON.stringify({...state,state_seq:this.stateSeq}));
          this.lastBehavior=fingerprint;this.lastBehaviorAt=now;
        }
      }
    }catch{this.fail('姿勢送信エラー');}
  }
}
