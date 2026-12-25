// Saves the song that plays through our server as an ordinary file.
import {deliverFile} from './device-library.js';
import {openYouTubeAudio} from './youtube-audio.js';
const PART=4*1024*1024,LIMIT=256*1024*1024;
const EXTENSIONS={'audio/mp4':'m4a','audio/webm':'webm','audio/mpeg':'mp3','audio/ogg':'ogg','audio/flac':'flac','audio/wav':'wav','audio/aac':'aac'};
export const songFileName=(title,artist,mime)=>[artist,title].filter(Boolean).join(' — ')+'.'+(EXTENSIONS[mime]||'m4a');
// YouTube slows down one long answer but serves ranges at full speed.
export async function readAudio(url,{signal,onProgress=()=>{},fetcher=fetch}={}){
 const parts=[];let at=0,total=Infinity,mime='';
 while(at<total){
  const response=await fetcher(url,{headers:{Range:'bytes='+at+'-'+(at+PART-1)},credentials:'omit',signal:AbortSignal.any([signal,AbortSignal.timeout(60000)].filter(Boolean))});
  if(!response.ok)throw Error('Источник не отдал песню целиком. Повтори сохранение.');
  mime=(response.headers.get('Content-Type')||'').split(';')[0];
  const part=await response.blob(),range=/^bytes (\d+)-(\d+)\/(\d+)$/.exec(response.headers.get('Content-Range')||'');
  if(response.status===206&&(!range||Number(range[1])!==at||!part.size))throw Error('Источник отдал песню с пропуском. Повтори сохранение.');
  parts.push(part);at+=part.size;total=response.status===206?Number(range[3]):at;
  if(total>LIMIT)throw Error('Песня больше 256 МБ.');
  onProgress(Math.min(1,at/total));
 }
 return new Blob(parts,{type:mime});
}
export async function saveAudio(url,{title,artist='',signal,onProgress}={}){
 const blob=await readAudio(url,{signal,onProgress});
 return deliverFile(blob,songFileName(title,artist,blob.type),{kind:'music'});
}
export async function saveSong(service,youtubeId,{title,artist='',signal,onProgress}={}){
 // Its own client id: opening the file must not close what the player is playing.
 const lease=await openYouTubeAudio(service,youtubeId,{signal:AbortSignal.any([signal,AbortSignal.timeout(75000)].filter(Boolean)),separate:true});
 try{return await saveAudio(lease.streamUrl,{title,artist,signal,onProgress});}finally{lease.close();}
}
