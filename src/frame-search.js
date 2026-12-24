// Films, series and doramas by a frame. trace.moe knows only anime, so a frame
// it does not recognise goes to our server: a model proposes names and the film
// catalogue confirms them. The result is a guess and is shown as one.
import {catalogItem} from './catalog.js';
import {isDorama} from './doramas.js';
const LIMIT=460*1024;
export async function shrinkFrame(file){
 const bitmap=await createImageBitmap(file),canvas=document.createElement('canvas');
 try{
  for(const [side,quality] of [[1280,.84],[1024,.8],[800,.72]]){
   const scale=Math.min(1,side/Math.max(bitmap.width,bitmap.height));canvas.width=Math.round(bitmap.width*scale);canvas.height=Math.round(bitmap.height*scale);
   canvas.getContext('2d').drawImage(bitmap,0,0,canvas.width,canvas.height);
   const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',quality));
   if(blob&&blob.size<=LIMIT)return blob;
  }
 }finally{bitmap.close?.();}
 throw Error('Не удалось подготовить кадр.');
}
export const canSearchFilms=service=>!!service?.request&&service.session?.frameSearch===true;
export const filmLabel=item=>item.kind==='movie'?'Фильм':isDorama(item)?'Дорама':'Сериал';
export function filmMatches(data){
 return (Array.isArray(data?.matches)?data.matches:[]).filter(row=>row?.item?.title&&['movie','tv'].includes(row.item.kind)).slice(0,4)
  .map(row=>({key:row.item.id,item:catalogItem(row.item),likely:row.confidence==='high',why:String(row.why||'')}));
}
export async function searchFilmFrame(service,file,{signal,shrink=shrinkFrame}={}){
 const body=await shrink(file);
 return filmMatches(await service.request('/discovery/frame',{method:'POST',body,signal:AbortSignal.any([signal,AbortSignal.timeout(45000)].filter(Boolean))}));
}
