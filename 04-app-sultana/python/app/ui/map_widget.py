from __future__ import annotations

import json

from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class _MapBridge(QObject):
    location_selected = Signal(float, float)
    map_center_changed = Signal(float, float, float)

    @Slot(float, float)
    def select_launch_site(self, latitude: float, longitude: float) -> None:
        self.location_selected.emit(latitude, longitude)

    @Slot(float, float, float)
    def update_map_center(self, latitude: float, longitude: float, zoom: float) -> None:
        self.map_center_changed.emit(latitude, longitude, zoom)


class MapWidget(QWidget):
    """Interactive MapLibre/OpenStreetMap map with launch, landing, and flight path."""

    location_selected = Signal(float, float)
    map_center_changed = Signal(float, float, float)
    _VARIANT_KEYS = frozenset({"with_canards", "without_canards"})

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._web = None
        self._ready = False
        self._launch: tuple[float, float, str] | None = None
        self._flights: dict[
            str, tuple[list[list[float]], list[float] | None, str]
        ] = {}
        self._visible = {key: True for key in self._VARIANT_KEYS}
        self._dispersions: dict[
            str,
            tuple[
                float,
                float,
                tuple[float, float],
                tuple[float, float, float],
                str,
            ],
        ] = {}
        try:
            from PySide6.QtWebChannel import QWebChannel
            from PySide6.QtWebEngineCore import QWebEngineSettings
            from PySide6.QtWebEngineWidgets import QWebEngineView

            self._web = QWebEngineView(self)
            self._web.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
            self._bridge = _MapBridge(self)
            self._bridge.location_selected.connect(self.location_selected)
            self._bridge.map_center_changed.connect(self.map_center_changed)
            channel = QWebChannel(self._web.page())
            channel.registerObject("bridge", self._bridge)
            self._web.page().setWebChannel(channel)
            self._web.loadFinished.connect(self._on_loaded)
            self._web.setHtml(self._html(), QUrl("https://sultana.local/"))
            layout.addWidget(self._web)
        except ImportError:
            self._fallback = QLabel("Mapa no disponible. Instale PySide6-WebEngine para usar el mapa interactivo.")
            self._fallback.setWordWrap(True)
            layout.addWidget(self._fallback)

    @staticmethod
    def _html() -> str:
        return """
<!doctype html><html><head><meta charset='utf-8'>
<link href='https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css' rel='stylesheet'>
<script src='qrc:///qtwebchannel/qwebchannel.js'></script>
<script src='https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js'></script>
<style>html,body,#map{width:100%;height:100%;margin:0;background:#172033}.maplibregl-ctrl-attrib{font-size:10px}#variant-legend{position:absolute;z-index:3;left:10px;top:10px;padding:8px 10px;border-radius:5px;background:rgba(23,21,19,.9);color:#fff8f1;font:12px 'Segoe UI',sans-serif;box-shadow:0 1px 4px #000}#variant-legend label{display:block;margin:3px 0;cursor:pointer}#variant-legend input{vertical-align:middle;margin-right:6px}#dispersion-legend{display:none;position:absolute;z-index:2;left:10px;bottom:24px;max-width:310px;padding:8px 10px;border-radius:5px;background:rgba(23,21,19,.88);color:#fff8f1;font:12px 'Segoe UI',sans-serif;box-shadow:0 1px 4px #000}#dispersion-panel{display:none;position:absolute;z-index:4;right:10px;bottom:24px;max-height:calc(100% - 130px);max-width:min(310px,42%);overflow-y:auto;flex-direction:column;gap:8px;pointer-events:none}.dispersion-popup{width:270px;max-width:100%;color:#1d2939;background:#fff;border-radius:6px;font:12px 'Segoe UI',sans-serif;box-shadow:0 2px 8px rgba(0,0,0,.38);pointer-events:auto}.dispersion-popup__header{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:7px 9px;background:#f7f9fc;border-radius:6px 6px 0 0}.dispersion-popup__title{font-weight:700}.dispersion-popup__toggle{min-width:25px;height:24px;border:0;border-radius:4px;background:#e4e9f1;color:#173457;cursor:pointer;font-size:16px;font-weight:700;line-height:20px}.dispersion-popup__body{padding:8px 9px;line-height:1.42;white-space:pre-line}.dispersion-popup.is-minimized{width:auto;align-self:flex-end}.dispersion-popup.is-minimized .dispersion-popup__header{border-radius:6px}.dispersion-popup.is-minimized .dispersion-popup__body{display:none}</style>
</head><body><div id='map'><div id='variant-legend'></div><div id='dispersion-legend'></div><div id='dispersion-panel'></div></div><script>
let bridge=null, launchMarker=null, landingMarker=null, parachuteMarker=null, dispersionMarker=null, dispersionPopup=null;
const map = new maplibregl.Map({container:'map', center:[-100.311,25.681], zoom:17,
  style:{version:8, sources:{osm:{type:'raster',tiles:['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],tileSize:256,attribution:'© OpenStreetMap contributors'}},
         layers:[{id:'osm',type:'raster',source:'osm',minzoom:0,maxzoom:19}]}});
map.addControl(new maplibregl.NavigationControl(), 'top-right');
new QWebChannel(qt.webChannelTransport, c => { bridge=c.objects.bridge; });
map.on('click', e => { if (bridge) bridge.select_launch_site(e.lngLat.lat, e.lngLat.lng); });
map.on('moveend', () => { const c=map.getCenter(); if (bridge) bridge.update_map_center(c.lat, c.lng, map.getZoom()); });
function marker(color, point, current) { if (current) current.remove(); return new maplibregl.Marker({color}).setLngLat(point).addTo(map); }
function dispersionPopupContent(titleText, label) {
  const card=document.createElement('div'); card.className='dispersion-popup';
  const header=document.createElement('div'); header.className='dispersion-popup__header';
  const title=document.createElement('span'); title.className='dispersion-popup__title'; title.textContent=titleText;
  const toggle=document.createElement('button'); toggle.className='dispersion-popup__toggle'; toggle.type='button'; toggle.textContent='−'; toggle.title='Minimizar tarjeta'; toggle.setAttribute('aria-label','Minimizar tarjeta');
  const body=document.createElement('div'); body.className='dispersion-popup__body'; body.textContent=label;
  toggle.onclick=() => { const minimized=card.classList.toggle('is-minimized'); toggle.textContent=minimized?'+':'−'; toggle.title=minimized?'Ampliar tarjeta':'Minimizar tarjeta'; toggle.setAttribute('aria-label',toggle.title); };
  header.append(title,toggle); card.append(header,body); return card;
}
function renderDispersionCard(key, title, label) {
  const panel=document.getElementById('dispersion-panel'), id='dispersion-card-'+key;
  const previous=document.getElementById(id), card=dispersionPopupContent(title,label); card.id=id;
  if(previous) previous.replaceWith(card); else panel.append(card);
  panel.style.display='flex';
}
function removeDispersionCard(key) {
  const card=document.getElementById('dispersion-card-'+key); if(card) card.remove();
  const panel=document.getElementById('dispersion-panel'); if(!panel.children.length) panel.style.display='none';
}
window.setLaunchSite = (lon,lat,name) => { launchMarker=marker('#00c7ff',[lon,lat],launchMarker); launchMarker.setPopup(new maplibregl.Popup().setText('Despegue: '+name)); map.flyTo({center:[lon,lat],zoom:17}); };
window.setFlight = (points, chutePoint) => {
  if (!points || !points.length) return;
  landingMarker=marker('#ff5c5c',points[points.length-1],landingMarker);
  landingMarker.setPopup(new maplibregl.Popup().setText('Aterrizaje simulado'));
  if (chutePoint) { parachuteMarker=marker('#ffae00',chutePoint,parachuteMarker); parachuteMarker.setPopup(new maplibregl.Popup().setText('Apertura de paracaidas')); }
  else if (parachuteMarker) { parachuteMarker.remove(); parachuteMarker=null; }
  const feature={type:'Feature',geometry:{type:'LineString',coordinates:points}};
  if(map.getSource('flight')) map.getSource('flight').setData(feature);
  else { map.addSource('flight',{type:'geojson',data:feature}); map.addLayer({id:'flight-line',type:'line',source:'flight',paint:{'line-color':'#ffbf4d','line-width':4}}); }
  const bounds=points.reduce((b,p)=>b.extend(p),new maplibregl.LngLatBounds(points[0],points[0])); map.fitBounds(bounds,{padding:40,maxZoom:14});
};
window.setDispersion = (originLat, originLon, centerEnu, ellipse, label) => {
  const earthRadius=6378137, radians=Math.PI/180, heading=ellipse[2]*radians, major=ellipse[0], minor=ellipse[1];
  const toLngLat=(east,north)=>[originLon + east/(earthRadius*Math.max(0.01,Math.cos(originLat*radians)))/radians, originLat + north/earthRadius/radians];
  const coordinates=[];
  for(let index=0; index<=72; index++) { const theta=index/72*2*Math.PI; const east=centerEnu[0]+major*Math.cos(theta)*Math.cos(heading)-minor*Math.sin(theta)*Math.sin(heading); const north=centerEnu[1]+major*Math.cos(theta)*Math.sin(heading)+minor*Math.sin(theta)*Math.cos(heading); coordinates.push(toLngLat(east,north)); }
  const feature={type:'Feature',geometry:{type:'Polygon',coordinates:[coordinates]}};
  if(map.getSource('dispersion')) map.getSource('dispersion').setData(feature);
  else { map.addSource('dispersion',{type:'geojson',data:feature}); map.addLayer({id:'dispersion-fill',type:'fill',source:'dispersion',paint:{'fill-color':'#9b5de5','fill-opacity':0.18}}); map.addLayer({id:'dispersion-outline',type:'line',source:'dispersion',paint:{'line-color':'#c77dff','line-width':3,'line-dasharray':[2,1]}}); }
  const center=toLngLat(centerEnu[0],centerEnu[1]); dispersionMarker=marker('#9b5de5',center,dispersionMarker); dispersionMarker.setPopup(new maplibregl.Popup().setText('Centro estimado de dispersión'));
  renderDispersionCard('single','Análisis de dispersión',label);
  const legend=document.getElementById('dispersion-legend'); legend.textContent='El área sombreada contiene aproximadamente 95% de las corridas simuladas.'; legend.style.display='block';
  const bounds=coordinates.reduce((b,p)=>b.extend(p),new maplibregl.LngLatBounds(coordinates[0],coordinates[0])); map.fitBounds(bounds,{padding:55,maxZoom:14});
};
window.clearDispersion = () => {
  if(dispersionMarker) { dispersionMarker.remove(); dispersionMarker=null; }
  if(dispersionPopup) { dispersionPopup.remove(); dispersionPopup=null; } removeDispersionCard('single');
  document.getElementById('dispersion-legend').style.display='none';
  for(const layer of ['dispersion-outline','dispersion-fill']) if(map.getLayer(layer)) map.removeLayer(layer);
  if(map.getSource('dispersion')) map.removeSource('dispersion');
};
const variants = {
  with_canards: {color:'#e87924', fill:'#e87924', label:'Con canards', flight:'flight-with_canards', dispersion:'dispersion-with_canards'},
  without_canards: {color:'#2684ff', fill:'#2684ff', label:'Sin canards', flight:'flight-without_canards', dispersion:'dispersion-without_canards'}
};
const flightMarkers = {}, dispersionMarkers = {};
const flightCoordinates = {}, variantVisibility = {with_canards:true, without_canards:true};
function requireVariant(key) { if(!variants[key]) throw new Error('Variante desconocida: '+key); return variants[key]; }
function markerVisible(current, visible) { if(current && current.getElement()) current.getElement().style.display=visible?'':'none'; }
function fitVisibleFlights() {
  const points=[]; Object.keys(flightCoordinates).forEach(key => { if(variantVisibility[key]) points.push(...flightCoordinates[key]); });
  if(!points.length) return;
  const bounds=points.reduce((b,p)=>b.extend(p),new maplibregl.LngLatBounds(points[0],points[0]));
  map.fitBounds(bounds,{padding:48,maxZoom:14});
}
function setLayerVisible(id, visible) { if(map.getLayer(id)) map.setLayoutProperty(id,'visibility',visible?'visible':'none'); }
function setupVariantLegend() {
  const legend=document.getElementById('variant-legend'); legend.replaceChildren();
  Object.keys(variants).forEach(key => {
    const row=document.createElement('label'); const box=document.createElement('input'); box.type='checkbox'; box.checked=true;
    const swatch=document.createElement('span'); swatch.textContent='● '; swatch.style.color=variants[key].color;
    const text=document.createTextNode(variants[key].label); box.onchange=()=>window.setVariantVisible(key,box.checked);
    row.append(box,swatch,text); legend.append(row); variants[key].checkbox=box;
  });
}
setupVariantLegend();
window.setVariantFlight = (key, points, chutePoint, label) => {
  const meta=requireVariant(key); if(!points || !points.length) return; flightCoordinates[key]=points;
  const sourceId=meta.flight, layerId=sourceId+'-line';
  const feature={type:'Feature',geometry:{type:'LineString',coordinates:points}};
  if(map.getSource(sourceId)) map.getSource(sourceId).setData(feature);
  else { map.addSource(sourceId,{type:'geojson',data:feature}); map.addLayer({id:layerId,type:'line',source:sourceId,paint:{'line-color':meta.color,'line-width':4}}); }
  const current=flightMarkers[key]||{};
  current.landing=marker(meta.color,points[points.length-1],current.landing); current.landing.setPopup(new maplibregl.Popup().setText('Aterrizaje · '+(label||meta.label)));
  if(chutePoint) { current.parachute=marker('#ffae00',chutePoint,current.parachute); current.parachute.setPopup(new maplibregl.Popup().setText('Apertura de paracaídas · '+(label||meta.label))); }
  else if(current.parachute) { current.parachute.remove(); current.parachute=null; }
  flightMarkers[key]=current; window.setVariantVisible(key,variantVisibility[key]); fitVisibleFlights();
};
window.setVariantVisible = (key, visible) => {
  const meta=requireVariant(key); variantVisibility[key]=!!visible;
  setLayerVisible(meta.flight+'-line',visible); setLayerVisible(meta.dispersion+'-fill',visible); setLayerVisible(meta.dispersion+'-outline',visible);
  const fm=flightMarkers[key]||{}; markerVisible(fm.landing,visible); markerVisible(fm.parachute,visible); markerVisible(dispersionMarkers[key],visible);
  const card=document.getElementById('dispersion-card-'+key); if(card) card.style.display=visible?'':'none';
  if(meta.checkbox) meta.checkbox.checked=!!visible; fitVisibleFlights();
};
window.clearVariantFlights = () => {
  Object.keys(variants).forEach(key => { const meta=variants[key], current=flightMarkers[key]||{}; if(current.landing) current.landing.remove(); if(current.parachute) current.parachute.remove(); delete flightMarkers[key]; delete flightCoordinates[key]; const layer=meta.flight+'-line'; if(map.getLayer(layer)) map.removeLayer(layer); if(map.getSource(meta.flight)) map.removeSource(meta.flight); });
};
window.setVariantDispersion = (key, originLat, originLon, centerEnu, ellipse, label) => {
  const meta=requireVariant(key), earthRadius=6378137, radians=Math.PI/180, heading=ellipse[2]*radians, major=ellipse[0], minor=ellipse[1];
  const toLngLat=(east,north)=>[originLon + east/(earthRadius*Math.max(0.01,Math.cos(originLat*radians)))/radians, originLat + north/earthRadius/radians];
  const coordinates=[]; for(let index=0;index<=72;index++){const theta=index/72*2*Math.PI;const east=centerEnu[0]+major*Math.cos(theta)*Math.cos(heading)-minor*Math.sin(theta)*Math.sin(heading);const north=centerEnu[1]+major*Math.cos(theta)*Math.sin(heading)+minor*Math.sin(theta)*Math.cos(heading);coordinates.push(toLngLat(east,north));}
  const feature={type:'Feature',geometry:{type:'Polygon',coordinates:[coordinates]}}, sourceId=meta.dispersion;
  if(map.getSource(sourceId)) map.getSource(sourceId).setData(feature); else {map.addSource(sourceId,{type:'geojson',data:feature});map.addLayer({id:sourceId+'-fill',type:'fill',source:sourceId,paint:{'fill-color':meta.fill,'fill-opacity':0.16}});map.addLayer({id:sourceId+'-outline',type:'line',source:sourceId,paint:{'line-color':meta.color,'line-width':3,'line-dasharray':[2,1]}});}
  const center=toLngLat(centerEnu[0],centerEnu[1]); dispersionMarkers[key]=marker(meta.color,center,dispersionMarkers[key]); dispersionMarkers[key].setPopup(new maplibregl.Popup().setText('Centro de dispersión · '+meta.label));
  renderDispersionCard(key,'Análisis · '+meta.label,label);
  document.getElementById('dispersion-legend').textContent='Las áreas sombreadas contienen aproximadamente 95% de las corridas simuladas.'; document.getElementById('dispersion-legend').style.display='block'; window.setVariantVisible(key,variantVisibility[key]);
};
window.clearVariantDispersion = key => {
  const keys=key===null?Object.keys(variants):[key]; keys.forEach(currentKey=>{const meta=requireVariant(currentKey);if(dispersionMarkers[currentKey]){dispersionMarkers[currentKey].remove();delete dispersionMarkers[currentKey];}removeDispersionCard(currentKey);for(const suffix of ['-outline','-fill'])if(map.getLayer(meta.dispersion+suffix))map.removeLayer(meta.dispersion+suffix);if(map.getSource(meta.dispersion))map.removeSource(meta.dispersion);});
  if(Object.keys(dispersionMarkers).length===0) document.getElementById('dispersion-legend').style.display='none';
};
</script></body></html>"""

    def _on_loaded(self, ok: bool) -> None:
        self._ready = ok
        if ok and self._launch:
            self.set_launch_site(*self._launch)
        if ok:
            for key, flight in self._flights.items():
                self.set_variant_flight(key, *flight)
            for key, visible in self._visible.items():
                self.set_variant_visible(key, visible)
            for key, dispersion in self._dispersions.items():
                self.set_variant_dispersion(key, *dispersion)

    def _javascript(self, expression: str) -> None:
        if self._web and self._ready:
            self._web.page().runJavaScript(expression)

    def set_launch_site(self, latitude: float, longitude: float, name: str = "sitio seleccionado") -> None:
        self._launch = (latitude, longitude, name)
        self._javascript(f"window.setLaunchSite({longitude:.8f}, {latitude:.8f}, {json.dumps(name)});")

    def set_flight_path(self, coordinates_lon_lat: list[list[float]], parachute_point_lon_lat: list[float] | None = None) -> None:
        self.set_variant_flight(
            "with_canards",
            coordinates_lon_lat,
            parachute_point_lon_lat,
            "Con canards",
        )

    @classmethod
    def _validate_variant_key(cls, key: str) -> None:
        if key not in cls._VARIANT_KEYS:
            raise ValueError(f"Variante desconocida: {key}")

    def set_variant_flight(
        self,
        key: str,
        coordinates_lon_lat: list[list[float]],
        parachute_point_lon_lat: list[float] | None,
        label: str,
    ) -> None:
        self._validate_variant_key(key)
        self._flights[key] = (
            coordinates_lon_lat,
            parachute_point_lon_lat,
            label,
        )
        self._javascript(
            "window.setVariantFlight("
            f"{json.dumps(key)}, {json.dumps(coordinates_lon_lat)}, "
            f"{json.dumps(parachute_point_lon_lat)}, {json.dumps(label)});"
        )

    def set_variant_visible(self, key: str, visible: bool) -> None:
        self._validate_variant_key(key)
        self._visible[key] = bool(visible)
        self._javascript(
            f"window.setVariantVisible({json.dumps(key)}, "
            f"{str(bool(visible)).lower()});"
        )

    def clear_variant_flights(self) -> None:
        self._flights.clear()
        self._javascript("window.clearVariantFlights();")

    def set_dispersion(
        self, origin_latitude: float, origin_longitude: float, center_enu_m: tuple[float, float],
        ellipse_95_m: tuple[float, float, float], label: str,
    ) -> None:
        self.set_variant_dispersion(
            "with_canards",
            origin_latitude,
            origin_longitude,
            center_enu_m,
            ellipse_95_m,
            label,
        )

    def set_variant_dispersion(
        self,
        key: str,
        origin_latitude: float,
        origin_longitude: float,
        center_enu_m: tuple[float, float],
        ellipse_95_m: tuple[float, float, float],
        label: str,
    ) -> None:
        self._validate_variant_key(key)
        self._dispersions[key] = (
            origin_latitude,
            origin_longitude,
            center_enu_m,
            ellipse_95_m,
            label,
        )
        self._javascript(
            "window.setVariantDispersion("
            f"{json.dumps(key)}, {origin_latitude:.8f}, {origin_longitude:.8f}, "
            f"{json.dumps(center_enu_m)}, {json.dumps(ellipse_95_m)}, "
            f"{json.dumps(label)});"
        )

    def clear_dispersion(self) -> None:
        self.clear_variant_dispersion()

    def clear_variant_dispersion(self, key: str | None = None) -> None:
        if key is None:
            self._dispersions.clear()
            self._javascript("window.clearVariantDispersion(null);")
            return
        self._validate_variant_key(key)
        self._dispersions.pop(key, None)
        self._javascript(
            f"window.clearVariantDispersion({json.dumps(key)});"
        )
