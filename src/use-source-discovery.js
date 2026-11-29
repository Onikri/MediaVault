import {useEffect,useRef,useState} from 'react';
import {guestLocked,GUEST_LOCKED} from './guest-session.js';
import {adultCard} from './source-genres.js';

// One discovery per work at a time. Every view of the same title (the player
// on the page and the save window) follows the same search and shares its
// snapshots, and a finished search is reused for a few minutes, so opening the
// save window never repeats a full discovery on the server. Retry refreshes.
const searches=new Map(),FRESH=5*60*1000;
function share(key){
 let search=searches.get(key);
 if(!search){search={data:null,error:'',done:false,at:0,listeners:new Set(),controller:null};searches.set(key,search);}
 return search;
}
function publish(search){for(const listener of search.listeners)listener(search);}
function prune(){for(const [key,search] of searches)if(!search.listeners.size&&(!search.done||Date.now()-search.at>FRESH))searches.delete(key);while(searches.size>20)searches.delete(searches.keys().next().value);}

export const INDEXED_VIDEO=new Set(['hanime','hanime1','hentaimama','watchhentai','ohentai','hentaihaven','hentaihaven-rule34']);
export function indexedVideoSources(item){
 return (Array.isArray(item?.indexedSources)?item.indexedSources:[]).filter(s=>INDEXED_VIDEO.has(s?.provider)&&typeof s.url==='string'&&s.url.startsWith('https://')&&s.url.length<=2048).slice(0,8).map(s=>({provider:s.provider,url:s.url}));
}
export default function useSourceDiscovery(item,service){
  const [data,setData]=useState(null),[loading,setLoading]=useState(false),[error,setError]=useState('');
  const retrySearch=useRef(null);
  // Index rows of catalogued video sites are their own series pages: the
  // server inspects them directly instead of re-finding the card by title.
  const sourceURL=item?.provider==='hentaichan-video'||INDEXED_VIDEO.has(item?.provider)?(item.sourceURL||item.sourceUrl):undefined;
  const indexedSources=indexedVideoSources(item);
  const externalIds=JSON.stringify(item?.ids||{});
  useEffect(()=>{
    setData(null);setError('');setLoading(false);
    if(!item||!['anime','tv','movie'].includes(item.kind)||(!service.session?.serverVersion&&service.status!=='connected'))return;
    if(guestLocked(service.session,item)){setError(GUEST_LOCKED);return;}
    if(service.session?.serverVersion&&service.session.serverVersion<7){setError('Сервер импорта нужно обновить для полного списка озвучек и качеств.');return;}
    const title=Object.fromEntries(['id','ids','title','titles','aliases','year','startDate','kind','format'].map(key=>[key,item[key]]));
    if(sourceURL){title.provider=item.provider;title.sourceURL=sourceURL;}
    if(indexedSources.length)title.indexedSources=indexedSources;
    const adult=adultCard(item);if(adult!==null)title.adult=adult;
    // Keyed like the effect: the same work, not its (late-arriving) aliases.
    const key=String(service.server||'')+'|'+JSON.stringify([item.id,item.kind,item.ids||{},item.startDate||item.year||null,sourceURL||'',indexedSources.map(s=>s.url)]);
    const search=share(key);
    const listener=value=>{setData(value.data);setError(value.error);setLoading(!value.done);};
    search.listeners.add(listener);
    function start(refresh){
      if(search.controller&&(!refresh||search.refreshing))return;
      search.controller?.abort();
      const controller=new AbortController();
      const retain=refresh&&!!search.data?.voices?.length;
      Object.assign(search,{error:'',done:false,controller,refreshing:refresh});publish(search);
      run(controller,refresh,retain).catch(cause=>{if(!controller.signal.aborted)search.error=cause.message;})
        .finally(()=>{if(controller.signal.aborted)return;search.done=true;search.at=Date.now();search.controller=null;publish(search);});
    }
    const run=async(controller,refresh,retain)=>{
      let value,continuing=false,previousProgress=-1,stalled=0;
      do{
        value=await service.request('/sources/discover',{method:'POST',body:{title,refresh:refresh||continuing,continuing},signal:AbortSignal.any([controller.signal,AbortSignal.timeout(90000)])});
        if(controller.signal.aborted)return;
        // A retry can return an empty or incomplete snapshot while providers
        // are still responding. Keep the menu populated until it settles.
        continuing=!!value.pending;
        if(!retain||!continuing){search.data=value;publish(search);}
        stalled=continuing&&value.progress===previousProgress?stalled+1:0;previousProgress=value.progress;
        if(stalled>=90)throw Error('Часть источников перестала отвечать. Найденные переводы сохранены; можно повторить проверку позже.');
        if(continuing)await new Promise(resolve=>{const timer=setTimeout(done,600);function done(){clearTimeout(timer);controller.signal.removeEventListener('abort',done);resolve();}controller.signal.addEventListener('abort',done,{once:true});});
      }while(continuing);
    };
    retrySearch.current=()=>start(true);
    if(search.controller||search.done&&!search.error&&Date.now()-search.at<FRESH)listener(search);
    else start(false);
    return()=>{
      retrySearch.current=null;
      search.listeners.delete(listener);
      // The last view leaving stops an unfinished search; while another view
      // still follows it, the search keeps running for that view.
      if(!search.listeners.size&&search.controller&&!search.done){search.controller.abort();searches.delete(key);}
      prune();
    };
  },[item?.id,item?.year,item?.startDate,externalIds,sourceURL,JSON.stringify(indexedSources),service.server,service.session?.serverVersion||service.status==='connected']);
  return {data,loading,error,retry:()=>retrySearch.current?.()};
}
