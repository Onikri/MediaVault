import {NavigationItem,NavigationRail} from './SectionNavigation.jsx';
import {useSectionBrandFor} from './section-brand-store.js';
import {isDorama} from './doramas.js';
import {taxonomyFacts,genreOptions,formatOptions,classifyLabel,filterValues,hasCatalogFilters,readableCatalogLabels} from './catalog-taxonomy.js';
import CatalogIndexProgress from './CatalogIndexProgress.jsx';
import CatalogFilterDock,{SortMenu,splitTags} from './CatalogFilterDock.jsx';
import {useCatalogFavorites} from './catalog-favorites.js';
import {readOnlineTitle,onlineTitleLocation} from './title-route.js';
import {CONTENT_LANGUAGES,useContentLanguage,setContentLanguage} from './content-language.js';
import {CatalogViewControls} from './blossom/components/CatalogViewControls.tsx';
import {CatalogResultsTable} from './blossom/components/CatalogResultsTable.tsx';
import {AnimeGrid} from './blossom/components/AnimeGrid.tsx';
import {AnimeCard} from './blossom/components/AnimeCard.tsx';
import {SkeletonGrid} from './blossom/components/SkeletonCard.tsx';
import {blossomRecord} from './blossom/media-adapter.js';
import React,{useCallback,useEffect,useLayoutEffect,useMemo,useRef,useState} from 'react';
import {motion,useReducedMotion} from 'motion/react';
import Icon from './Icons.jsx';
import {BROWSE_KINDS,CATALOG_SORTS,catalogItem,genreLabels,matchesFilters,providers} from './catalog.js';
import {useCatalog} from './use-catalog.js';
import {catalogKinds as kinds,Poster} from './ImportParts.jsx';
import CatalogSearch from './CatalogSearch.jsx';
import CatalogPager from './CatalogPager.jsx';
import {tagLabels,localLabel} from './taxonomy.js';
import {useVoices} from './use-voices.js';
import useGlobalManga from './use-global-manga.js';
import useMangaCatalog from './use-manga-catalog.js';
import {mangaFacetOptions,mangaFormatLabel} from './manga-catalog.js';
import {contentPolicyFacts,mangaPolicy,globalContentPolicy} from './manga-tag-policy.js';
import useContentCatalog from './use-content-catalog.js';
import useMangaPolicy from './use-manga-policy.js';
import MangaSearchDiagnostics from './MangaSearchDiagnostics.jsx';
import useSourceTitles from './use-source-titles.js';
import {useSourceOptions} from './SourceFilter.jsx';
import {worldResults} from './world-search.js';
import WorldTitlePage from './WorldTitlePage.jsx';
import './world-library.css';
import AnimeExplore from './AnimeExplore.jsx';
import {browseRoute} from './anime-navigation.js';
import {useTabIdentity} from './tab-identity.js';
import {useCatalogueAnnouncements} from './catalogue-preferences.js';
import {hasReleaseFilter} from './release-status.js';
const noTitles=Object.freeze([]);
const SOURCE_LANGUAGES=[['all','Все языки'],['ru','Русский'],['uk','Українська'],['en','Английский'],['ja','Японский, оригинал'],['ko','Корейский, оригинал'],['zh','Китайский · маньхуа']];
// Search results and short lists are ordered on the loaded page.
const SORTS=[['default','По совпадению'],['score','По рейтингу'],['new','Сначала новые'],['old','Сначала старые'],['title','По названию, А–Я'],['length','Больше серий и глав']];
const SORT_KEY='mediavault_catalog_sort_v1';
// The manga index orders the whole catalogue on the server.
const INDEX_SORTS=[['new','Сначала новые'],['old','Сначала старые'],['title','По названию'],['length','Больше глав'],['added','Недавно в каталоге']];
const CONTENT_INDEX_SORTS=[['trending','Популярное сейчас'],['score','По рейтингу'],['new','Сначала новые'],['old','Сначала старые'],['title','По названию'],['updated','Недавно обновлённые']];
const russianOrder=new Intl.Collator('ru').compare;
const INDEXED_CONTENT_KINDS=new Set(['anime','ranobe','movie','tv']);
// Enough whole rows for about two dozen cards, so the last row is never ragged.
export const pageSize=columns=>{const c=Math.max(1,Math.min(10,Math.round(columns)||1));return Math.min(50,c*Math.ceil(24/c));};
const number=value=>Number.isFinite(Number(value))&&value!==null&&value!==''?Number(value):null;
// Orders the loaded titles; unknown values go last so a missing year never jumps ahead.
export function sortTitles(items,order){
 if(order==='default'||!SORTS.some(([id])=>id===order))return items;
 const pick={score:item=>number(item.score),new:item=>number(item.year),old:item=>number(item.year),length:item=>number(item.episodes??item.chapters)}[order];
 const rows=items.map((item,index)=>({item,index}));
 if(order==='title')return rows.sort((a,b)=>String(a.item.title||'').localeCompare(String(b.item.title||''),'ru')||a.index-b.index).map(row=>row.item);
 const sign=order==='old'?1:-1;
 return rows.sort((a,b)=>{const x=pick(a.item),y=pick(b.item);if(x===null||y===null)return (x===null)-(y===null)||a.index-b.index;return (x-y)*sign||a.index-b.index;}).map(row=>row.item);
}
const titlesWord=n=>{const t=n%10,h=n%100;return t===1&&h!==11?'тайтл':t>=2&&t<=4&&(h<12||h>14)?'тайтла':'тайтлов';};

export function TitleDetails(props){return <WorldTitlePage {...props}/>;}

export default function CatalogBrowser({service,state,onSubmitted,onItems,onOpenLibrary,initialQuery,initialFilters,initialKind,initialTarget,initialItem,destination,favoritesOnly=false,tabLabel='',railed=false,section=''}){
 const contentLanguageValue=useContentLanguage();
  const bookmarks=useCatalogFavorites(state.user?.sub);
  const [layout,setLayout]=useState(()=>{try{const value=localStorage.getItem('mediavault_catalog_view_v2');return ['grid','compact','list','table'].includes(value)?value:'grid';}catch{return 'grid';}});
  const changeLayout=value=>{setLayout(value);try{localStorage.setItem('mediavault_catalog_view_v2',value);}catch{}};
  const [explore,setExplore]=useState(()=>browseRoute());
  useEffect(()=>{const update=()=>{setExplore(browseRoute());const route=readOnlineTitle();if(route)setSelected(route);else if(browseRoute()||location.hash==='#library')setSelected(null);};addEventListener('hashchange',update);return()=>removeEventListener('hashchange',update);},[]);
  const preset=initialTarget||initialItem;
  const [query,setQuery]=useState(initialQuery||''),[kind,setKind]=useState(initialKind||'anime'),[selected,setSelected]=useState(()=>readOnlineTitle()||preset||null);
  const [filters,setFilters]=useState(()=>({year:'',genre:'',tag:'',format:'',age:'',...Object.fromEntries(Object.entries(initialFilters||{}).filter(([key,value])=>['year','genre'].includes(key)&&value))})),[voice,setVoice]=useState(''),[showFilters,setShowFilters]=useState(true),[page,setPage]=useState(1),[composing,setComposing]=useState(false);
  useEffect(()=>{if(preset){setSelected(preset);onlineTitleLocation(preset,true);}},[preset]);
  const reduced=useReducedMotion();
  // «Всё» and «Избранное» name the tab themselves, not the kind of the first shelf.
  useTabIdentity(tabLabel,tabLabel?'':kind,!selected&&!explore);
  const [order,setOrder]=useState(()=>{try{return localStorage.getItem(SORT_KEY)||'trending';}catch{return 'trending';}});
  const changeOrder=value=>{setOrder(value);setPage(1);try{localStorage.setItem(SORT_KEY,value);}catch{}};
  const [columns,setColumns]=useState(()=>typeof innerWidth==='number'?Math.max(2,Math.floor((Math.min(innerWidth,1760)-120)/250)):4),contentRef=useRef(null);
  useLayoutEffect(()=>{const node=contentRef.current;if(!node||typeof ResizeObserver==='undefined')return;const measure=()=>{const grid=node.querySelector('.catalog-grid');if(!grid)return;const template=getComputedStyle(grid).gridTemplateColumns;if(!template||template==='none')return;const count=template.split(' ').filter(Boolean).length;if(count)setColumns(count);};measure();const observer=new ResizeObserver(measure);observer.observe(node);return()=>observer.disconnect();},[layout]);
  const perPage=pageSize(columns);
  const [sourceIds,setSourceIds]=useState([]),[sourceLanguage,setSourceLanguage]=useState('all'),[sourceRevision,setSourceRevision]=useState(0),[voiceOptions,setVoiceOptions]=useState([]);
  const [knownSources,setKnownSources]=useState({});
  const receiveSources=useCallback(rows=>setKnownSources(old=>({...old,...Object.fromEntries(rows.map(row=>[row.id,row]))})),[]);
  const sourceOptions=useSourceOptions(kind==='manga'?service:{status:'off'},sourceLanguage,receiveSources);

  const sourceTitles=useSourceTitles(query,kind,service,composing);
  const globalManga=useGlobalManga(query,kind,sourceLanguage,sourceIds,service,composing||!!selected,sourceRevision);
  const tagPolicyVersion=useMangaPolicy(service);
  const globalTags=globalContentPolicy();
  useEffect(()=>{setFilters(old=>{const next={...old};for(const field of ['genre','tag'])next[field]=filterValues(old[field]).filter(value=>mangaPolicy().key(value));return JSON.stringify(next)===JSON.stringify(old)?old:next;});},[tagPolicyVersion]);
  const browsing=!query.trim();
  const showAnnouncements=useCatalogueAnnouncements();
  const defaultStatus=destination==='online'&&browsing&&!favoritesOnly&&!showAnnouncements&&hasReleaseFilter(kind)?'available':'';
  const displayFilters=useMemo(()=>({...filters,status:filters.status??defaultStatus}),[filters,defaultStatus]);
  const supportsAvailability=service.session?.catalogueAvailability===true;
  const indexFilters=useMemo(()=>displayFilters.status==='available'&&!supportsAvailability?{...displayFilters,status:''}:displayFilters,[displayFilters,supportsAvailability]);
  const indexSupportsStatus=!indexFilters.status||service.session?.catalogueReleaseStatuses===true;
  const indexSpine=(browsing||!!filters.status)&&indexSupportsStatus&&kind==='manga'&&Number(service.session?.serverVersion)>=72&&!!service.server;
  const legacyTrending=!supportsAvailability&&INDEXED_CONTENT_KINDS.has(kind)&&order==='trending';
  const contentBrowse=browsing&&indexSupportsStatus&&!favoritesOnly&&!legacyTrending&&!!service.server&&service.session?.worldCatalogueBrowse===true&&INDEXED_CONTENT_KINDS.has(kind);
  const indexSorts=supportsAvailability?CONTENT_INDEX_SORTS:CONTENT_INDEX_SORTS.slice(2);
  const sorts=indexSpine?INDEX_SORTS:contentBrowse?indexSorts:browsing&&BROWSE_KINDS.includes(kind)?CATALOG_SORTS:browsing&&legacyTrending?[CATALOG_SORTS[0],...SORTS.slice(1)]:SORTS;
  const sort=sorts.some(([id])=>id===order)?order:sorts[0][0];
  const {items:metadataItems,statuses,pages:metadataPages,loading:metadataLoading,retry}=useCatalog(query,kind,filters.year,service.server,page,composing,displayFilters,{sort,perPage,off:indexSpine||contentBrowse});
  const contentIndex=useContentCatalog({service,state,kind,section,query,filters:indexFilters,rows:metadataItems,revision:tagPolicyVersion,page,limit:contentBrowse?perPage:30,sort:contentBrowse?sort:'',off:indexSpine});
  const indexed=useMangaCatalog({query,kind,filters:indexFilters,language:sourceLanguage,sourceIds,service,page,sort:indexSpine?sort:'',limit:indexSpine?perPage:30,paused:!!selected,composing,revision:[sourceRevision,globalManga.results?.length||0,globalManga.state,tagPolicyVersion].join(':')});
  const contentSpine=kind!=='manga'&&indexSupportsStatus&&contentIndex.ready&&hasCatalogFilters(filters);
  const catalogueRows=indexed.ready?indexed.results:globalManga.results||noTitles;
  // Without a query the page is one ordered list: the manga index or the
  // browse catalogue. Other lists would repeat titles from other pages.
  const items=useMemo(()=>{
    let rows;
    if(contentBrowse)rows=contentIndex.items.map(catalogItem);
    else if(contentSpine)rows=worldResults(contentIndex.items,[],query,[],[]);
    else if(indexSpine&&indexed.ready)rows=worldResults([],catalogueRows,query,sourceIds,indexed.candidates);
    else if(!browsing)rows=worldResults([...metadataItems,...contentIndex.items],[...catalogueRows,...sourceTitles.results],query,kind==='manga'?sourceIds:[],indexed.candidates);
    else rows=worldResults(contentIndex.ready&&indexSupportsStatus&&hasCatalogFilters(filters)?contentIndex.items:metadataItems,[],'',[],[]);
    return rows.map(contentPolicyFacts).map(taxonomyFacts);
  },[browsing,indexSpine,indexSupportsStatus,contentBrowse,metadataItems,contentIndex.items,catalogueRows,sourceTitles.results,query,sourceIds,kind,indexed.candidates,indexed.ready,contentIndex.ready,contentSpine,filters,tagPolicyVersion]);
  const pagingLoading=(contentBrowse?contentIndex.loading:metadataLoading)||sourceTitles.loading||indexed.loading;
  const loading=pagingLoading||globalManga.state==='running'||indexed.enriching;
  useEffect(()=>onItems?.(items),[items]);
  useEffect(()=>{const abort=new AbortController();if(kind!=='anime'||service.status!=='connected'||Number(service.session?.serverVersion)<16)return;const timer=setTimeout(()=>service.request('/discovery/voices?'+new URLSearchParams({q:voice}),{signal:abort.signal}).then(data=>{if(!abort.signal.aborted)setVoiceOptions(data.voices||[]);}).catch(()=>{}),250);return()=>{clearTimeout(timer);abort.abort();};},[kind,voice,service.status,service.server]);
  const voices=useVoices(kind==='anime'?items:noTitles,voice,service);
  const indexedRelease=supportsAvailability&&(contentBrowse||indexSpine&&indexed.ready&&browsing);
  const clientFilters=useMemo(()=>({...(contentBrowse?{}:displayFilters),status:indexedRelease?'':displayFilters.status}),[displayFilters,contentBrowse,indexedRelease]);
  const matched=useMemo(()=>items.filter(item=>item.kind===kind&&(section!=='dorama'||isDorama(item))&&(!favoritesOnly||bookmarks.has(item))&&
    matchesFilters(item,clientFilters)&&(!voice||(voices.results[item.id]?.dubs||[]).some(d=>d.toLocaleLowerCase().includes(voice.toLocaleLowerCase())))),
    [items,clientFilters,kind,section,voice,voices.results,favoritesOnly,bookmarks]);
  const visible=useMemo(()=>browsing?matched:sortTitles(matched,sort),[matched,sort,browsing]);
  const sourceFacets=useMemo(()=>kind==='manga'?mangaFacetOptions(indexed.taxonomy,indexed.facets,{sourceIds,sources:knownSources}):[],[kind,indexed.taxonomy,indexed.facets,sourceIds,knownSources,tagPolicyVersion]);
  const [sectionNode,setSectionNode]=useState(null);
  useSectionBrandFor(sectionNode,{sections:kinds,active:kind,onPick:value=>{setKind(value);setFilters({});setPage(1);}});
  const genres=useMemo(()=>readableCatalogLabels([...genreOptions(kind),...[...mangaPolicy().rules.values()].filter(row=>row.category==='genre').map(row=>row.label),...items.flatMap(item=>item.genres||[]),...sourceFacets.filter(t=>classifyLabel(t.label,t.type==='genre'?'genres':'tags',kind)?.category==='genres').map(t=>classifyLabel(t.label,'genres',kind).label)]).filter(label=>classifyLabel(label,'genres',kind)&&(!(kind==='manga'||globalTags)||mangaPolicy().key(label))),[kind,items,sourceFacets,tagPolicyVersion,globalTags]);
  const tagOptions=useMemo(()=>kind==='book'?[]:readableCatalogLabels([...mangaPolicy().rules.values()].filter(row=>row.category!=='genre').map(row=>row.label).concat(sourceFacets.map(t=>t.label),items.flatMap(item=>item.tags||[]))).filter(label=>classifyLabel(label,'tags',kind)?.category==='tags').sort(russianOrder),[kind,items,sourceFacets,tagPolicyVersion]);
  const formats=formatOptions(kind);
  const hasMore=contentBrowse||contentSpine?contentIndex.hasMore:indexSpine?!!indexed.hasMore:browsing?metadataPages?page<metadataPages:metadataItems.length>=16:!(!contentIndex.hasMore&&metadataItems.length<16&&(!indexed.ready||!indexed.hasMore));
  const pageCounts=contentBrowse||contentSpine?[contentIndex.pages].filter(Boolean):indexSpine?[indexed.ready&&(indexed.workTotal||indexed.total)?Math.ceil((indexed.workTotal||indexed.total)/perPage):null].filter(n=>n>0):browsing?[metadataPages].filter(n=>n>0):[metadataPages,contentIndex.pages,kind==='manga'&&indexed.ready&&indexed.total?Math.ceil(indexed.total/30):null].filter(n=>n>0);
  // Keep the last known page count while the next page loads, so the numbers do not jump.
  const pageScope=JSON.stringify([query.trim(),kind,displayFilters,voice,sourceIds,sourceLanguage,sort,perPage,contentBrowse]),knownPages=useRef({scope:'',pages:null});
  if(knownPages.current.scope!==pageScope)knownPages.current={scope:pageScope,pages:null};
  if(pageCounts.length)knownPages.current.pages=Math.max(...pageCounts);
  const totalPages=knownPages.current.pages?Math.max(page,knownPages.current.pages):null;
  useEffect(()=>{if(contentBrowse&&contentIndex.pages&&page>contentIndex.pages)setPage(contentIndex.pages);},[contentBrowse,contentIndex.pages,page]);
  // A new page starts at the top of the results, just under the sticky search row.
  const goPage=n=>{setPage(n);requestAnimationFrame(()=>{const heading=document.querySelector('.blossom-catalog-content>.section-heading'),bar=document.querySelector('.catalog-toolbar');if(!heading)return;const top=heading.getBoundingClientRect().top+scrollY-(bar?bar.getBoundingClientRect().height+(parseFloat(getComputedStyle(bar).top)||0)+12:120);if(top<scrollY)scrollTo({top,behavior:reduced?'instant':'smooth'});});};
  const suggestions=matched.slice(0,7),filter=(key,value)=>{setFilters(old=>({...old,[key]:value}));setPage(1);};
  function choose(item){setSelected(item);onlineTitleLocation(item);}
  useLayoutEffect(()=>{if(!selected)return;scrollTo({top:0,behavior:'instant'});const frame=requestAnimationFrame(()=>scrollTo({top:0,behavior:'instant'}));return()=>cancelAnimationFrame(frame);},[selected?.id]);
  const spelling=visible.find(item=>item.searchSpelling)?.searchSpelling;
  const unavailable=Object.values(statuses).includes('unavailable');
  const emptyLabel=indexed.error||contentBrowse&&contentIndex.error?'Каталог временно не загрузился':query?'Пока ничего не нашлось':contentBrowse||filters.status?'В этом разделе пока нет тайтлов по выбранным условиям':'Начни вводить название';
  if(selected)return <TitleDetails destination={destination} onOpenLibrary={onOpenLibrary} value={selected} service={service} state={state} onBack={()=>{setSelected(null);location.hash='library';}} onSubmitted={onSubmitted} onRelated={r=>choose({id:'related:'+r.kind+':'+r.id,provider:'shikimori',providerId:String(r.ids?.mal||r.id),providers:['shikimori'],kind:r.kind,title:r.title,titles:{},aliases:[r.title],genres:[],tags:[],links:[],ids:{mal:String(r.ids?.mal||r.id)},releases:[],cover:r.cover,format:r.format})}/>;
  if(explore)return <AnimeExplore route={explore} service={service} onChoose={choose} onBack={()=>{location.hash='library';setExplore(null);}}/>;
  return <>{!railed&&<><section className="world-catalog-intro"><span className="eyebrow">ОБЩАЯ БИБЛИОТЕКА</span><h2>Найди свою историю</h2><p>Смотри и читай онлайн. Сохраняй любимое в личную коллекцию.</p><CatalogIndexProgress service={service}/></section>
    <NavigationRail ref={setSectionNode} className="catalog-kind-row" variant="categories" count={kinds.length} aria-label="Тип произведения">
     {kinds.map(([id,label])=><NavigationItem key={id} label={label} aria-current={kind===id?'page':undefined}
      onClick={()=>{setKind(id);setVoice('');setSourceIds([]);setFilters({year:'',genre:'',tag:'',format:'',age:''});setPage(1);}}/>)}
    </NavigationRail></>}
    <div className="blossom-catalog-body is-docked"><div className="blossom-catalog-content" ref={contentRef}>
    <CatalogFilterDock mergeNavigation variant={railed?'drawer':'dock'} resultCount={visible.length} title={section==='dorama'?'Дорамы':kinds.find(([id])=>id===kind)?.[1]||'Каталог'} search={<CatalogSearch query={query} onQuery={value=>{setQuery(value);setPage(1);}} suggestions={suggestions} loading={loading} onChoose={choose} onComposing={setComposing}/>} kind={kind} filters={displayFilters} defaultStatus={defaultStatus} onFilter={filter} sources={kind==='manga'?{options:sourceOptions.sources,error:sourceOptions.error,value:sourceIds,disabled:service.status!=='connected'||Number(service.session?.serverVersion)<16,onChange:value=>{setSourceIds(value);setPage(1);}}:null} onReset={()=>{setFilters({year:'',genre:'',tag:'',format:'',age:''});setVoice('');setPage(1);}} genres={genres} tags={tagOptions} formats={formats}
     voice={voice} onVoice={setVoice} voiceDisabled={service.status!=='connected'} voiceOptions={[...new Set([...voiceOptions.map(v=>typeof v==='string'?v:v.name),...Object.values(voices.results).flatMap(v=>v.dubs||[])])].filter(Boolean)}
     voiceNote={voice?`Проверяем озвучку найденных карточек, осталось ${voices.pending}.`:'Озвучка проверяется у первых 24 карточек страницы.'}
     language={kind==='manga'?{label:'Язык источника',value:sourceLanguage,options:SOURCE_LANGUAGES,onChange:value=>{setSourceLanguage(value);setSourceIds([]);setPage(1);},note:'Список источников ниже подстроится под этот язык.'}:['anime','movie','tv'].includes(kind)?{label:'Язык озвучки',value:contentLanguageValue,options:CONTENT_LANGUAGES,onChange:setContentLanguage,note:'Сначала покажем озвучки на этом языке.'}:null}/>
    {kind==='manga'&&globalManga.progress&&<div className="world-search-progress" role="status"><span><i className={globalManga.state==='running'?'is-searching':''}/>{globalManga.state==='running'?'Ищем в источниках':'Поиск завершён'} · {globalManga.progress.completed} / {globalManga.progress.total}{globalManga.progress.cached?' · из индекса '+globalManga.progress.cached:''}</span><small>{globalManga.progress.failed?globalManga.progress.failed+' источников не ответили':'Результаты появляются по мере готовности'}</small></div>}
    {kind==='manga'&&indexed.ready&&<p className="fine catalog-index-status" role="status">По этим условиям в индексе: {indexed.total} записей · справочник: {sourceFacets.length} тегов и жанров. Метаданные дополняются по мере поиска.</p>}
    {kind==='manga'&&indexed.error&&<p className="fine" role="status">{indexed.retrying?'Восстанавливаем подключение к каталогу…':indexed.error} <button className="text-link" onClick={indexed.retry}>Повторить загрузку метаданных</button></p>}
    {contentBrowse&&contentIndex.error&&<p className="fine" role="status">{contentIndex.error} <button className="text-link" onClick={contentIndex.retry}>Повторить загрузку каталога</button></p>}
    {kind==='manga'&&globalManga.error&&<p className="inline-error" role="alert">{globalManga.error} <button className="text-link" onClick={()=>setSourceRevision(v=>v+1)}>Повторить</button></p>}
    {kind==='manga'&&service.status==='connected'&&Number(service.session?.serverVersion)<16&&<p className="fine">Глобальный поиск источников включится после обновления сервера до версии 16. Сейчас доступны каталоги метаданных.</p>}
    {kind==='manga'&&<MangaSearchDiagnostics providers={globalManga.providers} key={globalManga.id}/>}
    <p className="catalog-search-hint">Подсказки появляются сразу. Источники дополняют результаты в фоне.</p>

    {spelling&&<p className="fine catalog-spelling">Также ищем по написанию «{spelling}»</p>}<div className="section-heading"><h2 className="section-title">{query?'Результаты поиска':'Тайтлы'}</h2><span className="fine" role="status" aria-live="polite">{visible.length?visible.length+' '+titlesWord(visible.length):loading?'Обновляем карточки…':''}</span><div className="catalog-provider-row" aria-label="Источники метаданных">{Object.entries(statuses).map(([id,status])=><span key={id} className={'catalog-provider provider-'+status} title={status==='unavailable'?'Сейчас недоступен; поиск идёт в остальных каталогах':providers[id]}><i/>{providers[id]}</span>)}{unavailable&&<button className="catalog-retry" disabled={loading} onClick={retry}><Icon name="refresh" size={13}/>Повторить поиск</button>}</div><span className="heading-tools"><SortMenu value={sort} options={sorts} onChange={changeOrder}/><CatalogViewControls value={layout} onChange={changeLayout}/></span></div>
    {visible.length?layout==='table'?<CatalogResultsTable items={visible} onChoose={choose}/>:<AnimeGrid className={'media-grid catalog-grid library-layout-'+layout+' catalog-layout-'+layout}>{visible.map((item,i)=><AnimeCard depth favorite={bookmarks.has(item)} onFavorite={()=>bookmarks.toggle(item)} key={item.id} index={i} anime={blossomRecord({...item,genres:kind==='manga'?item.genres:item.genres.map(g=>genreLabels[g]||g)})} className="title-card catalog-card" titleName={item.title} category={item.kind} onOpen={()=>choose(item)} openLabel={'Выбрать '+item.title} artwork={<Poster item={item}/>} detail={[item.year,item.kind==='book'?(item.authors||[]).slice(0,2).join(', ')||item.format:item.format,item.episodes?item.episodes+' сер.':item.chapters?item.chapters+' гл.':null].filter(Boolean).join(' · ')||item.providerName||providers[item.provider]}/>)}</AnimeGrid>:loading?<SkeletonGrid count={6}/>:<div className="catalog-empty">{loading?<><span className="loading-ring"/><p>Собираем ответы каталогов…</p></>:<><Icon name="search" size={32}/><p>{emptyLabel}</p><small>{Object.values(statuses).some(s=>s==='unavailable')?'Некоторые каталоги недоступны. Попробуй другое написание или повтори поиск позже.':'Можно искать на русском, английском, японском, китайском и корейском. Результат зависит от названий и синонимов в каталогах.'}</small></>}</div>}
    {(visible.length>0||contentBrowse&&(page>1||contentIndex.hasMore))&&<CatalogPager page={page} pages={totalPages} hasMore={hasMore} onPage={goPage}/>}<p className="catalog-footnote">Каталоги дополняются подключёнными источниками Suwayomi. Отсутствие ответа сайта не подтверждает отсутствие произведения. Годы, жанры, возраст и статус выпуска фильтруются по известным сведениям.</p>
    {service.session?.worldCatalogueBrowse&&['movie','tv'].includes(kind)&&<p className="catalog-footnote">Метаданные <a href="https://www.omdb.org/en/us/content/Help%3ADataDownload" target="_blank" rel="noreferrer">omdb.org</a> · <a href="https://creativecommons.org/licenses/by/2.0/de/" target="_blank" rel="noreferrer">CC BY 2.0 DE</a>. Названия, жанры и теги адаптированы для каталога MediaVault.</p>}
    {service.session?.worldCatalogueBrowse&&kind==='tv'&&<p className="catalog-footnote">Сведения о дорамах <a href="https://www.tvmaze.com/" target="_blank" rel="noreferrer">TVmaze</a> · <a href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noreferrer">CC BY-SA 4.0</a>.</p>}
  </div></div></>;
}
