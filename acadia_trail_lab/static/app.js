'use strict';

// Deliberately buildless: the learner edits C++/Python, not a frontend toolchain.
const $ = (id) => document.getElementById(id);
const FEEDBACK_SUBJECT = 'Fieldwork feedback from Barnabas';
const state = {
  data: null, lesson: null, language: 'cpp', trail: null, view: 'learn',
  work: new Map(), map: null, base: null, selected: null, features: null,
  job: null, saving: Promise.resolve(), prefSaving: Promise.resolve(), saveTimer: null, hintLevel: 0,
  lastResult: null, chatBusy: false, weatherRequest: 0, change: 0, recommendations: null, transition: false,
};
const key = (lesson = state.lesson?.id, language = state.language) => `${lesson}:${language}`;
const work = () => state.work.get(key()) || {};
const element = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};
const escapeHTML = (s) => s.replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const storage = {
  get(k) { try { return JSON.parse(localStorage.getItem(`fieldwork:${k}`)); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(`fieldwork:${k}`, JSON.stringify(v)); } catch { /* Server remains primary. */ } },
};
let toastTimer;
function markTooltip(node, text) {
  node.dataset.tooltip = text;
  const describedBy = new Set((node.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean));
  describedBy.add('uiTooltip');
  node.setAttribute('aria-describedby', [...describedBy].join(' '));
  return node;
}
function installTooltips() {
  const tooltip = $('uiTooltip');
  document.querySelectorAll('[data-tooltip]').forEach(node => markTooltip(node, node.dataset.tooltip));
  let active = null;
  const show = node => {
    if (!node?.dataset.tooltip) return;
    active = node;
    tooltip.textContent = node.dataset.tooltip;
    tooltip.hidden = false;
    const rect = node.getBoundingClientRect();
    const box = tooltip.getBoundingClientRect();
    const left = Math.max(10, Math.min(innerWidth - box.width - 10, rect.left + (rect.width - box.width) / 2));
    let top = rect.bottom + 8;
    if (top + box.height > innerHeight - 10) top = rect.top - box.height - 8;
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${Math.max(10, top)}px`;
  };
  const hide = node => {
    if (node && active !== node) return;
    active = null;
    tooltip.hidden = true;
  };
  document.addEventListener('pointerover', event => show(event.target.closest?.('[data-tooltip]')));
  document.addEventListener('pointerout', event => {
    const node = event.target.closest?.('[data-tooltip]');
    if (node && !node.contains(event.relatedTarget) && document.activeElement !== node) hide(node);
  });
  document.addEventListener('focusin', event => show(event.target.closest?.('[data-tooltip]')));
  document.addEventListener('focusout', event => {
    const node = event.target.closest?.('[data-tooltip]');
    if (node && !node.contains(event.relatedTarget) && !node.matches(':hover')) hide(node);
  });
  document.addEventListener('keydown', event => { if (event.key === 'Escape') hide(); });
  window.addEventListener('scroll', () => hide(), true);
  window.addEventListener('resize', () => hide());
}
function toast(text) {
  $('toast').textContent = text;
  $('toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 5500);
}

async function api(path, body, method = body === undefined ? 'GET' : 'POST') {
  const response = await fetch(path, {
    method, headers: body === undefined ? {} : {'Content-Type': 'application/json'},
    ...(body === undefined ? {} : {body: JSON.stringify(body)}),
  });
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || `Request failed (${response.status})`);
  return value;
}

function preferences() {
  const body = {
    lesson: state.lesson.id, language: state.language, trail: state.trail?.id || '', view: state.view,
  };
  state.prefSaving = state.prefSaving.catch(() => {}).then(() => api('/api/preferences', body));
  return state.prefSaving.catch(() => {});
}

function codePayload() {
  return {lesson: state.lesson.id, language: state.language, code: $('codeEditor').value};
}

function queueSave() {
  clearTimeout(state.saveTimer);
  storage.set(`draft:${key()}`, {code: $('codeEditor').value, time: Date.now()});
  $('draftStatus').textContent = 'Saving this experiment…';
  $('saveStatus').textContent = 'Saving…';
  $('saveStatus').classList.add('unsaved');
  state.saveTimer = setTimeout(() => saveDraft().catch(() => {}), 650);
}

async function saveDraft() {
  clearTimeout(state.saveTimer);
  if (!state.lesson) return;
  const body = codePayload(), currentKey = key(), change = state.change;
  state.work.set(currentKey, {...state.work.get(currentKey), ...body});
  const task = state.saving.catch(() => {}).then(() => api('/api/draft', body));
  state.saving = task;
  try {
    await task;
    if (key() === currentKey && state.change === change && $('codeEditor').value === body.code) {
      $('draftStatus').textContent = 'Draft saved · checkpoint stays safe';
      $('saveStatus').textContent = 'Saved locally';
      $('saveStatus').classList.remove('unsaved');
    }
  } catch (error) {
    storage.set(`draft:${currentKey}`, {code: body.code, time: Date.now()});
    $('draftStatus').textContent = 'Server save failed · recovery copy in this browser';
    $('saveStatus').textContent = 'Save needs attention';
    $('saveStatus').classList.add('unsaved');
    throw error;
  }
}

function updateHighlight() {
  const source = $('codeEditor').value;
  const pattern = /(\/\/[^\n]*|#[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\b(?:double|int|float|bool|void|const|auto|return|for|if|else|class|struct|public|private|using|while|namespace|def|pass|in|None|True|False|from|import|not|and|or|is|try|except|std|self|nullptr)\b|\b\d+(?:\.\d+)?\b)/g;
  let html = '', end = 0;
  for (const match of source.matchAll(pattern)) {
    html += escapeHTML(source.slice(end, match.index));
    const value = match[0];
    const type = /^(\/\/|#)/.test(value) ? 'comment' : /^["']/.test(value) ? 'string' : /^\d/.test(value) ? 'number' : 'keyword';
    html += `<span class="token-${type}">${escapeHTML(value)}</span>`;
    end = match.index + value.length;
  }
  $('highlight').innerHTML = html + escapeHTML(source.slice(end)) + '\n';
  $('lineNumbers').textContent = Array.from({length: source.split('\n').length}, (_, i) => i + 1).join('\n');
  syncEditorScroll();
}

function syncEditorScroll() {
  $('highlight').scrollTop = $('codeEditor').scrollTop;
  $('highlight').scrollLeft = $('codeEditor').scrollLeft;
  $('lineNumbers').scrollTop = $('codeEditor').scrollTop;
}

function renderProgress() {
  const completed = state.data.lessons.filter(l => state.work.get(key(l.id))?.completed_at).length;
  $('progressCount').textContent = `${completed} / ${state.data.lessons.length}`;
  $('progressBar').style.width = `${completed / state.data.lessons.length * 100}%`;
}

function renderLesson(item, {recover = false} = {}) {
  state.lesson = item;
  state.hintLevel = 0;
  state.lastResult = null;
  $('cloudConsent').checked = false;
  $('tutorMode').textContent = 'Built-in guide · works without an API key';
  $('weatherCard').hidden = item.id !== 'weather-window';
  state.change += 1;
  const index = state.data.lessons.indexOf(item);
  const sandbox = item.kind === 'sandbox';
  $('missionNumber').textContent = sandbox ? '↗' : String(index + 1).padStart(2, '0');
  $('chapterLabel').textContent = item.chapter;
  $('lessonPosition').textContent = sandbox ? 'OPEN NOTEBOOK' : `${String(index + 1).padStart(2, '0')} / ${state.data.lessons.length}`;
  $('lessonPrevious').disabled = index <= 0;
  $('lessonNext').disabled = sandbox || index === state.data.lessons.length - 1;
  $('missionTitle').textContent = item.title;
  $('missionOutcome').textContent = item.outcome;
  $('concepts').replaceChildren(...item.concepts.map(c => element('span', '', c)));
  $('explanationText').replaceChildren(...item.explanation.split('\n\n').map(p => element('p', '', p)));
  $('pythonNote').hidden = state.language !== 'python' || !item.python_note;
  $('pythonNote').textContent = item.python_note;
  $('missionSteps').replaceChildren(...item.steps.map(step => element('li', '', step)));
  $('explanation').open = false;
  $('fileName').textContent = item.id.replaceAll('-', '_') + (state.language === 'cpp' ? '.cpp' : '.py');
  $('suppliedCode').textContent = state.data.supplied[state.language];
  $('transferTask').textContent = item.transfer;
  $('missionComplete').hidden = !work().completed_at;
  $('missionComplete').textContent = work().restored ? '✓ Restored' : '✓ Checked';
  $('codeEditor').value = work().code ?? item.starter[state.language];
  const recovery = storage.get(`draft:${key()}`);
  if (recover && recovery && recovery.code !== $('codeEditor').value &&
      recovery.time > Date.parse(work().updated_at || '1970-01-01')) {
    $('codeEditor').value = recovery.code;
    queueSave();
    toast('Recovered your latest browser draft. Your working checkpoint is unchanged.');
  }
  $('draftStatus').textContent = work().code ? 'Draft restored · checkpoint stays safe' : 'A safe place to experiment';
  document.querySelectorAll('[data-language]').forEach(button => {
    const active = button.dataset.language === state.language;
    button.classList.toggle('active', active);
    button.setAttribute('aria-pressed', String(active));
  });
  $('editorTools').hidden = true;
  $('editorMenuButton').setAttribute('aria-expanded', 'false');
  $('resultBadge').textContent = work().restored ? (work().checkpoint ? 'Restored checkpoint · recheck anytime' : 'Restored draft · ready to try') : work().completed_at ? 'Working checkpoint available' : 'Ready when you are';
  $('resultBadge').className = 'result-badge';
  $('resultMessage').textContent = 'Make a prediction. Change something. See what happens.';
  $('checkResults').replaceChildren();
  $('compilerOutput').hidden = true;
  $('completionPanel').hidden = !work().completed_at;
  $('reflection').value = work().reflection || 'practicing';
  $('continueButton').hidden = sandbox || index === state.data.lessons.length - 1;
  $('liveFeature').hidden = true;
  $('codeDistance').textContent = 'Waiting for your code';
  $('codeDistance').className = 'awaiting';
  updateHighlight();
  renderProgress();
  loadChat().catch(() => {});
}

async function chooseLesson(id) {
  if (state.job) return toast('Finish or stop this experiment before changing missions.');
  if (state.transition) return;
  const item = id === 'sandbox' ? state.data.sandbox : state.data.lessons.find(l => l.id === id);
  if (!item) return;
  setTransition(true);
  try {
    await saveDraft().catch(() => {});
    renderLesson(item, {recover: true});
    setView('learn');
    $('pathDialog').close();
    preferences();
    $('missionTitle').scrollIntoView({block: 'start', behavior: 'smooth'});
  } finally { setTransition(false); }
}

async function changeLanguage(language) {
  if (state.job) return toast('Finish or stop this experiment before changing languages.');
  if (state.language === language || state.transition) return;
  setTransition(true);
  try {
    await saveDraft().catch(() => {});
    state.language = language;
    renderLesson(state.lesson, {recover: true});
    preferences();
  } finally { setTransition(false); }
}

function setTransition(value) {
  state.transition = value;
  $('codeEditor').readOnly = value;
  $('runButton').disabled = value || Boolean(state.job) || !state.data.runner_ready;
  document.querySelector('.workbench').setAttribute('aria-busy', String(value));
  document.querySelectorAll('[data-language]').forEach(button => { button.disabled = value; });
  if (value) $('draftStatus').textContent = 'Saving before switching…';
}

function renderPath() {
  const nodes = [];
  let chapter = '';
  state.data.lessons.forEach((item, index) => {
    if (item.chapter !== chapter) {
      chapter = item.chapter;
      nodes.push(element('h3', 'path-chapter', chapter));
    }
    const button = markTooltip(element('button', `path-item${item.id === state.lesson.id ? ' current' : ''}`), `${item.title}. ${item.outcome}`);
    const title = element('span', 'path-title', item.title);
    title.append(element('small', '', item.concepts.join(' · ')));
    const saved = state.work.get(key(item.id));
    button.append(element('span', 'path-number', String(index + 1).padStart(2, '0')), title,
      element('span', 'path-status', saved?.completed_at ? `✓ ${saved.restored ? 'Restored' : saved.guided ? 'With guidance' : 'Checked'}` : '→'));
    button.addEventListener('click', () => chooseLesson(item.id));
    nodes.push(button);
  });
  $('pathList').replaceChildren(...nodes);
}

function setView(view) {
  if (!['learn', 'explore', 'journal', 'guide'].includes(view)) view = 'learn';
  state.view = view;
  for (const name of ['learn', 'explore', 'journal', 'guide']) $(name + 'View').hidden = name !== view;
  document.querySelectorAll('[data-view]').forEach(button => button.classList.toggle('active', button.dataset.view === view));
  $('viewLabel').textContent = {learn: 'The workshop', explore: 'Trail explorer', journal: 'Field journal', guide: 'Field guide'}[view];
  const weather = document.querySelector('.weather-card');
  if (view === 'explore') {
    $('weatherCard').hidden = false;
    $('exploreMapSlot').append($('mapCard'), $('liveFeature'), weather);
    renderTrailList();
  } else if (view === 'learn') {
    $('weatherCard').hidden = state.lesson.id !== 'weather-window';
    const column = document.querySelector('.field-column');
    column.prepend($('mapCard'), $('liveFeature'), weather);
  }
  if (view === 'journal') renderJournal();
  $('sidebar').classList.remove('open');
  $('menuButton').setAttribute('aria-expanded', 'false');
  requestAnimationFrame(() => { state.map?.invalidateSize(); });
  if (state.data) preferences();
}

function fillTrailSelectors() {
  const favorites = ['Jordan Pond Path', 'Ocean Path', 'Cadillac Summit Loop', 'Jesup Path', 'Bubbles Trail'];
  const sorted = [...state.data.trails].sort((a, b) => {
    const ai = favorites.indexOf(a.name), bi = favorites.indexOf(b.name);
    return (ai < 0 ? 99 : ai) - (bi < 0 ? 99 : bi) || a.name.localeCompare(b.name);
  });
  $('trailSelect').replaceChildren(...sorted.map(t => {
    const option = element('option', '', t.name); option.value = t.id; return option;
  }));
  $('noteTrail').replaceChildren(element('option', '', 'No specific trail'), ...sorted.map(t => {
    const option = element('option', '', t.name); option.value = t.id; return option;
  }));
  $('noteTrail').firstChild.value = '';
}

function setupMap(collection) {
  if (!window.L) {
    $('mapFallback').hidden = false;
    return;
  }
  state.features = collection;
  state.map = L.map('map', {zoomControl: false, scrollWheelZoom: false}).setView([44.33, -68.25], 12);
  L.control.zoom({position: 'bottomright'}).addTo(state.map);
  state.base = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 18, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  });
  let tileErrors = 0;
  state.base.on('tileerror', () => {
    if (++tileErrors === 5) {
      const tag = document.querySelector('.map-tag');
      tag.replaceChildren(element('span', 'tiny-dot'), document.createTextNode('BASE MAP UNAVAILABLE · NPS LINES STILL WORK'));
    }
  });
  const useBase = storage.get('basemap') !== false;
  $('basemapToggle').checked = useBase;
  if (useBase) state.base.addTo(state.map);
  L.geoJSON(collection, {
    style: {color: '#66856a', weight: 1.5, opacity: .42},
    onEachFeature(feature, layer) {
      layer.bindTooltip(element('span', '', feature.properties.name), {sticky: true});
      layer.on('click', () => selectTrail(feature.properties.id));
    },
  }).addTo(state.map);
}

function selectTrail(id, {fit = true} = {}) {
  const trail = state.data.trails.find(t => t.id === id) || state.data.trails[0];
  if (!trail) return;
  if (state.job && state.trail?.id !== trail.id) return toast('Finish or stop the experiment before changing its trail.');
  state.trail = trail;
  $('trailSelect').value = trail.id;
  $('trailDistance').replaceChildren(document.createTextNode(trail.km.toFixed(2)), element('small', '', ' km'));
  $('codeDistance').textContent = 'Waiting for your code';
  $('codeDistance').className = 'awaiting';
  $('geometryNote').textContent = `${trail.parts} mapped ${trail.parts === 1 ? 'part' : 'parts'} · ${trail.source}. Geometry length, not official hike mileage; parts may be disconnected.`;
  document.querySelector('.map-tag').replaceChildren(element('span', 'tiny-dot'),
    document.createTextNode(trail.source.includes('GPX') ? 'YOUR GPX · STORED LOCALLY' : 'REAL NPS TRAIL GEOMETRY'));
  $('exportGpx').href = `/api/routes/${encodeURIComponent(trail.id)}/export.gpx`;
  $('weatherContent').replaceChildren(element('p', 'muted', 'Load a forecast for a grid point near this trail.'));
  state.weatherRequest++;
  if (state.map && state.features) {
    if (state.selected) state.map.removeLayer(state.selected);
    const feature = state.features.features.find(f => f.properties.id === trail.id);
    if (feature) {
      const halo = L.geoJSON(feature, {style: {color: '#fffdf1', weight: 8, opacity: .9}});
      const route = L.geoJSON(feature, {style: {color: '#356d54', weight: 4, opacity: 1}});
      const coords = feature.geometry.type === 'LineString' ? feature.geometry.coordinates[0] : feature.geometry.coordinates[0][0];
      const marker = L.circleMarker([coords[1], coords[0]], {radius: 5, color: '#fffdf0', weight: 2, fillColor: '#bd7b44', fillOpacity: 1});
      marker.bindTooltip('First mapped point · not necessarily a trailhead');
      state.selected = L.featureGroup([halo, route, marker]).addTo(state.map);
      if (fit) state.map.fitBounds(route.getBounds(), {padding: [35, 35], maxZoom: 15});
    }
  }
  renderTrailList();
  preferences();
}

function renderTrailList() {
  const query = $('trailSearch').value.trim().toLowerCase(), max = Number($('maxDistance').value);
  $('maxDistanceLabel').textContent = max === 30 ? 'Any length' : `Up to ${max} km`;
  const trails = state.data.trails.filter(t => t.name.toLowerCase().includes(query) &&
    (max === 30 || t.km <= max) && (!state.recommendations || state.recommendations.includes(t.name)));
  $('recommendationNotice').hidden = !state.recommendations;
  const nodes = trails.map(t => {
    const button = markTooltip(element('button', `trail-item${t.id === state.trail?.id ? ' selected' : ''}`), `Select ${t.name}. Its ${t.km.toFixed(1)} km length is measured from map geometry, not an official route mileage.`);
    button.append(element('strong', '', t.name), element('span', '', `${t.km.toFixed(1)} km`));
    button.addEventListener('click', () => selectTrail(t.id));
    return button;
  });
  $('trailList').replaceChildren(...(nodes.length ? nodes : [element('p', 'muted', 'No matching map entries. Try a different name or length.')]));
}

async function runCode() {
  if (state.job || state.transition) return;
  if (!state.data.runner_ready) return toast('The isolated runner is not ready. Start Docker Compose, then retry.');
  state.job = 'starting';
  const body = {...codePayload(), trail_id: state.trail.id}, runKey = key(), trailId = state.trail.id;
  $('runButton').disabled = true;
  $('stopButton').hidden = false;
  $('stopButton').disabled = true;
  $('resultBadge').className = 'result-badge';
  $('resultBadge').textContent = 'Running in the isolated workspace…';
  $('resultMessage').textContent = 'Your last working checkpoint is unchanged while this experiment runs.';
  $('checkResults').replaceChildren();
  $('compilerOutput').hidden = true;
  $('completionPanel').hidden = true;
  try {
    await saveDraft().catch(() => {});
    const job = await api('/api/run', body);
    state.job = job.id;
    $('stopButton').disabled = false;
    const deadline = Date.now() + 165000;
    let result;
    do {
      await new Promise(resolve => setTimeout(resolve, 650));
      result = await api(`/api/jobs/${job.id}`);
    } while (result.status === 'running' && Date.now() < deadline);
    if (result.status === 'running') throw new Error('The runner is taking too long. Check Docker Compose logs, then retry.');
    state.lastResult = result;
    state.lastRunId = job.id;
    if (result.status === 'passed') {
      const saved = state.work.get(runKey) || {};
      state.work.set(runKey, {...saved, checkpoint: body.code, completed_at: new Date().toISOString(), restored: 0});
      $('missionComplete').hidden = false;
      $('missionComplete').textContent = '✓ Checked';
      if (result.preview !== null && result.preview !== undefined && state.trail.id === trailId) {
        $('codeDistance').replaceChildren(document.createTextNode(result.preview.toFixed(2)),
          element('small', '', state.lesson.id === 'miles' ? ' mi' : ' km'));
        $('codeDistance').className = 'computed';
      }
    }
    renderResult(result);
    renderLiveFeature(result);
    renderProgress();
    $('results').scrollIntoView({block: 'nearest', behavior: 'smooth'});
  } catch (error) {
    $('resultBadge').textContent = 'Could not finish this run';
    $('resultMessage').textContent = error.message;
    toast(error.message);
  } finally {
    state.job = null;
    $('runButton').disabled = !state.data.runner_ready;
    $('stopButton').hidden = true;
  }
}

function renderResult(result) {
  const passed = result.status === 'passed';
  $('resultBadge').className = `result-badge ${passed ? 'passed' : 'failed'}`;
  $('resultBadge').textContent = ({
    passed: '✓ Feature working', failed: 'Something to investigate', compile_error: 'Compiler feedback',
    timeout: 'Time limit reached', cancelled: 'Experiment stopped', error: 'Runner needs attention',
    experiment: 'Experiment complete',
  })[result.status] || result.status;
  $('resultMessage').textContent = result.status === 'timeout'
    ? 'This run took too long. Check for a loop that never finishes. Your checkpoint is safe.'
    : result.message || 'Your last working checkpoint is safe.';
  $('checkResults').replaceChildren(...(result.cases || []).map(test => {
    const li = element('li', test.passed ? 'passed' : '');
    li.append(element('span', 'check-icon', test.passed ? '✓' : '○'), document.createTextNode(test.label));
    if (!test.passed) li.append(element('p', 'check-detail', `Expected ${JSON.stringify(test.expected)} · received ${test.actual}`));
    return li;
  }));
  $('compilerOutput').textContent = result.output || '';
  $('compilerOutput').hidden = !result.output;
  $('completionPanel').hidden = !passed;
  $('reflection').value = work().reflection || 'practicing';
}

function renderLiveFeature(result) {
  const preview = result.feature_preview;
  $('liveFeature').hidden = true;
  $('useRecommendations').hidden = true;
  if (result.status !== 'passed' || !preview || preview.value === null) return;
  const value = preview.value, id = state.lesson.id;
  let title, text;
  if (id === 'trail-filter') {
    title = 'Your filter, real trails';
    text = `Your function found ${value} map entries at or below 5 km in the current trail library.`;
  } else if (id === 'elevation') {
    title = 'Climbing, calculated by you';
    text = `Your function measured ${Number(value).toFixed(1)} m of ascent. ${preview.source.includes('practice') ? 'This is a practice example, not an Acadia elevation profile.' : 'Separate GPX segments were evaluated separately; GPS noise is not corrected.'}`;
  } else if (id === 'weather-window') {
    title = 'A preference, not a safety verdict';
    const time = preview.rain_times?.[value];
    text = value < 0 ? 'Your search found no entry at or below 30% precipitation probability.'
      : time ? `Your first matching forecast entry is ${time.replace('T', ' at ')} Eastern Time (≤30% precipitation probability).`
        : `Your search found practice entry ${value} (zero-based) at or below 30% precipitation probability.`;
  } else if (id === 'export-name') {
    title = 'An export name made by your code';
    text = `${value}.gpx`;
  } else if (id === 'my-trail-finder') {
    title = 'Your first little product release';
    text = `Your code returned ${value.length} trail names from the real library. Apply them to the explorer, then choose a useful next improvement.`;
    $('useRecommendations').hidden = false;
    const runId = state.lastRunId;
    $('useRecommendations').onclick = async () => {
      try {
        const saved = await api('/api/recommendations', {run: runId});
        state.recommendations = saved.names;
        $('trailSearch').value = '';
        $('maxDistance').value = 30;
        setView('explore');
        toast('Your checked trail-finder results are saved and active in the explorer.');
      } catch (error) { toast(error.message); }
    };
  } else return;
  $('liveFeatureTitle').textContent = title;
  $('liveFeatureText').textContent = text;
  $('liveFeatureSource').textContent = preview.source;
  $('liveFeature').hidden = false;
}

async function loadWeather() {
  const request = ++state.weatherRequest, trail = state.trail.id;
  $('weatherButton').disabled = true;
  $('weatherContent').replaceChildren(element('p', 'muted', 'Fetching a real forecast…'));
  try {
    const response = await api(`/api/weather?trail=${encodeURIComponent(trail)}`);
    if (request !== state.weatherRequest) return;
    if (response.unavailable) throw new Error(response.error);
    const hourly = response.data.hourly;
    // API timestamps are local to America/New_York. Compare in that same zone,
    // not in the browser's potentially different timezone.
    const nowNY = new Intl.DateTimeFormat('sv-SE', {
      timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', hour12: false,
    }).format(new Date()).replace(' ', 'T');
    let start = hourly.time.findIndex(t => t >= nowNY);
    if (start < 0) start = Math.max(0, hourly.time.length - 4);
    const grid = element('div', 'forecast-grid');
    for (let i = start; i < Math.min(start + 4, hourly.time.length); i++) {
      const card = element('div', 'forecast-hour');
      const temp = hourly.temperature_2m[i], rain = hourly.precipitation_probability[i], wind = hourly.wind_speed_10m[i];
      card.append(element('span', '', `${hourly.time[i].slice(5,10)} · ${hourly.time[i].slice(11,16)}`),
        element('strong', '', temp === null ? '—' : `${Math.round(temp)}°F`),
        element('span', '', rain === null ? 'Rain: unavailable' : `${rain}% rain`),
        element('span', '', wind === null ? 'Wind: unavailable' : `${Math.round(wind)} mph wind`));
      grid.append(card);
    }
    const timestamp = element('p', 'weather-timestamp',
      `${response.stale ? 'CACHED · MAY BE OUT OF DATE · ' : ''}Retrieved ${new Date(response.retrieved_at).toLocaleString()} · times shown in Eastern Time.`);
    $('weatherContent').replaceChildren(grid, timestamp);
  } catch (error) {
    if (request === state.weatherRequest) $('weatherContent').replaceChildren(element('p', 'muted', error.message));
  } finally {
    $('weatherButton').disabled = false;
  }
}

function appendMessage(role, text, mode = 'guide') {
  const node = element('div', `chat-message ${role}`);
  node.append(element('span', 'message-source', role === 'user' ? 'YOU' : mode === 'ai' ? 'CLOUD AI TUTOR' : 'BUILT-IN GUIDE'));
  const pieces = text.split(/```(?:cpp|python)?\n?([\s\S]*?)```/g);
  pieces.forEach((part, i) => {
    if (!part) return;
    node.append(i % 2 ? element('pre', '', part) : document.createTextNode(part));
  });
  $('chatMessages').append(node);
  $('chatMessages').scrollTop = $('chatMessages').scrollHeight;
}

async function loadChat() {
  const currentKey = key();
  const messages = await api(`/api/chat/${state.lesson.id}/${state.language}`);
  if (key() !== currentKey) return;
  $('chatMessages').replaceChildren();
  if (!messages.length) appendMessage('assistant',
    `Barnabas, you’re working on “${state.lesson.title}.”\n\nWe can start with a small hint, unpack an error, or look at a worked solution. Asking for help does not erase your progress.`);
  else for (const message of messages) appendMessage(message.role, message.content, message.mode || 'guide');
}

async function askTutor(kind = 'question', message) {
  if (state.chatBusy) return;
  const text = message || $('chatInput').value.trim();
  if (!text) return;
  state.chatBusy = true;
  const currentKey = key();
  $('sendChatButton').disabled = true;
  appendMessage('user', text);
  $('chatInput').value = '';
  try {
    const response = await api('/api/tutor', {
      ...codePayload(), message: text, kind, hint_level: state.hintLevel,
      cloud_consent: $('cloudConsent').checked,
    });
    if (key() === currentKey) appendMessage('assistant', response.text, response.mode);
    state.work.set(currentKey, {...state.work.get(currentKey), guided: 1});
    if (kind === 'hint' && key() === currentKey) state.hintLevel = Math.min(2, state.hintLevel + 1);
  } catch (error) {
    if (key() === currentKey) appendMessage('assistant', `I couldn't receive a reply: ${error.message}\nYour code is unchanged. The lesson explanation and supplied tools are still available.`);
  } finally {
    state.chatBusy = false;
    $('sendChatButton').disabled = false;
  }
}

function openTutor() {
  if (!$('tutorDialog').open) $('tutorDialog').showModal();
}

function openFeedback() {
  const recipient = state.data?.feedback_to || '';
  $('feedbackText').value = '';
  $('feedbackError').textContent = '';
  $('feedbackRecipient').textContent = recipient
    ? `To: ${recipient} · Subject: ${FEEDBACK_SUBJECT}`
    : 'Dad’s email address has not been set up yet. Ask Dad for help.';
  $('openFeedbackDraft').disabled = !recipient;
  $('feedbackDialog').showModal();
}

function feedbackBody(message) {
  const pageNames = {learn: 'The trail tool', explore: 'Trail explorer', journal: 'Field journal', guide: 'Field guide'};
  const lines = [
    'Hi Dad,',
    '',
    'I have some feedback about Fieldwork.',
    `Page: ${pageNames[state.view] || state.view}`,
    `Date: ${new Date().toLocaleString()}`,
  ];
  if (state.view === 'learn' && state.lesson) {
    lines.push(`Project: ${state.lesson.title}`);
    lines.push(`Language: ${state.language === 'cpp' ? 'C++' : 'Python'}`);
  }
  if (['learn', 'explore', 'journal'].includes(state.view) && state.trail) {
    lines.push(`Selected trail: ${state.trail.name}`);
  }
  lines.push('', 'Barnabas’s message:', message.trim(), '', 'I can attach a screenshot to this email if it would help.');
  return lines.join('\n');
}

function openNote(entry = null) {
  $('noteId').value = entry?.id || '';
  $('noteDialogTitle').textContent = entry ? 'Edit field note' : 'New field note';
  $('noteTitle').value = entry?.title || '';
  const localDate = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0,10);
  $('noteDate').value = entry?.date || localDate;
  $('noteTrail').value = entry ? entry.trail_id || '' : state.trail?.id || '';
  $('noteText').value = entry?.notes || '';
  $('notePacking').value = entry?.packing || '';
  $('noteError').textContent = '';
  $('noteDialog').showModal();
}

function renderJournal() {
  const entries = state.data.journal;
  if (!entries.length) {
    const empty = element('div', 'empty-journal');
    empty.append(element('span', '', '⌁'), element('h2', '', 'Your first page is waiting.'),
      element('p', '', 'A plan for next summer, a packing list, or a memory from Acadia.'));
    const button = markTooltip(element('button', 'button primary', '+ Write a field note'), 'Create your first note, plan, or packing list.');
    button.addEventListener('click', () => openNote());
    empty.append(button);
    $('journalEntries').replaceChildren(empty);
    return;
  }
  $('journalEntries').replaceChildren(...entries.map(entry => {
    const card = element('article', 'journal-card');
    const date = element('time', '', entry.date); date.dateTime = entry.date;
    card.append(date, element('h2', '', entry.title));
    const trail = state.data.trails.find(t => t.id === entry.trail_id);
    if (trail) card.append(element('p', 'journal-trail', `⌁ ${trail.name}`));
    if (entry.notes) card.append(element('p', 'journal-text', entry.notes));
    if (entry.packing.trim()) {
      const list = element('div', 'packing-list');
      entry.packing.split('\n').forEach((text, index) => {
        if (!text.trim()) return;
        const checked = text.startsWith('[x] '), label = element('label', checked ? 'checked' : '');
        const box = markTooltip(document.createElement('input'), 'Mark this packing-list item as packed or not packed.'); box.type = 'checkbox'; box.checked = checked;
        const itemText = text.replace(/^\[[ x]\] /, '');
        label.append(box, document.createTextNode(itemText));
        box.addEventListener('change', async () => {
          const lines = entry.packing.split('\n');
          lines[index] = `${box.checked ? '[x] ' : ''}${itemText}`;
          const updated = {...entry, packing: lines.join('\n')};
          try {
            const saved = await api('/api/journal', updated);
            state.data.journal = state.data.journal.map(e => e.id === saved.id ? saved : e);
            renderJournal();
          } catch (error) { box.checked = !box.checked; toast(error.message); }
        });
        list.append(label);
      });
      card.append(list);
    }
    const actions = element('div', 'journal-actions');
    const edit = markTooltip(element('button', 'text-link', 'Edit note ↗'), 'Change this note or its packing list.');
    edit.addEventListener('click', () => openNote(entry));
    const remove = markTooltip(element('button', 'text-link muted', 'Delete'), 'Permanently delete this field note.');
    remove.addEventListener('click', async () => {
      if (!confirm('Delete this field note? This cannot be undone.')) return;
      try {
        await api(`/api/journal/${entry.id}`, undefined, 'DELETE');
        state.data.journal = state.data.journal.filter(e => e.id !== entry.id);
        renderJournal();
      } catch (error) { toast(error.message); }
    });
    actions.append(edit, remove); card.append(actions);
    return card;
  }));
}

function bindEvents() {
  installTooltips();
  document.querySelectorAll('[data-view]').forEach(button => button.addEventListener('click', () => setView(button.dataset.view)));
  document.querySelectorAll('[data-action="path"]').forEach(button => button.addEventListener('click', () => { renderPath(); $('pathDialog').showModal(); }));
  document.querySelectorAll('[data-action="tutor"]').forEach(button => button.addEventListener('click', openTutor));
  document.querySelectorAll('[data-action="feedback"]').forEach(button => button.addEventListener('click', openFeedback));
  document.querySelectorAll('[data-action="sandbox"]').forEach(button => button.addEventListener('click', () => chooseLesson('sandbox')));
  document.querySelectorAll('[data-close]').forEach(button => button.addEventListener('click', () => $(button.dataset.close).close()));
  document.querySelectorAll('[data-language]').forEach(button => button.addEventListener('click', () => changeLanguage(button.dataset.language)));
  $('menuButton').addEventListener('click', () => {
    const open = $('sidebar').classList.toggle('open');
    $('menuButton').setAttribute('aria-expanded', String(open));
  });
  $('codeEditor').addEventListener('input', () => { state.change++; updateHighlight(); queueSave(); });
  $('codeEditor').addEventListener('scroll', syncEditorScroll);
  $('codeEditor').addEventListener('keydown', event => {
    if (event.key === 'Tab') {
      event.preventDefault();
      const editor = event.target, start = editor.selectionStart, end = editor.selectionEnd;
      editor.setRangeText('    ', start, end, 'end');
      editor.dispatchEvent(new Event('input'));
    }
    if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) { event.preventDefault(); runCode(); }
  });
  $('runButton').addEventListener('click', runCode);
  $('stopButton').addEventListener('click', async () => {
    if (!state.job) return;
    try { await api(`/api/jobs/${state.job}/cancel`, {}); toast('Stopping this experiment…'); }
    catch (error) { toast(error.message); }
  });
  $('hintButton').addEventListener('click', () => { openTutor(); askTutor('hint', 'Give me a small hint.'); });
  $('drawerHint').addEventListener('click', () => askTutor('hint', 'Give me the next small hint.'));
  $('solutionButton').addEventListener('click', () => askTutor('solution', 'Show me a worked solution and explain how to practice it.'));
  $('practiceButton').addEventListener('click', () => askTutor('question', 'Give me a transfer practice problem.'));
  $('feedbackForm').addEventListener('submit', event => {
    event.preventDefault();
    const recipient = state.data?.feedback_to || '';
    if (!recipient) return openFeedback();
    const subject = encodeURIComponent(FEEDBACK_SUBJECT);
    const body = encodeURIComponent(feedbackBody($('feedbackText').value));
    window.location.href = `mailto:${recipient}?subject=${subject}&body=${body}`;
    $('feedbackDialog').close();
  });
  $('chatForm').addEventListener('submit', event => { event.preventDefault(); askTutor(); });
  $('cloudConsent').addEventListener('change', () => {
    $('tutorMode').textContent = $('cloudConsent').checked ? 'Cloud AI enabled · code and chat leave this device' : 'Built-in guide · works without an API key';
  });
  $('editorMenuButton').addEventListener('click', () => {
    $('editorTools').hidden = !$('editorTools').hidden;
    $('editorMenuButton').setAttribute('aria-expanded', String(!$('editorTools').hidden));
  });
  $('checkpointButton').addEventListener('click', () => {
    if (!work().checkpoint) return toast('No working checkpoint for this language yet. Run the checks first.');
    if (!confirm('Replace this draft with your last checked working code? Your completed checkpoint is preserved.')) return;
    $('codeEditor').value = work().checkpoint;
    $('codeEditor').dispatchEvent(new Event('input'));
    toast('Working checkpoint restored.');
  });
  $('resetButton').addEventListener('click', () => {
    if (!confirm('Reset this draft to the starter code? Your working checkpoint will remain available.')) return;
    $('codeEditor').value = state.lesson.starter[state.language];
    $('codeEditor').dispatchEvent(new Event('input'));
  });
  $('lessonPrevious').addEventListener('click', () => chooseLesson(state.data.lessons[state.data.lessons.indexOf(state.lesson) - 1]?.id));
  const nextLesson = () => chooseLesson(state.data.lessons[state.data.lessons.indexOf(state.lesson) + 1]?.id);
  $('lessonNext').addEventListener('click', nextLesson);
  $('continueButton').addEventListener('click', nextLesson);
  $('reflection').addEventListener('change', async () => {
    try {
      await api('/api/reflection', {lesson: state.lesson.id, language: state.language, reflection: $('reflection').value});
      state.work.set(key(), {...work(), reflection: $('reflection').value});
    } catch (error) { toast(error.message); }
  });
  $('trailSelect').addEventListener('change', () => selectTrail($('trailSelect').value));
  $('fitMap').addEventListener('click', () => {
    if (state.selected) state.map.fitBounds(state.selected.getBounds(), {padding: [35,35], maxZoom: 15});
  });
  $('basemapToggle').addEventListener('change', () => {
    storage.set('basemap', $('basemapToggle').checked);
    if (!state.map) return;
    if ($('basemapToggle').checked) state.base.addTo(state.map);
    else state.map.removeLayer(state.base);
  });
  $('trailSearch').addEventListener('input', renderTrailList);
  $('maxDistance').addEventListener('input', renderTrailList);
  $('clearRecommendations').addEventListener('click', async () => {
    try {
      await api('/api/recommendations', {run: null});
      state.recommendations = null; renderTrailList();
    } catch (error) { toast(error.message); }
  });
  $('weatherButton').addEventListener('click', loadWeather);
  $('newNoteButton').addEventListener('click', () => openNote());
  $('noteTrailButton').addEventListener('click', () => openNote());
  $('noteForm').addEventListener('submit', async event => {
    event.preventDefault();
    const button = event.submitter; button.disabled = true;
    try {
      const saved = await api('/api/journal', {
        id: $('noteId').value || undefined, title: $('noteTitle').value,
        date: $('noteDate').value, trail_id: $('noteTrail').value || null,
        notes: $('noteText').value, packing: $('notePacking').value,
      });
      state.data.journal = [saved, ...state.data.journal.filter(e => e.id !== saved.id)];
      renderJournal(); $('noteDialog').close(); toast('Field note saved locally.');
    } catch (error) { $('noteError').textContent = error.message; }
    finally { button.disabled = false; }
  });
  $('gpxInput').addEventListener('change', async event => {
    const file = event.target.files[0]; if (!file) return;
    try {
      if (file.size > 1000000) throw new Error('Please choose a GPX smaller than 1 MB.');
      $('importMessage').textContent = 'Reading your track…';
      const result = await api('/api/import', {gpx: await file.text()});
      state.data.trails.push(result.trail);
      const collection = await api('/api/trails'); state.features = collection;
      fillTrailSelectors(); selectTrail(result.trail.id);
      $('importMessage').textContent = `Imported ${result.trail.name}. Stored only in your local app.`;
    } catch (error) { $('importMessage').textContent = error.message; }
    event.target.value = '';
  });
  $('backupInput').addEventListener('change', async event => {
    const file = event.target.files[0]; if (!file) return;
    try {
      if (file.size > 8000000) throw new Error('Please choose a backup smaller than 8 MB.');
      if (work().code !== undefined || $('codeEditor').value !== state.lesson.starter[state.language]) await saveDraft();
      await api('/api/restore', {backup: JSON.parse(await file.text())});
      $('backupMessage').textContent = 'Backup merged. Reloading your workshop…';
      location.reload();
    } catch (error) { $('backupMessage').textContent = error.message; }
    event.target.value = '';
  });
  window.addEventListener('pagehide', () => {
    if (!state.lesson) return;
    const body = codePayload();
    storage.set(`draft:${key()}`, {code: body.code, time: Date.now()});
    fetch('/api/draft', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body), keepalive: true}).catch(() => {});
  });
}

async function boot() {
  try {
    const [data, collection] = await Promise.all([api('/api/bootstrap'), api('/api/trails')]);
    state.data = data;
    state.recommendations = data.recommendations?.names || null;
    for (const row of data.work) state.work.set(key(row.lesson, row.language), row);
    state.language = data.preferences.language === 'python' ? 'python' : 'cpp';
    renderLesson(data.preferences.lesson === 'sandbox' ? data.sandbox : data.lessons.find(l => l.id === data.preferences.lesson) || data.lessons[0], {recover: true});
    fillTrailSelectors();
    setupMap(collection);
    const defaultTrail = data.trails.find(t => t.name === 'Jordan Pond Path') || data.trails[0];
    selectTrail(data.preferences.trail || defaultTrail.id);
    bindEvents();
    setView(data.preferences.view || 'learn');
    $('cloudToggleLabel').hidden = !data.ai_available;
    $('sourceSummary').textContent = `Trail geometry: National Park Service public GIS snapshot, retrieved ${new Date(data.source.retrieved_at).toLocaleDateString()}. ${data.trails.length} named map entries.`;
    $('saveStatus').textContent = 'Saved locally';
    $('runButton').disabled = !data.runner_ready;
    if (!data.runner_ready) {
      $('resultMessage').textContent = 'The isolated runner is not ready yet. Start Docker Compose to run code; you can still explore, edit, and read lessons.';
    }
    setInterval(async () => {
      try {
        const health = await api('/api/health');
        state.data.runner_ready = health.runner_ready;
        if (!state.job && !state.transition) $('runButton').disabled = !health.runner_ready;
      } catch { /* Autosave provides a visible disconnected state when needed. */ }
    }, 5000);
  } catch (error) {
    $('bootError').hidden = false;
    $('bootError').textContent = `The workshop could not load: ${error.message}. Check that the app is running, then reload this page.`;
    $('saveStatus').textContent = 'Not connected';
  }
}

boot();
