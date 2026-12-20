/** Owns Engine clips only. Manual/continuous/capture playback remains with the host. */
export class BehaviorSession {
  constructor({transport,blocked,decode,present,pause,onPrompt,onError}) {
    Object.assign(this,{transport,blocked,decode,present,pause,onPrompt,onError});
    this.mode='off'; this.policy=''; this.revision=0;
    this.active=null; this.handled=new Set();
  }
  get loading(){return this.active?.phase==='loading';}
  get playing(){return this.active?.phase==='playing';}
  state(){
    const reason=this.loading?'engine_loading':this.playing?'engine_playback':this.blocked();
    return {type:'behavior_state',mode:this.mode,policy:this.policy,revision:this.revision,
      busy:!!reason,busy_reason:reason||'',client_phase:this.active?.phase||(reason?'blocked':'idle'),
      loading_id:this.loading?this.active.event.id:null,playing_id:this.playing?this.active.event.id:null};
  }
  terminal(status,expected=this.active){
    if(!expected||this.active!==expected)return false;
    this.active=null;
    this.transport.ackBehavior(expected.event,status,expected.session);
    return true;
  }
  ended(){if(this.playing)return this.terminal('finished');return false;}
  reset(){
    const previous=this.active;
    if(previous){if(previous.phase==='playing')this.pause();this.terminal('stopped',previous);}
    this.revision++;this.handled.clear();
  }
  setMode(mode,policy=''){
    if(!['off','recovery','autonomous'].includes(mode)||typeof policy!=='string'||policy.length>2000)throw Error('行動方針を確認してください');
    if(mode==='off'&&this.mode==='off'&&this.policy===policy&&!this.active)return;
    this.reset();this.mode=mode;this.policy=policy;
  }
  async receive(event){
    const session=this.transport.connectedId();
    if(!session||typeof event.id!=='string'||!event.id||event.id.length>64||!Number.isSafeInteger(event.revision))return;
    if(event.revision!==this.revision){this.transport.ackBehavior(event,'rejected',session);return;}
    if(this.handled.has(event.id))return;
    // Bound memory without accepting a duplicate still being decoded/played.
    if(this.handled.size>=256)this.handled.delete(this.handled.values().next().value);
    this.handled.add(event.id);
    if(this.mode==='off'||this.active||this.blocked()||!this.transport.sessionId()){
      this.transport.ackBehavior(event,'rejected',session);return;
    }
    const entry={event,session,phase:'loading'};this.active=entry;
    let presenting=false;
    try{
      const decoded=await this.decode(event);
      if(this.active!==entry)return; // cancellation already produced the terminal event
      if(session!==this.transport.connectedId()||event.revision!==this.revision||this.mode==='off'||this.blocked()||!this.transport.sessionId()){
        this.terminal('rejected',entry);return;
      }
      presenting=true;this.present(decoded);
      entry.phase='playing';
      this.transport.ackBehavior(event,'started',session);
      if(this.active===entry)this.onPrompt?.(event);
    }catch(error){
      if(this.active!==entry)return;
      if(presenting)this.pause();
      this.terminal('rejected',entry);this.onError?.(error);
    }
  }
}
