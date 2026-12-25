// «Дорамы» is a section of the series catalogue: live-action series of six
// countries. The server marks its rows; rows of other catalogues are judged by
// the same rule (server/catalogue_doramas.py, is_dorama).
export const DORAMA_COUNTRIES={KR:'Корея Южная',JP:'Япония',CN:'Китай',TW:'Тайвань',HK:'Гонконг',TH:'Таиланд'};
const PLACES=new Set([...Object.values(DORAMA_COUNTRIES),'Южная Корея'].map(value=>value.toLocaleLowerCase('ru')));
const NOT_DRAMA=new Set(['аниме','мультфильм','анимация','anime','animation','cartoon','реальное тв','ток-шоу','игра','новости','документальный','концерт','церемония']);
const labels=values=>(values||[]).map(value=>String(value).toLocaleLowerCase('ru'));
export function isDorama(item){
 if(item?.kind!=='tv')return false;
 if(item.sections?.includes('dorama'))return true;
 return labels(item.tags).some(tag=>PLACES.has(tag))&&![...labels(item.genres),...labels(item.tags)].some(label=>NOT_DRAMA.has(label));
}
export const doramaCountry=show=>DORAMA_COUNTRIES[(show?.network?.country||show?.webChannel?.country)?.code]||'';
