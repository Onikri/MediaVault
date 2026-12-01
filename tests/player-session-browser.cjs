const assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path'),{execFileSync}=require('node:child_process'),{chromium}=require('playwright');
let browser,vite,last;
const fixtureUrl='/.codex-local/test-output/player-session',dir=path.join(process.cwd(),fixtureUrl);
(async()=>{
 const root=process.cwd();await fs.mkdir(dir,{recursive:true});
 execFileSync('ffmpeg',['-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=8','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','30','-c:v','libx264','-c:a','aac','-preset','ultrafast','-pix_fmt','yuv420p','-movflags','+faststart','-y',path.join(dir,'player-session.mp4')]);
 await fs.writeFile(path.join(dir,'player-session.html'),'<meta name="viewport" content="width=device-width"><div id="root"></div><script type="module" src="./player-session.jsx"></script>');
 await fs.writeFile(path.join(dir,'player-session.jsx'),`
 import React,{useState}from'react';import{createRoot}from'react-dom/client';import Player from'/src/MediaVaultPlayer.jsx';import{useMediaVaultPlayer}from'/src/player-session.js';import'/src/styles.css';
 window.counts={setup:0,stop:0,abort:0,play:0};window.MEDIA_VAULT_CONFIG={};
 const item={id:'core',name:'Проверка React-плеера',category:'video'};
 const extension={id:'fixture',slot:'overlay',setup({on,signal}){window.counts.setup++;on('play',()=>window.counts.play++);signal.addEventListener('abort',()=>window.counts.abort++);return()=>window.counts.stop++;},Component:()=>{const api=useMediaVaultPlayer();return <button id="extension-seek" onClick={()=>api.seek(9)}>Модуль перемотки</button>;}};
 function Demo(){const[revision,setRevision]=useState(0),[enabled,setEnabled]=useState(true),[mounted,setMounted]=useState(true);return <><div className="app-header" style={{position:'fixed',top:0,left:0,width:'100%',height:56,minHeight:0,padding:0,zIndex:100,background:'#17171b'}}>Навигация</div><header id="outside" style={{height:220}}>Страница тайтла</header><main style={{maxWidth:900,margin:'0 auto'}}>{mounted&&<Player item={{...item,revision}} source="${fixtureUrl}/player-session.mp4" catalog={{items:[item]}} userId="test" libraryId="core" extensions={enabled?[extension]:[]} apiRef={api=>window.player=api}/>}<button id="rerender" onClick={()=>setRevision(n=>n+1)}>Сведения</button><button id="module" onClick={()=>setEnabled(v=>!v)}>Модуль</button><button id="unmount" onClick={()=>setMounted(false)}>Закрыть</button><div style={{height:1400}}/></main></>;}createRoot(document.getElementById('root')).render(<Demo/>);
 document.addEventListener('contextmenu',e=>window.contextTarget=e.target.tagName);
 `);
 const {createServer}=await import('vite');vite=await createServer({root,logLevel:'error',cacheDir:'.codex-local/player-session-vite',server:{watch:null,host:'127.0.0.1',port:0,strictPort:false}});await vite.listen();
 browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox','--enable-unsafe-swiftshader']});
 for(const width of [390,1440]){
  const page=await browser.newPage({viewport:{width,height:900}}),errors=[];last=page;page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>{
   const outputs=new Map(),{connect,disconnect}=AudioNode.prototype;
   AudioNode.prototype.connect=function(destination,...args){
    if(destination===this.context.destination&&!outputs.has(this)){
     const analyser=this.context.createAnalyser();
     outputs.set(this,analyser);connect.call(this,analyser);
    }
    return connect.call(this,destination,...args);
   };
   AudioNode.prototype.disconnect=function(...args){
    if(!args.length)outputs.delete(this);
    return disconnect.apply(this,args);
   };
   window.outputRms=()=>Math.max(0,...Array.from(outputs.values(),node=>{
    const samples=new Float32Array(node.fftSize);node.getFloatTimeDomainData(samples);
    return Math.sqrt(samples.reduce((sum,value)=>sum+value*value,0)/samples.length);
   }));
  });
  await page.goto('http://127.0.0.1:'+vite.httpServer.address().port+fixtureUrl+'/player-session.html');
  const video=page.locator('.mv-player-media');await page.waitForFunction(()=>window.player?.media?.readyState>=2);
  const sampleVolume=()=>page.evaluate(async()=>{
   await new Promise(resolve=>setTimeout(resolve,150));
   const values=[];
   for(let i=0;i<5;i++){
    values.push(window.outputRms());
    await new Promise(resolve=>setTimeout(resolve,24));
   }
   return values.reduce((sum,value)=>sum+value,0)/values.length;
  });
  await page.evaluate(()=>{window.originalVideo=window.player.media;window.originalRoot=window.player.root;});
  await video.click({position:{x:50,y:50}});await page.waitForFunction(()=>window.player.getSnapshot().playing);
  await page.waitForFunction(()=>window.player.media.currentTime>.2);
  await page.locator('#rerender').click();assert.equal(await page.evaluate(()=>window.originalVideo===window.player.media&&window.originalRoot===window.player.root),true);
  assert.equal(await page.evaluate(()=>window.counts.setup),1,'Re-rendering does not restart modules');
  await page.evaluate(()=>window.player.pause());await video.click({button:'right',position:{x:50,y:50}});assert.equal(await page.evaluate(()=>window.contextTarget),'VIDEO','The actual video receives the context menu');await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'Настройки плеера',exact:true}).click();const menu=page.getByRole('dialog',{name:'Настройки просмотра'});await menu.waitFor();await page.waitForTimeout(350);
  const offset=()=>menu.evaluate(n=>{const p=n.closest('.mv-player').getBoundingClientRect(),r=n.getBoundingClientRect();return {x:r.x-p.x,y:r.y-p.y,width:r.width,height:r.height,inside:r.x>=p.x&&r.right<=p.right+1&&r.y>=p.y&&r.bottom<=p.bottom+1};});
  const before=await offset();await page.evaluate(()=>scrollBy(0,80));await page.waitForTimeout(100);const after=await offset();assert.ok(before.inside&&after.inside);assert.ok(Math.abs(before.y-after.y)<1,'Menu scrolls with its player, not with the viewport');
  await page.keyboard.press('Escape');await menu.waitFor({state:'hidden'});
  await page.evaluate(()=>scrollTo(0,220));await page.getByRole('button',{name:'Настройки плеера',exact:true}).click();await menu.waitFor();await page.waitForTimeout(350);if(width<=640){assert.ok(await menu.evaluate(n=>n.classList.contains('is-sheet')&&Math.abs(n.getBoundingClientRect().bottom-innerHeight)<2),'Phone settings are a bottom sheet');await page.locator('.player-popover-scrim.is-sheet').click({position:{x:20,y:20}});await menu.waitFor({state:'hidden'});}else{assert.ok(await menu.evaluate(n=>n.getBoundingClientRect().top>=document.querySelector('.app-header').getBoundingClientRect().bottom),'Player menus clear the fixed site header');await page.locator('#rerender').click();await menu.waitFor({state:'hidden'});assert.equal(await page.locator('#rerender').evaluate(n=>document.activeElement===n),true,'An outside click closes the local menu without stealing focus');}
  await page.evaluate(()=>{scrollTo(0,0);window.player.theater(true);});await page.waitForFunction(()=>document.querySelector('.player-theater-dimmed'));
  assert.equal(await video.evaluate(n=>{for(let p=n;p;p=p.parentElement)if(+getComputedStyle(p).opacity<.99)return false;return true;}),true,'Theater never dims an ancestor of its video');
  await page.waitForFunction(()=>+getComputedStyle(document.querySelector('#outside')).opacity<=.161);
  await page.locator('.mv-player').focus();await page.keyboard.press('Escape');await page.waitForFunction(()=>!document.querySelector('.player-theater-dimmed'));
  await page.evaluate(()=>window.player.pause());await page.locator('.mv-player').hover();
  const rail=page.getByRole('slider',{name:'Перемотка видео',exact:true}),bounds=await rail.boundingBox(),target=await video.evaluate(v=>v.duration*.4);
  await rail.click({position:{x:bounds.width*.4,y:bounds.height/2}});
  assert.ok(Math.abs(await video.evaluate(v=>v.currentTime)-target)<.25,'First click seeks to the absolute pointer position');
  assert.equal(await page.locator('.mv-resume').count(),0,'Paused video has no duplicate continue prompt');
  await page.locator('#extension-seek').click();assert.ok(Math.abs(await video.evaluate(v=>v.currentTime)-9)<.1);
  await page.evaluate(()=>window.player.preferences({speed:1.5,volume:.4}));await page.waitForFunction(()=>window.player.media.playbackRate===1.5&&window.player.media.volume===.4);
  await page.evaluate(()=>window.player.play());await page.waitForFunction(()=>window.player.media.currentTime>9.1);
  await page.locator('#module').click();assert.deepEqual(await page.evaluate(()=>[window.counts.stop,window.counts.abort]),[1,1]);assert.equal(await page.locator('#extension-seek').count(),0);
  const events=await page.evaluate(()=>window.counts.play);await page.evaluate(async()=>{window.player.pause();await window.player.play();});assert.equal(await page.evaluate(()=>window.counts.play),events,'Removed modules have no media listeners');
  assert.equal(await page.evaluate(()=>window.originalVideo===window.player.media),true);
  if(width===390){
   const touch=await page.context().newCDPSession(page);await touch.send('Emulation.setTouchEmulationEnabled',{enabled:true,maxTouchPoints:1});await touch.send('Emulation.setCPUThrottlingRate',{rate:4});
   // A real touch must work on hybrid devices even when media queries prefer a mouse.
   await page.evaluate(()=>{window.originalMatchMedia=window.matchMedia;window.matchMedia=query=>{const result=window.originalMatchMedia.call(window,query);if(query.includes('pointer'))Object.defineProperty(result,'matches',{value:false});return result;};});
   await page.evaluate(()=>window.player.pause());
   const rect=await video.boundingBox(),vx=rect.x+rect.width*.85,vy=rect.y+rect.height*.5;
   await touch.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:vx,y:vy}]});await touch.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:vx,y:vy-40}]});await touch.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
   // The new volume reaches the element through a React effect, after the gesture ends.
   await page.waitForFunction(()=>window.player.media.volume>.4,null,{timeout:5000}).catch(()=>assert.fail('Touch volume works independently of pointer media queries'));
   for(let i=0;i<4;i++){
    const r=await video.boundingBox(),x=r.x+r.width*.5,y=r.y+r.height*.3;
    await touch.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y}]});await touch.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
    await page.waitForFunction(expected=>window.player.getSnapshot().playing===expected,i%2===0);
   }
   await page.evaluate(()=>window.matchMedia=window.originalMatchMedia);await touch.send('Emulation.setCPUThrottlingRate',{rate:1});await touch.send('Emulation.setTouchEmulationEnabled',{enabled:false});
  }
  await page.evaluate(()=>window.player.play());
  await page.getByRole('button',{name:'Настройки плеера',exact:true}).click();
  await menu.getByRole('button',{name:/^Громкость/}).click();
  const volume=menu.getByRole('slider',{name:'Громкость'});await volume.press('End');
  await page.waitForFunction(()=>window.player.getSnapshot().volume===2&&window.outputRms()>.13);
  const boosted=await sampleVolume();
  assert.equal(await volume.inputValue(),'2');
  await page.keyboard.press('Escape');await page.keyboard.press('Escape');await menu.waitFor({state:'hidden'});
  const mute=page.locator('.mvx-volume button');await mute.click();await page.waitForFunction(()=>window.player.getSnapshot().muted&&window.outputRms()<.001);
  await mute.click();await page.waitForFunction(()=>!window.player.getSnapshot().muted&&window.outputRms()>.13);
  assert.equal(await page.evaluate(()=>JSON.parse(localStorage.getItem('mediavault_player_preferences_v1')).volume),2);
  await page.evaluate(()=>window.player.preferences({volume:1}));
  await page.waitForFunction(()=>window.player.getSnapshot().volume===1&&window.outputRms()>.05&&window.outputRms()<.11);
  const unity=await sampleVolume();
  assert.ok(boosted/unity>1.8&&boosted/unity<2.2,`The rendered audio amplitude doubles at 200% (${boosted} / ${unity})`);
  assert.equal(await page.evaluate(()=>window.player.media===window.originalVideo),true,'Boost never replaces the video');
  await page.locator('.mv-player').focus();await page.keyboard.press('ArrowUp');
  await page.waitForFunction(()=>window.player.getSnapshot().volume===1.05);
  await page.evaluate(()=>window.player.pause());await page.locator('.mv-player').focus();await page.keyboard.press('k');await page.waitForFunction(()=>window.player.getSnapshot().playing);
  await page.evaluate(()=>window.player.theater(true));await page.locator('#unmount').evaluate(n=>n.click());await page.waitForFunction(()=>!document.querySelector('.mv-player'));assert.equal(await page.locator('.player-theater-dimmed').count(),0);
  assert.deepEqual(errors,[]);console.log('PASS React player identity, menus, commands, extension lifecycle and measured volume boost '+width);await page.close();
 }
})().catch(async error=>{console.error(error);if(last)await last.screenshot({path:path.join(dir,'failure.png')}).catch(()=>{});process.exitCode=1;}).finally(async()=>{await browser?.close();await vite?.close();for(const f of ['player-session.html','player-session.jsx'])await fs.rm(path.join(dir,f),{force:true});});
