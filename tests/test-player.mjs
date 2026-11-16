import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
process.on('uncaughtException',e=>{console.error(e.message);process.exit(1);});
globalThis.HTMLElement=class {};
globalThis.WebSocket={CLOSED:3,CONNECTING:0,OPEN:1};
const callbacks={};let ranges=[[0,1]];let plays=0;const removals=[];
const sb={updating:false,buffered:{get length(){return ranges.length},start:i=>ranges[i][0],end:i=>ranges[i][1]},addEventListener:(n,fn)=>callbacks[n]=fn,remove:(a,b)=>removals.push([a,b]),appendBuffer:()=>{}};
class FakeMediaSource{addEventListener(){}addSourceBuffer(){return sb}setLiveSeekableRange(){}}
globalThis.MediaSource=FakeMediaSource;globalThis.window={MediaSource:FakeMediaSource};
URL.createObjectURL=()=> 'blob:test';URL.revokeObjectURL=()=>{};
const source=await fs.readFile(new URL('../camera_local/web/video-rtc-stable.js',import.meta.url),'utf8');
const {VideoRTC}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const player=new VideoRTC();player.video={paused:true,currentTime:0,playbackRate:1};
player.play=()=>{plays++;player.video.paused=false;};player.onmessage={};
player.onmse();player.onmessage.mse({type:'mse',value:'video/mp4'});
callbacks.updateend();assert.equal(plays,0,'Wait for two seconds before playback');
ranges=[[0,2.2]];callbacks.updateend();assert.equal(plays,1);assert.ok(Math.abs(player.video.currentTime-.2)<1e-8);
// Regression: trimming at live-edge minus five seconds evicted the playhead.
ranges=[[0,8.66]];player.video.currentTime=3.66;callbacks.updateend();
assert.equal(removals.length,0,'Never remove unplayed frames because the live edge advanced');
// A keyframe-rounded gap already present must be recovered from actual ranges.
ranges=[[3.928,8.66]];player.video.currentTime=3.66;callbacks.updateend();
assert.ok(player.video.currentTime>3.928&&player.video.currentTime<8.66,'Seek inside a buffered range, not inside the missing interval');
ranges=[[0,30]];player.video.currentTime=25;callbacks.updateend();assert.deepEqual(removals.at(-1),[0,15],'Keep ten seconds behind playback');
assert.ok(player.video.playbackRate<=1.03&&player.video.playbackRate>=.97);
player.video.paused=true;player.video.currentTime=1;const previous=removals.length;callbacks.updateend();assert.equal(player.video.currentTime,1);assert.equal(removals.length,previous);assert.equal(plays,1);
console.log('PASS: startup reserve, playhead-safe eviction, keyframe-gap recovery, bounded rate, pause');
// Closing an old socket after recovery must not clobber the new connection.
class TestSocket {
 static CLOSED=3;static CONNECTING=0;static OPEN=1;
 constructor(){this.listeners={};}
 addEventListener(name,callback){this.listeners[name]=callback;}
 close(){}
}
globalThis.WebSocket=TestSocket;
const reconnected=new VideoRTC();reconnected.isConnected=true;reconnected.wsURL='ws://127.0.0.1/api/ws';
reconnected.video={src:'',srcObject:null};
reconnected.onconnect();const oldSocket=reconnected.ws;
reconnected.ondisconnect();reconnected.onconnect();const newSocket=reconnected.ws;
oldSocket.listeners.close();
assert.equal(reconnected.ws,newSocket,'A late old close event must not orphan the live socket');
console.log('PASS: stale socket events cannot break a recovered connection');
