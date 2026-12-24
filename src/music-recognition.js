// «Что за песня?»: the browser cuts ten seconds out of the microphone or a file,
// turns them into 16 kHz mono WAV and sends only that clip to our server, which
// asks Shazam. The original file never leaves the device.
export const RATE=16000,SECONDS=10;
const MAX_FILE=300*1024*1024;

export function wavClip(samples,rate=RATE){
 const bytes=new ArrayBuffer(44+samples.length*2),view=new DataView(bytes),text=(at,value)=>[...value].forEach((c,i)=>view.setUint8(at+i,c.charCodeAt(0)));
 text(0,'RIFF');view.setUint32(4,36+samples.length*2,true);text(8,'WAVEfmt ');view.setUint32(16,16,true);view.setUint16(20,1,true);view.setUint16(22,1,true);
 view.setUint32(24,rate,true);view.setUint32(28,rate*2,true);view.setUint16(32,2,true);view.setUint16(34,16,true);text(36,'data');view.setUint32(40,samples.length*2,true);
 for(let i=0;i<samples.length;i++){const v=Math.max(-1,Math.min(1,samples[i]));view.setInt16(44+i*2,v<0?v*0x8000:v*0x7fff,true);}
 return new Blob([bytes],{type:'audio/wav'});
}
// A song is easier to recognise past its intro, so a file is sampled a third in.
export function clipOffset(duration,seconds=SECONDS){return duration>seconds*2?Math.min(duration/3,duration-seconds):Math.max(0,(duration-seconds)/2);}
async function toWav(buffer,offset=0){
 const length=Math.min(SECONDS,buffer.duration-offset);
 if(length<3)throw Error('Отрывок слишком короткий: нужно хотя бы 3 секунды.');
 const offline=new OfflineAudioContext(1,Math.floor(length*RATE),RATE),node=offline.createBufferSource();
 node.buffer=buffer;node.connect(offline.destination);node.start(0,offset,length);
 return wavClip((await offline.startRendering()).getChannelData(0));
}
async function decode(data){
 const context=new AudioContext();
 try{return await context.decodeAudioData(data);}
 catch{throw Error('Браузер не смог прочитать звук из этого файла.');}
 finally{context.close().catch(()=>{});}
}
export async function clipFromFile(file){
 if(!/^(audio|video)\//.test(file?.type||'')&&!/\.(mp3|m4a|aac|ogg|opus|flac|wav|mp4|webm|mkv|mov)$/i.test(file?.name||''))throw Error('Нужен аудио- или видеофайл.');
 if(file.size>MAX_FILE)throw Error('Файл больше 300 МБ. Возьми отрывок покороче.');
 const buffer=await decode(await file.arrayBuffer());
 return toWav(buffer,clipOffset(buffer.duration));
}
const microphoneError=error=>error?.name==='NotAllowedError'?'Браузер не дал доступ к микрофону. Разреши его для сайта и попробуй снова.':error?.name==='NotFoundError'?'Микрофон не найден. Выбери аудиофайл.':'Не удалось включить микрофон.';
export async function clipFromMicrophone({signal,onLevel=()=>{},onTick=()=>{}}={}){
 if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder)throw Error('Этот браузер не умеет записывать звук. Выбери аудиофайл.');
 // Call processing removes music as «noise», so it is switched off.
 let stream;try{stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:false,noiseSuppression:false,autoGainControl:false}});}catch(error){throw Error(microphoneError(error));}
 const context=new AudioContext(),meter=context.createAnalyser(),levels=new Uint8Array(256),started=performance.now();let frame=0;
 meter.fftSize=512;context.createMediaStreamSource(stream).connect(meter);
 const draw=()=>{meter.getByteTimeDomainData(levels);let peak=0;for(const v of levels)peak=Math.max(peak,Math.abs(v-128));onLevel(Math.min(1,peak/90));onTick(Math.max(0,SECONDS-(performance.now()-started)/1000));frame=requestAnimationFrame(draw);};
 try{
  signal?.throwIfAborted();
  const recorder=new MediaRecorder(stream),parts=[];
  const finished=new Promise((resolve,reject)=>{recorder.ondataavailable=e=>e.data.size&&parts.push(e.data);recorder.onstop=resolve;recorder.onerror=()=>reject(Error('Запись прервалась. Попробуй ещё раз.'));});
  recorder.start();draw();
  const timer=setTimeout(()=>recorder.state!=='inactive'&&recorder.stop(),(SECONDS+.3)*1000),stop=()=>{clearTimeout(timer);if(recorder.state!=='inactive')recorder.stop();};
  signal?.addEventListener('abort',stop,{once:true});
  await finished;clearTimeout(timer);signal?.throwIfAborted();
  return await toWav(await decode(await new Blob(parts,{type:recorder.mimeType}).arrayBuffer()));
 }finally{cancelAnimationFrame(frame);onLevel(0);stream.getTracks().forEach(track=>track.stop());context.close().catch(()=>{});}
}
export async function recognizeSong(service,clip,{signal}={}){
 if(!service?.request)throw Error('Войди, чтобы узнавать песни.');
 const data=await service.request('/music/recognize',{method:'POST',body:clip,signal:AbortSignal.any([signal,AbortSignal.timeout(45000)].filter(Boolean))});
 if(!data?.found||!data.song?.title)return null;
 const recordings=(Array.isArray(data.recordings)?data.recordings:[]).filter(r=>/^[\w-]{11}$/.test(r?.id||''));
 return {song:data.song,recordings,best:recordings.find(r=>r.id===data.best)||null};
}
// The best YouTube record plays at once; without a confident match the player
// searches by title itself and offers the alternatives.
export function songTrack(song,recording){
 return {id:'shazam:'+(song.id||song.title)+(recording?':'+recording.id:''),title:song.title,artists:song.artist?[song.artist]:[],cover:song.cover||undefined,...(recording?{youtubeId:recording.id}:{}),source:'youtube'};
}
