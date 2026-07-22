const state = {
  category: "all",
  presets: [],
  categories: [],
  options: null,
  characters: [],
  activeCharacterId: window.__ACTIVE_CHARACTER_ID__ || null,
  intensity: 7,
  exposure: 3,
  intensityMeta: null,
  exposureMeta: null,
  abort: null,
  loadTimer: null,
  loadStartedAt: 0,
  search: "",
  lastPrompt: "",
};

const GEN_TIMEOUT_MS = 150000;

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => [...document.querySelectorAll(sel)];

function toast(msg, isError = false) {
  const el = $("#toast");
  el.hidden = false;
  el.textContent = msg;
  el.classList.toggle("error", isError);
  clearTimeout(toast._t);
  toast._t = setTimeout(() => {
    el.hidden = true;
  }, 4200);
}

function setLoading(on, label = "Imagine 생성 중…") {
  const el = $("#loading");
  if (!el) return;
  if (on) {
    el.hidden = false;
    el.classList.add("is-active");
    const text = $("#loadingText");
    if (text) text.textContent = label;
    state.loadStartedAt = Date.now();
    const tick = () => {
      const sec = Math.floor((Date.now() - state.loadStartedAt) / 1000);
      const elapsed = $("#loadingElapsed");
      const mode = state.activeCharacterId ? "인물 유지 편집" : "텍스트 생성";
      if (elapsed) elapsed.textContent = `${sec}초 경과 · ${mode} · 보통 5~40초`;
    };
    tick();
    clearInterval(state.loadTimer);
    state.loadTimer = setInterval(tick, 500);
  } else {
    el.hidden = true;
    el.classList.remove("is-active");
    clearInterval(state.loadTimer);
    state.loadTimer = null;
  }
}

function cancelGeneration() {
  if (state.abort) {
    try {
      state.abort.abort();
    } catch (_) {
      /* ignore */
    }
  }
  setLoading(false);
  toast("생성을 취소했습니다.", true);
}

async function api(path, options = {}) {
  const controller = new AbortController();
  state.abort = controller;
  const timeout = setTimeout(() => controller.abort(), options.timeoutMs || GEN_TIMEOUT_MS);
  try {
    const headers = { ...(options.headers || {}) };
    if (!(options.body instanceof FormData)) {
      headers["Content-Type"] = headers["Content-Type"] || "application/json";
    }
    const res = await fetch(path, {
      ...options,
      headers,
      signal: controller.signal,
    });
    let data = null;
    try {
      data = await res.json();
    } catch {
      data = null;
    }
    if (!res.ok) {
      const detail = data?.detail || data?.error || data?.message || res.statusText;
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return data;
  } catch (err) {
    if (err?.name === "AbortError") {
      throw new Error("요청이 취소되었거나 시간 초과되었습니다. 다시 시도해 주세요.");
    }
    throw err;
  } finally {
    clearTimeout(timeout);
    if (state.abort === controller) state.abort = null;
  }
}

function escapeHtml(s) {
  return String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function activeCharacter() {
  return state.characters.find((c) => c.id === state.activeCharacterId) || null;
}

function characterPayload() {
  return state.activeCharacterId ? { character_id: state.activeCharacterId } : {};
}

function intensityPayload() {
  return {
    intensity: Number(state.intensity) || 7,
    exposure: Number(state.exposure) || 3,
  };
}

function globalAspect() {
  return $("#globalAspect")?.value || "";
}

function globalModel() {
  return $("#globalModel")?.value || "grok-imagine-image-quality";
}

function updateStyleChips() {
  const chips = $("#styleChips");
  if (!chips) return;
  const iLabel = state.intensityMeta?.labels?.[String(state.intensity)] || "";
  const eLabel = state.exposureMeta?.labels?.[String(state.exposure)] || "";
  const iPart = iLabel ? `섹시 ${state.intensity} · ${iLabel}` : `섹시 ${state.intensity}`;
  const ePart = eLabel ? `노출 ${state.exposure} · ${eLabel}` : `노출 ${state.exposure}`;
  chips.textContent = `${iPart}  ·  ${ePart}`;
}

function updateIntensityUI(level) {
  const n = Math.max(1, Math.min(10, Number(level) || 7));
  state.intensity = n;
  const slider = $("#intensitySlider");
  if (slider && Number(slider.value) !== n) slider.value = String(n);
  const num = $("#intensityNum");
  if (num) num.textContent = String(n);
  const labels = state.intensityMeta?.labels || {};
  const shown = labels[String(n)] || state.intensityMeta?.label_ko || `Lv.${n}`;
  const el = $("#intensityLabel");
  if (el) el.textContent = `${n} · ${shown}`;
  const desc = $("#intensityDesc");
  if (desc) {
    const tips = {
      1: "일상 스냅에 가깝습니다.",
      2: "은은한 매력.",
      3: "가벼운 세덕티브.",
      4: "웜한 친밀 긴장.",
      5: "가이드북 기본 텐션.",
      6: "볼드한 시선·라인.",
      7: "하이 텐션 (추천).",
      8: "매거진 글램 맥스.",
      9: "울트라 텐션.",
      10: "텐션 상한 (노출량과 별개).",
    };
    const note = state.intensityMeta?.policy_note || "";
    desc.textContent = `${tips[n] || ""} ${note}`.trim();
  }
  updateStyleChips();
}

function updateExposureUI(level) {
  const n = Math.max(1, Math.min(10, Number(level) || 3));
  state.exposure = n;
  const slider = $("#exposureSlider");
  if (slider && Number(slider.value) !== n) slider.value = String(n);
  const num = $("#exposureNum");
  if (num) num.textContent = String(n);
  const labels = state.exposureMeta?.labels || {};
  const shown = labels[String(n)] || state.exposureMeta?.label_ko || `Lv.${n}`;
  const el = $("#exposureLabel");
  if (el) el.textContent = `${n} · ${shown}`;
  const desc = $("#exposureDesc");
  if (desc) {
    const tips = {
      1: "완전 가림 · 하이넥/긴소매 수준.",
      2: "단정한 커버리지.",
      3: "데일리 노출 (기본).",
      4: "쇄골·어깨·다리 살짝.",
      5: "패션 노출 · 딥넥/숏헴.",
      6: "과감 · 미니·미드립 가능.",
      7: "하이 노출 · 큰 피부 면적.",
      8: "맥시멀 패션 · 마이크로 실루엣.",
      9: "미니멀 커버 · 비키니/컷아웃 급.",
      10: "허용 상한 · 극소 커버(마이크로 스윔). 완전 하드코어 누드/성행위 아님. API 차단 가능.",
    };
    const note = state.exposureMeta?.policy_note || "";
    desc.textContent = `${tips[n] || ""} ${note}`.trim();
  }
  updateStyleChips();
}

async function loadIntensity() {
  try {
    const data = await api("/api/intensity");
    state.intensityMeta = data.sexy || data;
    state.exposureMeta = data.exposure || null;
    updateIntensityUI(state.intensity || state.intensityMeta?.default || 7);
    updateExposureUI(state.exposure || state.exposureMeta?.default || 3);
  } catch {
    updateIntensityUI(7);
    updateExposureUI(3);
  }
}

$("#intensitySlider")?.addEventListener("input", (e) => {
  updateIntensityUI(e.target.value);
});
$("#exposureSlider")?.addEventListener("input", (e) => {
  updateExposureUI(e.target.value);
});

/* Style panel collapse — default open on desktop, remember preference */
function initStyleToggle() {
  const panel = $("#gaugesBar");
  const btn = $("#styleToggle");
  if (!panel || !btn) return;
  const saved = localStorage.getItem("ms_style_collapsed");
  if (saved === "1" || (saved === null && window.innerWidth < 820)) {
    panel.classList.add("is-collapsed");
    btn.setAttribute("aria-expanded", "false");
  }
  btn.addEventListener("click", () => {
    const collapsed = panel.classList.toggle("is-collapsed");
    btn.setAttribute("aria-expanded", collapsed ? "false" : "true");
    localStorage.setItem("ms_style_collapsed", collapsed ? "1" : "0");
  });
}
initStyleToggle();

async function copyText(text, okMsg = "복사됨") {
  if (!text) {
    toast("복사할 내용이 없습니다.", true);
    return;
  }
  try {
    await navigator.clipboard.writeText(text);
    toast(okMsg);
  } catch {
    toast("복사에 실패했습니다.", true);
  }
}

function showResult(payload) {
  const pane = $("#resultPane");
  const body = $("#resultBody");
  pane.hidden = false;
  const images = payload.images || [];
  const mode = payload.mode || (payload.character_id ? "edit" : "generate");
  const inten = payload.intensity?.level ?? state.intensity;
  const intenLabel = payload.intensity?.label_ko || "";
  const expo = payload.exposure?.level ?? state.exposure;
  const expoLabel = payload.exposure?.label_ko || "";
  state.lastPrompt = payload.prompt || "";
  const copyBtn = $("#btnCopyResultPrompt");
  if (copyBtn) copyBtn.hidden = !state.lastPrompt;
  const imgs = images
    .map(
      (img) =>
        `<a href="${img.url}" target="_blank" rel="noopener"><img src="${img.url}" alt="${escapeHtml(
          img.title || ""
        )}" /></a>
         <div class="result-actions">
           <button class="btn primary" data-lock="${img.id}">이 인물로 고정</button>
           <a class="btn ghost" href="${img.url}" download>다운로드</a>
         </div>`
    )
    .join("");
  body.innerHTML = `
    <div class="mode-badge">${mode === "edit" ? "인물 유지 · edit" : "신규 생성 · generate"} · 섹시 ${inten}/10 ${escapeHtml(
      intenLabel
    )} · 노출 ${expo}/10 ${escapeHtml(expoLabel)}</div>
    ${imgs || "<p class='empty'>이미지 없음</p>"}
    <pre>${escapeHtml(payload.prompt || "")}</pre>
  `;
  body.querySelectorAll("[data-lock]").forEach((btn) => {
    btn.addEventListener("click", () => lockFromGallery(btn.dataset.lock));
  });
}

/* Tabs */
$$(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    $$(".tab").forEach((b) => {
      b.classList.remove("active");
      b.setAttribute("aria-selected", "false");
    });
    $$(".panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    btn.setAttribute("aria-selected", "true");
    $(`#tab-${btn.dataset.tab}`).classList.add("active");
    if (btn.dataset.tab === "gallery") loadGallery();
  });
});

$("#closeResult").addEventListener("click", () => {
  $("#resultPane").hidden = true;
});
$("#btnCancelGen")?.addEventListener("click", cancelGeneration);
$("#btnCopyResultPrompt")?.addEventListener("click", () => copyText(state.lastPrompt, "프롬프트 복사됨"));
$("#btnCopyPrompt")?.addEventListener("click", () => copyText($("#promptOut")?.value || "", "프롬프트 복사됨"));

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    const pane = $("#resultPane");
    if (pane && !pane.hidden) {
      pane.hidden = true;
      return;
    }
    if ($("#loading")?.classList.contains("is-active")) {
      cancelGeneration();
    }
  }
});

setLoading(false);

/* Characters */
async function loadCharacters() {
  const data = await api("/api/characters");
  state.characters = data.items || [];
  if (data.active_character_id) {
    state.activeCharacterId = data.active_character_id;
  }
  renderCharacterBar();
}

function renderCharacterBar() {
  const sel = $("#charSelect");
  const cur = state.activeCharacterId || "";
  sel.innerHTML =
    `<option value="">(없음 · 매번 새 얼굴)</option>` +
    state.characters
      .map(
        (c) =>
          `<option value="${c.id}" ${c.id === cur ? "selected" : ""}>${escapeHtml(c.name)}</option>`
      )
      .join("");

  const char = activeCharacter();
  const thumb = $("#charThumb");
  const status = $("#charStatus");
  const title = $("#charTitle");
  const hint = $("#presetHint");
  if (char) {
    thumb.style.backgroundImage = `url(${char.url})`;
    thumb.textContent = "";
    thumb.classList.add("has-img");
    if (title) title.textContent = "인물 유지 중";
    status.textContent = `고정: ${char.name} · 생성 시 같은 얼굴 유지`;
    if (hint) hint.textContent = `인물 「${char.name}」 고정 중 — 프리셋도 동일 인물로 장면을 바꿉니다.`;
  } else {
    thumb.style.backgroundImage = "";
    thumb.textContent = "?";
    thumb.classList.remove("has-img");
    if (title) title.textContent = "인물 유지";
    status.textContent = "고정된 인물 없음 · 생성 시 새 얼굴이 나옵니다";
    if (hint) hint.textContent = "인물을 고정하면 프리셋도 같은 얼굴로 장면을 바꿉니다.";
  }
}

async function setActiveCharacter(id) {
  state.activeCharacterId = id || null;
  await api("/api/characters/active", {
    method: "POST",
    body: JSON.stringify({ character_id: id || null }),
  });
  renderCharacterBar();
  toast(id ? "인물 고정됨" : "인물 고정 해제");
}

async function lockFromGallery(imageId) {
  const name = prompt("캐릭터 이름", `Character ${imageId.slice(0, 4)}`) || `Character ${imageId.slice(0, 4)}`;
  setLoading(true, "인물 등록 중…");
  try {
    const data = await api("/api/characters/from-gallery", {
      method: "POST",
      body: JSON.stringify({ image_id: imageId, name, set_active: true }),
    });
    state.activeCharacterId = data.character?.id || data.active_character_id;
    await loadCharacters();
    toast(`「${data.character?.name || name}」 인물 고정 완료`);
  } catch (err) {
    toast(err.message || String(err), true);
  } finally {
    setLoading(false);
  }
}

$("#charSelect").addEventListener("change", async (e) => {
  try {
    await setActiveCharacter(e.target.value || null);
  } catch (err) {
    toast(err.message || String(err), true);
  }
});

$("#btnCharClear").addEventListener("click", async () => {
  try {
    await setActiveCharacter(null);
  } catch (err) {
    toast(err.message || String(err), true);
  }
});

$("#btnCharDelete").addEventListener("click", async () => {
  const id = state.activeCharacterId || $("#charSelect").value;
  if (!id) {
    toast("삭제할 캐릭터가 없습니다.", true);
    return;
  }
  if (!confirm("이 캐릭터를 삭제할까요?")) return;
  try {
    await api(`/api/characters/${id}`, { method: "DELETE" });
    state.activeCharacterId = null;
    await loadCharacters();
    toast("캐릭터 삭제됨");
  } catch (err) {
    toast(err.message || String(err), true);
  }
});

$("#charUpload").addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  const name = prompt("캐릭터 이름", file.name.replace(/\.[^.]+$/, "")) || "Upload";
  const fd = new FormData();
  fd.append("file", file);
  fd.append("name", name);
  fd.append("set_active", "true");
  setLoading(true, "참조 사진 등록 중…");
  try {
    const data = await api("/api/characters/upload", { method: "POST", body: fd });
    state.activeCharacterId = data.character?.id || data.active_character_id;
    await loadCharacters();
    toast(`「${data.character?.name || name}」 업로드·고정 완료`);
  } catch (err) {
    toast(err.message || String(err), true);
  } finally {
    setLoading(false);
    e.target.value = "";
  }
});

/* Presets */
async function loadPresets() {
  const q = state.category === "all" ? "" : `?category=${encodeURIComponent(state.category)}`;
  const data = await api(`/api/presets${q}`);
  state.presets = data.presets;
  state.categories = data.categories;
  renderCategories();
  renderPresets();
}

function renderCategories() {
  const root = $("#categoryFilters");
  const cats = ["all", ...state.categories];
  root.innerHTML = cats
    .map(
      (c) =>
        `<button type="button" class="chip ${state.category === c ? "active" : ""}" data-cat="${c}">${
          c === "all" ? "전체" : escapeHtml(c)
        }</button>`
    )
    .join("");
  root.querySelectorAll(".chip").forEach((btn) => {
    btn.addEventListener("click", async () => {
      state.category = btn.dataset.cat;
      await loadPresets();
    });
  });
}

function filteredPresets() {
  const q = (state.search || "").trim().toLowerCase();
  if (!q) return state.presets;
  return state.presets.filter((p) => {
    const hay = [
      p.title,
      p.prompt_preview,
      String(p.id),
      ...(p.categories || []),
    ]
      .join(" ")
      .toLowerCase();
    return hay.includes(q);
  });
}

function renderPresets() {
  const grid = $("#presetGrid");
  const list = filteredPresets();
  const count = $("#presetCount");
  if (count) {
    count.textContent =
      list.length === state.presets.length
        ? `프리셋 ${list.length}개`
        : `검색 결과 ${list.length}개 / 전체 ${state.presets.length}개`;
  }
  if (!list.length) {
    grid.innerHTML = `<p class="empty">${state.search ? "검색 결과가 없습니다." : "프리셋이 없습니다."}</p>`;
    return;
  }
  grid.innerHTML = list
    .map(
      (p) => `
    <article class="preset-card" data-id="${p.id}">
      <div class="meta">
        <span class="badge">#${p.id}</span>
        <span class="cat">${escapeHtml(p.aspect_ratio || "3:4")}</span>
      </div>
      <h3>${escapeHtml(p.title)}</h3>
      <div class="cats">${(p.categories || [])
        .map((c) => `<span class="cat">${escapeHtml(c)}</span>`)
        .join("")}</div>
      <p>${escapeHtml(p.prompt_preview)}</p>
      <button type="button" class="btn primary" data-gen="${p.id}">생성</button>
    </article>`
    )
    .join("");

  grid.querySelectorAll("[data-gen]").forEach((btn) => {
    btn.addEventListener("click", () => generatePreset(Number(btn.dataset.gen)));
  });
}

$("#presetSearch")?.addEventListener("input", (e) => {
  state.search = e.target.value || "";
  renderPresets();
});

async function generatePreset(id) {
  setLoading(true, state.activeCharacterId ? "인물 유지로 프리셋 생성…" : "프리셋 생성…");
  try {
    const aspect = globalAspect() || null;
    const model = globalModel();
    const data = await api("/api/generate/preset", {
      method: "POST",
      body: JSON.stringify({
        preset_id: id,
        aspect_ratio: aspect,
        model,
        n: 1,
        ...characterPayload(),
        ...intensityPayload(),
      }),
    });
    showResult(data);
    toast(`프리셋 #${id} 완료${data.mode === "edit" ? " (인물 유지)" : ""}`);
  } catch (err) {
    toast(err.message || String(err), true);
  } finally {
    setLoading(false);
  }
}

/* Builder — expanded slots */
const FIELD_MAP = [
  ["subject_id", "subjects", "Subject"],
  ["expression_id", "expressions", "Expression"],
  ["pose_id", "poses", "Pose"],
  ["framing_id", "framings", "Framing"],
  ["hair_id", "hair", "Hair"],
  ["location_id", "locations", "Location"],
  ["wardrobe_id", "wardrobes", "Wardrobe"],
  ["lighting_id", "lightings", "Lighting"],
  ["mood_id", "moods", "Mood"],
  ["camera_id", "cameras", "Camera"],
  ["film_id", "films", "Film"],
];

const SLOT_ID_MAP = [
  ["subject_id", "subject"],
  ["expression_id", "expression"],
  ["pose_id", "pose"],
  ["framing_id", "framing"],
  ["hair_id", "hair"],
  ["location_id", "location"],
  ["wardrobe_id", "wardrobe"],
  ["lighting_id", "lighting"],
  ["mood_id", "mood"],
  ["camera_id", "camera"],
  ["film_id", "film"],
];

async function loadBuilder() {
  state.options = await api("/api/builder-options");
  const root = $("#builderFields");
  root.innerHTML = FIELD_MAP.map(([name, key, label]) => {
    const opts = (state.options[key] || [])
      .map((o) => `<option value="${o.id}">${escapeHtml(o.label || o.id)}</option>`)
      .join("");
    if (!opts) {
      return `<label class="muted-slot">${label}<select id="f_${name}" disabled><option>—</option></select></label>`;
    }
    return `<label>${label}<select id="f_${name}">${opts}</select></label>`;
  }).join("");

  const principles = await api("/api/principles");
  $("#principlesList").innerHTML = (principles.principles || [])
    .map(
      (p) =>
        `<li><strong>${escapeHtml(p.name_ko)}</strong> — ${(p.keywords || [])
          .slice(0, 4)
          .map(escapeHtml)
          .join(", ")}</li>`
    )
    .join("");
}

function collectBuilderBody(previewOnly = false) {
  const aspect = globalAspect() || "3:4";
  const body = {
    extra: $("#extra").value || "",
    aspect_ratio: aspect,
    model: globalModel(),
    n: 1,
    preview_only: previewOnly,
    ...characterPayload(),
    ...intensityPayload(),
  };
  for (const [name] of FIELD_MAP) {
    const el = $(`#f_${name}`);
    body[name] = el && !el.disabled ? el.value || null : null;
  }
  return body;
}

async function previewCustom() {
  try {
    const data = await api("/api/generate/custom", {
      method: "POST",
      body: JSON.stringify(collectBuilderBody(true)),
    });
    $("#promptOut").value = data.prompt || "";
    state.lastPrompt = data.prompt || "";
  } catch (err) {
    toast(err.message || String(err), true);
  }
}

async function generateCustom() {
  setLoading(true, state.activeCharacterId ? "인물 유지로 커스텀 생성…" : "커스텀 생성…");
  try {
    const data = await api("/api/generate/custom", {
      method: "POST",
      body: JSON.stringify(collectBuilderBody(false)),
    });
    $("#promptOut").value = data.prompt || "";
    showResult(data);
    toast(`커스텀 완료${data.mode === "edit" ? " (인물 유지)" : ""}`);
  } catch (err) {
    toast(err.message || String(err), true);
  } finally {
    setLoading(false);
  }
}

async function generateRandom() {
  setLoading(true, state.activeCharacterId ? "인물 유지 랜덤…" : "랜덤 생성…");
  try {
    const data = await api("/api/generate/random", {
      method: "POST",
      body: JSON.stringify({
        aspect_ratio: globalAspect() || "3:4",
        model: globalModel(),
        n: 1,
        preview_only: false,
        ...characterPayload(),
        ...intensityPayload(),
      }),
    });
    $("#promptOut").value = data.prompt || "";
    if (data.slots) {
      for (const [name, key] of SLOT_ID_MAP) {
        const el = $(`#f_${name}`);
        if (el && data.slots[key]?.id) el.value = data.slots[key].id;
      }
    }
    showResult(data);
    toast(`랜덤 완료${data.mode === "edit" ? " (인물 유지)" : ""}`);
  } catch (err) {
    toast(err.message || String(err), true);
  } finally {
    setLoading(false);
  }
}

$("#btnPreview").addEventListener("click", previewCustom);
$("#btnGenerateCustom").addEventListener("click", generateCustom);
$("#btnRandom").addEventListener("click", generateRandom);

/* Gallery */
async function loadGallery() {
  const data = await api("/api/gallery?limit=80");
  const grid = $("#galleryGrid");
  const items = data.items || [];
  if (!items.length) {
    grid.innerHTML = `<p class="empty">아직 생성된 이미지가 없습니다.</p>`;
    return;
  }
  grid.innerHTML = items
    .map(
      (item) => `
    <article class="g-item" data-id="${item.id}">
      <img src="${item.url}" alt="${escapeHtml(item.title || "")}" loading="lazy" />
      <div class="cap">
        ${item.character_id ? "🔒 " : ""}${escapeHtml(item.source || "")}
        · ${escapeHtml((item.created_at || "").slice(0, 16).replace("T", " "))}
        ${item.mode === "edit" ? " · edit" : ""}
      </div>
      <button type="button" class="btn ghost mini" data-lock="${item.id}">이 인물로 고정</button>
    </article>`
    )
    .join("");

  grid.querySelectorAll(".g-item").forEach((el) => {
    el.querySelector("img")?.addEventListener("click", () => {
      const item = items.find((x) => x.id === el.dataset.id);
      if (item) showResult({ images: [item], prompt: item.prompt, mode: item.mode, character_id: item.character_id });
    });
  });
  grid.querySelectorAll("[data-lock]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      lockFromGallery(btn.dataset.lock);
    });
  });
}

$("#btnRefreshGallery").addEventListener("click", loadGallery);

/* Boot */
(async function init() {
  try {
    await Promise.all([loadPresets(), loadBuilder(), loadCharacters(), loadIntensity()]);
  } catch (err) {
    toast(err.message || String(err), true);
  }
})();
