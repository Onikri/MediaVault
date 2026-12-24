import test from 'node:test';
import assert from 'node:assert/strict';
import {isDorama} from '../src/doramas.js';
import {contentCatalogParams} from '../src/use-content-catalog.js';
import {normalizeCatalog} from '../src/catalog.js';

test('a dorama is a live-action series of six countries',()=>{
 assert.equal(isDorama({kind:'tv',tags:['Корея Южная'],genres:['драма']}),true);
 assert.equal(isDorama({kind:'tv',tags:[],sections:['dorama']}),true,'the server marker is enough');
 assert.equal(isDorama({kind:'tv',tags:['Япония'],genres:['Аниме']}),false);
 assert.equal(isDorama({kind:'tv',tags:['США']}),false);assert.equal(isDorama({kind:'movie',tags:['Китай']}),false);
});
test('the section is a separate request parameter and other sections do not send it',()=>{
 const base={kind:'tv',query:'',filters:{}};
 assert.equal(contentCatalogParams({...base,section:'dorama'}).get('section'),'dorama');
 assert.equal(contentCatalogParams(base).has('section'),false);
});
test('a TVmaze search result carries its country',()=>{
 const [row]=normalizeCatalog('tvmaze',[{show:{id:1,name:'Good Casting',type:'Scripted',genres:['Drama'],network:{country:{code:'KR'}}}}],'tv');
 assert.deepEqual(row.tags,['Корея Южная']);assert.equal(isDorama(row),true);
});
