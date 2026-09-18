import {VideoRTC} from './video-rtc-stable.js';
class CameraVideo extends VideoRTC {
 onopen(){
  this.lastError='';
  this.ws.addEventListener('message',event=>{
   if(typeof event.data!=='string')return;
   try{const msg=JSON.parse(event.data);if(msg.type==='error')this.lastError=String(msg.value).replace(/rtsp:\/\/[^@\s]+@/g,'rtsp://[redacted]@').slice(0,300);}catch{}
  });
  return super.onopen();
 }
}
customElements.define('camera-video',CameraVideo);
const params=new URLSearchParams(location.search);
const source=params.get('src')==='camera_leve'?'camera_leve':'camera';
const player=document.createElement('camera-video');
const rtc=params.get('mode')==='webrtc';
player.mode=rtc?'webrtc':'mse';player.media='video';player.background=true;player.RECONNECT_TIMEOUT=3000;
player.pcConfig={iceServers:[]};
player.src=new URL('/api/ws?src='+source,location.href);
document.body.append(player);
const message=document.querySelector('#message');
let lastTime=-1,lastProgress=performance.now(),lastRecovery=0;
const report=text=>{message.textContent=text;parent.postMessage({type:'camera-video-status',text},'__PANEL_ORIGIN__');};
player.video.addEventListener('playing',()=>{lastProgress=performance.now();report('');});
player.video.addEventListener('waiting',()=>report('Aguardando vídeo…'));
player.video.addEventListener('error',()=>report('Reconectando vídeo…'));
player.video.addEventListener('pause',()=>report('Vídeo pausado'));
let tick=0;
const timer=setInterval(async()=>{
 const now=performance.now();
 if(player.video.currentTime!==lastTime){lastTime=player.video.currentTime;lastProgress=now;if(!player.video.paused)report('');}
 if(!player.video.paused&&now-lastProgress>12000&&now-lastRecovery>15000){
  lastRecovery=now;lastProgress=now;report('Recuperando transmissão…');
  if(player.ws)player.ws.close();
  if(player.pc){player.pc.close();player.pc=null;player.pcState=WebSocket.CLOSED;}
  player.onconnect();
 }
 if(++tick%3===0){
  const v=player.video,q=v.getVideoPlaybackQuality?.();
  const ranges=Array.from({length:v.buffered.length},(_,i)=>[v.buffered.start(i),v.buffered.end(i)]);
  const stats={mode:rtc?'webrtc':'mse',time:v.currentTime,ready:v.readyState,paused:v.paused,rate:v.playbackRate,ranges,decoded:q?.totalVideoFrames||0,dropped:q?.droppedVideoFrames||0,ws:player.wsState,pc:player.pc?.connectionState||'none',signal:player.pc?.signalingState||'none',ice:player.pc?.iceConnectionState||'none',error:player.lastError||'',codecs:RTCRtpReceiver.getCapabilities('video')?.codecs.map(c=>c.mimeType).join(',')||''};
  if(player.pc){try{for(const r of (await player.pc.getStats()).values()){if(r.type==='inbound-rtp'&&r.kind==='video'){for(const k of ['framesDecoded','framesDropped','freezeCount','packetsLost','jitter','bytesReceived'])if(typeof r[k]==='number')stats[k]=r[k];}}}catch{}}
  parent.postMessage({type:'camera-video-metrics',stats},'__PANEL_ORIGIN__');
 }
},1000);
window.addEventListener('pagehide',()=>{clearInterval(timer);player.ondisconnect();},{once:true});
