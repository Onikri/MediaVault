import test from 'node:test';
import assert from 'node:assert/strict';
import {clipOffset,recognizeSong,songTrack,wavClip} from '../src/music-recognition.js';
import {readAudio,songFileName} from '../src/music-save.js';

test('a clip is a 16 kHz mono 16-bit WAV with clipped peaks',async()=>{
 const view=new DataView(await wavClip(new Float32Array([0,1,-1,2])).arrayBuffer());
 assert.equal(view.byteLength,52);assert.equal(view.getUint32(24,true),16000);assert.equal(view.getUint16(22,true),1);
 assert.deepEqual([0,1,2,3].map(i=>view.getInt16(44+i*2,true)),[0,32767,-32768,32767]);
});
test('a long file is sampled past its intro and a short one from its middle',()=>{
 assert.equal(clipOffset(240),80);assert.equal(clipOffset(12),1);assert.equal(clipOffset(6),0);
});
test('the answer keeps only real YouTube records and names the one to play',async()=>{
 const service={request:async(path,options)=>{assert.equal(path,'/music/recognize');assert.equal(options.method,'POST');return {found:true,song:{id:'1',title:'Песня',artist:'Группа'},recordings:[{id:'bad'},{id:'OIBODIPC_8Y'}],best:'OIBODIPC_8Y'};}};
 const answer=await recognizeSong(service,new Blob(['x']));assert.equal(answer.recordings.length,1);
 assert.equal(songTrack(answer.song,answer.best).youtubeId,'OIBODIPC_8Y');assert.equal('youtubeId'in songTrack(answer.song,null),false);
 assert.equal(await recognizeSong({request:async()=>({found:false})},new Blob(['x'])),null);
 await assert.rejects(recognizeSong(null,new Blob(['x'])),/Войди/);
});
test('a song is assembled from ranges and refuses gaps',async()=>{
 const data=new Uint8Array(9*1024*1024).map((_,i)=>i%251);
 const server=shift=>async(url,{headers})=>{const [from,to]=headers.Range.match(/\d+/g).map(Number),end=Math.min(to,data.length-1);return new Response(data.slice(from,end+1),{status:206,headers:{'Content-Type':'audio/mp4','Content-Range':'bytes '+(from+shift)+'-'+end+'/'+data.length}});};
 const seen=[],blob=await readAudio('https://x/',{fetcher:server(0),onProgress:v=>seen.push(v)});
 assert.deepEqual(new Uint8Array(await blob.arrayBuffer()),data);assert.equal(blob.type,'audio/mp4');assert.equal(seen.at(-1),1);assert.equal(seen.length,3);
 await assert.rejects(readAudio('https://x/',{fetcher:server(1)}),/пропуском/);
});
test('files are named for a person',()=>{assert.equal(songFileName('勇者','YOASOBI','audio/mp4'),'YOASOBI — 勇者.m4a');assert.equal(songFileName('Тест','','audio/ogg'),'Тест.ogg');});
