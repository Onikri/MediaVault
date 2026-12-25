// While the page scrolls under a still cursor, every card it passes would start
// and cancel its hover: tilt, glow, caption and trailer timers. That was most of
// the scrolling cost. A transparent layer takes the pointer during the scroll
// and leaves right after it, so the card under the cursor lights up once.
export function installScrollShield(win=window,rest=90){
 if(!win.matchMedia?.('(hover:hover) and (pointer:fine)').matches)return()=>{};
 const doc=win.document,shield=doc.createElement('div');
 shield.setAttribute('aria-hidden','true');shield.dataset.scrollShield='';
 shield.style.cssText='position:fixed;inset:0;z-index:2147483000;display:none';
 doc.body.append(shield);
 let timer=0,pressed=false,shown=false;
 const hide=()=>{win.clearTimeout(timer);timer=0;if(shown){shown=false;shield.style.display='none';}};
 const scroll=()=>{if(pressed)return;if(!shown){shown=true;shield.style.display='block';}win.clearTimeout(timer);timer=win.setTimeout(hide,rest);};
 // A press that lands in that short tail still reaches the control beneath it.
 const down=event=>{
  pressed=true;if(event.target!==shield)return;
  hide();const target=doc.elementFromPoint(event.clientX,event.clientY)?.closest('a[href],button,input,select,textarea,label,[role=button],[role=tab]');
  if(!target||event.button!==0)return;
  event.preventDefault();
  win.addEventListener('pointerup',up=>{if(target.contains(doc.elementFromPoint(up.clientX,up.clientY))){target.focus?.({preventScroll:true});target.click();}},{once:true,capture:true});
 };
 const release=()=>{pressed=false;};
 win.addEventListener('scroll',scroll,{passive:true});
 win.addEventListener('pointerdown',down,true);
 win.addEventListener('pointerup',release,true);win.addEventListener('pointercancel',release,true);
 return()=>{hide();shield.remove();win.removeEventListener('scroll',scroll);win.removeEventListener('pointerdown',down,true);win.removeEventListener('pointerup',release,true);win.removeEventListener('pointercancel',release,true);};
}
