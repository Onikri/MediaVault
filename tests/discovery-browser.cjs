// «Дорамы», a film by its frame and a song by its sound in a real Chromium.
// trace.moe, Shazam, YouTube and the server are fixtures: this checks our
// interface and requests, not the quality of recognition.
const assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path'),{execFileSync}=require('node:child_process'),{chromium}=require('playwright');
const ROOT=path.resolve(__dirname,'..'),DIR=path.join(ROOT,'.codex-local/test-output/discovery'),BASE='/.codex-local/test-output/discovery/';let browser,vite,last;
const POSTER='<svg xmlns="http://www.w3.org/2000/svg" width="300" height="450"><rect width="300" height="450" fill="#37506b"/><circle cx="150" cy="190" r="90" fill="#d9a441"/></svg>';
(async()=>{
 await fs.mkdir(DIR,{recursive:true});
 const audioPath=path.join(DIR,'song.m4a'),framePath=path.join(DIR,'frame.png');
 execFileSync('ffmpeg',['-v','error','-f','lavfi','-i','sine=frequency=440:duration=24','-c:a','aac','-movflags','+faststart','-y',audioPath]);
 execFileSync('ffmpeg',['-v','error','-f','lavfi','-i','testsrc2=size=1920x1080:rate=1','-frames:v','1','-y',framePath]);
 const audio=await fs.readFile(audioPath);
 await fs.writeFile(path.join(DIR,'index.html'),'<html lang="ru"><meta name="viewport" content="width=device-width,initial-scale=1"><div id="root"></div><script type="module" src="'+BASE+'fixture.jsx"></script></html>');
 await fs.writeFile(path.join(DIR,'fixture.jsx'),`
 import React from'react';import{createRoot}from'react-dom/client';import{ThemeProvider}from'/src/blossom/ThemeProvider.tsx';import OnlineLibrary from'/src/OnlineLibrary.jsx';import SceneSearch from'/src/SceneSearch.jsx';import MiniMusicPlayer from'/src/MiniMusicPlayer.jsx';import'/src/styles.css';import'/src/title-page.css';import'/src/ui-system.css';
 window.MEDIA_VAULT_CONFIG={importServerUrl:location.origin};window.calls=[];
 const row=(id,title,over={})=>({id:'kinobox:'+id,provider:'kinobox',providers:['kinobox'],providerId:String(id),kind:'tv',title,aliases:[title],titles:{},ids:{kinopoisk:String(id)},genres:['драма'],tags:[],links:[],releases:[],year:2020,cover:'https://img.example/'+id+'.svg',...over});
 const korean=row(1,'Хороший кастинг',{sections:['dorama'],tags:['Корея Южная']}),american=row(2,'Обычный сериал',{tags:['США']}),film=row(3,'Интерстеллар',{kind:'movie',year:2014,tags:['США']});
 const service={server:location.origin,status:'connected',jobs:[],session:{serverVersion:200,worldCatalogueBrowse:true,catalogueReleaseStatuses:true,catalogueAvailability:true,frameSearch:!location.search.includes('old')},request:async(p,options={})=>{
  window.calls.push({path:p,size:options.body?.size||0,type:options.body?.type||''});
  if(p.startsWith('/catalog/content?')){const q=new URLSearchParams(p.split('?')[1]);const items=q.get('kind')==='tv'?[korean,american]:[];return{items,total:items.length,offset:0};}
  if(p==='/discovery/frame')return{matches:window.noFilm?[]:[{item:film,confidence:'high',why:'Скафандр и кукурузное поле'},{item:korean,confidence:'low',why:''}]};
  if(p==='/music/recognize')return{found:true,song:{id:'677742987',title:'勇者',artist:'YOASOBI',album:'The Book 3',year:'2023',genre:'J-Pop',cover:'https://img.example/song.svg',shazamUrl:'https://www.shazam.com/track/677742987'},best:'OIBODIPC_8Y',recordings:[{id:'OIBODIPC_8Y',title:'YOASOBI「勇者」',author:'YOASOBI',duration:'3:28',match:true},{id:'AAAAAAAAAAA',title:'勇者 Live',author:'YOASOBI',duration:'4:01'}]};
  if(p==='/music/play')return{id:'a'.repeat(43),streamUrl:'/online/'+'a'.repeat(43)+'/'+'b'.repeat(16),mime:'audio/mp4',duration:24,title:'勇者'};
  return{results:[],items:[],data:[]};
 }};
 function Demo(){const[category,setCategory]=React.useState('tv');return <ThemeProvider><MiniMusicPlayer service={service} placement="nav" userId="test"/><main className="app-main" style={{width:'100%',maxWidth:1440,minWidth:0,margin:'auto',padding:16}}><OnlineLibrary state={{user:{sub:'test'}}} service={service} category={category} onCategory={setCategory} onOpenLibrary={()=>{}} onChooseGlobal={()=>{}}/></main><SceneSearch service={service}/></ThemeProvider>;}
 createRoot(document.getElementById('root')).render(<Demo/>);
 `);
 const{createServer}=await import('vite');vite=await createServer({root:ROOT,cacheDir:'.codex-local/cache/vite-discovery',logLevel:'error',server:{watch:null,host:'127.0.0.1',port:0}});await vite.listen();
 browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox','--autoplay-policy=no-user-gesture-required']});
 const origin='http://127.0.0.1:'+vite.httpServer.address().port;
 const open=async(width,query='')=>{
  const page=await browser.newPage({viewport:{width,height:900},reducedMotion:'reduce'}),errors=[];last=page;page.setDefaultTimeout(15000);page.on('pageerror',e=>errors.push(e.message));page.errors=errors;
  await page.route('https://**',r=>r.fulfill({json:{data:[],results:[],pagination:{has_next_page:false}}}));
  await page.route('https://img.example/**',r=>r.fulfill({contentType:'image/svg+xml',body:POSTER}));
  await page.route('https://i.ytimg.com/**',r=>r.fulfill({contentType:'image/svg+xml',body:POSTER}));
  page.scene=.41;await page.route('https://api.trace.moe/**',r=>r.fulfill({headers:{'access-control-allow-origin':'*'},json:{error:'',quota:100,quotaUsed:3,result:[{anilist:{id:1,idMal:29787,title:{romaji:'Anime Guess'},isAdult:false},episode:3,from:10,to:12,similarity:page.scene,video:'',image:''}]}}));
  await page.route('**/online/**',async route=>{const range=route.request().headers().range,m=range?.match(/bytes=(\d+)-(\d*)/),start=m?Number(m[1]):0,end=m&&m[2]?Math.min(Number(m[2]),audio.length-1):audio.length-1;return route.request().method()==='DELETE'?route.fulfill({json:{closed:true}}):route.fulfill({status:m?206:200,contentType:'audio/mp4',headers:{'Accept-Ranges':'bytes','Content-Length':String(end-start+1),...(m?{'Content-Range':'bytes '+start+'-'+end+'/'+audio.length}:{})},body:audio.subarray(start,end+1)});});
  await page.goto(origin+BASE+'index.html'+query);return page;
 };
 const fits=page=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth);
 const section=(page,name)=>page.locator('nav button,.library-rail button',{hasText:name}).filter({visible:true}).first();
 const dropFrame=page=>page.locator('input[type=file][accept="image/*"]').last().setInputFiles(framePath);
 const flows=async width=>{
  const page=await open(width);
  // The series section shows both rows, «Дорамы» only the dorama and asks the server for the section.
  await page.getByText('Обычный сериал').first().waitFor();
  await section(page,'Дорамы').click();
  await page.waitForFunction(()=>window.calls.some(c=>c.path.startsWith('/catalog/content?')&&c.path.includes('section=dorama')&&c.path.includes('kind=tv')));
  await page.getByText('Хороший кастинг').first().waitFor();assert.equal(await page.getByText('Обычный сериал').count(),0,'An ordinary series stays out of the section');
  assert.equal(await page.getByRole('link',{name:'TVmaze'}).count(),1,'The licence of the dorama data is stated');
  assert.ok(await fits(page),'No sideways scroll in «Дорамы» at '+width);await page.screenshot({path:path.join(DIR,'dorama-'+width+'.png')});

  // A frame trace.moe is unsure about goes to our server as a small JPEG; the answer is a guess, not a fact.
  await dropFrame(page);await page.getByText('Вероятно, это').waitFor();await page.waitForFunction(()=>!document.querySelector('.scene-scan'));await page.waitForTimeout(500);
  const sent=await page.evaluate(()=>window.calls.find(c=>c.path==='/discovery/frame'));assert.equal(sent.type,'image/jpeg');assert.ok(sent.size>1000&&sent.size<=460*1024,'Reduced frame: '+sent.size);
  const lens=page.getByRole('dialog',{name:'Поиск по кадру'});assert.match(await lens.innerText(),/Интерстеллар[\s\S]*Фильм[\s\S]*2014[\s\S]*Скафандр/);assert.match(await lens.innerText(),/Дорама · 2020/);
  const box=await lens.boundingBox();assert.ok(box.x>=0&&box.x+box.width<=width+1,'The answer fits the screen at '+width);await page.screenshot({path:path.join(DIR,'frame-'+width+'.png')});
  await lens.getByRole('button',{name:'Открыть',exact:true}).click();await page.waitForFunction(()=>decodeURIComponent(location.href).includes('movie:kinobox:3'));
  // A certain anime answer never goes to the film search.
  page.scene=.97;await page.evaluate(()=>{window.calls=[];});await dropFrame(page);await page.getByText('Нашёл сцену').waitFor();
  await page.waitForFunction(()=>document.querySelectorAll('.scene-result').length===1);
  assert.equal(await page.evaluate(()=>window.calls.some(c=>c.path==='/discovery/frame')),false);await page.getByRole('button',{name:'Отмена'}).click();
  // Nothing confirmed: the weak anime guesses remain.
  page.scene=.41;await page.evaluate(()=>{window.noFilm=true;});await dropFrame(page);await page.getByText('Похоже, это').waitFor();await page.getByRole('button',{name:'Отмена'}).click();
  assert.deepEqual(page.errors,[]);await page.close();

  // A song from a file is recognised, plays in our player and can be saved.
  const music=await open(width);await section(music,'Музыка').click();const finder=music.getByRole('region',{name:'Узнать песню'});await finder.waitFor();
  await finder.locator('input[type=file]').setInputFiles(audioPath);await finder.getByText('勇者',{exact:true}).waitFor();
  const clip=await music.evaluate(()=>window.calls.find(c=>c.path==='/music/recognize'));assert.equal(clip.size,44+16000*2*10,'Ten seconds, 16 kHz, mono');
  assert.equal(await finder.locator('.song-finder-others button').count(),1,'The playing record is not offered again');
  await music.waitForFunction(()=>document.querySelector('audio.music-audio')?.currentTime>.1).catch(async e=>{throw Error('The song does not play: '+await music.locator('.kt-music,.music-island').first().innerText()+' '+JSON.stringify(await music.evaluate(()=>({src:document.querySelector('audio')?.src,code:document.querySelector('audio')?.error?.message,calls:window.calls.slice(-4)}))));});assert.equal(await music.locator('iframe').count(),0,'Only our player');
  assert.ok(await fits(music),'No sideways scroll in «Музыка» at '+width);await music.screenshot({path:path.join(DIR,'song-'+width+'.png')});
  const [download]=await Promise.all([music.waitForEvent('download'),finder.getByRole('button',{name:'Скачать',exact:true}).click()]);
  assert.match(download.suggestedFilename(),/YOASOBI.*勇者.*\.m4a$/);assert.equal((await fs.readFile(await download.path())).length,audio.length,'The whole song is saved');
  assert.deepEqual(music.errors,[]);await music.close();
  console.log('PASS dorama section, film by frame and song by sound at '+width);
 };
 for(const width of [1440,390])await flows(width);
 // A server without the new route: the anime search works as before.
 const old=await open(1440,'?old');await dropFrame(old);await old.getByText('Похоже, это').waitFor();assert.equal(await old.evaluate(()=>window.calls.some(c=>c.path==='/discovery/frame')),false);await old.close();
 console.log('PASS an older server keeps the anime frame search');
})().catch(async e=>{console.error(e);process.exitCode=1;try{await last?.screenshot({path:path.join(DIR,'failure.png')});}catch{}}).finally(async()=>{await browser?.close();await vite?.close();});
