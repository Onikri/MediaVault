import test from 'node:test';
import assert from 'node:assert/strict';
import {canSearchFilms,filmLabel,filmMatches,searchFilmFrame} from '../src/frame-search.js';

const item=(over={})=>({id:'kinobox:1',provider:'kinobox',providerId:'1',kind:'tv',title:'Хороший кастинг',year:2020,tags:['Корея Южная'],genres:['драма'],ids:{},...over});

test('films are searched only on a server that offers it',()=>{
 assert.equal(canSearchFilms(null),false);assert.equal(canSearchFilms({request(){},session:{}}),false);
 assert.equal(canSearchFilms({request(){},session:{frameSearch:true}}),true);
});
test('a guess keeps the difference between likely and possible',()=>{
 const rows=filmMatches({matches:[{item:item(),confidence:'high',why:'Вывеска'},{item:item({id:'kinobox:2'}),confidence:'medium'},{item:{kind:'anime',title:'x'}},null]});
 assert.deepEqual(rows.map(r=>[r.key,r.likely,r.why]),[['kinobox:1',true,'Вывеска'],['kinobox:2',false,'']]);
 assert.deepEqual(filmMatches({matches:'x'}),[]);assert.deepEqual(filmMatches(null),[]);
});
test('a dorama, a series and a film are named differently',()=>{
 assert.equal(filmLabel(item()),'Дорама');assert.equal(filmLabel(item({tags:['США']})),'Сериал');assert.equal(filmLabel(item({kind:'movie'})),'Фильм');
});
test('the reduced picture is what goes to the server',async()=>{
 let sent;const service={request:async(path,options)=>{sent={path,...options};return {matches:[{item:item(),confidence:'high'}]};}};
 const rows=await searchFilmFrame(service,'file',{shrink:async file=>'small '+file});
 assert.equal(sent.path,'/discovery/frame');assert.equal(sent.method,'POST');assert.equal(sent.body,'small file');assert.ok(sent.signal instanceof AbortSignal);
 assert.equal(rows[0].item.providers[0],'kinobox');
});
