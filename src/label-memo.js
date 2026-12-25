// Labels repeat thousands of times per render (rules, facets, every card), and
// each pass runs several Unicode regular expressions. Results depend only on
// the string, so they are kept; the oldest half goes when the store is full.
export function memoLabel(compute,limit=40000){
 const known=new Map();
 return value=>{
  if(typeof value!=='string')return compute(value);
  let result=known.get(value);
  if(result===undefined){
   result=compute(value);
   if(known.size>=limit){let drop=limit/2;for(const key of known.keys()){if(drop--<=0)break;known.delete(key);}}
   known.set(value,result);
  }
  return result;
 };
}
