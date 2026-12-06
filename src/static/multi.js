const map = L.map('map', {zoomControl:false, worldCopyJump:true}).setView([22, 12], 2);
L.control.zoom({position:'bottomright'}).addTo(map);
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {maxZoom:19, attribution:'© OpenStreetMap contributors'}).addTo(map);
const markers = new Map();
let devices = [];
let selected = new Set();
let targetMarker;
let activeMode = 'physical';
const palette = ['#42e0b2','#74aaff','#f5be69','#e7a0c2','#bc9cff','#ff8d73'];

function toast(message, error=false) {
  const el = document.getElementById('toast');
  el.textContent = message;
  el.className = 'toast' + (error ? ' error' : '');
  el.style.display = 'block';
  clearTimeout(window.toastTimer);
  window.toastTimer = setTimeout(() => el.style.display = 'none', 3500);
}
function safe(text) {
  return String(text ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function normalizeLongitude(longitude) {
  return ((longitude + 180) % 360 + 360) % 360 - 180;
}
function readTargetCoordinates() {
  const latitude = Number(document.getElementById('latitude').value);
  const longitude = Number(document.getElementById('longitude').value);
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) {
    throw new Error('Enter valid numeric coordinates');
  }
  if (latitude < -90 || latitude > 90) {
    throw new Error(`Latitude ${latitude} is outside -90 to 90`);
  }
  if (longitude < -180 || longitude > 180) {
    throw new Error(`Longitude ${longitude} is outside -180 to 180`);
  }
  return {latitude, longitude};
}
function updateModeChrome() {
  const physical = activeMode === 'physical';
  document.getElementById('mode-chip').innerHTML = `<i class="dot"></i> ${physical ? 'PHYSICAL MODE' : 'MOCK PREVIEW'}`;
  document.getElementById('mode-chip').classList.toggle('mock', !physical);
  document.getElementById('refresh').innerHTML = physical ? '↻ &nbsp;Discover iPhones' : '↻ &nbsp;Refresh preview';
  document.getElementById('banner-icon').textContent = physical ? 'ℹ' : '⚠';
  document.getElementById('banner-title').textContent = physical ? 'Physical iPhone testing' : 'Demo inventory only';
  document.getElementById('banner-text').textContent = physical
    ? 'Connect trusted iPhones by USB or Wi-Fi. Tests use Apple developer location services on iOS 17+; each device has an isolated worker.'
    : 'Sample devices only. Mock preview does not connect to or change any physical iPhone.';
  document.getElementById('banner-right').textContent = physical ? 'Developer Mode required' : 'Mock data';
  document.querySelectorAll('.mode-tab').forEach(button => button.classList.toggle('active', button.dataset.mode === activeMode));
  document.getElementById('footer-note').textContent = physical
    ? 'Simulated Core Location is for authorized testing; some apps may detect or ignore it.'
    : 'Mock workspace only · no physical-device operations';
}
function updateStats() {
  document.getElementById('online-count').textContent = devices.filter(d => d.connection_status === 'connected').length;
  document.getElementById('active-count').textContent = devices.filter(d => ['running','starting'].includes(d.simulation_status)).length;
  document.getElementById('transport-count').textContent = `${devices.filter(d => d.connection_status === 'connected' && d.transport === 'USB').length} / ${devices.filter(d => d.connection_status === 'connected' && (d.transport === 'Network' || d.transport === 'Wi-Fi')).length}`;
  document.getElementById('error-count').textContent = devices.filter(d => d.error || d.connection_status !== 'connected').length;
  document.getElementById('device-total').textContent = `(${devices.length})`;
  document.getElementById('selection-label').textContent = selected.size ? `${selected.size} selected` : 'No devices selected';
}
function markerIcon(index) {
  const color = palette[index % palette.length];
  return L.divIcon({className:'', html:`<div style="width:28px;height:28px;border:2px solid #06120f;border-radius:50% 50% 50% 3px;transform:rotate(-45deg);background:${color};box-shadow:0 3px 16px #0009"><div style="transform:rotate(45deg);color:#06120f;text-align:center;font-size:12px;line-height:24px;font-weight:800">${index+1}</div></div>`, iconSize:[28,28], iconAnchor:[14,26]});
}
function render() {
  const list = document.getElementById('device-list');
  if (!devices.length) {
    list.innerHTML = activeMode === 'physical'
      ? '<div class="empty">No physical iPhones discovered.<br><br>For USB, connect and unlock the iPhone, then accept <b>Trust This Computer</b>. For Wi-Fi on Windows, pair by USB first, then enable <b>Show this iPhone when on Wi-Fi</b> in classic iTunes and keep both devices on the same network. Wi-Fi alone does not pair the iPhone.</div>'
      : '<div class="empty">Mock inventory is empty.</div>';
  } else {
    list.innerHTML = devices.map((d,i) => {
      const chosen = selected.has(d.udid);
      const status = d.simulation_status || 'stopped';
      const statusLabel = status === 'running' ? 'RUNNING' : status === 'starting' ? 'STARTING' : status === 'error' ? 'ERROR' : status === 'stopping' ? 'STOPPING' : 'IDLE';
      const coords = Number.isFinite(Number(d.latitude)) && d.latitude !== null && d.longitude !== null
        ? `${Number(d.latitude).toFixed(5)}, ${Number(d.longitude).toFixed(5)}` : 'Not set';
      const isRunning = ['running','starting','stopping','error'].includes(status);
      const idLabel = activeMode === 'physical' ? `${safe(d.udid).slice(0,8)}…${safe(d.udid).slice(-6)}` : safe(d.udid);
      return `<div class="device-card ${chosen?'selected':''}" data-id="${safe(d.udid)}">
        <div class="device-top"><input class="check" type="checkbox" ${chosen?'checked':''} aria-label="Select ${safe(d.name)}"><div class="device-avatar">▣</div><div class="device-info"><div class="device-name">${safe(d.name)}</div><div class="device-meta">${safe(d.model)} · iOS ${safe(d.ios_version)} · <span style="color:${d.transport==='USB'?'#8bc8ec':'#b99be9'}">${safe(d.transport)}</span></div></div><span class="status-chip ${status}"><i class="dot" style="width:6px;height:6px;background:${status==='running'?'var(--mint)':status==='error'?'var(--red)':'#718092'};box-shadow:none"></i>${statusLabel}</span></div>
        <div class="device-details"><div><div class="detail-label">Test target</div><div class="detail-value">${safe(d.location_label || 'No test target')}</div></div><div><div class="detail-label">Coordinates</div><div class="detail-value">${coords}</div></div><div><div class="detail-label">Connection / pairing</div><div class="detail-value">${safe(d.connection_status)} · ${safe(d.pairing_status || 'unknown')}</div></div><div><div class="detail-label">UDID</div><div class="detail-value">${idLabel}</div></div>${d.error?`<div class="device-error">${safe(d.error)}</div>`:''}</div>
        <div class="device-actions"><button class="button small ${isRunning?'danger':'primary'} device-action" data-action="${isRunning?'stop':'start'}">${isRunning?'Stop & restore':'Start test'}</button><button class="button small device-action" data-action="focus" ${d.latitude===null?'disabled':''}>Focus</button></div>
      </div>`;
    }).join('');
  }
  devices.forEach((d,i) => {
    const hasPoint = d.latitude !== null && d.longitude !== null && Number.isFinite(Number(d.latitude)) && Number.isFinite(Number(d.longitude));
    let marker = markers.get(d.udid);
    if (hasPoint) {
      if (!marker) {
        marker = L.marker([d.latitude,d.longitude], {icon:markerIcon(i)}).addTo(map);
        markers.set(d.udid, marker);
      } else marker.setLatLng([d.latitude,d.longitude]);
      marker.bindPopup(`<b>${safe(d.name)}</b><br>${safe(d.location_label || 'Test target')}<br><small>${Number(d.latitude).toFixed(5)}, ${Number(d.longitude).toFixed(5)} · ${activeMode.toUpperCase()}</small>`);
    } else if (marker) { map.removeLayer(marker); markers.delete(d.udid); }
  });
  for (const [id,marker] of markers) if (!devices.some(d => d.udid === id)) { map.removeLayer(marker); markers.delete(id); }
  updateStats();
}
async function load() {
  const endpoint = activeMode === 'physical' ? '/api/physical/devices' : '/api/mock/devices';
  try {
    const response = await fetch(endpoint);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Could not refresh devices');
    devices = data.devices || [];
    selected = new Set([...selected].filter(id => devices.some(d => d.udid === id)));
    render();
  } catch (error) { toast(error.message, true); }
}
function endpointFor(action,id) { return `/api/${activeMode}/devices/${encodeURIComponent(id)}/${action}`; }
async function session(id,action,refresh=true) {
  try {
    const response = await fetch(endpointFor('session',id), {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Device action failed');
    if (refresh) {
      await load();
      if (action === 'start' && activeMode === 'physical') setTimeout(load, 2400);
    }
    return {id,ok:true};
  } catch (error) { return {id,ok:false,error:error.message}; }
}
async function setPoint(id, coordinates) {
  const label = document.getElementById('label').value;
  const response = await fetch(endpointFor('location',id), {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...coordinates,label})});
  const data = await response.json();
  if (!response.ok) throw new Error(`${devices.find(d=>d.udid===id)?.name || id}: ${data.error || 'Could not set target'}`);
  return {id,ok:true};
}

document.getElementById('device-list').addEventListener('change', event => {
  if (!event.target.matches('.check')) return;
  const id = event.target.closest('.device-card').dataset.id;
  event.target.checked ? selected.add(id) : selected.delete(id);
  render();
});
document.getElementById('device-list').addEventListener('click', async event => {
  const button = event.target.closest('.device-action');
  if (!button) return;
  const id = button.closest('.device-card').dataset.id;
  if (button.dataset.action === 'focus') {
    const device = devices.find(item => item.udid === id);
    if (device && device.latitude !== null) { map.setView([device.latitude,device.longitude],8); markers.get(id)?.openPopup(); }
    return;
  }
  const result = await session(id,button.dataset.action);
  if (!result.ok) toast(result.error,true);
});
document.getElementById('apply-target').onclick = async () => {
  if (!selected.size) { toast('Select one or more devices first',true); return; }
  let coordinates;
  try { coordinates = readTargetCoordinates(); }
  catch (error) { toast(error.message,true); return; }
  const results = await Promise.all([...selected].map(id => setPoint(id,coordinates).catch(error => ({ok:false,error:error.message}))));
  const successes = results.filter(result => result.ok).length;
  const failures = results.filter(result => !result.ok);
  const {latitude,longitude} = coordinates;
  if (targetMarker) targetMarker.setLatLng([latitude,longitude]);
  else targetMarker = L.circleMarker([latitude,longitude],{radius:8,color:'#6daaff',fillColor:'#6daaff',fillOpacity:.8,weight:2}).addTo(map);
  targetMarker.bindPopup(`${safe(document.getElementById('label').value)} · target`);
  await load();
  toast(failures.length ? `${successes} updated; ${failures.length} failed: ${failures[0].error}` : `Target assigned independently to ${successes} device${successes===1?'':'s'}`, failures.length>0);
};
map.on('click', event => {
  const latitude = event.latlng.lat;
  const longitude = normalizeLongitude(event.latlng.lng);
  const point = L.latLng(latitude,longitude);
  document.getElementById('latitude').value = latitude.toFixed(6);
  document.getElementById('longitude').value = longitude.toFixed(6);
  document.getElementById('label').value = 'Map selection';
  if (targetMarker) targetMarker.setLatLng(point);
  else targetMarker = L.circleMarker(point,{radius:8,color:'#6daaff',fillColor:'#6daaff',fillOpacity:.8,weight:2}).addTo(map);
});
document.getElementById('refresh').onclick = load;
document.getElementById('select-all').onclick = () => { selected = new Set(devices.map(d=>d.udid)); render(); };
document.getElementById('clear-selection').onclick = () => { selected.clear(); render(); };
async function runSelected(action) {
  if (!selected.size) { toast('Select one or more devices first',true); return; }
  const results = await Promise.all([...selected].map(id => session(id,action,false)));
  await load();
  if (action === 'start' && activeMode === 'physical') setTimeout(load, 2400);
  const failures = results.filter(result => !result.ok);
  const succeeded = results.length - failures.length;
  toast(failures.length ? `${succeeded} completed; ${failures.length} failed: ${failures[0].error}` : `${action==='start'?'Started':'Stopped'} ${succeeded} independent session${succeeded===1?'':'s'}`, failures.length>0);
}
document.getElementById('start-selected').onclick = () => runSelected('start');
document.getElementById('stop-selected').onclick = () => runSelected('stop');
document.getElementById('fit-devices').onclick = () => {
  const points = devices.filter(d=>d.latitude!==null&&d.longitude!==null).map(d=>[d.latitude,d.longitude]);
  if (points.length) map.fitBounds(points,{padding:[45,45],maxZoom:5});
};
document.querySelectorAll('.mode-tab').forEach(button => button.onclick = async () => {
  if (activeMode === button.dataset.mode) return;
  activeMode = button.dataset.mode;
  selected.clear();
  updateModeChrome();
  await load();
});
updateModeChrome();
load();
