function failureCode(text){
 if(/401|unauthorized|authentication failed/i.test(text))return 'authentication';
 if(/404|not found/i.test(text))return 'path';
 if(/refused/i.test(text))return 'refused';
 if(/timeout|timed out/i.test(text))return 'timeout';
 if(/no route|unreachable/i.test(text))return 'unreachable';
 if(/codec|unsupported|not supported/i.test(text))return 'codec';
 return 'unknown';
}
const params=new URLSearchParams(location.search);
const attempt=params.get('attempt')||'';
function notify(type,data={}){parent.postMessage({type,...(attempt?{attempt}:{}),...data},'__PANEL_ORIGIN__');}
function emit(event,data={}){notify('camera-video-event',{event,data:{elapsed_ms:Math.round(performance.now()),...data}});}
const {VideoRTC}=await import(params.get('mode')==='fast'?'./video-rtc.js?v=__ASSET_VERSION__':'./video-rtc-stable.js?v=__ASSET_VERSION__');
class CameraVideo extends VideoRTC {
 onopen(){
  this.lastError='';
  const socket=this.ws;
  if(!socket)return false;
  emit('ws_open');
  socket.addEventListener('close',event=>emit('ws_close',{close_code:event.code}));
  socket.addEventListener('message',event=>{
   if(this.ws!==socket||typeof event.data!=='string')return;
   try{
    const msg=JSON.parse(event.data);
    if(msg.type==='error'){
     this.lastError=failureCode(String(msg.value));
     notify('camera-video-failure',{code:this.lastError});
     emit('upstream_failure',{code:this.lastError});
    }
   }catch{}
  });
  return super.onopen();
 }
 resetConnection(){
  clearTimeout(this.reconnectTID);this.reconnectTID=0;
  super.ondisconnect();
  return this.onconnect();
 }
}
customElements.define('camera-video',CameraVideo);
const requestedSource=params.get('src') || 'camera';
const source=/^[a-z][a-z0-9_]{0,44}$/.test(requestedSource)?requestedSource:'camera';
const player=document.createElement('camera-video');
const rtc=params.get('mode')==='webrtc';
player.mode=rtc?'webrtc':'mse';player.media='video,audio';player.background=true;player.RECONNECT_TIMEOUT=3000;
player.pcConfig={iceServers:[]};
player.src=new URL('/api/ws?src='+source,location.href);
document.body.append(player);
const message=document.querySelector('#message');
let lastTime=-1,lastProgress=performance.now(),lastRecovery=-Infinity;
let intentionalPause=false,recovering=false,played=false,needsBufferReset=false,healthySince=0;
let recoveryAttempts=0,lastReport=null;
const report=text=>{if(text===lastReport)return;lastReport=text;message.textContent=text;notify('camera-video-status',{text});};
function recover(reason){
 const now=performance.now();
 if(intentionalPause||now-lastRecovery<(recoveryAttempts>=5?60000:15000))return;
 lastRecovery=now;lastProgress=now;healthySince=0;recovering=true;recoveryAttempts++;
 report('Recuperando transmissão…');
 emit('recovery_attempt',{reason,attempt:recoveryAttempts});
 // Fully reset the socket, RTC state and media pipeline, including pending reconnect timers.
 player.resetConnection();
 lastTime=-1;
}
player.video.addEventListener('playing',()=>{
 lastProgress=performance.now();intentionalPause=false;played=true;
 if(recovering)emit('recovered',{attempt:recoveryAttempts});
 recovering=false;healthySince=performance.now();player.lastError='';report('');emit('playing');
});
player.video.addEventListener('waiting',()=>{report('Aguardando vídeo…');emit('waiting');});
player.video.addEventListener('error',()=>{
 const code={1:'aborted',2:'network',3:'decode',4:'unsupported'}[player.video.error?.code]||'unknown';
 report('Reconectando vídeo…');emit('media_error',{code});
});
player.video.addEventListener('pause',()=>{
 if(!recovering&&player.video.readyState>=2&&!player.video.error){intentionalPause=true;report('Vídeo pausado');emit('pause');}
});
player.video.addEventListener('play',()=>{
 intentionalPause=false;
 if(needsBufferReset){needsBufferReset=false;recover('stall');}
});
player.addEventListener('stream-recovery-needed',()=>{
 if(intentionalPause)needsBufferReset=true;else recover('stall');
});
window.addEventListener('message',event=>{
 if(event.origin!=='__PANEL_ORIGIN__'||event.source!==parent||event.data?.type!=='camera-video-live')return;
 const video=player.video;
 if(rtc){if(video.paused)player.play();return;}
 const ranges=video.buffered;
 if(ranges.length){
  const end=ranges.end(ranges.length-1);
  const target=Math.max(ranges.start(ranges.length-1),end-(params.get('mode')==='stable'?2:0.3));
  if(Number.isFinite(target))video.currentTime=target;
 }
 if(video.paused)player.play();
});
let tick=0;
const timer=setInterval(async()=>{
 const now=performance.now(),video=player.video;
 if(video.currentTime!==lastTime){
  lastTime=video.currentTime;
  if(!video.paused&&video.readyState>=2){
   lastProgress=now;report('');
   if(healthySince&&now-healthySince>30000)recoveryAttempts=0;
  }
 }
 const permanent=['authentication','path','codec'].includes(player.lastError);
 if(!intentionalPause&&!permanent&&now-lastProgress>(played?12000:20000))recover(played?'stall':'startup');
 if(++tick%3===0){
  const v=video,q=v.getVideoPlaybackQuality?.();
  const ranges=Array.from({length:v.buffered.length},(_,i)=>[v.buffered.start(i),v.buffered.end(i)]);
  const stats={mode:rtc?'webrtc':'mse',time:v.currentTime,ready:v.readyState,paused:v.paused,rate:v.playbackRate,ranges,decoded:q?.totalVideoFrames||0,dropped:q?.droppedVideoFrames||0,ws:player.wsState,pc:player.pc?.connectionState||'none',signal:player.pc?.signalingState||'none',ice:player.pc?.iceConnectionState||'none',code:player.lastError||'none'};
  if(player.pc){try{for(const r of (await player.pc.getStats()).values()){if(r.type==='inbound-rtp'&&r.kind==='video'){for(const k of ['framesDecoded','framesDropped','freezeCount','packetsLost','jitter','bytesReceived'])if(typeof r[k]==='number')stats[k]=r[k];}}}catch{}}
  notify('camera-video-metrics',{stats});
 }
},1000);
window.addEventListener('pagehide',()=>{clearInterval(timer);clearTimeout(player.reconnectTID);player.ondisconnect();},{once:true});
