import {PoseSession} from "./pose-session.js";
import {BehaviorSession} from "./behavior-session.js";
import { $, msg, installIcons } from "./ui-common.js";
import { createAPI, events } from "./api-client.js";
import { createPlayer } from "./player.js";
import { ContinuousDemo } from "./continuous.js";
import { voiceListen } from "./voice-record.js";

installIcons();
const stage = $("stage"), connection = createAPI(() => {stopVoice();manualBehavior();poseSession.close();}, loadDefaults), api = connection.api;
let loading = false, busy = false, controller, captureOwnsPlayer = false;
let voiceSession = null;
function manualBehavior(){behavior.setMode('off');$('behaviorMode').value='off';$('behaviorStatus').textContent='手動操作';}
function behaviorBlocked(){
  if(!player.ready)return 'renderer_unavailable';
  if(captureOwnsPlayer)return 'direct_control';
  if(loading)return 'motion_loading';
  if(busy||voiceSession)return 'other_motion';
  if(player.playing)return 'motion_playback';
  return '';
}
function onBehaviorStatus(e){
  if(behavior.mode==='off'){if(e.type==='recognition_error')$('poseStatus').textContent='認識：'+e.detail;return;}
  if(e.revision!=null&&e.revision!==behavior.revision)return;
  const labels={busy:'他の動作の終了待ち',pose:'新しい姿勢データ待ち',recognition:'動作認識待ち',stale_recognition:'認識結果が古いため再認識待ち',planning:'Motion LLMで行動を計画中',generation:'モーション生成中',waiting:'待機中',playback:'再生中',prefetch_planning:'次の行動を計画中',prefetch_generation:'次のモーションを生成中',prefetched:'先読み完了',reconditioning:'実際の姿勢から再生成中',recovering:'完了イベント待ち'};
  if(e.type==='recognition_error')$('behaviorStatus').textContent='動作認識エラー：'+e.detail;
  else if(e.type==='behavior_error')$('behaviorStatus').textContent=(labels[e.stage]||e.stage)+'：'+e.detail;
  else {
    const times={recognition_seconds:'認識',planning_seconds:'計画',generation_seconds:'生成',gap_seconds:'完了通知から次の送信'};
    const timing=Object.entries(e.metrics??{}).filter(([k,v])=>times[k]&&Number.isFinite(v)).map(([k,v])=>times[k]+': '+v.toFixed(2)+'秒').join(' / ');
    const parts=[labels[e.stage]||e.stage,e.stage==='waiting'?(Number.isFinite(Number(e.detail))?e.detail+'秒':e.detail):e.detail||'',e.current_prompt?'再生：'+e.current_prompt:'',e.next_prompt?'次：'+e.next_prompt:'',timing].filter(Boolean);
    $('behaviorStatus').textContent=parts.join(' ｜ ');
    $('behaviorStatus').title=[e.goal?'目的：'+e.goal:'',...parts,`client: ${behavior.state().client_phase} / revision: ${behavior.revision} / ACK待ち: ${poseSession.events.size}`].filter(Boolean).join('\n');
  }
}
async function loadDefaults(){
  try{const v=await (await api("/v1/motions/defaults",{signal:AbortSignal.timeout(4000)})).json();
    for(const [id,key] of [["steps","steps"],["duration","duration"],["captureFPS","capture_fps"],["captureChunk","capture_chunk_duration"]])if(v[key]!=null)$(id).value=v[key];
    $("captureRoot").checked=!!v.capture_root_motion;
  }catch{}
}
const player = createPlayer({
  isContinuous: () => !!continuous.session,
  hasCurrentDemo: () => continuous.session?.current != null,
  onEnded: () => {if(!behavior.ended()&&continuous.session)continuous.ended();},
});
const poseSession=new PoseSession({authenticated:connection.authenticated,authenticate:connection.cameraAuth,sample:player.samplePose,recognize:()=>$('poseRecognition').checked,onCaption:text=>$('poseCaption').textContent=text,onStatus:text=>$('poseStatus').textContent=text,behaviorState:()=>behavior.state(),onBehavior:e=>behavior.receive(e),onBehaviorStatus,onDisconnect:()=>{behavior.reset();$('poseCaption').textContent='';}});
const behavior=new BehaviorSession({transport:poseSession,blocked:behaviorBlocked,
  decode:async e=>{
    if(typeof e.vrma!=='string'||e.vrma.length>12*1024*1024)throw Error('VRMA size');
    const bytes=Uint8Array.from(atob(e.vrma),c=>c.charCodeAt(0));
    const file=new File([bytes],'behavior.vrma',{type:'model/gltf-binary'});
    return {file,anim:await player.readMotion(file)};
  },
  present:({file,anim})=>{player.setLoop(false);$('loop').setAttribute('aria-pressed','false');player.showMotion(file,anim,true);},
  pause:()=>player.play(false),
  onPrompt:e=>{$('behaviorStatus').textContent=(e.goal?e.goal+'：':'')+e.prompt;},
  onError:err=>{$('behaviorStatus').textContent='再生できませんでした：'+err.message;},
});
const continuous = new ContinuousDemo({
  chooseNext: randomChoice,
  generate: (index, signal) => generateFile(choices[index][1], signal, choices[index][0] + ".vrma"),
  decode: player.readMotion,
  present: (file, anim) => player.showMotion(file, anim, true),
  changed: updatePads,
  prepared: index => msg(choices[index][0] + " の生成完了"),
  stopped: error => {
    busy = false;
    player.play(false);
    updatePads();
    lock();
    $("shuffle").textContent = "おまかせ開始";
    msg(error ? error.message : "連続生成を停止しました", Boolean(error));
  },
});
function startDemo(first = randomChoice()) {
  if (!connection.authenticated()) return $("connect").click();
  if (!player.ready || busy || loading || voiceSession) return;
  if (!validSettings()) return msg("生成条件を確認してください", true);
  player.play(false);
  manualBehavior();
  busy = true;
  $("shuffle").textContent = "連続生成を停止";
  continuous.start(first);
  lock();
}

function lock() {
  const demo = continuous.session;
  for (const id of [
    "open",
    "avatar",
    "generate",
    "voiceOpen",
    "voiceThreshold",
    "manualMode",
    "autoMode",
    "describe",
    "connect",
    "stream",
    "model",
  ])
    $(id).disabled = busy || loading || !!voiceSession;
  $("studioCapture").disabled = !!voiceSession;
  $("voiceMic").disabled = !voiceSession && (busy || loading);
  $("voiceMic").setAttribute("aria-pressed", String(!!voiceSession));
  $("voiceMic").textContent = voiceSession ? "マイク OFF（停止）" : "マイク ON";
  $("stop").hidden = !busy || !!demo;
  $("shuffle").disabled = !demo && (busy || loading || !!voiceSession);
  for (const id of ["loop", "play", "seek", "rewind", "duration", "steps"])
    $(id).disabled = !!demo || (["duration", "steps"].includes(id) && !!voiceSession);
  for (const pad of pads) pad.disabled = $("shuffle").disabled;
}
async function local(fn) {
  if (loading || busy || voiceSession) return;
  manualBehavior();
  loading = true;
  lock();
  msg("");
  try {
    await fn();
    $("loading").hidden = true;
  } catch (e) {
    msg(e.message, true);
    if (!player.ready) $("loading").textContent = "読み込みに失敗しました";
  } finally {
    loading = false;
    lock();
  }
}
$("home").onclick = player.home;
$("play").onclick = () => {if(behavior.active){manualBehavior();return;}manualBehavior();player.togglePlay();};
$("rewind").onclick = () => {manualBehavior();player.seek(0);};
$("loop").onclick = () => {manualBehavior();$("loop").setAttribute("aria-pressed", player.toggleLoop());};
$("seek").oninput = (e) => {manualBehavior();player.seek(Number(e.target.value));};
$("open").onclick = () => $("vrma").click();
$("avatar").onclick = () => $("choose").showModal();
$("userModel").onclick = () => {
  $("choose").close();
  $("vrm").click();
};
$("defaultModel").onclick = () => {
  $("choose").close();
  local(async () => (poseSession.close(),player.avatar(await (await fetch("/ui/milo.vrm")).blob())));
};
$("resetWave").onclick = () => {
  $("choose").close();
  local(async () => player.motion(await (await fetch("/ui/wave.vrma")).blob()));
};
$("dismiss").onclick = () => $("choose").close();
function read(file) {
  if (!file) return;
  local(async () => {
    if (/\.vrma$/i.test(file.name)) await player.motion(file);
    else if (/\.vrm$/i.test(file.name)) {poseSession.close();await player.avatar(file);}
    else throw Error("VRMまたはVRMAを指定してください");
  });
}
for (const id of ["vrm", "vrma"])
  $(id).onchange = (e) => {
    read(e.target.files[0]);
    e.target.value = "";
  };
stage.ondragover = (e) => e.preventDefault();
stage.ondrop = (e) => {
  e.preventDefault();
  read(e.dataTransfer.files[0]);
};
function validSettings() {
  return ["steps", "duration"].every(
    (id) => $(id).value && $(id).reportValidity(),
  );
}

async function generateFile(input, signal, name, language) {
  const body = {
    input,
    ...(language ? {language} : {}),
    steps: Number($("steps").value),
    duration: Number($("duration").value),
    stream: $("stream").checked,
    ...(continuous.session?.current!=null ? {initialPose:player.endpointPose()} : poseSession.fields()),
  };
  if (!body.input || !validSettings())
    throw Error("生成条件を確認してください");
  msg("生成中…");
  const res = await api("/v1/motions/generations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  let raw;
  if (body.stream) {
    let count = 0;
    await events(res, (e) => {
      if (!signal.aborted && e.type === "chunk")
        msg("生成中　" + ++count + " チャンク受信");
      if (e.type === "final")
        raw = Uint8Array.from(atob(e.vrma_base64), (x) => x.charCodeAt(0));
    });
    if (!raw) throw Error("VRMAが届きませんでした");
  } else raw = await res.blob();
  signal.throwIfAborted();
  return new File([raw], name);
}
const choices = [
  ["手を振る", "Wave your right hand in greeting, then lower it."],
  ["お辞儀", "Bow politely from the waist, then stand upright."],
  ["背伸び", "Stretch both arms high above your head, then lower them."],
  ["拍手", "Clap your hands several times at chest height, then relax."],
  ["左を指す", "Point to your left with your left arm, then lower it."],
  ["肩をすくめる", "Shrug both shoulders with palms up, then relax."],
  ["見回す", "Look left and right turning your upper body, then face forward."],
  ["ガッツポーズ", "Pump your right fist in celebration, then lower your arm."],
];
const pads = choices.map(([name, prompt], index) => {
  const button = document.createElement("button");
  button.textContent = name;
  button.title = prompt;
  button.append(document.createElement("small"));
  button.onclick = () => {
    if (!continuous.session) return startDemo(index);
    continuous.select(index);
  };
  $("pads").append(button);
  return button;
});

function updatePads() {
  const demo = continuous.session;
  pads.forEach((button, i) => {
    const state =
      i === demo?.current
        ? player.playing
          ? "再生中"
          : "待機中"
        : i !== demo?.next
          ? ""
          : demo.ready
            ? "次に再生"
            : demo.fetching === i
              ? "生成中"
              : "予約済み";
    button.dataset.state = state;
    button.lastChild.textContent = state;
  });
}

function changeMode(auto) {
  $("manualPanel").hidden = auto;
  $("autoPanel").hidden = !auto;
  $("manualMode").setAttribute("aria-pressed", String(!auto));
  $("autoMode").setAttribute("aria-pressed", String(auto));
  $("generate").hidden = auto;
  $("shuffle").hidden = !auto;
}
$("manualMode").onclick = () => changeMode(false);
$("autoMode").onclick = () => changeMode(true);
$("shuffle").onclick = () => (continuous.session ? continuous.stop() : startDemo());

function randomChoice(current) {
  const options = choices.map((_, i) => i).filter((i) => i !== current);
  return options[Math.floor(Math.random() * options.length)];
}

async function run(isGen) {
  if (busy || loading || voiceSession) return;
  if (!connection.authenticated()) {
    $("connect").click();
    return;
  }
  if (!player.ready || (!isGen && !player.blob)) {
    msg("アバターとVRMAを読み込んでください", true);
    return;
  }
  const stream = $("stream").checked;
  manualBehavior();
  busy = true;
  lock();
  controller = new AbortController();
  const signal = controller.signal;
  const start = performance.now();
  try {
    if (isGen) {
      const file = await generateFile(
        $("prompt").value.trim(),
        signal,
        "generated.vrma",
      );
      await player.motion(file, true, signal);
    } else {
      const form = new FormData();
      form.append("file", player.blob, "motion.vrma");
      form.append("model", $("model").value);
      form.append("stream", stream);
      msg("解析中…");
      $("result").className = "active";
      $("result").textContent = "";
      const res = await api("/v1/motions/descriptions", {
        method: "POST",
        body: form,
        signal,
      });
      if (stream)
        await events(res, (e) => {
          if (e.type === "caption")
            $("result").textContent +=
              e.start.toFixed(1) +
              "–" +
              e.end.toFixed(1) +
              " s　" +
              e.text +
              "\n";
        });
      else $("result").textContent = (await res.json()).text;
    }
    msg(
      (isGen ? "生成" : "解析") +
        "完了　" +
        ((performance.now() - start) / 1000).toFixed(2) +
        " 秒",
    );
  } catch (e) {
    msg(signal.aborted ? "中止しました" : e.message, !signal.aborted);
  } finally {
    controller = null;
    busy = false;
    lock();
  }
}
const MAX_VOICE_QUEUE = 3;
function voiceState(text) { $('voiceState').textContent=text; }
function stopVoice(error=null) {
  const session=voiceSession;
  if (!session) return;
  voiceSession=null;
  session.queue.length=0;
  session.abort.abort();
  session.job?.abort();
  voiceState(error ? error.message : 'マイク停止中');
  if (error) msg(error.message,true);
  lock();
}
async function pumpVoice(session) {
  if (session.running) return;
  session.running=true;
  try {
    while (voiceSession===session && session.queue.length) {
      await runVoice(session.queue.shift(),session);
    }
  } finally {session.running=false;}
}
function startVoice() {
  if (voiceSession) return stopVoice();
  if (!connection.authenticated()) return $('connect').click();
  if (!player.ready || busy || loading || !validSettings()) return;
  const threshold=Number($('voiceThreshold').value);
  if (!Number.isFinite(threshold) || threshold<0.1 || threshold>0.95) return msg('発声検出閾値を確認してください',true);
  manualBehavior();
  const session={abort:new AbortController(),queue:[],running:false,job:null};
  voiceSession=session; lock(); voiceState('マイク接続中…');
  voiceListen({signal:session.abort.signal, authenticate:connection.cameraAuth, threshold,
    onState:state=>{if(voiceSession===session) voiceState(state==='speech'?'発声を録音中…':'発声を待っています…');},
    onUtterance:file=>{
      if(voiceSession!==session) return;
      if(session.queue.length>=MAX_VOICE_QUEUE) {msg('音声指示が混み合っています．新しい指示を破棄しました',true);return;}
      session.queue.push(file);
      void pumpVoice(session);
    }
  }).then(()=>{if(voiceSession===session) stopVoice();},error=>{if(voiceSession===session) stopVoice(error);});
}
async function runVoice(file,session=null) {
  if (session ? voiceSession!==session : !!voiceSession) return;
  if (!connection.authenticated()) {if(session)stopVoice();else $('connect').click();return;}
  if (!player.ready || busy || loading || !validSettings()) return;
  manualBehavior();
  busy=true; controller=new AbortController(); const job=controller, signal=job.signal;
  if(session) session.job=job;
  lock(); $('voiceTranscript').textContent='';
  try {
    if(!session) {
      const status=await (await api('/v1/motions/voice/status',{signal})).json();
      if(!status.configured) throw Error('サーバーの音声設定が未構成です');
    }
    if(file.size>16*1024*1024) throw Error('音声ファイルが16 MiBを超えています');
    const form=new FormData(); form.append('file',file,file.name);
    msg('音声認識・動作指示の解釈中…');
    const plan=await (await api('/v1/motions/voice/prepare',{method:'POST',body:form,signal})).json();
    signal.throwIfAborted();
    $('voiceTranscript').textContent=plan.transcript || '発声を認識できませんでした';
    if(!plan.is_motion) {msg('モーション指示ではありません'); return;}
    $('prompt').value=plan.display_prompt || plan.prompt; $('duration').value=Math.max(0.2, Math.round(plan.duration*10)/10);
    const result=await generateFile(plan.prompt,signal,'voice.vrma','en');
    signal.throwIfAborted(); await player.motion(result, true, signal); msg('音声からのモーション生成完了');
  } catch(e) {if(!session || voiceSession===session) msg(signal.aborted?'中止しました':e.message,!signal.aborted);}
  finally {if(session) session.job=null; controller=null; busy=false; lock();}
}
$('voiceMic').onclick=startVoice;
$('voiceOpen').onclick=()=> $('voiceFile').click();
$('voiceFile').onchange=e=>{const file=e.target.files[0];e.target.value='';if(file)runVoice(file);};

$("generate").onclick = () => run(true);
$("describe").onclick = () => run(false);
$("stop").onclick = () => controller?.abort();
$('behaviorApply').onclick=()=>{
  const mode=$('behaviorMode').value;
  if(mode!=='off'&&(!connection.authenticated()||!player.ready||busy||loading||voiceSession||captureOwnsPlayer)){msg('接続・モデル・動作状態を確認してください',true);return;}
  try{behavior.setMode(mode,$('behaviorPolicy').value.trim());}catch(e){msg(e.message,true);return;}
  $('poseCaption').textContent='';
  if(mode!=='off'){$('poseRecognition').checked=true;player.play(false);}
  $('behaviorStatus').textContent=mode==='off'?'OFF':'Engineの認識・計画待ち';
};
$('poseRecognition').addEventListener('change',()=>{if(!$('poseRecognition').checked)manualBehavior();});
local(async () => {
  player.setup();
  await (poseSession.close(),player.avatar(await (await fetch("/ui/milo.vrm")).blob()));
  await player.motion(await (await fetch("/ui/wave.vrma")).blob(), false);
});


// Capture shares the player, authentication and busy state with VRM Motion Engine WebConsole.
window.motionCaptureStudio = {
  authenticated: connection.authenticated,
  available: () => player.ready && !loading && !busy && !voiceSession,
  connect: () => $("connect").click(),
  api,
  cameraAuth: connection.cameraAuth,
  poseFields:()=>poseSession.fields(),
  begin() {
    if (!player.ready || loading || busy || voiceSession) return false;
    manualBehavior();
    if(!player.beginCapture())return false;
    captureOwnsPlayer = busy = true;
    lock();
    $("stop").hidden = true;
    for (const id of ["loop", "play", "seek", "rewind", "speed"]) $(id).disabled = true;
    return true;
  },
  pose: player.pose,
  end() {
    if (!captureOwnsPlayer) return;
    captureOwnsPlayer = busy = false;
    player.endCapture();
    $("speed").disabled = false;
    lock();
  },
  load: file => local(() => player.motion(file, true)),
};
addEventListener("pagehide", event => {
  poseSession.close();
  stopVoice();
  controller?.abort();
  continuous.stop();
  if (!event.persisted) player.dispose();
});
