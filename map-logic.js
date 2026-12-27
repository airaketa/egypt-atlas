/* Generic Atlas map renderer: local PMTiles first, online fallback second. */
(() => {
'use strict';

const RUNTIME={maplibre:'./vendor/maplibre-gl.js',css:'./vendor/maplibre-gl.css',pmtiles:'./vendor/pmtiles.js'};
const ONLINE_STYLE='https://tiles.openfreemap.org/styles/liberty';
const FIT_ICON='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 9V5h4M15 5h4v4M19 15v4h-4M9 19H5v-4"/></svg>';
const LOCATE_ICON='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19.5 4.5L13.2 19l-2.3-6-6.4-2.2 15-6.3z"/></svg>';
let map=null,markers=[],geoMarker=null,watchId=null,loadPromise=null,currentContainer=null,countryResizeHandler=null,countryResizeTimer=null,pointMarkerGroups=[];
const MAP_DEFAULTS={
 background:'#f2ead9',earth:'#eee5d2',landcover:'#e5dfd4',landuse:'#e5dfd4',water:'#a9d5df',
 sand:'#ead5aa',barren:'#e5d7bd',urban:'#e5dfd4',farmland:'#b8c985',forest:'#729d6c',
 grass:'#a7c979',scrub:'#bdc185',park:'#88b972',wetland:'#72aa96',glacier:'#f4f7f6',aerodrome:'#ded6c7',
 building:'#d3c3aa',buildingOutline:'#b8a78e',roadCasing:'#b8a990',road:'#fffaf0',
 boundary:'#a89070',poi:'#8c4f35',route:'#168f89'
};
function themeColor(property,fallback){
 const value=getComputedStyle(document.documentElement).getPropertyValue(property).trim();
 return /^#[0-9a-f]{6}$/i.test(value)?value:fallback;
}
function mapPalette(){
 return {
  background:themeColor('--map-background',MAP_DEFAULTS.background),earth:themeColor('--map-earth',MAP_DEFAULTS.earth),
  landcover:themeColor('--map-landcover',MAP_DEFAULTS.landcover),landuse:themeColor('--map-landuse',MAP_DEFAULTS.landuse),
  sand:themeColor('--map-sand',MAP_DEFAULTS.sand),barren:themeColor('--map-barren',MAP_DEFAULTS.barren),
  urban:themeColor('--map-urban',MAP_DEFAULTS.urban),farmland:themeColor('--map-farmland',MAP_DEFAULTS.farmland),
  forest:themeColor('--map-forest',MAP_DEFAULTS.forest),grass:themeColor('--map-grass',MAP_DEFAULTS.grass),
  scrub:themeColor('--map-scrub',MAP_DEFAULTS.scrub),park:themeColor('--map-park',MAP_DEFAULTS.park),
  wetland:themeColor('--map-wetland',MAP_DEFAULTS.wetland),glacier:themeColor('--map-glacier',MAP_DEFAULTS.glacier),
  aerodrome:themeColor('--map-aerodrome',MAP_DEFAULTS.aerodrome),
  water:themeColor('--map-water',MAP_DEFAULTS.water),building:themeColor('--map-building',MAP_DEFAULTS.building),
  buildingOutline:themeColor('--map-building-outline',MAP_DEFAULTS.buildingOutline),
  roadCasing:themeColor('--map-road-casing',MAP_DEFAULTS.roadCasing),road:themeColor('--map-road',MAP_DEFAULTS.road),
  boundary:themeColor('--map-boundary',MAP_DEFAULTS.boundary),poi:themeColor('--map-poi',MAP_DEFAULTS.poi),
  route:themeColor('--map-route',MAP_DEFAULTS.route)
 };
}

const SAND_KINDS=['beach','dune','sand'];
const BARREN_KINDS=['barren','bare_rock','cliff','quarry','rock','scree','shingle','stone'];
const FOREST_KINDS=['forest','wood'];
// A protected boundary does not imply vegetation: archaeological sites and
// desert reserves (including the Giza Plateau) must keep the underlying land
// colour. Only explicitly landscaped/recreational areas are green here.
const PARK_KINDS=['dog_park','garden','golf_course','park','village_green','zoo'];
const GRASS_KINDS=['grass','grassland','meadow'];
const SCRUB_KINDS=['scrub'];
const FARMLAND_KINDS=['farmland','orchard','plant_nursery','vineyard'];
const URBAN_KINDS=['commercial','industrial','neighbourhood','residential'];
const AERODROME_KINDS=['aerodrome','airfield'];
const ROAD_KINDS=['highway','major_road','minor_road','road','service','street','track'];
const PATH_KINDS=['path','pedestrian'];
const RAIL_KINDS=['light_rail','rail','subway','tram'];
const FERRY_KINDS=['ferry'];
const AEROWAY_KINDS=['aeroway','runway','taxiway'];
const VEGETATION_KINDS=[...FOREST_KINDS,...PARK_KINDS,...GRASS_KINDS,...SCRUB_KINDS,...FARMLAND_KINDS];
function mapKind(){return ['coalesce',['get','kind'],['get','subclass'],['get','class'],''];}
function kindIn(values){return ['in',mapKind(),['literal',values]];}
function landcoverColor(colors){
 return ['case',
  kindIn(SAND_KINDS),colors.sand,kindIn(BARREN_KINDS),colors.barren,
  kindIn(FOREST_KINDS),colors.forest,
  kindIn(PARK_KINDS),colors.park,kindIn(GRASS_KINDS),colors.grass,
  kindIn(SCRUB_KINDS),colors.scrub,kindIn(FARMLAND_KINDS),colors.farmland,
  ['==',mapKind(),'wetland'],colors.wetland,['==',mapKind(),'glacier'],colors.glacier,
  ['==',mapKind(),'urban_area'],colors.urban,colors.landuse];
}
function landuseColor(colors){
 return ['case',
  kindIn(SAND_KINDS),colors.sand,kindIn(BARREN_KINDS),colors.barren,
  kindIn(FOREST_KINDS),colors.forest,
  kindIn(PARK_KINDS),colors.park,kindIn(GRASS_KINDS),colors.grass,
  kindIn(SCRUB_KINDS),colors.scrub,kindIn(FARMLAND_KINDS),colors.farmland,
  ['==',mapKind(),'wetland'],colors.wetland,['==',mapKind(),'glacier'],colors.glacier,
  kindIn(URBAN_KINDS),colors.urban,kindIn(AERODROME_KINDS),colors.aerodrome,
  colors.landuse];
}
function earthColor(colors){return ['case',kindIn(BARREN_KINDS),colors.barren,colors.earth];}
function transportColor(colors,casing=false){
 return ['case',kindIn(RAIL_KINDS),colors.boundary,kindIn(FERRY_KINDS),colors.route,
  kindIn(AEROWAY_KINDS),colors.aerodrome,casing?colors.roadCasing:colors.road];
}

function loadScript(src,ready){
 if(ready())return Promise.resolve();
 return new Promise((resolve,reject)=>{
  const script=document.createElement('script');script.src=src;script.async=true;
  const timer=setTimeout(()=>{script.remove();reject(new Error('Превышено время загрузки '+src));},15000);
  script.onload=()=>{clearTimeout(timer);ready()?resolve():reject(new Error('Модуль не экспортирован: '+src));};
  script.onerror=()=>{clearTimeout(timer);reject(new Error('Не найден модуль: '+src));};
  document.head.appendChild(script);
 });
}
function loadRuntime(){
 if(window.maplibregl&&window.pmtiles)return Promise.resolve();
 if(loadPromise)return loadPromise;
 loadPromise=(async()=>{
  let css=document.getElementById('maplibre-css');
  if(!css){css=document.createElement('link');css.id='maplibre-css';css.rel='stylesheet';css.href=RUNTIME.css;document.head.appendChild(css);}
  await loadScript(RUNTIME.maplibre,()=>!!window.maplibregl);
  await loadScript(RUNTIME.pmtiles,()=>!!window.pmtiles);
  if(!window.__atlasPmtilesProtocol){const protocol=new window.pmtiles.Protocol();window.maplibregl.addProtocol('pmtiles',protocol.tile);window.__atlasPmtilesProtocol=protocol;}
 })().catch(error=>{loadPromise=null;throw error;});
 return loadPromise;
}
function localLayers(source,suffix,colors){
 return [
  {id:`earth-${suffix}`,type:'fill',source,'source-layer':'earth',paint:{'fill-color':earthColor(colors)}},
  {id:`landcover-${suffix}`,type:'fill',source,'source-layer':'landcover',maxzoom:8,paint:{'fill-color':landcoverColor(colors),'fill-opacity':['interpolate',['linear'],['zoom'],5,.72,7,0]}},
  {id:`landuse-base-${suffix}`,type:'fill',source,'source-layer':'landuse',paint:{'fill-color':colors.landuse,'fill-opacity':.3}},
  {id:`landuse-urban-${suffix}`,type:'fill',source,'source-layer':'landuse',filter:kindIn([...URBAN_KINDS,...AERODROME_KINDS]),paint:{'fill-color':landuseColor(colors),'fill-opacity':.55}},
  {id:`landuse-sand-${suffix}`,type:'fill',source,'source-layer':'landuse',filter:kindIn(SAND_KINDS),paint:{'fill-color':landuseColor(colors),'fill-opacity':.88}},
  {id:`landuse-vegetation-${suffix}`,type:'fill',source,'source-layer':'landuse',filter:kindIn(VEGETATION_KINDS),paint:{'fill-color':landuseColor(colors),'fill-outline-color':colors.forest,'fill-opacity':.88}},
  {id:`landuse-wetland-${suffix}`,type:'fill',source,'source-layer':'landuse',filter:['==',mapKind(),'wetland'],paint:{'fill-color':colors.wetland,'fill-outline-color':colors.wetland,'fill-opacity':.84}},
  {id:`landuse-glacier-${suffix}`,type:'fill',source,'source-layer':'landuse',filter:['==',mapKind(),'glacier'],paint:{'fill-color':colors.glacier,'fill-opacity':.9}},
  {id:`water-${suffix}`,type:'fill',source,'source-layer':'water',filter:['==',['geometry-type'],'Polygon'],paint:{'fill-color':colors.water}},
  {id:`waterways-${suffix}`,type:'line',source,'source-layer':'water',filter:['all',['==',['geometry-type'],'LineString'],kindIn(['river','canal','stream','drain','ditch'])],paint:{'line-color':colors.water,'line-width':['interpolate',['linear'],['zoom'],9,.6,13,1.4,17,4]}},
  {id:`buildings-${suffix}`,type:'fill',source,'source-layer':'buildings',minzoom:12,paint:{'fill-color':colors.building,'fill-outline-color':colors.buildingOutline,'fill-opacity':.82}},
  {id:`road-casing-${suffix}`,type:'line',source,'source-layer':'roads',filter:kindIn(ROAD_KINDS),paint:{'line-color':colors.roadCasing,'line-opacity':.78,'line-width':['interpolate',['linear'],['zoom'],10,1,15,5,19,12]}},
  {id:`roads-${suffix}`,type:'line',source,'source-layer':'roads',filter:kindIn(ROAD_KINDS),paint:{'line-color':colors.road,'line-width':['interpolate',['linear'],['zoom'],10,.6,15,3.2,19,9]}},
  {id:`paths-${suffix}`,type:'line',source,'source-layer':'roads',filter:kindIn(PATH_KINDS),paint:{'line-color':colors.roadCasing,'line-opacity':.65,'line-width':['interpolate',['linear'],['zoom'],12,.45,15,1,19,2]}},
  {id:`rails-${suffix}`,type:'line',source,'source-layer':'roads',filter:kindIn(RAIL_KINDS),paint:{'line-color':colors.boundary,'line-opacity':.76,'line-width':['interpolate',['linear'],['zoom'],8,.55,15,1.8,19,3],'line-dasharray':[2,2]}},
  {id:`ferries-${suffix}`,type:'line',source,'source-layer':'roads',filter:kindIn(FERRY_KINDS),paint:{'line-color':colors.route,'line-opacity':.82,'line-width':['interpolate',['linear'],['zoom'],7,.8,15,2.2],'line-dasharray':[3,2]}},
  {id:`aeroways-${suffix}`,type:'line',source,'source-layer':'roads',filter:kindIn(AEROWAY_KINDS),paint:{'line-color':colors.aerodrome,'line-width':['interpolate',['linear'],['zoom'],9,1.2,15,4,19,8]}},
  {id:`boundaries-${suffix}`,type:'line',source,'source-layer':'boundaries',paint:{'line-color':colors.boundary,'line-width':1,'line-dasharray':[3,3]}},
  {id:`pois-${suffix}`,type:'circle',source,'source-layer':'pois',minzoom:14,paint:{'circle-radius':2.5,'circle-color':colors.poi,'circle-stroke-color':'#fff','circle-stroke-width':1}}
 ];
}
function localStyle(paths){
 const colors=mapPalette(),sources={},layers=[{id:'background',type:'background',paint:{'background-color':colors.background}}];
 paths.forEach((path,index)=>{
  const source=`atlas-basemap-${index}`;
  sources[source]={type:'vector',url:'pmtiles://'+new URL(path,location.href).href};
  layers.push(...localLayers(source,String(index),colors));
 });
 return {version:8,name:'Atlas Offline',sources,layers};
}
function themeOnlineMap(){
 const colors=mapPalette();
 for(const layer of map?.getStyle()?.layers||[]){
  const id=layer.id.toLowerCase();
  const sourceLayer=(layer['source-layer']||'').toLowerCase();
  try{
   if(layer.type==='background')map.setPaintProperty(layer.id,'background-color',colors.background);
   else if(layer.type==='fill'&&id.includes('water'))map.setPaintProperty(layer.id,'fill-color',colors.water);
   else if(layer.type==='fill'&&sourceLayer==='landcover')map.setPaintProperty(layer.id,'fill-color',landcoverColor(colors));
   else if(layer.type==='fill'&&sourceLayer==='landuse')map.setPaintProperty(layer.id,'fill-color',landuseColor(colors));
   else if(layer.type==='fill'&&id.includes('park'))map.setPaintProperty(layer.id,'fill-color',landuseColor(colors));
   else if(layer.type==='fill'&&sourceLayer==='aeroway')map.setPaintProperty(layer.id,'fill-color',colors.aerodrome);
   else if(layer.type==='fill'&&id.includes('building'))map.setPaintProperty(layer.id,'fill-color',colors.building);
   else if(layer.type==='line'&&(sourceLayer==='waterway'||id.includes('waterway')))map.setPaintProperty(layer.id,'line-color',colors.water);
   else if(layer.type==='line'&&(sourceLayer==='boundary'||id.includes('boundary')))map.setPaintProperty(layer.id,'line-color',colors.boundary);
   else if(layer.type==='line'&&sourceLayer==='transportation')map.setPaintProperty(layer.id,'line-color',transportColor(colors,id.includes('casing')));
   else if(layer.type==='line'&&id.includes('road'))map.setPaintProperty(layer.id,'line-color',id.includes('casing')?colors.roadCasing:colors.road);
  }catch(_){/* External styles may use immutable expressions for some layers. */}
 }
}
async function archiveAvailable(path){
 if(!path)return false;
 try{const response=await fetch(new URL(path,location.href),{headers:{Range:'bytes=0-6'}});if(!response.ok)return false;const bytes=new Uint8Array(await response.arrayBuffer());return new TextDecoder().decode(bytes.slice(0,7))==='PMTiles';}catch(_){return false;}
}
function stopLocation(){
 if(watchId!==null&&navigator.geolocation){navigator.geolocation.clearWatch(watchId);watchId=null;}
 if(geoMarker){geoMarker.remove();geoMarker=null;}
}
function unmount(){
 stopLocation();markers.forEach(marker=>marker.remove());markers=[];
 pointMarkerGroups=[];
 if(countryResizeHandler){window.removeEventListener('resize',countryResizeHandler);countryResizeHandler=null;}
 if(countryResizeTimer!==null){clearTimeout(countryResizeTimer);countryResizeTimer=null;}
 if(map){map.remove();map=null;}currentContainer=null;
}
function markerGroups(attraction,visiblePoints=attraction.points){
 const groups=new Map(),points=attraction.map?.geoPoints||{};
 visiblePoints.forEach((point,index)=>{
  const location=points[point.id]||point.location;if(!location||!Number.isFinite(location.lat)||!Number.isFinite(location.lng))return;
  const key=`${location.lat.toFixed(6)},${location.lng.toFixed(6)}`;
  if(!groups.has(key))groups.set(key,{location,items:[]});groups.get(key).items.push({point,index});
 });
 return [...groups.values()];
}
function spreadMarkerOffsets(count){
 if(count<=1)return [[0,0]];
 const markerDiameter=38,gap=10,minimumDistance=markerDiameter+gap;
 const radius=Math.max(26,minimumDistance/(2*Math.sin(Math.PI/count)));
 const startAngle=count===2?0:-Math.PI/2;
 return Array.from({length:count},(_,index)=>{
  const angle=startAngle+(Math.PI*2*index/count);
  return [Math.round(Math.cos(angle)*radius),Math.round(Math.sin(angle)*radius)];
 });
}
function hasAttractionMap(attraction){
 const center=attraction?.map?.center;
 return Array.isArray(center)&&center.length===2&&center.every(Number.isFinite)&&markerGroups(attraction).length>0;
}
function setActivePoint(pointId){
 pointMarkerGroups.forEach(group=>{
  const active=Boolean(pointId)&&group.pointIds.includes(pointId);
  group.element.classList.toggle('active',active);
  group.element.setAttribute('aria-pressed',active?'true':'false');
 });
}
function drawMarkers(attraction,openPoint,visiblePoints){
 markerGroups(attraction,visiblePoints).forEach(group=>{
  const offsets=spreadMarkerOffsets(group.items.length);
  group.items.forEach((item,itemIndex)=>{
   const element=document.createElement('button');element.type='button';element.className='map-marker attraction-map-marker';
   element.setAttribute('aria-pressed','false');
   element.textContent=String(item.index+1);
   element.setAttribute('aria-label',`${item.index+1}. ${item.point.title}`);
   if(attraction.map?.qaNotice&&group.location.note)element.title=item.point.location?.note||group.location.note;
   element.addEventListener('click',()=>{
    setActivePoint(item.point.id);
    openPoint(item.point.id);
   });
   pointMarkerGroups.push({element,pointIds:[item.point.id]});
   markers.push(new maplibregl.Marker({element,anchor:'center',offset:offsets[itemIndex]}).setLngLat([group.location.lng,group.location.lat]).addTo(map));
  });
 });
}
function cityLocations(city){
 return city.attractions.map((attraction,index)=>({attraction,index,location:attraction.map?.center})).filter(item=>Array.isArray(item.location)&&Number.isFinite(item.location[0])&&Number.isFinite(item.location[1]));
}
function drawCityMarkers(city,openAttraction){
 cityLocations(city).forEach(({attraction,index,location})=>{
  const element=document.createElement('button');element.type='button';element.className='map-marker city-map-marker';
  element.textContent=String(index+1);element.setAttribute('aria-label',`${index+1}. ${attraction.title}: открыть карточку достопримечательности`);
  element.addEventListener('click',()=>openAttraction(attraction.id));
  markers.push(new maplibregl.Marker({element,anchor:'center'}).setLngLat(location).addTo(map));
 });
}
function countryLocations(country){
 const cities=country.country?.manifest?.cities||[];
 return cities.map((city,index)=>({city,index,location:city.location})).filter(item=>Array.isArray(item.location)&&Number.isFinite(item.location[0])&&Number.isFinite(item.location[1]));
}
function drawCountryMarkers(country,handlers){
 countryLocations(country).forEach(({city,index,location})=>{
  const element=document.createElement('button');element.type='button';element.className='map-marker country-city-marker';
  const label=document.createElement('span');label.textContent=String(index+1);element.appendChild(label);element.setAttribute('aria-label',`${city.title}: открыть карточку города`);
  element.addEventListener('click',()=>handlers.openCity?.(city.id));
  const marker=new maplibregl.Marker({element,anchor:'center'}).setLngLat(location).addTo(map);
  markers.push(marker);
 });
}
function mapViewportPadding(level){
 const mobile=window.innerWidth<=720;
 if(mobile){
  if(level==='country')return {top:180,right:76,bottom:118,left:105};
  return {top:level==='attraction'?205:165,right:76,bottom:118,left:28};
 }
 return {top:level==='attraction'?205:level==='city'?185:150,right:150,bottom:115,left:level==='country'?145:70};
}
function mercatorY(latitude){
 const clamped=Math.max(-85.05112878,Math.min(85.05112878,latitude));
 const radians=clamped*Math.PI/180;
 return (1-Math.log(Math.tan(radians)+1/Math.cos(radians))/Math.PI)/2;
}
function mercatorLatitude(y){return Math.atan(Math.sinh(Math.PI*(1-2*y)))*180/Math.PI;}
function tileAlignedBounds(bounds,zoom){
 if(!Array.isArray(bounds)||bounds.length!==2)return bounds;
 const [[west,south],[east,north]]=bounds,z=Math.max(0,Math.floor(zoom)),scale=2**z;
 const westTile=Math.floor((west+180)/360*scale),eastTile=Math.ceil((east+180)/360*scale)-1;
 const northTile=Math.floor(mercatorY(north)*scale),southTile=Math.ceil(mercatorY(south)*scale)-1;
 return [[westTile/scale*360-180,mercatorLatitude((southTile+1)/scale)],[(eastTile+1)/scale*360-180,mercatorLatitude(northTile/scale)]];
}
function boundsCoverageZoom(bounds,canvas){
 if(!Array.isArray(bounds)||bounds.length!==2)return NaN;
 const [[west,south],[east,north]]=bounds,width=canvas.clientWidth,height=canvas.clientHeight;
 const xSpan=(east-west)/360,ySpan=Math.abs(mercatorY(north)-mercatorY(south));
 if(!(width>0&&height>0&&xSpan>0&&ySpan>0))return NaN;
 // The country archive is a bounded extract. Keep the whole viewport inside
 // that extract so wide screens cannot expose unloaded PMTiles outside it.
 return Math.max(Math.log2(width/(512*xSpan)),Math.log2(height/(512*ySpan)));
}
function countryArchiveBounds(countryMap){return tileAlignedBounds(countryMap.navBounds,countryMap.maxZoom||7);}
function countryCoverageZoom(countryMap,canvas,fallback){
 const required=boundsCoverageZoom(countryArchiveBounds(countryMap),canvas);
 return Number.isFinite(required)?Math.max(fallback,required+.08):fallback;
}
function constrainCountryCoverage(countryMap,canvas,local){
 if(!map)return;
 const configuredMin=countryMap.minZoom||4,configuredMax=countryMap.maxZoom||7;
 const minimum=local?countryCoverageZoom(countryMap,canvas,configuredMin):configuredMin;
 map.setMinZoom(minimum);map.setMaxZoom(Math.max(configuredMax,minimum));
 if(map.getZoom()<minimum)map.jumpTo({zoom:minimum});
}
function fitAttraction(attraction,animated=true,visiblePoints=attraction.points){
 if(!map)return;const groups=markerGroups(attraction,visiblePoints);
 if(!groups.length){const camera={center:attraction.map.center,zoom:attraction.map.zoom||15};animated?map.flyTo(camera):map.jumpTo(camera);return;}
 const bounds=new maplibregl.LngLatBounds();groups.forEach(group=>bounds.extend([group.location.lng,group.location.lat]));
 map.fitBounds(bounds,{padding:mapViewportPadding('attraction'),maxZoom:attraction.map.zoom||17,duration:animated?500:0});
}
function fitCity(city,animated=true){
 if(!map)return;const locations=cityLocations(city);
 if(!locations.length)return;
 const bounds=new maplibregl.LngLatBounds();locations.forEach(item=>bounds.extend(item.location));
 if(locations.length===1){const camera={center:locations[0].location,zoom:13};animated?map.flyTo(camera):map.jumpTo(camera);}
 else map.fitBounds(bounds,{padding:mapViewportPadding('city'),maxZoom:13,duration:animated?500:0});
}
function fitCountry(country,animated=true){
 if(!map)return;const countryMap=country.country?.manifest?.map||{};
 const locations=countryLocations(country);if(!locations.length)return;
 const box=new maplibregl.LngLatBounds();locations.forEach(item=>box.extend(item.location));
 const overviewZoom=Math.max(countryMap.zoom||6,map.getMinZoom());
 if(locations.length===1){const camera={center:locations[0].location,zoom:overviewZoom};animated?map.flyTo(camera):map.jumpTo(camera);return;}
 map.fitBounds(box,{padding:mapViewportPadding('country'),maxZoom:overviewZoom,duration:animated?500:0});
}
function revealPositionedMap(canvas){
 let revealed=false;
 const reveal=()=>{if(revealed)return;revealed=true;canvas.classList.remove('map-positioning');};
 map?.once('render',()=>requestAnimationFrame(reveal));
 setTimeout(reveal,600);
}
function locate(status,prefix=''){
 const message=value=>{status.textContent=prefix?prefix+' · '+value:value;};
 status.hidden=false;
 if(!navigator.geolocation){message('GPS недоступен');return;}
 if(!window.isSecureContext){message('GPS работает только через HTTPS');return;}
 if(watchId!==null)return;
 message('Ищем местоположение…');
 watchId=navigator.geolocation.watchPosition(position=>{
  const {longitude,latitude,accuracy}=position.coords;
  if(!map)return;
  if(!geoMarker){const element=document.createElement('div');element.className='map-user-dot';geoMarker=new maplibregl.Marker({element}).setLngLat([longitude,latitude]).addTo(map);map.flyTo({center:[longitude,latitude],zoom:16});}
  else geoMarker.setLngLat([longitude,latitude]);
  message(`GPS · точность около ${Math.round(accuracy)} м`);
 },error=>{message('Не удалось определить геопозицию');console.warn(error);},{enableHighAccuracy:true,maximumAge:10000,timeout:20000});
}
async function showLive(container,attraction,openPoint,note,visiblePoints){
 const canvas=container.querySelector('.map-canvas');
 canvas.classList.add('map-positioning');
 try{
  await loadRuntime();if(currentContainer!==container)return;
  const local=await archiveAvailable(attraction.map.archive);if(currentContainer!==container)return;
  map=new maplibregl.Map({container:canvas,style:local?localStyle([attraction.map.archive]):ONLINE_STYLE,center:attraction.map.center,zoom:attraction.map.zoom||15,minZoom:9,maxZoom:20,maxBounds:attraction.map.navBounds,attributionControl:false});
  map.addControl(new maplibregl.NavigationControl({showCompass:false}),'bottom-right');
  map.addControl(new maplibregl.AttributionControl({compact:true,customAttribution:'© OpenStreetMap contributors · Protomaps'}),'bottom-left');
  map.on('load',()=>{if(!local)themeOnlineMap();drawMarkers(attraction,openPoint,visiblePoints);fitAttraction(attraction,false,visiblePoints);revealPositionedMap(canvas);note.textContent=attraction.map.qaNotice||(local?'Локальная PMTiles-карта. После установки пакета работает без интернета.':'Резервная онлайн-карта; скачайте пакет города для офлайна.')+' Геометки ориентировочные.';note.hidden=!attraction.map.qaNotice;});
  map.on('error',event=>console.warn('Atlas map',event.error));
 }catch(error){canvas.classList.remove('map-positioning');note.textContent='Интерактивная карта недоступна: '+error.message;}
}
function mount(container,attraction,openPoint,visiblePoints=attraction.points){
 unmount();if(!container||!hasAttractionMap(attraction))return false;currentContainer=container;
 container.innerHTML=`<section class="map-shell"><div class="map-canvas"></div><div class="map-toolbar"><div class="map-toolbar-actions"><button type="button" class="map-tool" data-map-fit aria-label="Показать все точки">${FIT_ICON}<span>Все точки</span></button><button type="button" class="map-tool" data-map-locate aria-label="Показать моё местоположение">${LOCATE_ICON}<span>Моё место</span></button></div></div><p class="map-note">Загружаем карту…</p></section>`;
 const note=container.querySelector('.map-note');
 container.querySelector('[data-map-fit]').addEventListener('click',()=>fitAttraction(attraction,true,visiblePoints));
 if(attraction.map.qaNotice){note.classList.add('map-qa-note');note.title=attraction.map.qaNotice;}
 container.querySelector('[data-map-locate]').addEventListener('click',()=>locate(note,attraction.map.qaNotice||''));
 showLive(container,attraction,openPoint,note,visiblePoints);
 return true;
}

async function showCity(container,city,openAttraction,note){
 const canvas=container.querySelector('.map-canvas');
 canvas.classList.add('map-positioning');
 try{
  await loadRuntime();if(currentContainer!==container)return;
  const cityMap=city.city?.map||{},local=await archiveAvailable(cityMap.archive);if(currentContainer!==container)return;
  const first=cityMap.center||cityLocations(city)[0]?.location||[31.2357,30.0444];
  map=new maplibregl.Map({container:canvas,style:local?localStyle([cityMap.archive]):ONLINE_STYLE,center:first,zoom:cityMap.zoom||11,minZoom:7,maxZoom:20,maxBounds:cityMap.navBounds,attributionControl:false});
  map.addControl(new maplibregl.NavigationControl({showCompass:false}),'bottom-right');
  map.addControl(new maplibregl.AttributionControl({compact:true,customAttribution:'© OpenStreetMap contributors · Protomaps'}),'bottom-left');
  map.on('load',()=>{if(!local)themeOnlineMap();drawCityMarkers(city,openAttraction);fitCity(city,false);revealPositionedMap(canvas);note.textContent=local?'Обзорная PMTiles-карта работает офлайн после установки пакета города.':'Резервная онлайн-карта; скачайте пакет города для офлайна.';note.hidden=true;});
  map.on('error',event=>console.warn('Atlas city map',event.error));
 }catch(error){canvas.classList.remove('map-positioning');note.textContent='Обзорная карта недоступна: '+error.message;}
}
function mountCity(container,city,openAttraction){
 unmount();if(!container||!city?.attractions?.length)return;currentContainer=container;
 container.innerHTML=`<section class="map-shell city-map-shell"><div class="map-canvas"></div><div class="map-toolbar"><div class="map-toolbar-actions"><button type="button" class="map-tool" data-map-fit aria-label="Показать все места">${FIT_ICON}<span>Все места</span></button><button type="button" class="map-tool" data-map-locate aria-label="Показать моё местоположение">${LOCATE_ICON}<span>Моё место</span></button></div></div><p class="map-note">Загружаем обзорную карту…</p></section>`;
 const note=container.querySelector('.map-note');
 container.querySelector('[data-map-fit]').addEventListener('click',()=>fitCity(city));
 container.querySelector('[data-map-locate]').addEventListener('click',()=>locate(note));
 showCity(container,city,openAttraction,note);
}

async function showCountry(container,country,handlers,note){
 const canvas=container.querySelector('.map-canvas');
 canvas.classList.add('map-positioning');
 try{
  await loadRuntime();if(currentContainer!==container)return;
  const countryMap=country.country?.manifest?.map||{},local=await archiveAvailable(countryMap.archive);if(currentContainer!==container)return;
  const first=countryMap.center||countryLocations(country)[0]?.location||[0,20];
  const minimum=local?countryCoverageZoom(countryMap,canvas,countryMap.minZoom||4):countryMap.minZoom||4;
  const navigationBounds=local?countryArchiveBounds(countryMap):countryMap.navBounds;
  map=new maplibregl.Map({container:canvas,style:local?localStyle([countryMap.archive]):ONLINE_STYLE,center:first,zoom:Math.max(countryMap.zoom||5,minimum),minZoom:minimum,maxZoom:Math.max(countryMap.maxZoom||7,minimum),maxBounds:navigationBounds,attributionControl:false});
  map.addControl(new maplibregl.NavigationControl({showCompass:false}),'bottom-right');
  map.addControl(new maplibregl.AttributionControl({compact:true,customAttribution:'© OpenStreetMap contributors · Protomaps'}),'bottom-left');
  map.on('load',()=>{
   if(!local)themeOnlineMap();
   constrainCountryCoverage(countryMap,canvas,local);drawCountryMarkers(country,handlers);fitCountry(country,false);revealPositionedMap(canvas);
   if(local){
    countryResizeHandler=()=>{
     if(countryResizeTimer!==null)clearTimeout(countryResizeTimer);
     countryResizeTimer=setTimeout(()=>{
      countryResizeTimer=null;if(currentContainer!==container||!map)return;
      constrainCountryCoverage(countryMap,canvas,true);fitCountry(country);
     },120);
    };
    window.addEventListener('resize',countryResizeHandler,{passive:true});
   }
   note.textContent=local?'Карта страны доступна офлайн вместе с приложением.':'Локальная карта страны недоступна; используется резервная онлайн-карта.';note.hidden=true;
  });
  map.on('error',event=>console.warn('Atlas country map',event.error));
 }catch(error){canvas.classList.remove('map-positioning');note.textContent='Карта страны недоступна: '+error.message;}
}
function mountCountry(container,country,handlers={}){
 unmount();if(!container||!country?.country?.manifest)return;currentContainer=container;
 container.innerHTML=`<section class="map-shell country-map-shell"><div class="map-canvas"></div><div class="map-toolbar"><div class="map-toolbar-actions"><button type="button" class="map-tool" data-map-fit aria-label="Показать всю страну">${FIT_ICON}<span>Вся страна</span></button><button type="button" class="map-tool" data-map-locate aria-label="Показать моё местоположение">${LOCATE_ICON}<span>Моё место</span></button></div></div><p class="map-note">Загружаем карту страны…</p></section>`;
 const note=container.querySelector('.map-note');
 container.querySelector('[data-map-fit]').addEventListener('click',()=>fitCountry(country));
 container.querySelector('[data-map-locate]').addEventListener('click',()=>locate(note));
 showCountry(container,country,handlers,note);
}

window.AtlasMap={mount,mountCity,mountCountry,hasAttractionMap,setActivePoint,unmount};
})();
