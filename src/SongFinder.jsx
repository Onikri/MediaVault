import {MOVE} from './motion-tokens.js';
import {useEffect,useRef,useState} from 'react';
import {AnimatePresence,motion,useReducedMotion} from 'motion/react';
import {ArrowUpRight,Download,FileAudio,LoaderCircle,Mic,Play,Square} from 'lucide-react';
import {SECONDS,clipFromFile,clipFromMicrophone,recognizeSong,songTrack} from './music-recognition.js';
import {saveSong} from './music-save.js';
import {playMusic} from './music-player.js';
import './song-finder.css';

const LABEL={idle:'Что за песня?',listen:'Слушаю…',ask:'Узнаю песню…'};
// Shazam for the site: ten seconds from the microphone or a file, then the song
// plays in our player at once.
export default function SongFinder({service}){
 const reduce=useReducedMotion(),[phase,setPhase]=useState('idle'),[left,setLeft]=useState(SECONDS),[found,setFound]=useState(null),[error,setError]=useState(''),[saving,setSaving]=useState(null),[saved,setSaved]=useState('');
 const abort=useRef(null),save=useRef(null),ring=useRef(null),picker=useRef(null);
 useEffect(()=>()=>{abort.current?.abort();save.current?.abort();},[]);
 const level=value=>ring.current?.style.setProperty('--level',value.toFixed(3));
 async function run(makeClip){
  abort.current?.abort();save.current?.abort();const controller=new AbortController();abort.current=controller;
  setError('');setFound(null);setSaving(null);setSaved('');
  try{
   const clip=await makeClip(controller.signal);if(controller.signal.aborted)return;
   setPhase('ask');const answer=await recognizeSong(service,clip,{signal:controller.signal});if(controller.signal.aborted)return;
   if(!answer)setError('Shazam не узнал эту песню. Возьми отрывок погромче или с припевом.');
   else{setFound(answer);playMusic(songTrack(answer.song,answer.best));}
  }catch(e){if(!controller.signal.aborted)setError(e.message||'Не удалось узнать песню.');}
  finally{if(!controller.signal.aborted)setPhase('idle');}
 }
 const listen=()=>run(signal=>{setPhase('listen');setLeft(SECONDS);return clipFromMicrophone({signal,onLevel:level,onTick:value=>setLeft(Math.ceil(value))});});
 const fromFile=file=>file&&run(()=>{setPhase('ask');return clipFromFile(file);});
 function stop(){abort.current?.abort();setPhase('idle');}
 async function keep(){
  const recording=found.best||found.recordings[0],controller=new AbortController();save.current=controller;setSaving(0);setSaved('');setError('');
  try{const where=await saveSong(service,recording.id,{title:found.song.title,artist:found.song.artist,signal:controller.signal,onProgress:setSaving});if(!controller.signal.aborted)setSaved(where==='folder'?'Сохранено в твою папку':'Сохранено в загрузки');}
  catch(e){if(!controller.signal.aborted)setError(e.message||'Не удалось сохранить песню.');}
  finally{if(!controller.signal.aborted)setSaving(null);}
 }
 const busy=phase!=='idle',others=found?.recordings.filter(r=>r!==found.best).slice(0,3)||[];
 return <section className="song-finder" aria-label="Узнать песню" data-phase={phase} onDragOver={e=>{if([...e.dataTransfer.items].some(i=>/^(audio|video)\//.test(i.type)))e.preventDefault();}} onDrop={e=>{const file=[...e.dataTransfer.files].find(f=>/^(audio|video)\//.test(f.type));if(file){e.preventDefault();e.stopPropagation();fromFile(file);}}}>
  <div className="song-finder-head">
   <button ref={ring} type="button" className="song-finder-mic" aria-label={phase==='listen'?'Остановить запись':'Узнать песню через микрофон'} disabled={phase==='ask'||!service?.request} onClick={phase==='listen'?stop:listen}>{phase==='ask'?<LoaderCircle className="song-finder-spin" size={26}/>:phase==='listen'?<Square size={20} fill="currentColor"/>:<Mic size={26}/>}</button>
   <div className="song-finder-text"><h3>{LABEL[phase]}</h3><p role="status">{phase==='listen'?<>Осталось <span className="song-finder-left">{left}</span> с</>:phase==='ask'?'Сверяем с Shazam и ищем запись на YouTube':service?.request?'Включи музыку рядом с микрофоном или выбери файл':'Войди, чтобы узнавать песни'}</p></div>
   <button type="button" className="btn btn-secondary" disabled={busy||!service?.request} onClick={()=>picker.current?.click()}><FileAudio size={16}/>Из файла</button>
   <input ref={picker} type="file" accept="audio/*,video/*" hidden onChange={e=>{fromFile(e.target.files?.[0]);e.target.value='';}}/>
  </div>
  {error&&<p className="song-finder-error" role="alert">{error}</p>}
  <AnimatePresence initial={false}>{found&&<motion.div key={found.song.id||found.song.title} className="song-finder-result" initial={reduce?false:{opacity:0,y:12}} animate={{opacity:1,y:0}} exit={{opacity:0}} transition={reduce?{duration:0}:MOVE}>
   {found.song.cover&&<img src={found.song.cover} alt="" width="112" height="112" referrerPolicy="no-referrer"/>}
   <div className="song-finder-song" translate="no"><strong>{found.song.title}</strong><span>{found.song.artist}</span><small>{[found.song.album,found.song.year,found.song.genre].filter(Boolean).join(' · ')}</small></div>
   <div className="song-finder-actions">
    <button type="button" className="btn btn-primary" onClick={()=>playMusic(songTrack(found.song,found.best))}><Play size={16} fill="currentColor"/>Слушать</button>
    {found.recordings.length>0&&<button type="button" className="btn btn-secondary" disabled={saving!==null} onClick={keep}><Download size={16}/>{saving===null?'Скачать':saving?Math.round(saving*100)+'%':'Готовим…'}</button>}
    {found.song.shazamUrl&&<a className="btn btn-secondary" href={found.song.shazamUrl} target="_blank" rel="noopener noreferrer">Shazam<ArrowUpRight size={16}/></a>}
    {saved&&<span className="song-finder-saved" role="status">{saved}</span>}
   </div>
   {others.length>0&&<div className="song-finder-others"><h4>Другие записи на YouTube</h4>{others.map(r=><button key={r.id} type="button" onClick={()=>playMusic(songTrack(found.song,r))}><Play size={14} fill="currentColor"/><span translate="no">{r.title}</span><small translate="no">{r.author} · {r.duration}</small></button>)}</div>}
  </motion.div>}</AnimatePresence>
 </section>;
}
