"use strict";

const $ = id => document.getElementById(id);
const icon = name => `<svg class="icon" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const photo = id => `/api/shots/${id}/photo`;
const pad = number => String(number).padStart(2, "0");
const state = {
  config: null,
  settings: null,
  draft: null,
  result: null,
  viewer: null,
  library: [],
  favorites: false,
  running: false,
  previewVersion: 0,
};
const storage = {
  get(key) {
    try { return localStorage.getItem("velvet." + key); } catch { return null; }
  },
  set(key, value) {
    try {
      if (value === null) localStorage.removeItem("velvet." + key);
      else localStorage.setItem("velvet." + key, value);
    } catch { /* Private browsing can disable storage. */ }
  },
};

let noticeTimer;
function notice(message, error = false) {
  clearTimeout(noticeTimer);
  $("noticeText").textContent = message;
  $("notice").classList.toggle("error", error);
  $("notice").hidden = false;
  noticeTimer = setTimeout(() => { $("notice").hidden = true; }, error ? 10000 : 3000);
}
$("dismiss").onclick = () => { $("notice").hidden = true; };

async function api(path, data, method = data ? "POST" : "GET") {
  let response;
  try {
    response = await fetch("/api/" + path, {
      method,
      headers: { "Content-Type": "application/json", "X-Velvet": "1" },
      body: data && JSON.stringify(data),
      signal: AbortSignal.timeout(25000),
    });
  } catch {
    throw new Error("서버에 연결할 수 없습니다. Mac과 네트워크 연결을 확인해 주세요.");
  }
  const result = await response.json().catch(() => null);
  if (!response.ok || result === null) {
    const detail = typeof result?.detail === "string" ? result.detail : "요청을 처리할 수 없습니다. 설정을 확인해 주세요.";
    throw Object.assign(new Error(detail), { status: response.status });
  }
  return result;
}

function makeControls(config) {
  $("looks").innerHTML = config.scenes.map(scene => `
    <button class="look" data-id="${scene.id}">
      ${scene.sample ? `<img src="${scene.sample}" alt="">` : ""}
      <i>${icon("check")}</i><strong>${scene.name}</strong>
    </button>`).join("");
  $("looks").onclick = event => {
    const button = event.target.closest("button");
    if (button) setScene(button.dataset.id);
  };
  const sets = {
    ...config.choices,
    ratio: Object.fromEntries(config.ratios.map(ratio => [ratio, ratio])),
    resolution: { "1k": "1K · 표준", "2k": "2K · 고해상도" },
  };
  delete sets.scene;
  for (const [key, choices] of Object.entries(sets)) {
    const group = $(key);
    for (const [value, label] of Object.entries(choices)) {
      const button = document.createElement("button");
      button.dataset.id = value;
      button.type = "button";
      button.setAttribute("aria-label", label);
      button.title = label;
      if (key === "pose") {
        button.innerHTML = `<svg class="figure" aria-hidden="true"><use href="#p-${value}"/></svg>${label}`;
      } else if (key === "color") {
        button.style.background = config.swatches[value];
        button.style.color = ["cream", "gold", "rose"].includes(value) ? "#19191b" : "#fff";
        button.innerHTML = icon("check");
      } else if (key === "ratio") {
        const [w, h] = value.split(":").map(Number);
        const size = 16 / Math.max(w, h);
        button.innerHTML = `<i style="width:${w*size}px;height:${h*size}px"></i>${label}`;
      } else {
        button.textContent = label;
      }
      button.onclick = () => {
        const editing = group.closest("dialog");
        const target = editing ? state.draft : state.settings;
        target[key] = value;
        if (editing) updateDetails();
        else syncControls();
      };
      group.append(button);
    }
  }
  for (const key of ["intensity", "exposure"]) {
    $(key).oninput = event => {
      state.settings[key] = Number(event.target.value);
      syncMeter(key);
    };
  }
}

function checked(group, value) {
  for (const button of $(group).children) {
    button.setAttribute("aria-pressed", String(button.dataset.id === value));
  }
}

function syncMeter(key) {
  const value = state.settings[key];
  const title = (key === "intensity" ? state.config.directions : state.config.cuts)[value-1];
  $(key).value = value;
  $(key).style.setProperty("--level", ((value-1)/9 * 100) + "%");
  $(key).setAttribute("aria-valuetext", `${value} / 10 · ${title}`);
  $(key+"Name").textContent = title;
  $(key+"Value").textContent = value;
}

function syncControls() {
  const s = state.settings;
  const choices = state.config.choices;
  checked("looks", s.scene);
  for (const key of ["pose", "color", "ratio"]) checked(key, s[key]);
  syncMeter("intensity");
  syncMeter("exposure");
  $("colorName").textContent = choices.color[s.color];
  $("summary").textContent = [s.reference ? "모델 고정" : choices.model[s.model],
    choices.film[s.film], s.resolution.toUpperCase()].join("  ·  ");
  $("lockBar").hidden = !s.reference;
  if (s.reference) $("lockThumb").src = photo(s.reference) + "?thumb=true";
}

function renderStage() {
  const galleryShot = state.result;
  const { scenes } = state.config;
  const index = scenes.findIndex(s => s.id === state.settings.scene);
  const scene = scenes[index];
  const image = $("cover");
  const src = galleryShot ? photo(galleryShot.id) : scene.sample;
  image.hidden = !src;
  $("expand").hidden = !src;
  if (src && image.getAttribute("src") !== src) {
    image.classList.remove("enter");
    image.onload = () => { image.classList.add("enter"); };
    image.src = src;
  }
  image.alt = scene.name + (galleryShot ? " 생성 결과" : " 콘셉트 예시");
  $("stage").classList.toggle("result", !!galleryShot);
  $("caption").hidden = !!galleryShot;
  $("resultActions").hidden = !galleryShot;
  $("sceneTitle").textContent = scene.title;
  $("sceneTitle").classList.toggle("long", scene.title.length >= 9);
  $("stageLabel").innerHTML = icon(galleryShot ? "check" : "images") + (galleryShot ? "생성 완료" : src ? "콘셉트 예시" : "촬영 콘셉트");
  $("counter").innerHTML = `<b>${pad(index+1)}</b><i>/</i>${pad(scenes.length)}`;
  if (galleryShot) {
    $("saveResult").href = photo(galleryShot.id) + "?download=true";
    $("likeResult").setAttribute("aria-pressed", String(galleryShot.liked));
  }
}

function setScene(id) {
  if (state.running) return;
  state.settings.scene = id;
  state.result = null;
  syncControls();
  renderStage();
  const list = $("looks");
  const current = list.querySelector('[aria-pressed="true"]');
  if (list.scrollWidth > list.clientWidth) {
    const center = current.getBoundingClientRect().left - list.getBoundingClientRect().left + current.offsetWidth/2;
    list.scrollBy({ left: center - list.clientWidth/2, behavior: "smooth" });
  }
}

function step(amount) {
  const { scenes } = state.config;
  const i = scenes.findIndex(s => s.id === state.settings.scene);
  setScene(scenes[(i + amount + scenes.length) % scenes.length].id);
}
$("previous").onclick = () => step(-1);
$("next").onclick = () => step(1);
$("shuffle").onclick = () => step(1 + Math.floor(Math.random() * (state.config.scenes.length-1)));
$("reset").onclick = () => {
  state.settings = { ...state.config.defaults, scene: state.settings.scene };
  setScene(state.settings.scene);
  notice("스타일을 기본값으로 돌렸습니다.");
};
$("backToLook").onclick = () => setScene(state.settings.scene);
$("unlock").onclick = () => {
  state.settings.reference = null;
  syncControls();
};
let swipe;
$("stage").ontouchstart = event => { swipe = event.touches[0]; };
$("stage").ontouchend = event => {
  if (!swipe || state.result || state.running) return;
  const { clientX, clientY } = event.changedTouches[0];
  const dx = clientX - swipe.clientX;
  if (Math.abs(dx)>65 && Math.abs(dx)>2*Math.abs(clientY-swipe.clientY)) step(dx<0 ? 1 : -1);
};

for (const dialog of document.querySelectorAll("dialog")) {
  dialog.querySelector("[data-close]").onclick = () => dialog.close();
  dialog.addEventListener("click", e => {
    if (e.target !== dialog) return;
    const b = dialog.getBoundingClientRect();
    if (e.clientX<b.left || e.clientX>b.right || e.clientY<b.top || e.clientY>b.bottom) dialog.close();
  });
}

async function updateDetails() {
  const draft = state.draft;
  for (const id of ["model", "frame", "film", "resolution"]) checked(id, draft[id]);
  const models = {
    seoul: "28세 한국인 · 긴 흑발과 내추럴 메이크업",
    bob: "30세 한국인 · 단정한 단발과 또렷한 눈썹",
    honey: "29세 지중해 출신 · 브라운 웨이브와 올리브 피부",
    curly: "32세 흑인 · 풍성한 컬과 골드 아이 메이크업",
  };
  $("modelHint").textContent = draft.reference ? "고정한 화보 속 모델로 촬영합니다." : models[draft.model];
  for (const button of $("model").children) button.disabled = !!draft.reference;
  const version = ++state.previewVersion;
  $("preview").textContent = "프롬프트 준비 중…";
  $("copy").disabled = true;
  try {
    const result = await api("preview", draft);
    if (version !== state.previewVersion) return;
    $("preview").textContent = result.prompt;
    $("preview").scrollTop = 0;
    $("copy").disabled = false;
  } catch (error) {
    if (version === state.previewVersion) $("preview").textContent = error.message;
  }
}
$("advanced").onclick = () => {
  state.draft = { ...state.settings };
  updateDetails();
  $("details").showModal();
  $("details").querySelector(".extra").scrollTop = 0;
};
$("apply").onclick = () => {
  state.settings = state.draft;
  syncControls();
  $("details").close();
};
$("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText($("preview").textContent);
    $("copy").textContent = "복사 완료";
  } catch {
    const select = window.getSelection();
    select.selectAllChildren($("preview"));
    $("copy").textContent = "직접 복사";
  }
  setTimeout(() => { $("copy").innerHTML = icon("copy") + "복사"; }, 2000);
};

let clock;
function working(active) {
  state.running = active;
  $("busy").hidden = !active;
  $("controls").disabled = active;
  for (const button of document.querySelectorAll(".concepts button, #stage button, #reset")) button.disabled = active;
  $("generate").querySelector("span").textContent = active ? "Grok 촬영 중…" : "화보 생성하기";
  clearInterval(clock);
  if (active) {
    const started = Date.now();
    const tick = () => { $("elapsed").textContent = `${Math.floor((Date.now()-started)/1000)}초 경과`; };
    tick();
    clock = setInterval(tick, 1000);
    $("notice").hidden = true;
    if (window.innerWidth < 750) window.scrollTo({ top: 0, behavior: "smooth" });
  }
}

async function follow(id) {
  working(true);
  let errors = 0;
  try {
    while (true) {
      let shot;
      try {
        shot = await api("shots/" + id);
        errors = 0;
      } catch (error) {
        if (error.status === 404) storage.set("job", null);
        if (error.status || ++errors >= 4) throw error;
      }
      if (shot && shot.state !== "working") {
        storage.set("job", null);
        if (shot.state === "done") {
          state.result = shot;
          state.settings = { ...shot.settings };
          syncControls();
          renderStage();
          if (!$("library").hidden) await loadLibrary();
          notice("완성한 화보를 보관함에 저장했습니다.");
        } else {
          notice(shot.message, true);
        }
        return;
      }
      await new Promise(resolve => setTimeout(resolve, 1800));
    }
  } catch (error) {
    notice(error.message, true);
  } finally {
    working(false);
  }
}

async function capture() {
  if (state.running) return;
  if (storage.get("job")) return follow(storage.get("job"));
  const id = crypto.randomUUID();
  working(true);
  storage.set("job", id);
  try {
    await api("shots", { id, settings: state.settings, adult: true });
  } catch (error) {
    if (!error.status) return follow(id);
    storage.set("job", null);
    working(false);
    notice(error.message, true);
    return;
  }
  await follow(id);
}
$("generate").onclick = () => {
  if (!state.config.connected) return openConnection();
  if (storage.get("adult") === "yes") return capture();
  $("adult").checked = false;
  $("confirmShoot").disabled = true;
  $("confirm").showModal();
};
$("adult").onchange = () => { $("confirmShoot").disabled = !$("adult").checked; };
$("confirmShoot").onclick = () => {
  if (!$("adult").checked) return;
  storage.set("adult", "yes");
  $("confirm").close();
  capture();
};

function openViewer(shot = null) {
  state.viewer = shot;
  $("full").src = shot ? photo(shot.id) : $("cover").src;
  $("viewInfo").hidden = !shot;
  if (shot) {
    const s = shot.settings;
    $("viewTitle").textContent = state.config.choices.scene[s.scene];
    $("viewSummary").textContent = `섹시 ${s.intensity} · 노출 ${s.exposure} · ${s.ratio} · ${s.resolution.toUpperCase()}`;
    $("likeView").setAttribute("aria-pressed", String(shot.liked));
    $("saveView").href = photo(shot.id) + "?download=true";
    $("lockView").disabled = $("reuse").disabled = state.running;
  }
  $("viewer").showModal();
}
$("expand").onclick = () => openViewer(state.result);
$("cover").onclick = () => { if (!state.running) openViewer(state.result); };

function reuse(shot, lock) {
  if (state.running || !shot) return;
  $("viewer").close();
  if (lock) {
    state.settings.reference = shot.id;
  } else {
    state.settings = { ...shot.settings };
  }
  if (location.hash !== "#studio") location.hash = "studio";
  setScene(state.settings.scene);
  window.scrollTo(0, 0);
  notice(lock ? "이 모델의 얼굴을 다음 화보에 사용합니다." : "화보에 사용한 설정을 불러왔습니다.");
}
$("reuse").onclick = () => reuse(state.viewer, false);
$("lockResult").onclick = () => reuse(state.result, true);
$("lockView").onclick = () => reuse(state.viewer, true);

const updating = new Set();
async function toggleFavorite(shot) {
  if (!shot || updating.has(shot.id)) return;
  updating.add(shot.id);
  try {
    const { liked } = await api("shots/" + shot.id, {liked: !shot.liked}, "PATCH");
    for (const item of [state.result, state.viewer, ...state.library]) {
      if (item?.id === shot.id) item.liked = liked;
    }
    if (state.result?.id === shot.id) $("likeResult").setAttribute("aria-pressed", String(liked));
    if (state.viewer?.id === shot.id) $("likeView").setAttribute("aria-pressed", String(liked));
    if (!$("library").hidden) renderLibrary();
  } catch (error) { notice(error.message, true); }
  finally { updating.delete(shot.id); }
}
$("likeResult").onclick = () => toggleFavorite(state.result);
$("likeView").onclick = () => toggleFavorite(state.viewer);

function renderLibrary() {
  $("all").setAttribute("aria-pressed", String(!state.favorites));
  $("favorites").setAttribute("aria-pressed", String(state.favorites));
  const items = state.favorites ? state.library.filter(item => item.liked) : state.library;
  $("total").textContent = items.length;
  $("empty").hidden = items.length > 0;
  $("emptyTitle").textContent = state.favorites ? "즐겨찾기가 비어 있어요" : "첫 화보를 만들어 보세요";
  $("emptyText").textContent = state.favorites ? "마음에 드는 화보에 하트를 눌러 보세요." : "Grok으로 생성한 화보가 여기에 저장됩니다.";
  $("gallery").innerHTML = items.map(item => {
    const s = item.settings;
    const name = state.config.choices.scene[s.scene];
    return `<article class="photo" data-id="${item.id}">
      <button class="open" aria-label="${name} 화보 보기">
        <img loading="lazy" src="${photo(item.id)}?thumb=true" alt="">
        <strong>${name}</strong><small>섹시 ${s.intensity} · 노출 ${s.exposure} · ${s.ratio}</small>
      </button>
      <button class="round" aria-label="즐겨찾기" aria-pressed="${item.liked}">${icon("heart")}</button>
    </article>`;
  }).join("");
}
$("gallery").onclick = event => {
  const card = event.target.closest("[data-id]");
  if (!card) return;
  const item = state.library.find(shot => shot.id === card.dataset.id);
  if (event.target.closest(".round")) toggleFavorite(item);
  else openViewer(item);
};
$("favorites").onclick = () => { state.favorites = true; renderLibrary(); };
$("all").onclick = () => { state.favorites = false; renderLibrary(); };
async function loadLibrary() {
  try {
    state.library = await api("shots");
    renderLibrary();
  } catch (error) { notice(error.message, true); }
}

function route() {
  if (!state.config) return;
  const archive = location.hash === "#library";
  $("library").hidden = !archive;
  $("studio").hidden = archive;
  $("goLibrary").removeAttribute("aria-current");
  $("goStudio").removeAttribute("aria-current");
  $(archive ? "goLibrary" : "goStudio").setAttribute("aria-current", "page");
  window.scrollTo(0, 0);
  if (archive) loadLibrary();
}
window.addEventListener("hashchange", route);
document.querySelectorAll('a[href^="#"]').forEach(link => {
  link.onclick = event => {
    event.preventDefault();
    if (location.hash === link.hash) route();
    else location.hash = link.hash;
  };
});
function connectionState(connected) {
  $("account").classList.toggle("online", connected);
  $("account").classList.toggle("offline", !connected);
  $("account").title = connected ? "Grok 세션 연결됨" : "Grok 로그인 필요";
  $("connectionText").textContent = connected
    ? "이 Mac의 Grok CLI 로그인 세션에 연결됐습니다. 촬영할 때마다 이미지 한 장을 요청합니다."
    : "이 Mac의 터미널에서 grok login으로 로그인한 뒤 연결을 확인해 주세요.";
}
function openConnection() { $("connection").showModal(); }
$("account").onclick = openConnection;
$("reconnect").onclick = async () => {
  $("reconnect").disabled = true;
  try {
    const result = await api("studio");
    if (!state.config) return window.location.reload();
    state.config.connected = result.connected;
    connectionState(result.connected);
    if (result.connected) {
      $("connection").close();
      notice("Grok 계정에 연결됐습니다.");
    }
  } catch (error) { $("connectionText").textContent = error.message; }
  finally { $("reconnect").disabled = false; }
};

async function boot() {
  const config = await api("studio");
  state.config = config;
  state.settings = { ...config.defaults };
  makeControls(config);
  connectionState(config.connected);
  syncControls();
  renderStage();
  $("boot").hidden = true;
  route();
  const job = config.active || storage.get("job");
  if (job) {
    storage.set("job", job);
    follow(job);
  }
}
boot().catch(error => {
  $("boot").textContent = error.message;
  connectionState(false);
});
