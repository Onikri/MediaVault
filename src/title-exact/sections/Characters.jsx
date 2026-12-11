import {useEffect, useLayoutEffect, useRef, useState} from 'react';
import {createPortal} from 'react-dom';
import {AnimatePresence, motion, useReducedMotion} from 'motion/react';
import {ArrowUpRight, BookOpen, ChevronLeft, ChevronRight, ExternalLink, Images, Tv, X} from 'lucide-react';
import {gsap} from '../../motion-icons/gsap-setup.js';
import {SplitText} from 'gsap/SplitText';
import {browseHref} from '../../anime-navigation.js';
import {SectionFrame, ease, glass, roundButton, useEntered} from './ui.jsx';
import Panorama from './Panorama.jsx';

gsap.registerPlugin(SplitText);
const ROLES = {main: 'Главный', supporting: 'Второстепенный', background: 'Эпизодический'};
const roleName = role => ROLES[String(role || '').toLowerCase()] || role || '';

/* Персонажи: two rows of portrait cards with a panorama map of the whole cast;
   a card flies out into the glass dossier (the design's «Досье»). */
const plural = n => n % 10 === 1 && n % 100 !== 11 ? 'персонаж' : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? 'персонажа' : 'персонажей';
export function CharactersRow({k, isNoir, characters, onOpen, renderImage, emptyNote}) {
  const [ref, entered] = useEntered();
  if (!characters?.length) return <SectionFrame><p className="text-[13px] text-zinc-400">{emptyNote}</p></SectionFrame>;
  return <SectionFrame>
    <div ref={ref}>
      <Panorama items={characters} idOf={c => String(c.id || c.name)} k={k} isNoir={isNoir} label="Персонажи" mapLabel="Карта персонажей" caption={`${characters.length} ${plural(characters.length)} · нажми на карточку, чтобы открыть досье`}
        renderCard={(c, idx) => <button type="button" onClick={e => onOpen(c, e.currentTarget)} aria-label={'Досье: ' + c.name}
          className={`kt-char group relative block w-full aspect-[3/4] rounded-[22px] overflow-hidden border text-left transition-[transform,box-shadow,border-color,opacity] duration-700 hover:-translate-y-1.5 ${isNoir ? 'border-white/20 hover:border-white/60' : 'border-white/[0.08] hover:border-rose-300/40 hover:shadow-[0_24px_50px_-22px_rgba(225,29,72,0.55)]'} ${entered ? 'opacity-100 translate-y-0' : 'opacity-0 translate-y-8'}`}
          style={{transitionDelay: entered ? `${Math.min(idx, 12) * 45}ms` : '0ms'}}>
          <span aria-hidden="true" className={`absolute inset-0 p-3.5 bg-[radial-gradient(circle_at_30%_20%,rgba(244,63,94,0.22),transparent_65%)] ${glass(isNoir)}`}><span className="block text-[30px] leading-[0.9] font-black tracking-tighter text-white/[0.16] break-words transition-colors duration-500 group-hover:text-white/[0.24]">{c.name}</span></span>
            {c.image && <span className={`absolute inset-0 kt-cover kt-top transition-transform duration-700 ease-out group-hover:scale-[1.07] ${isNoir ? 'grayscale' : ''}`}>{renderImage(c)}</span>}
          <span className="absolute inset-0 bg-gradient-to-t from-black/90 via-black/20 to-transparent"/>
          {roleName(c.role) && <span className="absolute top-3 left-3 px-2 py-0.5 rounded-full bg-black/45 border border-white/15 text-[9px] uppercase tracking-[0.14em] text-white/90">{roleName(c.role)}</span>}
          <span className="absolute inset-x-3.5 bottom-3.5">
            <span className="block text-[15px] font-black tracking-tight text-white leading-tight line-clamp-2">{c.name}</span>
            {c.voice && <span className={`block mt-1 text-[10px] truncate ${isNoir ? 'text-zinc-300' : 'text-rose-200/80'}`}>Сэйю · {c.voice}</span>}
          </span>
          <span className="absolute top-3 right-3 w-7 h-7 grid place-items-center rounded-full bg-black/45 border border-white/15 text-white opacity-0 -translate-y-1 group-hover:opacity-100 group-hover:translate-y-0 transition-all duration-300"><ArrowUpRight size={13}/></span>
        </button>}
        renderMini={c => <>
          <span className={`absolute inset-0 ${glass(isNoir)}`}/>{c.image && <span className={`absolute inset-0 kt-cover kt-top transition-transform duration-500 group-hover:scale-110 ${isNoir ? 'grayscale' : ''}`}>{renderImage(c)}</span>}
          <span className="absolute inset-0 bg-gradient-to-t from-black/85 via-transparent to-transparent"/>
          <span className="absolute inset-x-2 bottom-1.5 text-[10px] font-bold leading-tight text-white line-clamp-2">{c.name}</span>
        </>}/>
    </div>
  </SectionFrame>;
}

// Thin bars, the current one long. Changing pages, the coloured drop stretches
// across to the next bar, then its tail pulls in while the bars resize under it.
const BAR = 12, LONG = 32, GAP = 6;
const barLeft = (i, active) => i * (BAR + GAP) + (i > active ? LONG - BAR : 0);
function LiquidPager({index, names, onPick, isNoir}) {
  const drop = useRef(null), last = useRef(index), count = names.length;
  useLayoutEffect(() => {
    const from = last.current, to = index, el = drop.current;
    last.current = index;
    const a = barLeft(from, from), b = barLeft(to, to);
    if (from === to) { gsap.set(el, {left: b, width: LONG}); return; }
    const right = to > from;
    const tl = gsap.timeline()
      .to(el, {left: right ? a : b, width: right ? b + LONG - a : a + LONG - b, duration: .3, ease: 'power2.inOut'})
      .to(el, {left: b, width: LONG, duration: .45, ease: 'back.out(2.2)'});
    return () => tl.kill();
  }, [index]);
  return <div className="relative h-1.5" style={{width: (count - 1) * (BAR + GAP) + LONG}}>
    {names.map((name, i) => <button key={i} type="button" aria-label={name} aria-current={i === index ? 'true' : undefined} onClick={() => onPick(i)}
      className="absolute top-0 h-1.5 rounded-full bg-white/20 hover:bg-white/40 transition-[left,width,background-color] duration-500 ease-[cubic-bezier(.22,1,.36,1)]"
      style={{left: barLeft(i, index), width: i === index ? LONG : BAR}}/>)}
    <span ref={drop} className={`absolute top-0 h-1.5 rounded-full pointer-events-none ${isNoir ? 'bg-white' : 'bg-rose-500'}`}/>
  </div>;
}

/* The dossier: the portrait flies in from the card, the name splits into
   letters. Walking the cast is direction-aware: the text leaves against the
   move and the next one enters with it; the portrait slides the same way. */
export function Dossier({characters, character, busy, error, origin, isNoir, onPick, onClose, renderArtwork, onRelated, workTitle = '', kind = 'character'}) {
  const root = useRef(null), art = useRef(null), body = useRef(null), dir = useRef(1), moving = useRef(false), shownIndex = useRef(-1), reduce = useReducedMotion();
  const [spoilers, setSpoilers] = useState(false);
  const found = characters.findIndex(c => String(c.id) === String(character.id));
  const index = found < 0 ? 0 : found, count = characters.length;
  const indexRef = useRef(index); indexRef.current = index;
  useEffect(() => setSpoilers(false), [character.id]);
  useLayoutEffect(() => {
    if (reduce) return;
    const from = origin?.isConnected ? origin.getBoundingClientRect() : null, to = art.current.getBoundingClientRect();
    const tl = gsap.timeline();
    tl.from(root.current.querySelector('.kt-dossier-veil'), {opacity: 0, duration: .4});
    if (from && to.width) tl.from(art.current, {x: from.left - to.left, y: from.top - to.top, scaleX: from.width / to.width, scaleY: from.height / to.height, transformOrigin: '0 0', borderRadius: 24, duration: .75, ease: 'expo.out'}, 0);
    tl.from(root.current.querySelector('.kt-dossier-card'), {opacity: 0, duration: .35}, 0);
    tl.from(root.current.querySelector('.kt-dossier-panel'), {opacity: 0, x: 40, duration: .6, ease: 'expo.out'}, .15);
    return () => tl.kill();
  }, []);
  // The new text enters along the direction of travel; the first open rises from below.
  useLayoutEffect(() => {
    if (shownIndex.current === index) return;
    const first = shownIndex.current < 0;
    shownIndex.current = index;
    if (reduce) { moving.current = false; return; }
    const d = dir.current, name = body.current.querySelector('.kt-dossier-name');
    const split = SplitText.create(name, {type: 'chars', mask: 'chars'}), lines = body.current.querySelectorAll('.kt-dossier-in');
    const tl = gsap.timeline({onComplete: () => { moving.current = false; }});
    if (first) {
      tl.from(split.chars, {yPercent: 110, duration: .6, stagger: .025, ease: 'power4.out'}, .1)
        .from(lines, {opacity: 0, y: 14, stagger: .06, duration: .5, ease: 'power3.out'}, .2);
    } else {
      tl.fromTo(split.chars, {xPercent: d * 120, opacity: 0, skewX: -d * 14}, {xPercent: 0, opacity: 1, skewX: 0, duration: .55, stagger: {each: .022, from: d > 0 ? 'start' : 'end'}, ease: 'power4.out'})
        .fromTo(lines, {x: d * 46, opacity: 0, filter: 'blur(6px)'}, {x: 0, opacity: 1, filter: 'blur(0px)', duration: .5, stagger: .05, ease: 'power3.out'}, .05);
    }
    return () => { tl.kill(); split.revert(); };
  }, [index]);
  // Leave against the move, then load the next character.
  const go = target => {
    const current = indexRef.current, next = (target + count) % count;
    if (moving.current || next === current || count < 2) return;
    moving.current = true;
    const d = target > current ? 1 : -1;
    dir.current = d;
    if (reduce) { onPick(characters[next]); return; }
    const nodes = body.current.querySelectorAll('.kt-dossier-name, .kt-dossier-in');
    gsap.to(nodes, {x: -d * 40, opacity: 0, filter: 'blur(4px)', duration: .22, stagger: .02, ease: 'power2.in',
      onComplete: () => { gsap.set(nodes, {clearProps: 'x,opacity,filter'}); onPick(characters[next]); }});
  };
  const goRef = useRef(go); goRef.current = go;
  useEffect(() => {
    const key = e => {
      if (e.key === 'Escape') { e.preventDefault(); onClose(); }
      if (e.key === 'ArrowRight') goRef.current(indexRef.current + 1);
      if (e.key === 'ArrowLeft') goRef.current(indexRef.current - 1);
    };
    addEventListener('keydown', key);
    root.current?.focus({preventScroll: true});
    return () => removeEventListener('keydown', key);
  }, []);
  function openArts() {
    const query = [character.original, ...(character.aliases || []), character.name].find(name => /^[ -~]+$/.test(String(name || '').trim()) && /[a-z]/i.test(name)) || character.original || character.name;
    onClose();
    dispatchEvent(new CustomEvent('mediavault:arts', {detail: {query, title: workTitle}}));
  }
  const accent = isNoir ? 'text-white' : 'text-rose-300';
  const attributes = character.attributes || [], facts = attributes.filter(f => !f.spoiler), spoilerFacts = attributes.filter(f => f.spoiler);
  const voices = character.actors?.length ? character.actors.slice(0, 4).join(', ') : character.voice || character.voiceActors?.map(v => v.name).join(', ');
  const role = roleName(character.role);
  const label = 'text-zinc-500 uppercase tracking-[0.16em] text-[10px]';
  return createPortal(<div className="mv-tw" style={{display: 'contents'}}><div ref={root} tabIndex={-1} className="fixed inset-0 flex items-center justify-center p-3 sm:p-10 outline-none" style={{zIndex: 1250}} role="dialog" aria-modal="true" aria-label={(kind === 'person' ? 'Создатель: ' : 'Досье: ') + character.name}>
    <div className="kt-dossier-veil absolute inset-0 bg-black/70 backdrop-blur-xl" onClick={onClose}/>
    <div className={`kt-dossier-card relative w-full max-w-6xl h-[calc(100vh-24px)] md:h-[min(680px,calc(100vh-64px))] grid grid-rows-[38vh_minmax(0,1fr)] md:grid-rows-1 grid-cols-1 md:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] rounded-[32px] overflow-hidden border ${isNoir ? 'bg-black border-white/20' : 'bg-[#12080d]/90 border-white/[0.08]'} shadow-[0_40px_120px_-20px_rgba(0,0,0,0.9)]`}>
      <div ref={art} className={`relative h-full min-h-0 overflow-hidden bg-white/[0.03] ${isNoir ? 'grayscale' : ''}`}>
        <AnimatePresence mode="popLayout" initial={false} custom={dir.current}>
          <motion.span key={character.id} custom={dir.current} className="absolute inset-0 kt-cover kt-top"
            variants={{enter: d => ({opacity: 0, x: d * 90, scale: 1.08}), center: {opacity: 1, x: 0, scale: 1}, exit: d => ({opacity: 0, x: -d * 90, scale: 1.02})}}
            initial={reduce ? false : 'enter'} animate="center" exit="exit" transition={{duration: reduce ? 0 : .65, ease}}>{character.image ? renderArtwork(character) : <span aria-hidden="true" className="absolute inset-0 flex items-end p-8 bg-[radial-gradient(circle_at_30%_20%,rgba(244,63,94,0.18),transparent_60%)]"><span className="text-[clamp(48px,7vw,96px)] font-black tracking-tighter leading-[0.85] text-white/[0.07] break-words">{character.name}</span></span>}</motion.span>
        </AnimatePresence>
        <span className={`absolute inset-0 bg-gradient-to-t from-black/70 via-transparent to-transparent md:bg-gradient-to-r md:from-transparent md:via-transparent ${isNoir ? 'md:to-black/90' : 'md:to-[#12080d]/90'}`}/>
        <span className="absolute left-6 bottom-6 font-mono text-[11px] tracking-[0.3em] text-white/60">{String(index + 1).padStart(2, '0')} / {String(count).padStart(2, '0')}</span>
      </div>
      <div ref={body} translate="no" className="kt-dossier-panel relative min-h-0 h-full p-7 sm:p-10 flex flex-col">
        <button type="button" onClick={onClose} aria-label={kind === 'person' ? 'Закрыть участника группы' : 'Закрыть персонажа'} className={`kt-dossier-close absolute top-5 right-5 z-10 ${roundButton}`}><X size={18}/></button>
        <div className="flex-1 min-h-0 -mr-3 pr-3 flex flex-col gap-6 overflow-y-auto overscroll-contain [scrollbar-width:thin] [scrollbar-color:rgba(255,255,255,0.14)_transparent]">
        {kind === 'person' ? <>
        <p className={`kt-dossier-in pr-12 text-[11px] uppercase tracking-[0.24em] ${accent}`}>{character.role || 'Создатель'}</p>
        <h3 key={character.id + ':' + character.name} className="kt-dossier-name pr-12 text-4xl sm:text-6xl font-black tracking-tight leading-[0.95] text-white">{character.name}</h3>
        {character.facts?.length > 0 && <div className="kt-dossier-in flex flex-wrap gap-2">
          {character.facts.slice(0, 6).map(([k, v]) => <span key={k} className={`px-3 py-1 rounded-full text-[11px] border ${isNoir ? 'border-white/25 text-white' : 'border-rose-400/25 bg-rose-500/10 text-rose-200'}`}>{k} · {v}</span>)}
        </div>}
        <div className="kt-dossier-in text-[15px] leading-[1.75] text-zinc-300 max-w-xl whitespace-pre-line" role={busy ? 'status' : undefined}>{busy && !character.description ? <span className="block space-y-2.5" aria-label="Загружаем сведения">{[92, 100, 84, 96, 60].map((w, i) => <span key={i} className="block h-3 rounded-full bg-white/[0.07] animate-pulse" style={{width: w + '%', animationDelay: i * 120 + 'ms'}}/>)}</span> : character.description || 'Русская биография пока не опубликована в каталоге.'}</div>
        <div className="kt-dossier-in grid grid-cols-2 gap-4 pt-5 border-t border-white/[0.08] text-[12px]">
          <div><p className={label}>В этом тайтле</p><p className="mt-1.5 text-white font-semibold">{character.role || 'Участник'}</p></div>
          <div><p className={label}>Работы</p><a href={browseHref('person', '', character.id, character.name)} onClick={onClose} className={`mt-1.5 inline-flex items-center gap-1.5 font-semibold ${accent} hover:text-white`}>Все аниме автора<ExternalLink size={12}/></a></div>
        </div>
        {character.bioSource && <div className="kt-dossier-in text-[11px] text-zinc-500"><a href={character.bioSource} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:text-white">Источник биографии{character.license ? ' · ' + character.license : ''}<ExternalLink size={11}/></a></div>}
        </> : <>
        <p className={`kt-dossier-in pr-12 text-[11px] uppercase tracking-[0.24em] ${accent}`}>{[role, character.nativeName].filter(Boolean).join(' · ') || 'Персонаж'}</p>
        <h3 key={character.id + ':' + character.name} className="kt-dossier-name pr-12 text-4xl sm:text-6xl font-black tracking-tight leading-[0.95] text-white">{character.name}</h3>
        {(character.aliases?.length > 0 || facts.length > 0) && <div className="kt-dossier-in flex flex-wrap gap-2">
          {character.aliases?.slice(0, 3).map(a => <span key={'a' + a} className="px-3 py-1 rounded-full text-[11px] border border-white/15 text-zinc-300">{a}</span>)}
          {facts.slice(0, 6).map(f => <span key={f.key} title={f.source} className={`px-3 py-1 rounded-full text-[11px] border ${isNoir ? 'border-white/25 text-white' : 'border-rose-400/25 bg-rose-500/10 text-rose-200'}`}>{f.label} · {f.value}</span>)}
        </div>}
        <div className="kt-dossier-in text-[15px] leading-[1.75] text-zinc-300 max-w-xl whitespace-pre-line" role={busy ? 'status' : undefined}>{busy && !character.description ? <span className="block space-y-2.5" aria-label="Загружаем сведения">{[92, 100, 84, 96, 60].map((w, i) => <span key={i} className="block h-3 rounded-full bg-white/[0.07] animate-pulse" style={{width: w + '%', animationDelay: i * 120 + 'ms'}}/>)}</span> : character.description || 'Описание пока не опубликовано в каталоге.'}</div>
        <div className="kt-dossier-in grid grid-cols-2 gap-4 pt-5 border-t border-white/[0.08] text-[12px]">
          <div><p className={label}>Сэйю</p><p className="mt-1.5 text-white font-semibold">{voices || 'Не указаны'}</p></div>
          <div><p className={label}>Арты</p><button type="button" onClick={openArts} className={`mt-1.5 inline-flex items-center gap-1.5 font-semibold ${accent} hover:text-white`}><Images size={14}/>Посмотреть арты</button></div>
        </div>
        {spoilerFacts.length > 0 && <div className="kt-dossier-in">
          <button type="button" aria-expanded={spoilers} onClick={() => setSpoilers(v => !v)} className="text-[12px] text-zinc-400 hover:text-white underline underline-offset-4 decoration-white/20">{spoilers ? 'Скрыть' : 'Показать'} сведения с возможными спойлерами · {spoilerFacts.length}</button>
          {spoilers && <dl className="mt-3 grid gap-2">{spoilerFacts.map(f => <div key={f.key} className="text-[12px]"><dt className={label}>{f.label}</dt><dd className="mt-1 text-zinc-200">{f.value} <a href={f.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-zinc-500 hover:text-white">{f.source}<ExternalLink size={10}/></a></dd></div>)}</dl>}
        </div>}
        {character.appearances?.length > 0 && <div className="kt-dossier-in">
          <p className={label}>Появления в произведениях</p>
          <ul className="mt-2 grid gap-1">{character.appearances.slice(0, 12).map(work => <li key={work.kind + work.id}>
            <button type="button" onClick={() => { onClose(); onRelated?.({...work, ids: {mal: work.id}}); }} className="w-full flex items-center gap-3 px-3 py-2 -mx-3 rounded-2xl text-left text-[13px] text-zinc-200 hover:bg-white/[0.05] hover:text-white">
              {work.kind === 'manga' ? <BookOpen size={14} className="text-zinc-500 shrink-0"/> : <Tv size={14} className="text-zinc-500 shrink-0"/>}
              <span className="flex-1 min-w-0 truncate">{work.title}</span><small className="text-[11px] text-zinc-500">{work.role}</small>
            </button>
          </li>)}</ul>
        </div>}
        <div className="kt-dossier-in flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-zinc-500">
          <a href={browseHref('character', '', character.id, character.name)} className="inline-flex items-center gap-1 hover:text-white">Все появления героя<ExternalLink size={11}/></a>
          {character.sources?.map(s => <a key={s.url} href={s.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:text-white">{s.name}<ExternalLink size={11}/></a>)}
        </div>
        </>}
        {error && <p className="text-[12px] text-rose-300" role="alert">{error}</p>}
        </div>
        {/* The design's row: arrows on the left, the bars on the right; only the drop animates. */}
        {count > 1 && <div className="shrink-0 flex items-center justify-between gap-4 pt-5 mt-2 border-t border-white/[0.06]">
          <div className="flex gap-2">
            <button type="button" aria-label={kind === 'person' ? 'Предыдущий создатель' : 'Предыдущий персонаж'} onClick={() => go(index - 1)} className="w-11 h-11 grid place-items-center rounded-full bg-white/[0.06] border border-white/[0.1] text-zinc-300 hover:text-white hover:bg-white/[0.12]"><ChevronLeft size={18}/></button>
            <button type="button" aria-label={kind === 'person' ? 'Следующий создатель' : 'Следующий персонаж'} onClick={() => go(index + 1)} className="w-11 h-11 grid place-items-center rounded-full bg-white/[0.06] border border-white/[0.1] text-zinc-300 hover:text-white hover:bg-white/[0.12]"><ChevronRight size={18}/></button>
          </div>
          {count <= 20 ? <LiquidPager index={index} names={characters.map(c => c.name)} onPick={go} isNoir={isNoir}/> : <span className="font-mono text-[11px] tabular-nums text-zinc-400">{String(index + 1).padStart(2, '0')} / {count}</span>}
        </div>}
      </div>
    </div>
  </div></div>, document.body);
}
