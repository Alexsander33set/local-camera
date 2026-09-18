"use strict";
const statusEl=document.querySelector('#status');
const moveButtons=[...document.querySelectorAll('.move')];
const stopButton=document.querySelector('#stop');
let token=null,busy=false,ptzEnabled=false;
function status(text,error=false){statusEl.textContent=text;statusEl.classList.toggle('error',error);}
function setBusy(value){busy=value;moveButtons.forEach(b=>b.disabled=value||!token||!ptzEnabled);}
async function command(action,data={}){
 const r=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Camera-Token':token},body:JSON.stringify(data),signal:AbortSignal.timeout(8000)});
 const body=await r.json();if(!r.ok)throw new Error(body.error||'Falha ao enviar comando.');return body;
}
moveButtons.forEach(button=>button.addEventListener('click',async()=>{
 if(busy||!token)return;
 setBusy(true);status('Enviando movimento…');
 try{await command('move',{direction:button.dataset.direction});status('Passo enviado. Confira o enquadramento no vídeo.');}
 catch(error){status(error.name==='TimeoutError'?'O comando demorou a responder. Use Parar e confira o vídeo.':error.message,true);}
 finally{setBusy(false);}
}));
stopButton.addEventListener('click',async()=>{
 if(!token)return;
 status('Enviando parada…');
 try{const result=await command('stop');status(result.acknowledged?'Parada confirmada.':'Parada enviada. Este firmware não retorna confirmação; confira o vídeo.');}
 catch(error){status('Não foi possível enviar a parada. Confira a conexão com a câmera.',true);}
});
function reloadVideo(){
 const source=document.querySelector('#quality').value==='camera_leve'?'camera_leve':'camera';
 const mode=document.querySelector('#playback').value;const stable=mode==='stable';
 document.querySelector('#video').src='__VIDEO_ORIGIN__/'+(mode==='fast'?'stream.html?mode=mse&src=':'player.html?mode='+mode+'&src=')+source;
 document.querySelector('#video-status').textContent=stable?'Preparando reserva de vídeo…':'';
}
document.querySelector('#quality').addEventListener('change',reloadVideo);
document.querySelector('#playback').addEventListener('change',reloadVideo);
document.querySelector('#reload').addEventListener('click',reloadVideo);
window.addEventListener('message',event=>{
 if(event.origin!=='__VIDEO_ORIGIN__'||event.source!==document.querySelector('#video').contentWindow)return;
 if(event.data?.type==='camera-video-metrics'&&token){command('playback',event.data.stats).catch(()=>{});}
 if(event.data?.type==='camera-video-status'&&typeof event.data.text==='string')document.querySelector('#video-status').textContent=event.data.text;
});
window.addEventListener('keydown',event=>{if(event.key==='Escape'&&token){event.preventDefault();stopButton.click();}});
fetch('/api/status').then(r=>{if(!r.ok)throw new Error();return r.json();}).then(data=>{
 token=data.csrf;ptzEnabled=data.ptz;setBusy(false);stopButton.disabled=!ptzEnabled;document.querySelector('#camera-address').textContent=data.ip;document.querySelector('#camera-firmware').textContent=data.firmware;status('Controles prontos. Esc também envia uma parada.');
}).catch(()=>status('Não foi possível conectar aos controles. Abra novamente pelo atalho Câmera local.',true));
