import {useEffect,useRef,useState} from 'react';

const MAX_BOOST=2;

export function playerVolume(value,max=MAX_BOOST){
 const number=typeof value==='number'||typeof value==='string'&&value.trim()?Number(value):1;
 return Number.isFinite(number)?Math.max(0,Math.min(max,number)):1;
}

function createGraph(Context){
 const context=new Context();
 const gain=context.createGain(),limiter=context.createDynamicsCompressor();
 limiter.threshold.value=-3;
 limiter.knee.value=6;
 limiter.ratio.value=16;
 limiter.attack.value=.003;
 limiter.release.value=.15;
 limiter.connect(context.destination);
 gain.connect(context.destination);
 return {context,gain,limiter,inputs:new Map(),limiting:false,resume:null};
}

function audioContext(){
 const agent=navigator.userAgent;
 // WebKit can deliver silence to Web Audio for HLS, including ManagedMediaSource.
 // A player can switch between files and HLS without replacing the video node.
 if(/iPhone|iPad|iPod/.test(agent)||/AppleWebKit/.test(agent)&&!/Chrome|Chromium|Edg|OPR/.test(agent))return null;
 return globalThis.AudioContext||globalThis.webkitAudioContext;
}

// Creating a MediaElementAudioSourceNode permanently reroutes that element's
// audio. Wait for a running context, then keep the route across stream changes.
export default function usePlayerVolume({videoRef,source,audioRef,audioSource,value}){
 const Context=audioContext();
 const graph=useRef(null),[unavailable,setUnavailable]=useState(false);
 const max=Context&&!unavailable?MAX_BOOST:1;
 const volume=playerVolume(value,max);

 useEffect(()=>()=>{const current=graph.current;graph.current=null;current?.context.close().catch(()=>{});},[]);
 useEffect(()=>{
  const media=[videoRef.current,audioRef.current].filter(Boolean);
  if(!media.length)return;
  let closed=false;
  function apply(){
   if(closed)return;
   const current=graph.current;
   if(current){
    for(const [element,input] of current.inputs)if(!media.includes(element)){
     input.disconnect();
     current.inputs.delete(element);
    }
    const boosted=volume>1;
    if(current.limiting!==boosted){
     current.gain.disconnect();
     current.gain.connect(boosted?current.limiter:current.context.destination);
     current.limiting=boosted;
    }
    current.gain.gain.setTargetAtTime(volume,current.context.currentTime,.01);
    if(boosted&&current.context.state==='running'){
     for(const element of media)if(!current.inputs.has(element)){
      try{
       const input=current.context.createMediaElementSource(element);
       input.connect(current.gain);
       current.inputs.set(element,input);
      }catch{setUnavailable(true);}
     }
    }
   }
   for(const element of media){
    const nativeVolume=current?.inputs.has(element)?1:Math.min(1,volume);
    if(element.volume!==nativeVolume)element.volume=nativeVolume;
   }
  }
  function enable(){
   if(closed||!Context||volume<=1&&!graph.current)return;
   if(!graph.current){
    // Leave the native path at 100% until the browser allows audio processing.
    if(navigator.userActivation?.hasBeenActive===false)return;
    try{graph.current=createGraph(Context);}catch{setUnavailable(true);return;}
   }
   const current=graph.current;
   if(current.context.state==='running'){apply();return;}
   current.resume??=current.context.resume().catch(()=>{}).finally(()=>{current.resume=null;});
   current.resume.then(apply);
  }
  apply();
  if(volume>1||graph.current){
   enable();
   window.addEventListener('pointerup',enable,true);
   window.addEventListener('keydown',enable,true);
   for(const element of media)element.addEventListener('play',enable);
  }
  return()=>{
   closed=true;
   window.removeEventListener('pointerup',enable,true);
   window.removeEventListener('keydown',enable,true);
   for(const element of media)element.removeEventListener('play',enable);
  };
 },[videoRef,source,audioRef,audioSource,volume,Context]);

 return {volume,max};
}

