import GoogleKeySettings from './GoogleKeyFields.jsx';
import useMangaPolicy from './use-manga-policy.js';
import {RetainedMediaProvider,VideoDock,useRetainedWorkspace} from './RetainedMedia.jsx';
import {ChapterSaveDock} from './ChapterSaveView.jsx';
import NotificationBell from './NotificationBell.jsx';
import NavThemeToggle from './title-exact/navbar/NavThemeToggle.jsx';
import DriveServerStatus from './DriveServerStatus.jsx';
import HistoryTimeline from './HistoryTimeline.jsx';
import ProfileAvatar from './ProfileAvatar.jsx';
import ProfileMenu from './ProfileMenu.jsx';
import SceneSearch from './SceneSearch.jsx';
import GuestAccess from './GuestAccess.jsx';
import {clearGuestSession,readInviteToken,useGuestSession} from './guest-session.js';
import MangaSourceManager from './MangaSourceManager.jsx';
import {roomLink} from './watch-room.js';
import AllohaConnection from './AllohaConnection.jsx';
import {readOnlineTitle} from './title-route.js';
import {setHistoryScope} from './history-scope.js';
import {NavigationItem,NavigationRail} from './SectionNavigation.jsx';
import DeviceShelf from './DeviceShelf.jsx';
import {LibraryRail,RailHeader,RailLayout} from './LibraryRail.jsx';
import {FilePlus2,FolderPlus,Plus,RefreshCw,Sparkles} from 'lucide-react';
import CrashBoundary from './CrashBoundary.jsx';
import React,{lazy,Suspense,useCallback,useEffect,useLayoutEffect,useMemo,useRef,useState} from 'react';
import {motion,useReducedMotion} from 'motion/react';
import ServerImport from './ServerImport.jsx';
import LocalTitleUpload from './LocalTitleUpload.jsx';
import {useImportService} from './import-service.js';
import useLibraryProfiles from './use-library-profiles.js';
import DeviceSettings,{CookieNotice} from './PrivacySettings.jsx';
import * as Dialog from '@radix-ui/react-dialog';
import LibrarySetup from './LibrarySetup.jsx';
import TitleBrowser from './TitleBrowser.jsx';
import {TitleImage} from './TitlePage.jsx';
import {clearArtworkCache} from './title-artwork.js';
import {voiceLabel} from './player-model.js';
import {buildTitles} from './library-model.js';
import './title-page.css';
import './blossom/ambient.css';
import {LIBRARY_SORTS,SECTION_LABELS,sectionForItem,sortLibrary} from './library-model.js';
import CatalogFilterDock,{SortMenu,splitTags} from './CatalogFilterDock.jsx';
import {useSectionBrandFor} from './section-brand-store.js';
import {useVault,formatSize,labels} from './vault.js';
import Icon,{BrandMark} from './Icons.jsx';
import {MotionIcon,SiteIcon,glyph} from './motion-icons/MotionIcon.jsx';
import {BootSplash} from './motion/splash.jsx';
import './title-exact/theme-mode.js';
import RoomEntrance from './motion/RoomEntrance.jsx';
import Artwork from './Artwork.jsx';
import {MusicShelf} from './Soundtrack.jsx';
import MiniMusicPlayer from './MiniMusicPlayer.jsx';
import {playMusic} from './music-player.js';
import OnlineLibrary from './OnlineLibrary.jsx';
import {ImportSettings} from './ImportParts.jsx';
import MusicConnections from './MusicConnections.jsx';
import YouTubeServerSession from './YouTubeServerSession.jsx';
import './world-library.css';
import {browseRoute} from './anime-navigation.js';
import {ThemeProvider,AppearanceSettings} from './blossom/ThemeProvider.tsx';
import LanguageSettings from './i18n/LanguageSettings.jsx';
import CatalogueSettings from './CatalogueSettings.jsx';
import {AnimatedNavbar} from './blossom/components/AnimatedNavbar.tsx';
import {AnimeCard} from './blossom/components/AnimeCard.tsx';
import {HeroBanner} from './blossom/components/HeroBanner.tsx';
import {AnimeCarousel} from './blossom/components/AnimeCarousel.tsx';
import {HomeDiscover} from './blossom/HomeDiscover.tsx';
import {SearchSheet} from './title-exact/navbar/NavSearch.jsx';
import {blossomRecord} from './blossom/media-adapter.js';
import {uiLocale} from './i18n/index.js';
import {usePlaceSync} from './use-place-sync.js';

const WatchRoomPage=lazy(()=>import('./WatchRoomPage.jsx'));
// The admin console and the readers load when they open, not with the first page.
const ControlCenter=lazy(()=>import('./control/ControlCenter.jsx'));
const MediaViewer=lazy(()=>import('./MediaViewer.jsx'));
const SharedTitlePage=lazy(()=>import('./SharedTitlePage.jsx'));
const sections=[{id:'anime',art:'video',name:'Аниме',formats:'ТАЙТЛЫ · СЕЗОНЫ · СЕРИИ',icon:'video'},
  {id:'manga',art:'manga',name:'Манга',formats:'ТАЙТЛЫ · ТОМА · ГЛАВЫ',icon:'manga'},
  {id:'ranobe',art:'book',name:'Ранобэ',formats:'ТАЙТЛЫ · ТОМА',icon:'book'},
  {id:'book',art:'book',name:'Книги',formats:'АВТОРЫ · КНИГИ',icon:'book'},
  {id:'music',art:'audio',name:'Музыка',formats:'АЛЬБОМЫ · ТРЕКИ',icon:'audio'}];
const navigation=[{id:'home',label:'Главная',icon:'home'},{id:'library',label:'Библиотека',icon:'library'},{id:'collection',label:'Коллекция',icon:'cloud'},
  {id:'history',label:'История',icon:'history'},{id:'profile',label:'Профиль',icon:'user'}];
const filters=[{id:'all',label:'Всё'},...Object.entries(SECTION_LABELS).map(([id,label])=>({id,label}))];
const guide='https://github.com/Onikri/MediaVault/blob/main/README.md';
function readLocal(key,fallback){try{return JSON.parse(localStorage.getItem(key))||fallback;}catch{return fallback;}}
function writeLocal(key,value){try{localStorage.setItem(key,JSON.stringify(value));}catch{}}
function plural(n){return n%10===1&&n%100!==11?'материал':n%10>=2&&n%10<=4&&(n%100<12||n%100>14)?'материала':'материалов';}

function relatedPage(value,catalog){
  const externalId=value.ids?.mal||value.id;
  const existing=buildTitles(catalog).find(t=>String(t.profile?.sourceId||t.metadataId)===String(externalId)&&t.section===value.kind);
  return existing||{id:'remote:'+value.kind+':'+value.id,name:value.title,section:value.kind,category:value.kind==='anime'?'video':value.kind==='manga'?'manga':'book',items:[],parts:[],metadataId:value.ids?.mal||(value.provider==='wikidata'?null:value.id),
    profile:{...value,source:value.provider==='wikidata'&&!value.ids?.mal?'wikidata':'shikimori',sourceId:externalId,sourceURL:value.sourceURL||'https://shikimori.one/'+(['manga','ranobe'].includes(value.kind)?'mangas':'animes')+'/'+value.id,cover:value.cover,language:'ru',characters:[],related:[],screenshots:[]},external:true};
}
function routedTitle(catalog,id){
  const existing=buildTitles(catalog).find(t=>t.id===id);if(existing)return existing;
  const [prefix,kind,identity]=String(id||'').split(':');if(prefix!=='remote')return null;
  for(const profile of Object.values(catalog?.titleProfiles||{})){
    const value=profile.related?.find(r=>r.kind===kind&&String(r.id)===identity);
    if(value)return relatedPage({...value,artwork:profile.artwork,savedAt:profile.savedAt},catalog);
  }
  return null;
}

function MediaCard({item,saved,onSave,onOpen,readWhole,vaultKey,displayName,detail,hideSave=false,profile,actions,libraryId}){
  const [cover,setCover]=useState('');
  const reduced=useReducedMotion();
  const card=useRef(null);
  const preview=item.previewArtwork,previewURL=preview?'drive:'+preview.id:'';
  const posterURL=hideSave?profile?.cover||previewURL:previewURL||profile?.cover;
  const artworkProfile=preview?{...profile,artwork:{...profile?.artwork,[previewURL]:preview}}:profile;
  useEffect(()=>{
    if(posterURL||!vaultKey||!['image','manga'].includes(item.category)||item.size>20*1024*1024)return;
    let url='',closed=false;const abort=new AbortController();
    const observer=new IntersectionObserver(entries=>{
      if(!entries.some(entry=>entry.isIntersecting))return;
      observer.disconnect();
      (async()=>{
        let blob=await readWhole(item,{silent:true,signal:abort.signal});
        if(item.category==='manga'){
          const {default:JSZip}=await import('jszip');
          const zip=await JSZip.loadAsync(blob);
          const page=Object.values(zip.files).filter(entry=>!entry.dir&&/\.(jpe?g|png|webp|gif)$/i.test(entry.name)).sort((a,b)=>a.name.localeCompare(b.name,undefined,{numeric:true}))[0];
          if(!page)return;blob=await page.async('blob');
        }
        if(closed)return;url=URL.createObjectURL(blob);setCover(url);
      })().catch(()=>{});
    },{rootMargin:'180px'});
    if(card.current)observer.observe(card.current);
    return()=>{closed=true;abort.abort();observer.disconnect();if(url)URL.revokeObjectURL(url);};
  },[item.id,vaultKey,readWhole,posterURL]);
  return <div ref={card} className="blossom-card-slot"><AnimeCard anime={{...blossomRecord(item,profile),title:displayName||item.name}} className={hideSave?'title-card':''} titleName={hideSave?displayName:undefined} depth category={sectionForItem(item)} onOpen={()=>onOpen(item)} favorite={saved} onFavorite={onSave?()=>onSave(item.id):undefined} artwork={posterURL?<TitleImage url={posterURL} profile={artworkProfile} actions={actions} libraryId={libraryId}/>:cover?<img src={cover} alt="" loading="lazy"/>:undefined} detail={detail||formatSize(item.size)}/></div>;
}

function EmptyState({icon='library',title,text,button,onClick}){
  return <div className="empty-state"><div className="empty-illustration"><Icon name={icon} size={42}/><span/><span/></div><h2>{title}</h2><p>{text}</p>{button&&<button className="btn btn-primary" onClick={onClick}>{button}<Icon name="arrow" size={18}/></button>}</div>;
}

function MediaVaultApp(){
  const {state,actions}=useVault();
  const importService=useImportService(state,actions);
  useMangaPolicy(importService);
  const retained=useRetainedWorkspace();useEffect(()=>{setHistoryScope(state.user?.sub);retained?.scope(state.user?.sub);},[retained,state.user?.sub]);
  usePlaceSync(state.user?.sub,importService,retained);
  const [importTab,setImportTab]=useState('catalog');
  const guestSession=useGuestSession(),guest=!state.user?guestSession:null;
  const [guestScreen,setGuestScreen]=useState(()=>readInviteToken()?{mode:'invite',invite:readInviteToken()}:location.hash==='#signin'?{mode:'login'}:null);
  const [profileTab,setProfileTab]=useState(()=>{try{return sessionStorage.getItem('mediavault_control_tab')||'account';}catch{return 'account';}});
  useLibraryProfiles(state,actions,importService.server,importService.active,!!(importService.session?.driveConnected&&importService.session?.serverVersion>=5));
  const reduced=useReducedMotion();
  const [view,setView]=useState(()=>readOnlineTitle()||browseRoute()?'library':new URLSearchParams(location.hash.slice(1)).has('title')?'collection':['home','library','collection','import','history','profile'].includes(location.hash.slice(1))?location.hash.slice(1):'home');
  const [libraryDialog,setLibraryDialog]=useState(false),[libraryIntent,setLibraryIntent]=useState('online');
  const [importTarget,setImportTarget]=useState(null);
  const [importQuery,setImportQuery]=useState(''),[importKind,setImportKind]=useState('anime');
  const [category,setCategory]=useState(()=>readOnlineTitle()?.kind||'all');
  // Doramas are a section of the online library; in the collection they are series.
  const shelf=category==='dorama'?'tv':category;
  const [searchOpen,setSearchOpen]=useState(false),[catalogSearch,setCatalogSearch]=useState({revision:0,item:null,query:''});
  const [query,setQuery]=useState('');
  const [sort,setSort]=useState('newest');
  const [favoritesOnly,setFavoritesOnly]=useState(false);
  const [favorites,setFavorites]=useState([]);
  const [history,setHistory]=useState([]);
  const [selected,setSelected]=useState(null);
  const [activeTitle,setActiveTitle]=useState(null);
  const [genre,setGenre]=useState(''),[year,setYear]=useState(''),[voice,setVoice]=useState(''),[tagFilter,setTagFilter]=useState(''),[formatFilter,setFormatFilter]=useState('');
  const [collectionRail,setCollectionRail]=useState(null);
  const clearCollectionFilters=()=>{setGenre('');setYear('');setVoice('');setTagFilter('');setFormatFilter('');};
  // Each section has its own genres, formats and versions, so filters start over with it.
  useEffect(()=>clearCollectionFilters(),[category]);
  const [libraryId,setLibraryId]=useState(state.libraryId);
  const [passphrase,setPassphrase]=useState('');
  const [again,setAgain]=useState('');
  const [inviteEmail,setInviteEmail]=useState('');
  const [inviteOpen,setInviteOpen]=useState(false);
  const [uploadCollection,setUploadCollection]=useState('');
  const [uploadSection,setUploadSection]=useState('auto'),[uploadPart,setUploadPart]=useState(''),[localTitleOpen,setLocalTitleOpen]=useState(false);
  const search=useRef(null),fileInput=useRef(null),libraryOpener=useRef(null),vaultRef=useRef(state);vaultRef.current=state;
  // Set when the device unlock button in settings opens the vault: that is a request to see the library.
  const unlockedHere=useRef(false);
  const pendingRoute=useRef(/(?:^#|&)(?:episode|title)=/.test(location.hash)?location.hash:'');
  const localPrefix='mediavault_ui_'+(state.libraryId||'none');
  const items=state.catalog?.items||[];
  const busy=!!state.busy;
  const onlineAccess=libraryIntent==='online';
  useEffect(()=>{if(libraryDialog&&onlineAccess&&state.admin&&importService.status==='connected')setLibraryDialog(false);},[libraryDialog,onlineAccess,state.admin,importService.status]);
  useEffect(()=>{setLibraryId(state.libraryId);setFavorites(readLocal(localPrefix+'_saved',[]));setHistory(readLocal(localPrefix+'_history',[]));},[state.libraryId]);
  useLayoutEffect(()=>{if(!state.catalog){setSelected(null);setActiveTitle(null);}clearArtworkCache(state.catalog?state.libraryId+':'+state.user?.sub:'');},[!!state.catalog,state.libraryId,state.user?.sub]);
  function titleLocation(value,replace=false){
    const hash=value?'#'+new URLSearchParams({title:value.id}):'#collection';
    if(location.hash!==hash)window.history[replace?'replaceState':'pushState'](null,'',location.pathname+location.search+hash);
  }
  function restoreRoute(hash){
    const catalog=vaultRef.current.catalog;if(!catalog)return false;
    const params=new URLSearchParams(hash.slice(1)),episodeId=params.get('episode');
    if(episodeId){
      const item=catalog.items.find(i=>i.id===episodeId&&i.category==='video');if(!item)return false;
      const title=buildTitles(catalog).find(t=>t.items.some(i=>i.id===item.id)),point=Number(params.get('t'));
      if(Number.isFinite(point)&&point>=0)sessionStorage.setItem('mediavault_pending_time_'+item.id,String(point));
      setView('collection');setSelected(item);setActiveTitle(title);titleLocation(title,true);return true;
    }
    const title=routedTitle(catalog,params.get('title'));
    if(title){setView('collection');setSelected(current=>title.items.some(item=>item.id===current?.id)?current:null);setActiveTitle(title);titleLocation(title,true);return true;}return false;
  }
  useEffect(()=>{const previous=window.history.scrollRestoration;window.history.scrollRestoration='manual';return()=>{window.history.scrollRestoration=previous;};},[]);
  useEffect(()=>{window.scrollTo({top:0,behavior:'instant'});},[view]);
  useEffect(()=>{
    const change=()=>{const invite=readInviteToken();if(invite){setGuestScreen({mode:'invite',invite});return;}if(location.hash==='#signin'){setGuestScreen({mode:'login'});return;}if(readOnlineTitle()){setView('library');setCategory(readOnlineTitle().kind);return;}if(browseRoute()){setView('library');setCategory('anime');setActiveTitle(null);setSelected(null);return;}if(restoreRoute(location.hash))return;const next=location.hash.slice(1);if(['home','library','collection','import','history','profile'].includes(next)){setView(next);setActiveTitle(null);setSelected(null);}};
    window.addEventListener('hashchange',change);return()=>window.removeEventListener('hashchange',change);
  },[]);
  useEffect(()=>{
    if(!state.catalog)return;
    const resume=pendingRoute.current;
    if(resume){pendingRoute.current='';if(!restoreRoute(resume))go('collection');}
    // Only the landing page jumps to the collection; a reload on #profile stays in the control center.
    else if(state.remembered&&(view==='home'||unlockedHere.current)){unlockedHere.current=false;go('collection');}
  },[!!state.catalog,state.libraryId]);
  const go=useCallback(next=>{setView(next);setActiveTitle(null);if(location.hash!=='#'+next)location.hash=next;},[]);
  useEffect(()=>{const ask=()=>showLibrarySetup('online');addEventListener('mediavault:request-login',ask);return()=>removeEventListener('mediavault:request-login',ask);});
  const openSettings=useCallback(tab=>{setProfileTab(tab||'account');go('profile');},[go]);
  function finishGuest(){setGuestScreen(null);window.history.replaceState(null,'',location.pathname+location.search+'#home');setView('home');}
  function closeGuest(){setGuestScreen(null);if(readInviteToken()||location.hash==='#signin')window.history.replaceState(null,'',location.pathname+location.search+'#'+view);}
  function logout(){if(guest&&!state.user){clearGuestSession();go('home');return;}actions.logout();setPassphrase('');setAgain('');}
  const closeViewer=useCallback(()=>setSelected(null),[]);
  function selectCategory(id){setCategory(id);setFavoritesOnly(false);setQuery('');go('library');}
  function save(id){const next=favorites.includes(id)?favorites.filter(value=>value!==id):[...favorites,id];setFavorites(next);writeLocal(localPrefix+'_saved',next);}
  function open(item){
    if(['video','manga'].includes(item.category)){const title=buildTitles(state.catalog).find(t=>t.items.some(v=>v.id===item.id));setView('collection');setActiveTitle(title);titleLocation(title);}
    if(item.category==='audio'){setSelected(null);const queue=items.filter(i=>i.category==='audio'&&i.collectionId===item.collectionId).map(i=>({id:i.id,title:i.name.replace(/\.[^.]+$/,''),source:'library',item:i,artists:i.artists||[]}));const track=queue.find(t=>t.id===item.id);if(track)playMusic(track,queue);}else setSelected(item);
    const next=[{id:item.id,at:Date.now()},...history.filter(entry=>entry.id!==item.id)].slice(0,60);
    setHistory(next);writeLocal(localPrefix+'_history',next);
  }
  const resumeOpen=useRef(open);resumeOpen.current=open;
  useEffect(()=>{const restore=event=>{const item=vaultRef.current.catalog?.items.find(v=>v.id===event.detail?.id);if(item)resumeOpen.current(item);};addEventListener('mediavault:resume-item',restore);return()=>removeEventListener('mediavault:resume-item',restore);},[]);
  function showLibrarySetup(intent){libraryOpener.current=document.activeElement;setLibraryIntent(typeof intent==='string'?intent:view==='collection'?'drive':'online');setLibraryDialog(true);}
  async function openLibrary(create=false,stay=false){
    const resume=pendingRoute.current;
    const ok=create?await actions.createLibrary(passphrase,again):await actions.unlock(libraryId,passphrase);
    if(ok){setPassphrase('');setAgain('');setCategory('all');if(stay)setLibraryDialog(false);else if(resume)setView('collection');else go('collection');}
  }
  async function connect(){const ok=await actions.connectDrive();if(ok&&state.catalog)go('collection');}
  async function upload(event){const files=Array.from(event.target.files||[]);event.target.value='';if(files.length&&await actions.refreshCatalog())actions.uploadFiles(files,{collection:uploadCollection,section:uploadSection==='auto'?(shelf==='all'?undefined:shelf):uploadSection,part:uploadPart});}
  async function sendInvite(){if(await actions.invite(inviteEmail))setInviteEmail('');}
  function find(){setSearchOpen(true);}
  // «Посмотреть арты» from a character opens the library's art board.
  useEffect(()=>{const arts=event=>{const {query='',title=''}=event.detail||{};setCategory('art');setFavoritesOnly(false);setCatalogSearch(old=>({revision:old.revision+1,item:null,query,filters:{title}}));go('library');window.scrollTo({top:0,behavior:'instant'});};addEventListener('mediavault:arts',arts);return()=>removeEventListener('mediavault:arts',arts);});
  function openSearchResult(item,query='',kind='anime',filters=null){if(item?.kind==='music')playMusic({id:'youtube:'+item.youtubeId,youtubeId:item.youtubeId,title:item.title,artists:item.artists||[],source:'youtube'});go('library');setCategory(item?.kind||kind);setCatalogSearch(old=>({revision:old.revision+1,item,query,filters}));setSearchOpen(false);}
  const allTitles=useMemo(()=>buildTitles(state.catalog),[state.catalog]);
  const favoriteTitles=allTitles.filter(t=>t.items.some(i=>favorites.includes(i.id))).length;
  // Owner tools of the collection live in its rail, under the sections.
  const collectionActions=state.admin&&state.catalog?[
   {id:'title',label:'Добавить тайтл',icon:<Plus size={15}/>,on:localTitleOpen,onClick:()=>setLocalTitleOpen(v=>!v)},
   {id:'files',label:'Файлы',icon:<FilePlus2 size={15}/>,disabled:busy,onClick:()=>fileInput.current?.click()},
   {id:'folder',label:'Папку',icon:<FolderPlus size={15}/>,disabled:busy,title:'Загрузить папку целиком: структура тайтлов и сезонов определится сама',onClick:()=>document.getElementById('foldersInput')?.click()},
   {id:'enrich',label:'Обновить сведения',icon:<Sparkles size={15}/>,disabled:busy||!importService.session?.driveConnected,title:'Сервер заново подберёт обложки, кадры и описания для тайтлов коллекции',onClick:()=>importService.enrichLibrary().then(()=>actions.notify('Кадры и сведения обновляются на сервере. Прогресс — в загрузках профиля.')).catch(actions.error)},
   {id:'reread',label:'Перечитать Диск',icon:<RefreshCw size={15}/>,disabled:busy,title:'Перечитать коллекцию с Google Диска',onClick:actions.refreshCatalog}
  ]:[];
  const collectionHeading=favoritesOnly?'Избранное':filters.find(f=>f.id===shelf)?.label||'Всё';
  useSectionBrandFor(collectionRail,{enabled:view==='collection'&&!activeTitle,sections:[...filters.map(f=>[f.id,f.label]),['favorites','Избранное']],active:favoritesOnly?'favorites':shelf,onPick:id=>{if(id==='favorites'){setFavoritesOnly(true);setCategory('all');return;}setCategory(id);setFavoritesOnly(false);}});
  const itemProfile=item=>{const title=allTitles.find(t=>t.items.some(v=>v.id===item.id));return {...title?.profile,sourceId:title?.profile?.sourceId||title?.metadataId};};
  const sectionTitles=allTitles.filter(t=>shelf==='all'||t.section===shelf),sectionItems=items.filter(item=>shelf==='all'||sectionForItem(item)===shelf);
  const words=list=>[...new Set(list.filter(value=>typeof value==='string'&&value.trim()))].sort((a,b)=>a.localeCompare(b,'ru'));
  const genres=words(sectionTitles.flatMap(t=>t.profile?.genres||[]));
  const years=[...new Set(sectionTitles.map(t=>t.profile?.year).filter(Boolean))].sort((a,b)=>b-a);
  const themes=words(sectionTitles.flatMap(t=>t.profile?.themes||[])),formats=words(sectionTitles.map(t=>t.profile?.format));
  // Video carries a voice-over, reading material a translation; the filter is named after what the section has.
  const versionTitle=['manga','ranobe','book'].includes(shelf)?'Перевод':['anime','movie','tv','video'].includes(shelf)?'Озвучка':'Озвучка и перевод';
  const voices=words(sectionItems.filter(i=>!['audio','image'].includes(i.category)).map(i=>voiceLabel(i,'')));
  const filtered=useMemo(()=>sortLibrary(items.filter(item=>(shelf==='all'||sectionForItem(item)===shelf)&&(!genre||(itemProfile(item)?.genres||[]).includes(genre))&&(!year||String(itemProfile(item)?.year)===year)&&(!voice||voiceLabel(item,'')===voice)&&(!tagFilter||splitTags(tagFilter).every(tag=>(itemProfile(item)?.themes||[]).includes(tag)))&&(!formatFilter||itemProfile(item)?.format===formatFilter)&&(!favoritesOnly||favorites.includes(item.id))&&[item.name,state.catalog?.storage?.collections?.find(group=>group.id===item.collectionId)?.name,itemProfile(item)?.title,...(itemProfile(item)?.aliases||[]),...Object.values(state.catalog?.storage?.collections?.find(group=>group.id===item.collectionId)?.metadata?.titles||{})].join(' ').toLocaleLowerCase().includes(query.toLocaleLowerCase())),sort,itemProfile),[state.catalog,shelf,query,favoritesOnly,favorites,sort,genre,year,voice,tagFilter,formatFilter]);
  const recent=history.map(entry=>({entry,item:items.find(item=>item.id===entry.id)})).filter(record=>record.item);
  const totalSize=items.reduce((sum,item)=>sum+item.size,0);
  const card=item=><MediaCard key={item.id} item={item} saved={favorites.includes(item.id)} onSave={save} onOpen={open} readWhole={actions.readWhole} vaultKey={state.key} profile={itemProfile(item)} actions={actions} libraryId={state.libraryId}/>;
  function saveTitle(title){const ids=title.items.map(i=>i.id),remove=ids.some(id=>favorites.includes(id)),next=remove?favorites.filter(id=>!ids.includes(id)):[...new Set([...favorites,...ids])];setFavorites(next);writeLocal(localPrefix+'_saved',next);}
  const titleCard=(title,onOpen)=>{const cover=title.items.find(item=>item.category==='image')||title.items[0];return <MediaCard key={title.id} item={cover} displayName={title.profile?.title||title.name} detail={title.items.length+' '+plural(title.items.length)+' · '+formatSize(title.size)} hideSave saved={title.items.some(i=>favorites.includes(i.id))} onSave={()=>saveTitle(title)} onOpen={onOpen} readWhole={actions.readWhole} vaultKey={state.key} profile={{...title.profile,sourceId:title.profile?.sourceId||title.metadataId}} actions={actions} libraryId={state.libraryId}/>;};

  return <div className="app-shell" data-view={view}>
    <div className="ambient-backdrop" aria-hidden="true"><b className="ambient-depth"><i/><i/><i/></b></div>
    <AnimatedNavbar links={navigation.map(v=>({...v,icon:<SiteIcon name={v.id} size={17}/>}))} active={view} onNavigate={go} onSearch={find} searchActive={searchOpen} search={<SearchSheet key="search" service={importService} onClose={()=>setSearchOpen(false)} onChoose={item=>openSearchResult(item)} onBrowse={(query,kind,filters)=>openSearchResult(null,query,kind,filters)}/>} onBrand={()=>go('home')}><MiniMusicPlayer service={importService} placement="nav" userId={state.user?.sub} prepareStream={actions.prepareStream} readWhole={actions.readWhole} resolveItem={id=>state.catalog?.items.find(i=>i.id===id)}/><VideoDock/><ChapterSaveDock userId={String(state.user?.sub||'')}/><NavThemeToggle/><NotificationBell userId={state.user?.sub} notice={state.toast} onOpenTask={()=>{setImportTab('queue');go('import');}}/><ProfileMenu state={state} guest={guest?.guest} importActive={importService.active} onNavigate={next=>next==='profile'?openSettings('account'):go(next)} onDownloads={()=>{setImportTab('queue');go('import');}} onGuests={()=>openSettings('guests')} onControl={()=>openSettings('overview')} onLogin={actions.login} onGuestLogin={()=>setGuestScreen({mode:'login'})} onLogout={logout}/></AnimatedNavbar>
    <motion.main key={view} className="app-main" initial={reduced?false:{opacity:0,y:7}} animate={{opacity:1,y:0}} transition={{duration:reduced?0:.45,ease:[.22,1,.36,1]}}>
      {view==='home'&&<>
        <HomeDiscover server={importService.server} onChoose={item=>openSearchResult(item)} onCatalog={()=>go('library')}/>
        <NavigationRail className="home-sections" variant="categories" count={sections.length+3} aria-label="Разделы медиа">
         {[...sections,{id:'movie',name:'Фильмы',icon:'video'},{id:'tv',name:'Сериалы',icon:'video'},{id:'dorama',name:'Дорамы',icon:'video'}].map(section=>
          <NavigationItem key={section.id} label={section.name} icon={<SiteIcon name={glyph(section.id)?section.id:section.id==='dorama'?'tv':'anime'}/>} onClick={()=>selectCategory(section.id)}/>)}
        </NavigationRail>
        {state.catalog&&recent.length>0&&<AnimeCarousel title="Продолжить" moreLabel="История" onMore={()=>go('history')}>{recent.filter(({item},i,values)=>values.findIndex(v=>v.item.collectionId===item.collectionId)===i).slice(0,12).map(({item})=><MediaCard key={item.id} item={item} displayName={itemProfile(item)?.title||item.name} detail={(item.category==='manga'?'Глава ':item.category==='video'?'Серия ':'')+(item.episode||'')} saved={favorites.includes(item.id)} onSave={save} onOpen={open} readWhole={actions.readWhole} vaultKey={state.key} profile={itemProfile(item)} actions={actions} libraryId={state.libraryId}/>)}</AnimeCarousel>}
        {state.catalog&&allTitles.length>0&&<AnimeCarousel title="В коллекции" onMore={()=>{setCategory('all');go('collection');}}>{allTitles.slice().sort((a,b)=>new Date(b.addedAt)-new Date(a.addedAt)).slice(0,12).map(title=>titleCard(title,()=>{go('collection');setActiveTitle(title);titleLocation(title);window.scrollTo({top:0,behavior:'instant'});}))}</AnimeCarousel>}
        <footer className="app-footer"><BrandMark/><span>MediaVault</span><a href={guide} target="_blank" rel="noopener noreferrer">Справка</a></footer>
      </>}

      {view==='import'&&<ServerImport initialTab={importTab} state={state} actions={actions} service={importService} initialItem={importTarget} initialQuery={importQuery} initialKind={importKind} onOpenLibrary={showLibrarySetup} onConnect={showLibrarySetup}/>}

      {['library','collection'].includes(view)&&<>
        <div className="page-title-row"><div><p className="eyebrow">Каталог</p><h1 className="page-title">{view==='library'?'Библиотека':'Моя коллекция'}</h1><p className="page-subtitle">{view==='library'?'Поиск в онлайн-каталогах и источниках.':<><span id="count">{items.length} файлов</span>{items.length>0?' · '+formatSize(totalSize):''}</>}</p></div><Icon name="library" size={29}/></div>
        {view==='library'?<OnlineLibrary key={catalogSearch.revision} actions={actions} initialItem={catalogSearch.item} initialQuery={catalogSearch.query} initialFilters={catalogSearch.filters} state={state} service={importService} category={category} onCategory={setCategory} onChooseGlobal={item=>openSearchResult(item)} onOpenLibrary={showLibrarySetup}/>:<>
        {category==='music'&&<MusicShelf userId={state.user?.sub}/>}
        <div className={'library-workspace collection-workspace is-railed'+(activeTitle?' title-is-open':'')}>
        
        <div className="library-workspace-main"><RailLayout rail={!activeTitle&&<LibraryRail railRef={setCollectionRail} className="library-rail collection-rail" label="Разделы коллекции" kicker="Коллекция" note={items.length+' '+plural(items.length)+(items.length>0?' · '+formatSize(totalSize):'')} sections={[...filters.map(f=>({id:f.id,label:f.label,ariaLabel:'Раздел '+f.label,count:f.id==='all'?allTitles.length:allTitles.filter(t=>t.section===f.id).length})),{id:'favorites',label:'Избранное',ariaLabel:'Раздел Избранное',count:favoriteTitles}]} active={favoritesOnly?'favorites':shelf} onPick={id=>{if(id==='favorites'){setFavoritesOnly(!favoritesOnly);setCategory('all');}else{setCategory(id);setFavoritesOnly(false);}}} actions={collectionActions}/>}>{state.admin&&state.catalog&&<section id="adminPanel" className="collection-admin" aria-label="Пополнение коллекции"><input id="foldersInput" type="file" webkitdirectory="" directory="" multiple hidden onChange={upload}/><input ref={fileInput} id="filesInput" type="file" multiple hidden onChange={upload}/>{localTitleOpen&&<LocalTitleUpload state={state} actions={actions} service={importService} onOpenLibrary={showLibrarySetup} initialKind={['book','ranobe','manga','anime','music'].includes(category)?category:'book'}/>}<details className="upload-options"><summary><span>Куда добавлять файлы</span><b>{[uploadSection==='auto'?'По папке или формату':SECTION_LABELS[uploadSection],uploadCollection,uploadPart].filter(Boolean).join(' · ')}</b></summary><div className="local-upload-settings"><div className="import-field-grid"><div className="form-field"><label className="input-label" htmlFor="uploadSection">Раздел</label><select id="uploadSection" className="field-input" value={uploadSection} onChange={event=>setUploadSection(event.target.value)}><option value="auto">По папке или формату</option>{Object.entries(SECTION_LABELS).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></div><div className="form-field"><label className="input-label" htmlFor="uploadCollection">Название тайтла / альбома</label><input id="uploadCollection" className="field-input" value={uploadCollection} onChange={event=>setUploadCollection(event.target.value)} placeholder="Например, Наруто — без номера сезона"/></div></div><label className="input-label" htmlFor="uploadPart">Сезон, том или часть</label><input id="uploadPart" className="field-input" value={uploadPart} onChange={event=>setUploadPart(event.target.value)} placeholder="Необязательно: Сезон 1, Том 2…"/><span className="fine">При выборе папки структура определяется автоматически. Ранобэ можно выбрать отдельно от книг. Все файлы одного тайтла попадут в его папку.</span></div></details><div id="uploadQueue" className="upload-panel">{state.uploadProgress.map(progress=><div className="upload-row" key={progress.id}><div><span>{progress.status==='done'?'✓ ':progress.status==='error'?'✕ ':''}{progress.name}</span><small>{progress.status==='error'?progress.error:progress.status==='done'?'В библиотеке':({preparing:'Подготовка',encrypting:'Шифрование',uploading:'Загрузка',saving:'Сохранение каталога'}[progress.phase]||'Загрузка')+' · '+Math.min(100,Math.round(progress.loaded/(progress.total||1)*100))+'%'}</small></div><div className="progress-track"><div className="progress-fill" style={{width:(progress.loaded/(progress.total||1)*100)+'%'}}/></div></div>)}</div></section>}{!activeTitle&&<><RailHeader title={collectionHeading} count={favoritesOnly?favoriteTitles:category==='all'?allTitles.length:allTitles.filter(t=>t.section===category).length}/><DeviceShelf userId={state.user?.sub}/><CatalogFilterDock morphId="collection-filters" kind="collection" variant="drawer" title={collectionHeading} search={<div className="catalog-search-wrap"><div className="search-bar catalog-search"><Icon name="search" size={20}/><input id="searchInput" ref={search} className="search-input" value={query} onChange={event=>{setQuery(event.target.value);setActiveTitle(null);setSelected(null);}} placeholder="Поиск по коллекции" aria-label="Поиск в библиотеке"/>{query&&<button className="search-clear icon-button" onClick={()=>setQuery('')} aria-label="Очистить поиск"><Icon name="close" size={17}/></button>}</div></div>} fields={['genre','year','tag','format',...(['music','image'].includes(category)?[]:['voice'])]} filters={{genre,year,tag:tagFilter,format:formatFilter,age:''}} genres={genres} years={years} tags={themes} formats={formats} voice={voice} voiceExact voiceTitle={versionTitle} voiceOptions={voices} onVoice={setVoice} onFilter={(key,value)=>({genre:setGenre,year:setYear,tag:setTagFilter,format:setFormatFilter})[key]?.(value)} onReset={clearCollectionFilters}/></>}
        <TitleBrowser shareService={importService} tools={<SortMenu value={sort} options={LIBRARY_SORTS} onChange={setSort}/>} isFavorite={title=>title.items.some(i=>favorites.includes(i.id))} onFavorite={saveTitle} catalog={state.catalog} items={filtered} sort={sort} renderFile={card} renderTitle={titleCard} state={{...state,importActive:importService.active,server:importService.server}} actions={actions} selected={activeTitle} onSelectTitle={value=>{setActiveTitle(value);titleLocation(value);window.scrollTo({top:0,behavior:'instant'});}} onPlay={open} selectedVideo={selected?.category==='video'?selected:null} onClosePlayer={closeViewer} onImport={(name,kind,p)=>{setImportTarget(p?.sourceId?{...p,id:'shikimori:'+kind+':'+p.sourceId,provider:'shikimori',providers:['shikimori'],providerId:p.sourceId,kind:['anime','manga','ranobe','movie','tv'].includes(kind)?kind:'anime',ids:{mal:p.sourceId},titles:{ru:name},aliases:p.aliases||[],genres:p.genres||[],tags:p.themes||[],links:[],releases:[]}:null);setImportQuery(name);setImportKind(['anime','manga','ranobe','movie','tv'].includes(kind)?kind:'anime');go('import');}} onRelated={value=>{setSelected(null);openSearchResult({id:'related:'+value.kind+':'+value.id,kind:value.kind,provider:'shikimori',providerId:String(value.ids?.mal||value.id),ids:{mal:String(value.ids?.mal||value.id)},title:value.title,cover:value.cover,aliases:[value.title],genres:[],tags:[],links:[],releases:[]});}}/>
        {!state.catalog?<EmptyState icon="lock" title="Коллекция не подключена" text="Войди через Google и открой личную библиотеку. Здесь будут твои манга, фильмы, книги и музыка." button="Подключить библиотеку" onClick={()=>go('profile')}/>:filtered.length===0?<EmptyState icon={query?'search':favoritesOnly?'bookmark':'book'} title={query?'Ничего не нашлось':favoritesOnly?'Сохрани самое любимое':'В коллекции пока нет файлов'} text={query?'Попробуй другое название или выбери другой раздел.':favoritesOnly?'Нажми на закладку на обложке, чтобы добавить материал сюда.':state.admin?'Добавь первый файл — и твоя следующая история будет здесь.':'Когда владелец добавит материалы, они появятся в этом разделе.'} button={state.admin&&!query&&!favoritesOnly?'Добавить первый файл':undefined} onClick={()=>fileInput.current?.click()}/>:null}</RailLayout>
        </div></div>
        </>}
      </>}

      {view==='history'&&<>
        <div className="page-title-row"><div><p className="eyebrow">Знакомые истории</p><h1 className="page-title">История</h1><p className="page-subtitle">Всё, что ты открывал в библиотеке и коллекции на этом устройстве</p></div><Icon name="history" size={29}/></div>
        <HistoryTimeline recent={recent} onOpen={open} userId={state.user?.sub} libraryId={state.libraryId} actions={actions} onForgetCollection={id=>{const next=history.filter(v=>v.id!==id);setHistory(next);writeLocal(localPrefix+'_history',next);}} onClearCollection={()=>{setHistory([]);writeLocal(localPrefix+'_history',[]);}} renderCover={item=>{const profile=itemProfile(item),preview=item.previewArtwork,url=preview?'drive:'+preview.id:profile?.cover||item.preview;return url?<TitleImage url={url} profile={preview?{...profile,artwork:{...profile?.artwork,[url]:preview}}:profile} actions={actions} libraryId={state.libraryId}/>:<Artwork kind={item.category}/>;}} empty={<EmptyState icon="history" title="История пуста" text="Открой тайтл в библиотеке или файл из коллекции — он появится здесь." button="Открыть библиотеку" onClick={()=>go('library')}/>}/>
      </>}

      {view==='profile'&&<Suspense fallback={<div className="lazy-stage" role="status" aria-label="Загружаем…"/>}><ControlCenter state={state} guest={guest} service={importService} initialTab={profileTab} onLogout={logout} onOpenRoom={id=>window.open(roomLink(id),'_blank','noopener')} panels={{
        account:<>        <section className="profile-card"><ProfileAvatar user={state.user} className="profile-avatar" editable/><div className="profile-meta"><h2>{state.user?(state.user.given_name||'Твой профиль'):guest?guest.guest.name:'Добро пожаловать'}</h2><p>{state.user?state.user.email:guest?'Гостевой профиль · @'+guest.guest.login+(guest.guest.expiresAt?' · до '+new Date(guest.guest.expiresAt*1000).toLocaleDateString(uiLocale()):''):'Войди, чтобы открыть свою коллекцию'}</p><span id="status" className={'status-pill'+(state.catalog?' connected':'')}>{state.status}</span></div><div className="profile-actions"><button id="loginBtn" className="btn btn-primary" disabled={!!state.user||busy} onClick={actions.login}>{state.user?<><Icon name="check" size={17}/>Вход выполнен</>:<><GoogleMark/>Войти через Google</>}</button>{!state.user&&!guest&&<button className="btn btn-secondary" onClick={()=>setGuestScreen({mode:'login'})}><Icon name="user" size={17}/>Вход по приглашению</button>}{state.user&&(!state.driveConnected||state.catalog)&&<button id="driveBtn" className="btn btn-secondary" disabled={busy} onClick={connect}><Icon name="cloud" size={18}/>{state.driveConnected?'Обновить доступ к файлам':state.catalog?'Подключить Drive заново':'Разрешить доступ к файлам'}</button>}</div></section>
        {state.notice&&<aside id="notice" className="notice-card"><span><Icon name={state.authConfigured?'lock':'cloud'} size={21}/></span><div><h3 className="notice-title">{state.authConfigured?state.notice.title:'Остался один шаг для входа'}</h3><p>{state.authConfigured?state.notice.text:'Нужно завершить настройку Google. Пока коллекция закрыта, твои файлы остаются в твоём Drive.'}</p>{!state.authConfigured&&<a className="text-link" href={guide} target="_blank" rel="noopener noreferrer">Как подключить Google<Icon name="arrow" size={15}/></a>}</div></aside>}
        {state.driveConnected&&!state.catalog&&<LibrarySetup state={state} libraryId={libraryId} setLibraryId={setLibraryId} passphrase={passphrase} setPassphrase={setPassphrase} again={again} setAgain={setAgain} onOpen={openLibrary} onFind={actions.findMyLibrary}/>}
        
        <section className="settings-card about-card"><BrandMark/><div><h3>MediaVault</h3><p>Личная медиатека. Файлы шифруются перед сохранением в твоём Google Drive.</p><a className="text-link" href={guide} target="_blank" rel="noopener noreferrer">Помощь и настройка<Icon name="arrow" size={14}/></a></div></section>
</>,
        appearance:<><LanguageSettings/><AppearanceSettings/><CatalogueSettings/></>,
        storage:!guest||state.user?<>{state.catalog&&<section className="settings-card"><div className="section-heading"><h2 className="section-title">Твоя коллекция</h2><span className="status-pill connected"><Icon name="check" size={13}/> Открыта</span></div><div className="profile-stats"><div><strong>{items.length}</strong><span>{plural(items.length)}</span></div><div><strong>{formatSize(totalSize)}</strong><span>в твоём Drive</span></div><div><strong>{state.admin?'Владелец':'Зритель'}</strong><span>твой доступ</span></div></div><button className="btn btn-secondary" onClick={()=>go('collection')}>В мою коллекцию<Icon name="arrow" size={17}/></button></section>}<section className="settings-card connection-settings-card"><h2>Подключения и импорт</h2><p className="fine">Настройки соединения с сервером и Google Диском доступны только в профиле.</p><ImportSettings service={importService} state={state} onConnect={showLibrarySetup}/><div className="connection-settings-status" role="status"><span className={importService.status==='connected'?'is-ready':''}>{importService.status==='connected'?'Сервер подключён':'Сервер не подключён'}</span><span>{state.driveConnected?'Браузер: Google Диск подключён':'Браузер: Google Диск не подключён'}</span></div></section><DriveServerStatus service={importService} enabled={!!(state.admin&&state.user)}/></>:null,
        sources:!guest||state.user?<>{state.admin&&<section className="settings-card"><h2>Переводчик Google</h2><GoogleKeySettings scope={state.user?.sub} service={importService} server onSaveServer={slots=>importService.request('/reader/google/keys',{method:'POST',body:{slots}})}/></section>}<AllohaConnection service={importService}/><YouTubeServerSession service={importService} enabled={!!(state.admin&&state.user)}/><MusicConnections userId={state.user?.sub}/>{state.admin&&importService.status==='connected'&&Number(importService.session?.serverVersion)>=14&&<section className="settings-card manga-sources-card"><h2>Читалки манги</h2><p className="fine">Расширения Suwayomi на ВМ. Подключённые читалки появятся в общем поиске переводов.</p><MangaSourceManager service={importService}/></section>}</>:null,
        privacy:<DeviceSettings state={state} actions={{...actions,biometricUnlock:()=>{unlockedHere.current=true;return actions.biometricUnlock();}}}/>
      }}/></Suspense>}
    </motion.main>
    <CookieNotice state={state} actions={actions}/>
    <SceneSearch service={importService}/>
    {guestScreen&&<GuestAccess mode={guestScreen.mode} invite={guestScreen.invite} onDone={finishGuest} onClose={closeGuest} onGoogle={()=>{closeGuest();actions.login();}}/>}

    <Dialog.Root open={libraryDialog} onOpenChange={value=>{setLibraryDialog(value);if(!value){setPassphrase('');setAgain('');}}}><Dialog.Portal><Dialog.Overlay className="dialog-overlay"/><Dialog.Content className="server-dialog import-library-dialog" onCloseAutoFocus={event=>{event.preventDefault();libraryOpener.current?.isConnected&&libraryOpener.current.focus({preventScroll:true});}}><Dialog.Close className="icon-button dialog-close" aria-label="Закрыть подключение библиотеки"><Icon name="close" size={18}/></Dialog.Close><Dialog.Title>{onlineAccess?'Онлайн-просмотр':'Библиотека для импорта'}</Dialog.Title><Dialog.Description>Выбранные тайтл, озвучка и серии останутся на странице.</Dialog.Description>{!state.user&&guest&&onlineAccess?<><p>{importService.error||'Ты вошёл как гость «'+guest.guest.name+'». Подключаем источники.'}</p><button className="btn btn-primary" onClick={()=>importService.refresh().then(()=>setLibraryDialog(false)).catch(()=>{})}>Подключить</button></>:!state.user?<div className="form-actions"><button className="btn btn-primary" disabled={busy} onClick={actions.login}><GoogleMark/>Войти через Google</button><button className="btn btn-secondary" onClick={()=>{setLibraryDialog(false);setGuestScreen({mode:'login'});}}>Вход по приглашению</button></div>:!state.admin?<><p>Войди владельцем: roma.shevchenko2020@gmail.com.</p><button className="btn btn-secondary" onClick={actions.logout}>Сменить аккаунт</button></>:onlineAccess?<><p>{importService.error||'Подключаем источники. Google Диск открывать не требуется.'}</p><button className="btn btn-primary" onClick={()=>importService.refresh().catch(()=>{})}>Подключить сервер</button></>:!state.driveConnected?<button className="btn btn-primary" disabled={busy} onClick={actions.connectDrive}>Разрешить доступ к библиотеке</button>:!state.catalog?<LibrarySetup state={state} libraryId={libraryId} setLibraryId={setLibraryId} passphrase={passphrase} setPassphrase={setPassphrase} again={again} setAgain={setAgain} onOpen={create=>openLibrary(create,true)} onFind={actions.findMyLibrary}/>:<button className="btn btn-primary" onClick={()=>setLibraryDialog(false)}>Библиотека открыта — продолжить</button>}</Dialog.Content></Dialog.Portal></Dialog.Root>

    {selected&&selected.category!=='video'&&state.catalog&&<Suspense fallback={null}><MediaViewer userId={state.user?.sub} key={selected.category==='manga'?'manga-reader':selected.id} item={selected} catalog={state.catalog} libraryId={state.libraryId} onSelectItem={open} onClose={closeViewer} readWhole={actions.readWhole} readRange={actions.readRange} readerService={importService} prepareStream={actions.prepareStream} onError={actions.error}/></Suspense>}
  </div>;
}

function GoogleMark(){return <svg width="17" height="17" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M21.8 12.2c0-.7-.1-1.4-.2-2.1H12v4h5.5a4.7 4.7 0 0 1-2.1 3.1v2.6h3.4c2-1.8 3-4.4 3-7.6ZM12 22c2.8 0 5.1-.9 6.8-2.4l-3.4-2.6a6.2 6.2 0 0 1-9.2-3.2H2.7v2.7A10.2 10.2 0 0 0 12 22ZM6.2 13.8a6.1 6.1 0 0 1 0-3.6V7.5H2.7a10 10 0 0 0 0 9l3.5-2.7ZM12 6c1.5 0 2.8.5 3.9 1.5l3-3A10.2 10.2 0 0 0 2.7 7.5l3.5 2.7A6.1 6.1 0 0 1 12 6Z"/></svg>}

export default function App(){const [share,setShare]=useState(()=>new URLSearchParams(location.hash.slice(1)).get('share'));useEffect(()=>{const update=()=>setShare(new URLSearchParams(location.hash.slice(1)).get('share'));addEventListener('hashchange',update);return()=>removeEventListener('hashchange',update);},[]);const [room,setRoom]=useState(()=>new URLSearchParams(location.hash.slice(1)).get('room'));useEffect(()=>{const update=()=>setRoom(new URLSearchParams(location.hash.slice(1)).get('room'));addEventListener('hashchange',update);return()=>removeEventListener('hashchange',update);},[]);return <ThemeProvider><RetainedMediaProvider>{share?<Suspense fallback={<div className="watch-room-gate">Открываем…</div>}><SharedTitlePage token={share}/></Suspense>:room?<CrashBoundary label="Комната" className="crash-page"><RoomEntrance key={room} identity={room}/><Suspense fallback={<div className="watch-room-gate">Загружаем комнату…</div>}><WatchRoomPage identity={room}/></Suspense></CrashBoundary>:<><BootSplash/><MediaVaultApp/></>}</RetainedMediaProvider></ThemeProvider>;}
