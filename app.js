/* Atlas v2: data-driven country/city/attraction navigation and city packages. */
(() => {
'use strict';

const $ = id => document.getElementById(id);
const ROOT = new URL('./', location.href);
const CATALOG_URL = './content-data/catalog.json';
const OFFLINE_URL = './content-data/offline-packages.json';
const BUILD_INFO_URL = './content-data/build-info.json';
const INSTALLED_KEY = 'atlas-installed-cities-v2';
const PLAYBACK_RATES = [0.75, 1, 1.25, 1.5, 2];
const DEFAULT_THEME = {
  ink:'#17231d',muted:'#69746e',paper:'#f5f2e9',surface:'#fffdf8',line:'#ded9cc',
  primary:'#254f3d',primary_alt:'#39755a',soft:'#dce9df',accent:'#c6923d',sand:'#eadcc3',
};
const DEFAULT_MAP_THEME = {
  background:'#f2ead9',earth:'#eee5d2',landcover:'#e5dfd4',landuse:'#e5dfd4',water:'#a9d5df',
  sand:'#ead5aa',barren:'#e5d7bd',urban:'#e5dfd4',farmland:'#b8c985',forest:'#729d6c',
  grass:'#a7c979',scrub:'#bdc185',park:'#88b972',wetland:'#72aa96',glacier:'#f4f7f6',aerodrome:'#ded6c7',
  building:'#d3c3aa',building_outline:'#b8a78e',road_casing:'#b8a990',road:'#fffaf0',
  boundary:'#a89070',poi:'#8c4f35',marker:'#254f3d',marker_approximate:'#9c713a',
  marker_secondary:'#c6923d',route:'#168f89',
};
const THEME_PROPERTIES = {
  ink:'--ink',muted:'--muted',paper:'--paper',surface:'--surface',line:'--line',
  primary:'--green',primary_alt:'--green-2',soft:'--mint',accent:'--gold',sand:'--sand',
};
const MAP_THEME_PROPERTIES = {
  background:'--map-background',earth:'--map-earth',landcover:'--map-landcover',landuse:'--map-landuse',
  sand:'--map-sand',barren:'--map-barren',urban:'--map-urban',farmland:'--map-farmland',
  forest:'--map-forest',grass:'--map-grass',scrub:'--map-scrub',park:'--map-park',
  wetland:'--map-wetland',glacier:'--map-glacier',aerodrome:'--map-aerodrome',
  water:'--map-water',building:'--map-building',building_outline:'--map-building-outline',
  road_casing:'--map-road-casing',road:'--map-road',boundary:'--map-boundary',poi:'--map-poi',
  marker:'--map-marker',marker_approximate:'--map-marker-approximate',
  marker_secondary:'--map-marker-secondary',route:'--map-route',
};
const state = {
  catalog: null,
  offline: null,
  buildInfo: null,
  packages: new Map(),
  renderToken: 0,
  programModes: new Map(),
  toastTimer: null,
  downloading: false,
  playback: null,
  autoNext: null,
  speedIndex: 1,
  cityDialogToken: 0,
};

function escapeHtml(value='') {
  return String(value).replace(/[&<>'"]/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[char]));
}
function safeThemeColor(value,fallback) {
  return /^#[0-9a-f]{6}$/i.test(String(value||''))?value:fallback;
}
function applyTheme(theme={}) {
  for(const [name,property] of Object.entries(THEME_PROPERTIES)){
    document.documentElement.style.setProperty(property,safeThemeColor(theme[name],DEFAULT_THEME[name]));
  }
  const mapTheme=theme.map||{};
  for(const [name,property] of Object.entries(MAP_THEME_PROPERTIES)){
    document.documentElement.style.setProperty(property,safeThemeColor(mapTheme[name],DEFAULT_MAP_THEME[name]));
  }
}
function safeExternalUrl(value='') {
  try { const url=new URL(value); return /^https?:$/.test(url.protocol)?url.href:''; } catch (_) { return ''; }
}
function formatBytes(bytes=0) {
  if (bytes < 1024) return `${bytes} Б`;
  if (bytes < 1024*1024) return `${Math.round(bytes/1024)} КБ`;
  return `${(bytes/1024/1024).toFixed(bytes < 10*1024*1024 ? 1 : 0)} МБ`;
}
function formatTime(value) {
  if (!Number.isFinite(value)) return '0:00';
  const minutes=Math.floor(value/60),seconds=Math.floor(value%60);
  return `${minutes}:${String(seconds).padStart(2,'0')}`;
}
function toast(message) {
  const element=$('toast');
  element.textContent=message;element.hidden=false;
  clearTimeout(state.toastTimer);
  state.toastTimer=setTimeout(()=>{element.hidden=true;},3600);
}
async function fetchJson(path) {
  const response=await fetch(new URL(path,ROOT),{cache:'no-store'});
  if(!response.ok)throw new Error(`${path}: HTTP ${response.status}`);
  return response.json();
}

function installedState() {
  try {
    const value=JSON.parse(localStorage.getItem(INSTALLED_KEY)||'{}');
    return value&&typeof value==='object'&&value.cities?value:{cities:{}};
  } catch (_) { return {cities:{}}; }
}
function saveInstalled(value) { localStorage.setItem(INSTALLED_KEY,JSON.stringify(value)); }
function offlinePackage(id) { return state.offline?.packages?.find(item=>item.id===id); }
function isCityInstalled(packageId) {
  const record=installedState().cities[packageId],manifest=offlinePackage(packageId);
  return !!(record&&manifest&&record.revision===manifest.revision&&!manifest.missing.length);
}
function countryInstalledCityIds(countryId) {
  const installed=installedState();
  return Object.keys(installed.cities).filter(packageId=>offlinePackage(packageId)?.country_id===countryId);
}
function isCommonInstalled(country) {
  return country.cities.some(city=>isCityInstalled(city.package_id)&&offlinePackage(city.package_id)?.requires?.includes(country.package_id));
}
function packageBadge(packageId) {
  return isCityInstalled(packageId)
    ? '<span class="package-badge">На устройстве</span>'
    : '<span class="package-badge remote">Нужен интернет</span>';
}

async function loadPackage(id, url) {
  if(state.packages.has(id))return state.packages.get(id);
  const promise=fetchJson(url).catch(error=>{state.packages.delete(id);throw error;});
  state.packages.set(id,promise);
  return promise;
}
function countryRef(id) { return state.catalog?.countries.find(item=>item.id===id); }
function cityRef(countryId,cityId) { return countryRef(countryId)?.cities.find(item=>item.id===cityId); }
async function countryData(countryId) {
  const item=countryRef(countryId);if(!item)throw new Error('Страна не найдена');
  return loadPackage(item.package_id,item.package_url);
}
async function cityData(countryId,cityId) {
  const item=cityRef(countryId,cityId);if(!item)throw new Error('Город не найден');
  return loadPackage(item.package_id,item.package_url);
}

function parseRoute() {
  const parts=(location.hash.replace(/^#\/?/,'')||'').split('/').filter(Boolean).map(decodeURIComponent);
  if(!parts.length)return {name:'home'};
  if((parts[0]==='map'||parts[0]==='list')&&parts[1])return {
    name:parts[0],countryId:parts[1],cityId:parts[2]||null,attractionId:parts[3]||null,
  };
  if(parts[0]==='radio'&&parts[1])return {name:'radio',countryId:parts[1],cityId:parts[2]||null};
  if(parts[0]==='country'&&parts[1])return {name:'country',countryId:parts[1]};
  if(parts[0]==='city'&&parts[1]&&parts[2])return {name:'city',countryId:parts[1],cityId:parts[2]};
  if(parts[0]==='attraction'&&parts[1]&&parts[2]&&parts[3])return {name:'attraction',countryId:parts[1],cityId:parts[2],attractionId:parts[3]};
  if(parts[0]==='point'&&parts[1]&&parts[2]&&parts[3]&&parts[4])return {name:'point',countryId:parts[1],cityId:parts[2],attractionId:parts[3],pointId:parts[4]};
  if(parts[0]==='story'&&parts[1]&&parts[2]&&parts[3])return {name:'story',countryId:parts[1],cityId:parts[2]==='_'?null:parts[2],storyId:parts[3]};
  return {name:'not-found'};
}
function href(...parts) { return '#/'+parts.map(part=>encodeURIComponent(part)).join('/'); }
function hierarchyHref(tab,route) {
  const countryId=route.countryId||state.catalog?.countries?.[0]?.id;
  if(!countryId)return '#/';
  return href(tab,countryId,...(route.cityId?[route.cityId]:[]),...(route.attractionId?[route.attractionId]:[]));
}
function normalizedRoute(route) {
  const firstCountry=state.catalog?.countries?.[0]?.id;
  if(route.name==='home'&&firstCountry)return href('map',firstCountry);
  if(route.name==='country')return href('map',route.countryId);
  if(route.name==='city')return href('map',route.countryId,route.cityId);
  if(route.name==='attraction')return href('map',route.countryId,route.cityId,route.attractionId);
  return '';
}
function parentRoute(route) {
  if(route.name==='map'||route.name==='list'){
    if(route.attractionId)return href(route.name,route.countryId,route.cityId);
    if(route.cityId)return href(route.name,route.countryId);
    return hierarchyHref('map',route);
  }
  if(route.name==='country')return '#/';
  if(route.name==='city')return href('country',route.countryId);
  if(route.name==='attraction')return href('city',route.countryId,route.cityId);
  if(route.name==='point')return href('list',route.countryId,route.cityId,route.attractionId);
  if(route.name==='story')return route.cityId?href('radio',route.countryId,route.cityId):href('radio',route.countryId);
  return '#/';
}
function breadcrumb(items) {
  return `<nav class="breadcrumb" aria-label="Навигационная цепочка">${items.map((item,index)=>
    index===items.length-1?`<span>${escapeHtml(item.title)}</span>`:`<a href="${item.url}">${escapeHtml(item.title)}</a><span>›</span>`
  ).join('')}</nav>`;
}
function listSectionBreadcrumb(items) {
  if(!items.length)return '';
  return `<nav class="list-section-breadcrumb" aria-label="Родительские разделы">${items.map((item,index)=>
    `${index?'<span aria-hidden="true">›</span>':''}<a href="${item.url}">${escapeHtml(item.title)}</a>`
  ).join('')}</nav>`;
}

function storySections(stories,countryId,cityId=null) {
  if(!stories?.episodes?.length)return '<p class="page-lead">Рассказы пока не добавлены.</p>';
  const byId=new Map(stories.episodes.map(item=>[item.id,item]));
  const used=new Set();
  const sections=(stories.sections||[]).map(section=>{
    const episodes=(section.episode_ids||[]).map(id=>byId.get(id)).filter(Boolean);episodes.forEach(item=>used.add(item.id));
    return {title:section.title,episodes};
  });
  const rest=stories.episodes.filter(item=>!used.has(item.id));
  if(rest.length)sections.push({title:'Другие истории',episodes:rest});
  return `<div class="story-sections">${sections.filter(section=>section.episodes.length).map(section=>`
    <section class="story-section"><h3>${escapeHtml(section.title)}</h3><div class="story-list">
      ${section.episodes.map(episode=>storyCard(episode,countryId,cityId)).join('')}
    </div></section>`).join('')}</div>`;
}
function storyCard(episode,countryId,cityId) {
  const route=href('story',countryId,cityId||'_',episode.id);
  return `<article class="story-card">
    <button class="play-button" type="button" data-play="${escapeHtml(episode.audio)}" data-title="${escapeHtml(episode.title)}" aria-label="Воспроизвести ${escapeHtml(episode.title)}"><span data-play-glyph>▶</span></button>
    <div><h4><a href="${route}">${escapeHtml(episode.title)}</a></h4><p>≈ ${escapeHtml(episode.estimated_min_at_130_wpm||'—')} мин · ${escapeHtml(episode.section||'Аудиоистория')}</p></div>
    <span class="story-mode">${episode.mode==='practical'?'Практика':'История'}</span>
  </article>`;
}

function renderHome() {
  const countries=state.catalog.countries;
  const cities=countries.reduce((sum,item)=>sum+item.cities.length,0);
  $('app-main').innerHTML=`<div class="page">
    <section class="hero">
      <span class="eyebrow">Путешествуйте глубже</span>
      <h1>Мир говорит.<br>Слушайте.</h1>
      <p>Истории стран и городов, экскурсии по достопримечательностям и точные офлайн-пакеты без лишних загрузок.</p>
      <div class="hero-stats"><span>${countries.length} ${countries.length===1?'страна':'стран'}</span><span>${cities} города</span><span>Пакеты по городам</span></div>
    </section>
    <div class="section-head"><div><span class="eyebrow">Каталог</span><h2>Куда отправимся?</h2></div><p>Выберите страну. Новые направления появятся здесь автоматически после добавления контента.</p></div>
    <div class="card-grid">${countries.map((country,index)=>`<a class="country-card" href="${href('country',country.id)}">
      <span class="card-number">${String(index+1).padStart(2,'0')}</span><span class="card-arrow">↗</span>
      <h3>${escapeHtml(country.title)}</h3><div class="card-meta"><span>${country.cities.length} города</span><span>·</span><span>${country.story_count} историй страны</span></div>
    </a>`).join('')}</div>
  </div>`;
}

async function renderCountry(route) {
  const ref=countryRef(route.countryId),data=await countryData(route.countryId);
  const hero=data.country.manifest.hero||{},palette=Array.isArray(hero.palette)?hero.palette:[];
  const heroStyle=`--hero-start:${safeThemeColor(palette[0],'#17291f')};--hero-middle:${safeThemeColor(palette[1],'#315b44')};--hero-end:${safeThemeColor(palette[2],'#9b7a42')}`;
  const heroArt=hero.art?`<img class="country-hero-art" src="${escapeHtml(hero.art)}" alt="" aria-hidden="true">`:'';
  $('app-main').innerHTML=`<div class="page">
    ${breadcrumb([{title:'Все страны',url:'#/'},{title:ref.title}])}
    <section class="hero country-hero" style="${heroStyle}">${heroArt}<span class="eyebrow">Страна</span><h1>${escapeHtml(ref.title)}</h1><p>Общие истории страны загрузятся автоматически вместе с первым выбранным городом.</p>
      <div class="hero-stats"><span>${ref.cities.length} города</span><span>${ref.story_count} общих историй</span></div></section>
    <div class="section-head"><div><span class="eyebrow">Направления</span><h2>Города и регионы</h2></div><p>Каждый город — самостоятельный офлайн-пакет с историями, фото, аудио и картами.</p></div>
    <div class="card-grid">${ref.cities.map((city,index)=>`<a class="city-card" href="${href('city',ref.id,city.id)}">
      ${packageBadge(city.package_id)}<span class="card-arrow">↗</span><h3>${escapeHtml(city.title)}</h3>
      <div class="card-meta"><span>${city.attraction_count} достопримечательности</span><span>·</span><span>${city.story_count} историй</span></div>
    </a>`).join('')}</div>
    <div class="section-head"><div><span class="eyebrow">Слушать заранее</span><h2>${escapeHtml(data.stories.title)}</h2></div><p>Общие культурные и практические рассказы о стране.</p></div>
    ${storySections(data.stories,ref.id)}
  </div>`;
}

function programSwitch(attraction,mode) {
  return `<div class="program-switch" role="group" aria-label="Программа экскурсии">
    <button type="button" data-program="must_see" class="${mode==='must_see'?'active':''}">Главное · ${attraction.programs.must_see.ordered_point_ids.length}</button>
    <button type="button" data-program="full" class="${mode==='full'?'active':''}">Полная · ${attraction.programs.full.ordered_point_ids.length+(attraction.programs.full.optional_point_ids||[]).length}</button>
  </div>`;
}
function programModeKey(route,attraction) {
  return `${route.countryId}/${route.cityId}/${attraction.id}`;
}
function selectedProgramMode(route,attraction) {
  const key=programModeKey(route,attraction),available=attraction.programs||{};
  let mode=state.programModes.get(key);
  if(!mode){
    try { mode=localStorage.getItem(`atlas-program:${key}`); } catch (_) { /* Storage may be unavailable. */ }
  }
  if(!available[mode])mode=available.full?'full':Object.keys(available)[0];
  state.programModes.set(key,mode);
  return mode;
}
function bindProgramSwitch(route,attraction) {
  document.querySelectorAll('[data-program]').forEach(button=>button.addEventListener('click',()=>{
    const key=programModeKey(route,attraction),mode=button.dataset.program;
    state.programModes.set(key,mode);
    try { localStorage.setItem(`atlas-program:${key}`,mode); } catch (_) { /* Keep the in-memory selection. */ }
    renderRoute(false);
  }));
}
function attractionThumbnailPhoto(attraction) {
  return attraction.points.find(point=>point.media?.photo?.path)?.media.photo||null;
}
function photoCreditLabel(photo) {
  if(!photo?.author||!photo?.license)return '';
  return `${photo.author} · ${photo.license}`;
}
function photoCreditHtml(photo,showLegacySource=false) {
  const source=safeExternalUrl(photo?.source_url||''),license=safeExternalUrl(photo?.license_url||'');
  const label=photoCreditLabel(photo);
  if(!label)return showLegacySource&&source?`<a class="source-link" href="${escapeHtml(source)}" target="_blank" rel="noopener">Источник фотографии ↗</a>`:'';
  const title=(photo.source_filename||'Wikimedia Commons').replaceAll('_',' ');
  return `<p class="source-link">${photo.review_status==='metadata_reviewed_image_unverified'&&photo.accuracy_note?escapeHtml(photo.accuracy_note)+' · ':''}Фото: ${escapeHtml(label)}${source?` · <a href="${escapeHtml(source)}" target="_blank" rel="noopener">${escapeHtml(title)} ↗</a>`:''}${license?` · <a href="${escapeHtml(license)}" target="_blank" rel="noopener">Лицензия ↗</a>`:''}</p>`;
}
function pointList(route,attraction,points) {
  return `<div class="points-list">${points.map((point,index)=>`<a class="point-card" href="${href('point',route.countryId,route.cityId,attraction.id,point.id)}">
    <span class="point-index">${index+1}</span><span><h3>${escapeHtml(point.title)}</h3><p>${escapeHtml(point.summary||point.where_to_listen||'Открыть рассказ')}</p></span><span class="chevron">›</span></a>`).join('')}</div>`;
}
function cityPreviewPhoto(data) {
  for(const attraction of data?.attractions||[]){
    const photo=attractionThumbnailPhoto(attraction);
    if(photo)return photo;
  }
  return null;
}
function showCityDialog(dialog) {
  dialog.scrollTop=0;
  if(typeof dialog.show==='function'&&!dialog.open)dialog.show();else if(!dialog.open)dialog.setAttribute('open','');
}
async function openCityDialog(countryId,cityId) {
  const ref=cityRef(countryId,cityId);if(!ref)return;
  const token=++state.cityDialogToken,dialog=$('city-dialog');
  $('city-dialog-close').setAttribute('aria-label','Закрыть город');
  $('city-dialog-content').innerHTML=`<article class="city-dialog-card city-dialog-loading"><span class="eyebrow">Город</span><h2 id="city-dialog-title">${escapeHtml(ref.title)}</h2><p>Загружаем карточку города…</p></article>`;
  showCityDialog(dialog);
  try {
    const data=await cityData(countryId,cityId);if(token!==state.cityDialogToken||!dialog.open)return;
    const photo=cityPreviewPhoto(data),image=photo?.path||'',summary=data.city?.summary||ref.summary||`Аудиогид по городу ${ref.title}: главные места, маршруты и истории.`;
    const attractionCount=data.attractions?.length||ref.attraction_count||0;
    const pointCount=(data.attractions||[]).reduce((sum,attraction)=>sum+(attraction.points?.length||0),0);
    const storyCount=data.stories?.episodes?.length||ref.story_count||0;
    $('city-dialog-content').innerHTML=`<article class="city-dialog-card">
      ${image?`<div class="city-dialog-photo"><img src="${escapeHtml(image)}" alt="${escapeHtml(ref.title)}"></div>`:''}
      <div class="city-dialog-copy"><span class="eyebrow">Город</span><h2 id="city-dialog-title">${escapeHtml(ref.title)}</h2><p class="city-dialog-summary">${escapeHtml(summary)}</p>${photoCreditHtml(photo)}
        <div class="city-dialog-stats" aria-label="Статистика города"><span><strong>${attractionCount}</strong> достопримечательностей</span><span><strong>${pointCount}</strong> точек</span><span><strong>${storyCount}</strong> историй</span></div>
        <div class="city-dialog-actions"><a class="primary-button" href="${href('radio',countryId,cityId)}">Радио города</a><a class="secondary-button" href="${href('map',countryId,cityId)}">Перейти на карту →</a></div>
      </div></article>`;
    dialog.querySelectorAll('a').forEach(link=>link.addEventListener('click',()=>dialog.close()));
  } catch(error) {
    if(token!==state.cityDialogToken||!dialog.open)return;
    $('city-dialog-content').innerHTML=`<article class="city-dialog-card city-dialog-loading"><span class="eyebrow">Город</span><h2 id="city-dialog-title">${escapeHtml(ref.title)}</h2><p>${escapeHtml(ref.summary||'Подробности о городе станут доступны после подключения к интернету или загрузки пакета.')}</p><div class="city-dialog-actions"><a class="primary-button" href="${href('radio',countryId,cityId)}">Радио города</a><a class="secondary-button" href="${href('map',countryId,cityId)}">Перейти на карту →</a></div></article>`;
    dialog.querySelectorAll('a').forEach(link=>link.addEventListener('click',()=>dialog.close()));
  }
}

function openAttractionDialog(route,data,attractionId) {
  const attraction=data.attractions?.find(item=>item.id===attractionId);if(!attraction)return;
  state.cityDialogToken++;
  const dialog=$('city-dialog'),photo=attractionThumbnailPhoto(attraction),image=photo?.path||'',pointCount=attraction.points?.length||0;
  const mustSeeCount=attraction.programs?.must_see?.ordered_point_ids?.length||0;
  const photoCount=(attraction.points||[]).filter(point=>point.media?.photo?.path).length;
  const summary=attraction.summary||attraction.description||`${attraction.title} — аудиомаршрут по ${pointCount} точкам с короткой и полной программой.`;
  const hasMap=window.AtlasMap?.hasAttractionMap?.(attraction)??true;
  const destination=hasMap?href('map',route.countryId,route.cityId,attraction.id):href('list',route.countryId,route.cityId,attraction.id);
  const actionLabel=hasMap?'Перейти к осмотру →':'Открыть список точек →';
  $('city-dialog-close').setAttribute('aria-label','Закрыть достопримечательность');
  $('city-dialog-content').innerHTML=`<article class="city-dialog-card">
    ${image?`<div class="city-dialog-photo"><img src="${escapeHtml(image)}" alt="${escapeHtml(attraction.title)}"></div>`:''}
    <div class="city-dialog-copy"><span class="eyebrow">Достопримечательность</span><h2 id="city-dialog-title">${escapeHtml(attraction.title)}</h2><p class="city-dialog-summary">${escapeHtml(summary)}</p>${photoCreditHtml(photo)}
      <div class="city-dialog-stats" aria-label="Статистика достопримечательности"><span><strong>${pointCount}</strong> точек</span><span><strong>${mustSeeCount}</strong> в главном</span><span><strong>${photoCount}</strong> фото</span></div>
      <div class="city-dialog-actions city-dialog-actions-single"><a class="primary-button" href="${destination}">${actionLabel}</a></div>
    </div></article>`;
  dialog.querySelectorAll('a').forEach(link=>link.addEventListener('click',()=>dialog.close()));
  showCityDialog(dialog);
}

async function renderCountryMap(route) {
  const ref=countryRef(route.countryId),data=await countryData(route.countryId);
  $('app-main').innerHTML=`<div class="map-fullscreen-page">
    <div class="map-stage" id="country-map"></div>
  </div>`;
  if(window.AtlasMap)window.AtlasMap.mountCountry($('country-map'),data,{
    openCity:cityId=>openCityDialog(route.countryId,cityId),
  });
}
async function renderCityMap(route) {
  const country=countryRef(route.countryId),city=cityRef(route.countryId,route.cityId),data=await cityData(route.countryId,route.cityId);
  $('app-main').innerHTML=`<div class="map-fullscreen-page">
    <div class="map-stage" id="city-map"></div>
    <a class="map-screen-back" href="${href('map',country.id)}" aria-label="Вернуться к карте ${escapeHtml(country.title)}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg></a>
  </div>`;
  if(window.AtlasMap)window.AtlasMap.mountCity($('city-map'),data,attractionId=>openAttractionDialog(route,data,attractionId));
}
async function renderAttractionMap(route) {
  const country=countryRef(route.countryId),city=cityRef(route.countryId,route.cityId);
  const {attraction}=await attractionContext(route),mode=selectedProgramMode(route,attraction),points=orderedPoints(attraction,mode);
  if(window.AtlasMap?.hasAttractionMap&&!window.AtlasMap.hasAttractionMap(attraction)){
    location.replace(href('list',country.id,city.id,attraction.id));return;
  }
  $('app-main').innerHTML=`<div class="map-fullscreen-page">
    <div class="map-stage" id="attraction-map"></div>
    <a class="map-screen-back" href="${href('map',country.id,city.id)}" aria-label="Вернуться к карте ${escapeHtml(city.title)}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg></a>
    <div class="map-program-overlay">${programSwitch(attraction,mode)}</div>
  </div>`;
  bindProgramSwitch(route,attraction);
  if(window.AtlasMap)window.AtlasMap.mount($('attraction-map'),attraction,pointId=>openPointDialog(route,attraction,points,pointId),points);
}
async function renderMapRoute(route) {
  if(!route.cityId)return renderCountryMap(route);
  if(!route.attractionId)return renderCityMap(route);
  return renderAttractionMap(route);
}

async function renderCountryList(route) {
  const ref=countryRef(route.countryId),data=await countryData(route.countryId);
  const hero=data.country.manifest.hero||{},palette=Array.isArray(hero.palette)?hero.palette:[];
  const heroStyle=`--hero-start:${safeThemeColor(palette[0],'#17291f')};--hero-middle:${safeThemeColor(palette[1],'#315b44')};--hero-end:${safeThemeColor(palette[2],'#9b7a42')}`;
  const heroArt=hero.art?`<img class="country-hero-art" src="${escapeHtml(hero.art)}" alt="" aria-hidden="true">`:'';
  $('app-main').innerHTML=`<div class="page list-tab-page">
    <section class="hero country-hero" style="${heroStyle}">${heroArt}<span class="eyebrow">Страна</span><h1>${escapeHtml(ref.title)}</h1><p>Выберите город, чтобы увидеть его достопримечательности.</p>
      <div class="hero-stats"><span>${ref.cities.length} города</span><span>${ref.story_count} общих историй</span></div></section>
    <div class="hierarchy-list country-list-after-hero">${ref.cities.map((city,index)=>`<a class="hierarchy-card" href="${href('list',route.countryId,city.id)}">
      <span class="hierarchy-index">${String(index+1).padStart(2,'0')}</span><span><strong>${escapeHtml(city.title)}</strong><small>${city.attraction_count} достопримечательности · ${city.story_count} историй</small></span>${packageBadge(city.package_id)}<span class="chevron">›</span>
    </a>`).join('')}</div>
  </div>`;
}
async function renderCityList(route) {
  const country=countryRef(route.countryId),city=cityRef(route.countryId,route.cityId),data=await cityData(route.countryId,route.cityId);
  $('app-main').innerHTML=`<div class="page list-tab-page">
    ${listSectionBreadcrumb([{title:country.title,url:href('list',country.id)}])}
    <div class="list-page-head"><h1 class="page-title">${escapeHtml(city.title)}</h1><p class="page-lead">Выберите достопримечательность, чтобы открыть список её точек.</p></div>
    <div class="hierarchy-list">${data.attractions.map((attraction,index)=>{const photo=attractionThumbnailPhoto(attraction),image=photo?.path||'',credit=photoCreditLabel(photo);return `<a class="hierarchy-card attraction-list-card" href="${href('list',route.countryId,route.cityId,attraction.id)}">
      ${image?`<img src="${escapeHtml(image)}" alt="" loading="lazy">`:`<span class="hierarchy-index">${String(index+1).padStart(2,'0')}</span>`}<span><strong>${escapeHtml(attraction.title)}</strong><small>${attraction.points.length} точек · полный и must-see</small>${credit?`<small>Фото: ${escapeHtml(credit)}</small>`:''}</span><span class="chevron">›</span>
    </a>`;}).join('')}</div>
  </div>`;
}
async function renderAttractionList(route) {
  const country=countryRef(route.countryId),city=cityRef(route.countryId,route.cityId);
  const {attraction}=await attractionContext(route),mode=selectedProgramMode(route,attraction),points=orderedPoints(attraction,mode);
  const hasMap=window.AtlasMap?.hasAttractionMap?.(attraction)??true;
  $('app-main').innerHTML=`<div class="page list-tab-page">
    ${listSectionBreadcrumb([{title:country.title,url:href('list',country.id)},{title:city.title,url:href('list',country.id,city.id)}])}
    <div class="list-page-head"><h1 class="page-title">${escapeHtml(attraction.title)}</h1><p class="page-lead">Нажмите на точку, чтобы открыть информацию и аудио.</p></div>
    ${programSwitch(attraction,mode)}${pointList(route,attraction,points)}
  </div>`;
  if(!hasMap){
    $('map-nav').href=href('map',country.id,city.id);
    $('map-nav').setAttribute('aria-label',`Открыть карту города ${city.title}`);
  }
  bindProgramSwitch(route,attraction);
}
async function renderListRoute(route) {
  if(!route.cityId)return renderCountryList(route);
  if(!route.attractionId)return renderCityList(route);
  return renderAttractionList(route);
}

async function renderRadio(route) {
  const ref=countryRef(route.countryId),country=await countryData(route.countryId);
  const cityRadios=await Promise.all(ref.cities.map(async city=>{
    try { return {ref:city,data:await cityData(route.countryId,city.id),error:null}; }
    catch(error) { return {ref:city,data:null,error}; }
  }));
  $('app-main').innerHTML=`<div class="page radio-tab-page">
    <div class="radio-page-head"><span class="eyebrow">Радио</span><h1>Эфир ${escapeHtml(ref.title)}</h1><p>Общие рассказы о стране и отдельные выпуски её городов.</p></div>
    <section class="radio-country-section" id="radio-country"><div class="section-head"><div><span class="eyebrow">Страна</span><h2>${escapeHtml(country.stories.title)}</h2></div><p>${country.stories.episodes.length} выпусков о культуре и практической стороне путешествия.</p></div>
      ${storySections(country.stories,route.countryId)}
    </section>
    <div class="section-head radio-cities-head"><div><span class="eyebrow">Города</span><h2>Местный эфир</h2></div><p>Откройте нужный город, чтобы выбрать выпуск.</p></div>
    <div class="radio-city-groups">${cityRadios.map(({ref:city,data,error})=>{
      if(error)return `<article class="radio-city-unavailable" id="radio-city-${escapeHtml(city.id)}"><div><strong>${escapeHtml(city.title)}</strong><small>Радио недоступно без загруженного пакета.</small></div><button class="small-button" type="button" data-install="${escapeHtml(city.package_id)}">Скачать</button></article>`;
      return `<details class="radio-city-group" id="radio-city-${escapeHtml(city.id)}" ${route.cityId===city.id?'open':''}><summary><span><strong>${escapeHtml(data.stories.title||city.title)}</strong><small>${data.stories.episodes.length} выпусков · ${escapeHtml(city.title)}</small></span><span class="radio-city-toggle" aria-hidden="true">+</span></summary><div class="radio-city-content">${storySections(data.stories,route.countryId,city.id)}</div></details>`;
    }).join('')}</div>
  </div>`;
}

async function renderCity(route) {
  const cref=countryRef(route.countryId),ref=cityRef(route.countryId,route.cityId),data=await cityData(route.countryId,route.cityId);
  const manifest=offlinePackage(ref.package_id),installed=isCityInstalled(ref.package_id);
  $('app-main').innerHTML=`<div class="page">
    ${breadcrumb([{title:'Все страны',url:'#/'},{title:cref.title,url:href('country',cref.id)},{title:ref.title}])}
    <div class="title-row"><div><span class="eyebrow">Город</span><h1 class="page-title">${escapeHtml(ref.title)}</h1><p class="page-lead">Выберите достопримечательность или включите городскую историю перед прогулкой.</p></div>
      ${installed?'':`<button class="primary-button" type="button" data-install="${escapeHtml(ref.package_id)}">Скачать офлайн · ${formatBytes((manifest?.bytes||0)+(manifest?.requires||[]).reduce((sum,id)=>sum+(offlinePackage(id)?.bytes||0),0))}</button>`}</div>
    <div class="section-head"><div><span class="eyebrow">Ориентирование</span><h2>Достопримечательности на карте</h2></div><p>Нажмите на метку, чтобы открыть выбранное место.</p></div>
    <div id="city-map"></div>
    <div class="section-head"><div><span class="eyebrow">Исследовать</span><h2>Достопримечательности</h2></div><p>${data.attractions.length} маршрутов с точками интереса и двумя уровнями рассказа.</p></div>
    <div class="card-grid">${data.attractions.map((item,index)=>`<a class="attraction-card" href="${href('attraction',route.countryId,route.cityId,item.id)}">
      <span class="card-number">${String(index+1).padStart(2,'0')}</span><span class="card-arrow">↗</span><h3>${escapeHtml(item.title)}</h3>
      <div class="card-meta"><span>${item.points.length} точек</span><span>·</span><span>полный и must-see</span></div></a>`).join('')}</div>
    <div class="section-head"><div><span class="eyebrow">Аудиожурнал</span><h2>${escapeHtml(data.stories.title)}</h2></div><p>Истории города не привязаны к GPS — слушайте когда удобно.</p></div>
    ${storySections(data.stories,route.countryId,route.cityId)}
  </div>`;
  if(window.AtlasMap)window.AtlasMap.mountCity($('city-map'),data,attractionId=>href('attraction',route.countryId,route.cityId,attractionId));
}

async function attractionContext(route) {
  const city=await cityData(route.countryId,route.cityId);
  const attraction=city.attractions.find(item=>item.id===route.attractionId);
  if(!attraction)throw new Error('Достопримечательность не найдена');
  return {city,attraction};
}
function orderedPoints(attraction,mode) {
  const program=attraction.programs[mode]||attraction.programs.full;
  const ids=[...(program.ordered_point_ids||[]),...(program.optional_point_ids||[])];
  const byId=new Map(attraction.points.map(item=>[item.id,item]));
  return ids.map(id=>byId.get(id)).filter(Boolean);
}
function openPointDialog(route,attraction,programPoints,pointId) {
  const point=attraction.points.find(item=>item.id===pointId);if(!point)return;
  window.AtlasMap?.setActivePoint?.(pointId);
  const sequence=programPoints.some(item=>item.id===pointId)?programPoints:attraction.points;
  const index=sequence.findIndex(item=>item.id===pointId),nextPoint=sequence.length>1&&index>=0?sequence[(index+1)%sequence.length]:null;
  const photo=point.media?.photo||{},main=point.narrations.main,more=point.narrations.learn_more;
  const sources=(point.source_candidates_unchecked||[]).map(url=>safeExternalUrl(url)).filter(Boolean);
  $('point-dialog-content').innerHTML=`<article class="point-dialog-card">
    <div class="point-dialog-overview ${photo.path?'has-photo':''}">
      ${photo.path?`<div class="point-dialog-photo"><img src="${escapeHtml(photo.path)}" alt="${escapeHtml(point.title)}"></div>`:''}
      <div class="point-dialog-heading"><span class="eyebrow">Точка ${index>=0?index+1:'—'} из ${sequence.length}</span><h2 id="point-dialog-title">${escapeHtml(point.title)}</h2>
        ${point.summary?`<p class="point-dialog-summary">${escapeHtml(point.summary)}</p>`:''}
        <p class="point-dialog-location"><strong>Где слушать:</strong> ${escapeHtml(point.where_to_listen||'У памятника, не мешая проходу.')}</p>
      </div>
    </div>
    <div class="point-dialog-body">
      ${photoCreditHtml(photo)}
      ${attraction.map?.qaNotice&&point.location?.note?`<p class="point-dialog-details-location"><strong>Метка на карте:</strong> ${escapeHtml(point.location.note)}</p>`:''}
      <div class="point-dialog-actions"><button class="primary-button" type="button" data-play="${escapeHtml(main.audio)}" data-title="${escapeHtml(point.title)}" data-next-play="${escapeHtml(more.audio)}" data-next-title="${escapeHtml(point.title)} · Хочу узнать больше"><span data-play-glyph>▶</span> Основной рассказ</button>
      <button class="secondary-button" type="button" data-play="${escapeHtml(more.audio)}" data-title="${escapeHtml(point.title)} · Хочу узнать больше"><span data-play-glyph>▶</span> Хочу узнать больше</button></div>
      <details class="point-dialog-text"><summary>Подробнее и тексты рассказов</summary><p class="point-dialog-details-location"><strong>Где слушать:</strong> ${escapeHtml(point.where_to_listen||'У памятника, не мешая проходу.')}</p><h3>Основной рассказ</h3><p class="narration-text">${escapeHtml(main.text)}</p><h3>Хочу узнать больше</h3><p class="narration-text">${escapeHtml(more.text)}</p>${sources.length?`<p>${sources.map(url=>`<a class="source-link" href="${escapeHtml(url)}" target="_blank" rel="noopener">Источник-кандидат ↗</a>`).join('<br>')}</p>`:''}</details>
      <div class="point-dialog-footer">${nextPoint?`<button class="primary-button" type="button" data-dialog-next="${escapeHtml(nextPoint.id)}" aria-label="Следующая точка: ${escapeHtml(nextPoint.title)}">Следующая точка →</button>`:''}</div>
    </div></article>`;
  const dialog=$('point-dialog');dialog.scrollTop=0;
  dialog.querySelector('[data-dialog-next]')?.addEventListener('click',event=>openPointDialog(route,attraction,programPoints,event.currentTarget.dataset.dialogNext));
  if(typeof dialog.show==='function'&&!dialog.open)dialog.show();else if(!dialog.open)dialog.setAttribute('open','');
  syncAudioButtons();
}
async function renderAttraction(route) {
  const cref=countryRef(route.countryId),cityRefValue=cityRef(route.countryId,route.cityId);
  const {attraction}=await attractionContext(route);
  const mode=selectedProgramMode(route,attraction),points=orderedPoints(attraction,mode);
  $('app-main').innerHTML=`<div class="page">
    ${breadcrumb([{title:cref.title,url:href('country',cref.id)},{title:cityRefValue.title,url:href('city',cref.id,cityRefValue.id)},{title:attraction.title}])}
    <span class="eyebrow">Достопримечательность</span><h1 class="page-title">${escapeHtml(attraction.title)}</h1>
    <p class="page-lead">Выберите короткую подборку главного или полную экскурсию. Геометки — ориентиры, а не обещание доступного прохода.</p>
    <div class="program-switch" role="group" aria-label="Программа экскурсии">
      <button type="button" data-program="must_see" class="${mode==='must_see'?'active':''}">Главное · ${attraction.programs.must_see.ordered_point_ids.length}</button>
      <button type="button" data-program="full" class="${mode==='full'?'active':''}">Полная · ${attraction.programs.full.ordered_point_ids.length+(attraction.programs.full.optional_point_ids||[]).length}</button>
    </div>
    <div id="attraction-map"></div>
    <div class="points-list">${points.map((point,index)=>`<button class="point-card" type="button" data-point-dialog="${escapeHtml(point.id)}">
      <span class="point-index">${index+1}</span><span><h3>${escapeHtml(point.title)}</h3><p>${escapeHtml(point.summary||point.where_to_listen||'Открыть рассказ')}</p></span><span class="chevron">›</span></button>`).join('')}</div>
  </div>`;
  document.querySelectorAll('[data-program]').forEach(button=>button.addEventListener('click',()=>{
    const key=programModeKey(route,attraction),mode=button.dataset.program;
    state.programModes.set(key,mode);
    try { localStorage.setItem(`atlas-program:${key}`,mode); } catch (_) { /* Keep the in-memory selection. */ }
    renderRoute(false);
  }));
  document.querySelectorAll('[data-point-dialog]').forEach(button=>button.addEventListener('click',()=>openPointDialog(route,attraction,points,button.dataset.pointDialog)));
  if(window.AtlasMap)window.AtlasMap.mount($('attraction-map'),attraction,pointId=>openPointDialog(route,attraction,points,pointId),points);
}

async function renderPoint(route) {
  const cref=countryRef(route.countryId),cityRefValue=cityRef(route.countryId,route.cityId);
  const {attraction}=await attractionContext(route),point=attraction.points.find(item=>item.id===route.pointId);
  if(!point)throw new Error('Точка интереса не найдена');
  const photo=point.media?.photo||{},main=point.narrations.main,more=point.narrations.learn_more;
  const sources=(point.source_candidates_unchecked||[]).map(url=>safeExternalUrl(url)).filter(Boolean);
  $('app-main').innerHTML=`<div class="page page-narrow">
    ${listSectionBreadcrumb([{title:cref.title,url:href('list',cref.id)},{title:cityRefValue.title,url:href('list',cref.id,cityRefValue.id)},{title:attraction.title,url:href('list',cref.id,cityRefValue.id,attraction.id)}])}
    <div class="point-hero ${photo.path?'has-photo':'no-photo'}">${photo.path?`<div class="point-photo"><img src="${escapeHtml(photo.path)}" alt="${escapeHtml(point.title)}" loading="eager"></div>`:''}
      <div class="point-copy"><h1>${escapeHtml(point.title)}</h1>
      ${point.summary?`<p class="point-page-summary">${escapeHtml(point.summary)}</p>`:''}
      <p class="listen-note"><strong>Где слушать:</strong> ${escapeHtml(point.where_to_listen||'У памятника, не мешая проходу.')}</p>
      ${attraction.map?.qaNotice&&point.location?.note?`<p class="point-dialog-details-location"><strong>Метка на карте:</strong> ${escapeHtml(point.location.note)}</p>`:''}
      <button class="primary-button" type="button" data-play="${escapeHtml(main.audio)}" data-title="${escapeHtml(point.title)}" data-next-play="${escapeHtml(more.audio)}" data-next-title="${escapeHtml(point.title)} · Хочу узнать больше"><span data-play-glyph>▶</span> Слушать основной рассказ</button></div></div>
    <details class="narration narration-details"><summary>Текст основного рассказа</summary><div class="narration-details-body"><p class="narration-text">${escapeHtml(main.text)}</p></div></details>
    <section class="continue-card">
      <div class="continue-head"><div><span class="eyebrow">Продолжение</span><h2>Хочу узнать больше</h2><p>Дополнительный рассказ · ≈ ${escapeHtml(more.estimated_minutes||'—')} мин</p></div>
      <button class="primary-button" type="button" data-play="${escapeHtml(more.audio)}" data-title="${escapeHtml(point.title)} · Хочу узнать больше"><span data-play-glyph>▶</span> Слушать продолжение</button></div>
      <details><summary>Показать текст продолжения</summary><p class="narration-text">${escapeHtml(more.text)}</p>
        ${sources.length?`<p>${sources.map(url=>`<a class="source-link" href="${escapeHtml(url)}" target="_blank" rel="noopener">Источник-кандидат ↗</a>`).join('<br>')}</p>`:''}
      </details>
    </section>
    ${photoCreditHtml(photo,true)}
  </div>`;
}

async function renderStory(route) {
  const cref=countryRef(route.countryId),cityReference=route.cityId?cityRef(route.countryId,route.cityId):null;
  const data=route.cityId?await cityData(route.countryId,route.cityId):await countryData(route.countryId);
  const story=data.stories.episodes.find(item=>item.id===route.storyId);
  if(!story)throw new Error('Рассказ не найден');
  const parent=route.cityId?href('radio',route.countryId,route.cityId):href('radio',route.countryId);
  $('app-main').innerHTML=`<div class="page page-narrow">
    ${breadcrumb([{title:`Радио ${cref.title}`,url:href('radio',cref.id)},...(cityReference?[{title:cityReference.title,url:parent}]:[]),{title:story.title}])}
    <span class="eyebrow">${escapeHtml(story.section||'Аудиоистория')}</span><h1 class="page-title">${escapeHtml(story.title)}</h1>
    <p class="page-lead">≈ ${escapeHtml(story.estimated_min_at_130_wpm||'—')} мин · ${story.mode==='practical'?'Практический рассказ':'История и культура'}</p>
    <article class="narration"><div class="narration-head"><h2>Слушать</h2><button class="primary-button" type="button" data-play="${escapeHtml(story.audio)}" data-title="${escapeHtml(story.title)}"><span data-play-glyph>▶</span> Включить</button></div><p class="narration-text">${escapeHtml(story.text)}</p></article>
  </div>`;
}

function renderNotFound() {
  $('app-main').innerHTML='<div class="page"><div class="error-state"><h1>Страница не найдена</h1><p>Вернитесь в каталог и выберите направление заново.</p><a class="primary-button" href="#/">На главную</a></div></div>';
}
function showLoading() { $('app-main').innerHTML='<section class="loading-screen"><span class="loading-orbit"></span><p>Загружаем контент…</p></section>'; }
function showError(error) {
  console.error(error);
  $('app-main').innerHTML=`<div class="page"><div class="error-state"><h1>Не удалось открыть раздел</h1><p>${escapeHtml(error.message||error)}</p><button class="primary-button" type="button" onclick="location.reload()">Повторить</button></div></div>`;
}
function showLocalServerHelp() {
  $('app-main').innerHTML=`<div class="page"><div class="error-state">
    <h1>Откройте Atlas через локальный сервер</h1>
    <p>Браузер не разрешает загружать каталог, карты и аудио при открытии HTML-файла напрямую.</p>
    <p>Запустите в папке проекта:</p>
    <code>START_LOCAL_SERVER_WINDOWS.bat</code>
    <p>Скрипт соберёт сайт и откроет <strong>http://127.0.0.1:8000/</strong>.</p>
  </div></div>`;
}
function renderCountrySelector(activeId) {
  const list=$('country-selector-list');if(!list||!state.catalog)return;
  list.innerHTML=state.catalog.countries.map(country=>{
    const manifestColor=country.id===activeId?'var(--green)':'var(--line)';
    return `<button class="country-option ${country.id===activeId?'active':''}" type="button" data-country-select="${escapeHtml(country.id)}" style="--country-option-color:${manifestColor}">
      <span><strong>${escapeHtml(country.title)}</strong><small>${country.cities.length} города · ${country.story_count} историй страны</small></span><span aria-hidden="true">${country.id===activeId?'✓':'›'}</span>
    </button>`;
  }).join('');
}
function openCountrySelector() {
  const route=parseRoute(),dialog=$('country-dialog');
  renderCountrySelector(route.countryId||state.catalog?.countries?.[0]?.id);
  if(typeof dialog.showModal==='function'&&!dialog.open)dialog.showModal();else if(!dialog.open)dialog.setAttribute('open','');
}
function updateNavigation(route) {
  const mapUrl=hierarchyHref('map',route),listUrl=hierarchyHref('list',route),radioUrl=route.countryId?href('radio',route.countryId):'#/';
  const radioActive=route.name==='radio'||route.name==='story';
  const listActive=route.name==='list'||route.name==='point';
  $('map-nav').href=mapUrl;$('list-nav').href=listUrl;$('radio-nav').href=radioUrl;$('brand-link').href=route.countryId?href('map',route.countryId):mapUrl;
  $('map-nav').removeAttribute('aria-label');
  $('map-nav').classList.toggle('active',route.name==='map');$('list-nav').classList.toggle('active',listActive);$('radio-nav').classList.toggle('active',radioActive);
  document.body.classList.toggle('map-screen-active',route.name==='map');
  $('map-nav').setAttribute('aria-current',route.name==='map'?'page':'false');$('list-nav').setAttribute('aria-current',listActive?'page':'false');$('radio-nav').setAttribute('aria-current',radioActive?'page':'false');
  const country=countryRef(route.countryId);
  $('brand-link').setAttribute('aria-label',country?`Atlas — к карте страны «${country.title}»`:'Atlas — к карте страны');
  renderCountrySelector(route.countryId);
}
async function renderRoute(scroll=true) {
  let route=parseRoute();const redirect=normalizedRoute(route);
  if(redirect&&redirect!==location.hash){history.replaceState(null,'',redirect);route=parseRoute();}
  const token=++state.renderToken;
  if($('point-dialog')?.open)$('point-dialog').close();
  state.cityDialogToken++;
  if($('city-dialog')?.open)$('city-dialog').close();
  if(window.AtlasMap)window.AtlasMap.unmount();
  updateNavigation(route);showLoading();
  try {
    const themedCountry=route.countryId?await countryData(route.countryId):null;
    if(token!==state.renderToken)return;
    applyTheme(themedCountry?.country?.manifest?.theme);
    if(route.name==='map')await renderMapRoute(route);
    else if(route.name==='list')await renderListRoute(route);
    else if(route.name==='radio')await renderRadio(route);
    else if(route.name==='home')renderHome();
    else if(route.name==='country')await renderCountry(route);
    else if(route.name==='city')await renderCity(route);
    else if(route.name==='attraction')await renderAttraction(route);
    else if(route.name==='point')await renderPoint(route);
    else if(route.name==='story')await renderStory(route);
    else renderNotFound();
    if(token!==state.renderToken)return;
    syncAudioButtons();
    if(scroll){
      if(route.name==='radio'&&route.cityId)document.getElementById(`radio-city-${route.cityId}`)?.scrollIntoView({block:'start',behavior:'auto'});
      else scrollTo({top:0,behavior:'auto'});
    }
  } catch(error) { if(token===state.renderToken){applyTheme();showError(error);} }
}

function syncAudioButtons() {
  const audio=$('audio-element');
  const activeUrl=audio.src;
  document.querySelectorAll('[data-play]').forEach(button=>{
    const buttonUrl=button.dataset.play?new URL(button.dataset.play,ROOT).href:'';
    const playing=!!buttonUrl&&buttonUrl===activeUrl&&!audio.paused&&!audio.ended;
    button.classList.toggle('is-playing',playing);
    const glyph=button.querySelector('[data-play-glyph]');
    if(glyph)glyph.textContent=playing?'❚❚':'▶';
    button.setAttribute('aria-pressed',String(playing));
  });
}
function clearAutoNext(hide=true) {
  if(state.autoNext){clearTimeout(state.autoNext.timer);clearInterval(state.autoNext.interval);}
  state.autoNext=null;
  const button=$('dock-next');button.classList.remove('is-countdown');
  if(hide)button.hidden=true;
}
function scheduleAutoNext(path,title) {
  if(!path)return;
  clearAutoNext();
  const button=$('dock-next');let remaining=5;
  button.dataset.play=path;button.dataset.title=title;button.hidden=false;button.classList.add('is-countdown');
  const update=()=>{button.textContent=`Отменить автозапуск · ${title.split(' · ').pop()} · ${remaining} с`;};
  update();
  const launch=()=>{
    const pending=state.autoNext;if(!pending)return;
    clearAutoNext();playAudio(pending.path,pending.title);
  };
  state.autoNext={path,title,remaining,timer:setTimeout(launch,5000),interval:setInterval(()=>{remaining=Math.max(0,remaining-1);if(state.autoNext){state.autoNext.remaining=remaining;update();}},1000)};
}
function playAudio(path,title,{nextPath='',nextTitle=''}={}) {
  if(!path){toast('Для этой записи аудио ещё не опубликовано.');return;}
  clearAutoNext();
  const audio=$('audio-element'),url=new URL(path,ROOT).href;
  if(audio.src===url){
    if(nextPath)state.playback={...(state.playback||{}),url,title,nextPath,nextTitle};
    $('audio-dock').hidden=false;document.body.classList.add('audio-active');
    if(!audio.paused){audio.pause();return;}
    audio.play().catch(()=>toast(navigator.onLine?'Аудио ещё не опубликовано или повреждено.':'Этот аудиопакет не скачан.'));
    return;
  }
  state.playback={url,title,nextPath,nextTitle};
  $('dock-next').hidden=true;
  audio.src=url;audio.playbackRate=PLAYBACK_RATES[state.speedIndex];
  $('dock-title').textContent=title;$('audio-dock').hidden=false;document.body.classList.add('audio-active');
  audio.play().catch(()=>toast(navigator.onLine?'Аудио ещё не опубликовано или повреждено.':'Этот аудиопакет не скачан.'));
}
function setupPlayer() {
  const audio=$('audio-element'),progress=$('dock-progress');
  $('dock-play').addEventListener('click',()=>audio.paused?audio.play():audio.pause());
  $('dock-rewind').addEventListener('click',()=>{audio.currentTime=Math.max(0,(audio.currentTime||0)-5);});
  $('dock-forward').addEventListener('click',()=>{audio.currentTime=Math.min(Number.isFinite(audio.duration)?audio.duration:Infinity,(audio.currentTime||0)+5);});
  progress.addEventListener('input',()=>{if(Number.isFinite(audio.duration)&&audio.duration>0)audio.currentTime=audio.duration*Number(progress.value)/100;});
  $('dock-speed').addEventListener('click',()=>{
    state.speedIndex=(state.speedIndex+1)%PLAYBACK_RATES.length;
    audio.playbackRate=PLAYBACK_RATES[state.speedIndex];
    $('dock-speed').textContent=`${PLAYBACK_RATES[state.speedIndex]}×`;
  });
  $('dock-close').addEventListener('click',()=>{
    clearAutoNext();
    audio.pause();audio.removeAttribute('src');audio.load();state.playback=null;
    $('audio-dock').hidden=true;document.body.classList.remove('audio-active');progress.value='0';
    $('dock-current').textContent='0:00';$('dock-duration').textContent='0:00';syncAudioButtons();
  });
  $('dock-next').addEventListener('click',event=>{
    const button=event.currentTarget;
    if(state.autoNext){
      const pending=state.autoNext;clearAutoNext(false);
      button.dataset.play=pending.path;button.dataset.title=pending.title;button.textContent=`▶ ${pending.title.split(' · ').pop()}`;button.hidden=false;
      toast('Автозапуск продолжения отменён.');return;
    }
    playAudio(button.dataset.play,button.dataset.title);
  });
  audio.addEventListener('play',()=>{clearAutoNext();$('dock-play').textContent='❚❚';syncAudioButtons();});
  audio.addEventListener('pause',()=>{$('dock-play').textContent='▶';syncAudioButtons();});
  audio.addEventListener('ended',()=>{
    $('dock-play').textContent='▶';syncAudioButtons();
    if(state.playback?.nextPath){
      scheduleAutoNext(state.playback.nextPath,state.playback.nextTitle);
    }
  });
  audio.addEventListener('timeupdate',()=>{
    $('dock-current').textContent=formatTime(audio.currentTime);$('dock-duration').textContent=formatTime(audio.duration);
    progress.value=String(audio.duration?audio.currentTime/audio.duration*100:0);
  });
  audio.addEventListener('loadedmetadata',()=>{$('dock-duration').textContent=formatTime(audio.duration);});
  audio.addEventListener('error',()=>{syncAudioButtons();toast(navigator.onLine?'Не удалось открыть аудио.':'Аудио недоступно офлайн: скачайте пакет города.');});
}

async function sha256(buffer) {
  const digest=await crypto.subtle.digest('SHA-256',buffer);
  return Array.from(new Uint8Array(digest),value=>value.toString(16).padStart(2,'0')).join('');
}
async function validCached(cache,file) {
  const response=await cache.match(new URL(file.path,ROOT).href);
  return !!(response&&response.headers.get('X-Atlas-Sha256')===file.sha256&&Number(response.headers.get('Content-Length')||file.bytes)===file.bytes);
}
function setDownloadProgress(title,done,total,note='') {
  const box=$('download-progress');box.hidden=false;
  const percent=total?Math.round(done/total*100):0;
  $('download-progress-title').textContent=title;$('download-progress-value').textContent=`${percent}%`;
  $('download-progress-bar').value=percent;$('download-progress-note').textContent=note;
}
async function installPackageSet(cityPackages,title) {
  if(state.downloading)return;
  if(!('caches'in window)||!crypto?.subtle){toast('Этот браузер не поддерживает безопасные офлайн-пакеты.');return;}
  if(!cityPackages.length)return;
  const dependencyIds=[...new Set(cityPackages.flatMap(item=>item.requires||[]))];
  const packages=[...dependencyIds.map(offlinePackage),...cityPackages].filter(Boolean);
  const missing=packages.flatMap(item=>item.missing||[]);
  if(missing.length){toast(`Пакет ещё не опубликован полностью: не хватает ${missing.length} файлов.`);return;}
  state.downloading=true;renderPackageManager();
  try {
    if(navigator.storage?.persist)await navigator.storage.persist();
    const cache=await caches.open(state.offline.cache_name);
    const files=[];const seen=new Set();
    packages.forEach(pack=>pack.files.forEach(file=>{if(!seen.has(file.path)){seen.add(file.path);files.push({...file,packageTitle:pack.title});}}));
    let done=0;
    for(const file of files){
      setDownloadProgress(`Скачиваем ${title}`,done,files.length,`${done+1}/${files.length} · ${file.path.split('/').pop()}`);
      if(await validCached(cache,file)){done++;continue;}
      const url=new URL(file.path,ROOT).href;
      const response=await fetch(url,{cache:'no-store',headers:{'X-Atlas-Download':'1'}});
      if(!response.ok||response.status!==200)throw new Error(`${file.path}: HTTP ${response.status}`);
      const payload=await response.arrayBuffer();
      if(payload.byteLength!==file.bytes)throw new Error(`${file.path}: неверный размер`);
      if(await sha256(payload)!==file.sha256)throw new Error(`${file.path}: неверная контрольная сумма`);
      const headers=new Headers(response.headers);headers.set('X-Atlas-Sha256',file.sha256);headers.set('Content-Length',String(file.bytes));
      await cache.put(url,new Response(payload,{status:200,headers}));done++;
    }
    const installed=installedState();
    cityPackages.forEach(cityPackage=>{
      installed.cities[cityPackage.id]={revision:cityPackage.revision,countryId:cityPackage.country_id,installedAt:new Date().toISOString()};
    });
    saveInstalled(installed);setDownloadProgress(`${title}: готово`,files.length,files.length,'Можно включать авиарежим.');
    toast(`${title}: офлайн-пакеты установлены.`);
  } catch(error) {
    console.error(error);toast('Загрузка остановилась: '+error.message);
  } finally {
    state.downloading=false;await renderPackageManager();renderRoute(false);
  }
}
async function installCity(packageId) {
  const cityPackage=offlinePackage(packageId);if(!cityPackage)return;
  return installPackageSet([cityPackage],cityPackage.title);
}
async function installCountry(countryId) {
  const country=countryRef(countryId);if(!country)return;
  const packages=country.cities.map(city=>offlinePackage(city.package_id)).filter(Boolean);
  return installPackageSet(packages,`${country.title} · все города`);
}
async function deletePackageFiles(cache,manifest) {
  for(const file of manifest.files)await cache.delete(new URL(file.path,ROOT).href);
}
async function removeCity(packageId) {
  if(state.downloading)return;
  const manifest=offlinePackage(packageId);if(!manifest||!isCityInstalled(packageId))return;
  if(!confirm(`Удалить офлайн-пакет «${manifest.title}» с устройства?`))return;
  const cache=await caches.open(state.offline.cache_name),installed=installedState();
  await deletePackageFiles(cache,manifest);delete installed.cities[packageId];
  const countryStillUsed=Object.keys(installed.cities).some(id=>offlinePackage(id)?.country_id===manifest.country_id);
  if(!countryStillUsed){
    for(const dependencyId of manifest.requires){const dependency=offlinePackage(dependencyId);if(dependency)await deletePackageFiles(cache,dependency);}
  }
  saveInstalled(installed);toast(`${manifest.title}: файлы удалены.`);await renderPackageManager();renderRoute(false);
}
async function removeCountry(countryId) {
  if(state.downloading)return;
  const country=countryRef(countryId),packageIds=countryInstalledCityIds(countryId);
  if(!country||!packageIds.length)return;
  if(!confirm(`Удалить все офлайн-пакеты страны «${country.title}» с устройства?`))return;
  const cache=await caches.open(state.offline.cache_name),installed=installedState();
  for(const packageId of packageIds){
    const manifest=offlinePackage(packageId);if(manifest)await deletePackageFiles(cache,manifest);
    delete installed.cities[packageId];
  }
  const common=offlinePackage(country.package_id);if(common)await deletePackageFiles(cache,common);
  saveInstalled(installed);toast(`${country.title}: все офлайн-пакеты удалены.`);await renderPackageManager();renderRoute(false);
}
async function storageText() {
  if(!navigator.storage?.estimate)return 'Браузер не сообщает объём хранилища.';
  const {usage=0}=await navigator.storage.estimate();
  return `Хранилище браузера: занято ${formatBytes(usage)}. Не очищайте данные сайта перед поездкой.`;
}
async function renderPackageManager() {
  if(!state.offline)return;
  $('storage-card').textContent=await storageText();
  const build=state.buildInfo;
  $('build-version').textContent=build
    ? `Версия ${build.version} · контент ${build.content_revision} · сборка ${build.build_id}`
    : 'Версия публикации недоступна.';
  const installed=installedState();
  $('package-manager-list').innerHTML=state.catalog.countries.map(country=>{
    const common=offlinePackage(country.package_id);
    const installedIds=countryInstalledCityIds(country.id),commonReady=isCommonInstalled(country);
    const countryPackages=country.cities.map(city=>offlinePackage(city.package_id)).filter(Boolean);
    const countryIncomplete=(common?.missing.length||0)+countryPackages.reduce((sum,pack)=>sum+(pack?.missing.length||0),0);
    const commonStatus=commonReady?'На устройстве':installedIds.length?'Требуется обновление':'Не на устройстве';
    return `<section class="manager-country"><div class="manager-country-head"><div><h3>${escapeHtml(country.title)}</h3><small><span class="package-status ${commonReady?'installed':''}">${commonStatus}</span><span>·</span><span>Контент страны: ${formatBytes(common?.bytes||0)}</span></small></div>
      ${installedIds.length?`<button class="danger-button" type="button" data-remove-country="${escapeHtml(country.id)}" ${state.downloading?'disabled':''}>Удалить всё</button>`:`<button class="primary-button" type="button" data-install-country="${escapeHtml(country.id)}" ${countryIncomplete||state.downloading?'disabled':''}>Скачать всё</button>`}</div>
      ${country.cities.map(city=>{
        const pack=offlinePackage(city.package_id),ready=isCityInstalled(city.package_id),hasRecord=!!installed.cities[city.package_id];
        const incomplete=(pack?.missing.length||0)+(pack?.requires||[]).reduce((sum,id)=>sum+(offlinePackage(id)?.missing.length||0),0);
        const status=ready?`На устройстве · ${formatBytes(pack?.bytes||0)}`:incomplete?`Не опубликовано файлов: ${incomplete}`:hasRecord?`Требуется обновление · ${formatBytes(pack?.bytes||0)}`:`Не на устройстве · ${formatBytes(pack?.bytes||0)}`;
        return `<div class="manager-package"><div><strong>${escapeHtml(city.title)}</strong><small>${status}</small></div>
          <div class="manager-actions">${ready?`<button class="danger-button" type="button" data-remove="${escapeHtml(city.package_id)}">Удалить</button>`:`<button class="primary-button" type="button" data-install="${escapeHtml(city.package_id)}" ${incomplete||state.downloading?'disabled':''}>${hasRecord?'Обновить':'Скачать'}</button>`}</div></div>`;
      }).join('')}
      ${common?.missing.length?`<p class="manager-warning">Общий пакет страны пока неполный: ${common.missing.length} файлов отсутствуют.</p>`:''}
    </section>`;
  }).join('');
}
async function openManager() {
  const dialog=$('downloads-dialog');await renderPackageManager();
  if(typeof dialog.showModal==='function'&&!dialog.open)dialog.showModal();else dialog.setAttribute('open','');
}

async function registerServiceWorker() {
  if(location.protocol==='file:'||!('serviceWorker'in navigator))return;
  try { await navigator.serviceWorker.register('./sw.js');await navigator.serviceWorker.ready; }
  catch(error){console.warn('Service worker:',error);}
}
function updateNetwork() {
  $('network-state').classList.toggle('offline',!navigator.onLine);
  $('network-state').title=navigator.onLine?'Есть интернет':'Офлайн';
}
function setupEvents() {
  $('country-menu-button').addEventListener('click',openCountrySelector);
  $('country-dialog-close').addEventListener('click',()=>$('country-dialog').close());
  $('country-dialog').addEventListener('click',event=>{if(event.target===$('country-dialog'))$('country-dialog').close();});
  $('country-selector-list').addEventListener('click',event=>{
    const button=event.target.closest('[data-country-select]');if(!button)return;
    $('country-dialog').close();location.hash=href('map',button.dataset.countrySelect);
  });
  $('point-dialog-close').addEventListener('click',()=>$('point-dialog').close());
  $('point-dialog').addEventListener('close',()=>window.AtlasMap?.setActivePoint?.(null));
  $('point-dialog').addEventListener('click',event=>{
    if(event.target===$('point-dialog')){$('point-dialog').close();return;}
    const play=event.target.closest('[data-play]');if(play){event.preventDefault();playAudio(play.dataset.play,play.dataset.title,{nextPath:play.dataset.nextPlay||'',nextTitle:play.dataset.nextTitle||''});}
  });
  $('city-dialog-close').addEventListener('click',()=>{$('city-dialog').close();state.cityDialogToken++;});
  $('city-dialog').addEventListener('click',event=>{if(event.target===$('city-dialog')){$('city-dialog').close();state.cityDialogToken++;}});
  $('downloads-button').addEventListener('click',openManager);
  $('downloads-close').addEventListener('click',()=>$('downloads-dialog').close());
  $('downloads-dialog').addEventListener('click',event=>{if(event.target===$('downloads-dialog'))$('downloads-dialog').close();});
  $('app-main').addEventListener('click',event=>{
    const play=event.target.closest('[data-play]');if(play){event.preventDefault();playAudio(play.dataset.play,play.dataset.title,{nextPath:play.dataset.nextPlay||'',nextTitle:play.dataset.nextTitle||''});return;}
    const install=event.target.closest('[data-install]');if(install){event.preventDefault();installCity(install.dataset.install);return;}
  });
  $('package-manager-list').addEventListener('click',event=>{
    const install=event.target.closest('[data-install]');if(install)installCity(install.dataset.install);
    const installCountryButton=event.target.closest('[data-install-country]');if(installCountryButton)installCountry(installCountryButton.dataset.installCountry);
    const remove=event.target.closest('[data-remove]');if(remove)removeCity(remove.dataset.remove);
    const removeCountryButton=event.target.closest('[data-remove-country]');if(removeCountryButton)removeCountry(removeCountryButton.dataset.removeCountry);
  });
  addEventListener('hashchange',()=>renderRoute());addEventListener('online',updateNetwork);addEventListener('offline',updateNetwork);
}

async function init() {
  setupPlayer();setupEvents();updateNetwork();
  if(location.protocol==='file:'){
    showLocalServerHelp();
    return;
  }
  try {
    [state.catalog,state.offline,state.buildInfo]=await Promise.all([
      fetchJson(CATALOG_URL),fetchJson(OFFLINE_URL),fetchJson(BUILD_INFO_URL),
    ]);
    if(state.catalog.schema_version!==2||state.offline.schema_version!==2)throw new Error('Неподдерживаемая версия каталога');
    await registerServiceWorker();renderRoute();
  } catch(error){showError(error);}
}

init();
})();
