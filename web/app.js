const $ = (id) => document.getElementById(id);
const labels = {
  distant_major_road: "More than 25 m from major road",
  near_equal_candidates: "Near-equal road candidates",
  missing_equipment_attribute: "Missing equipment attribute",
  coincident_signal: "Coincident source signal",
  unshared_endpoint: "Unshared endpoint",
  near_endpoint_gap: "Near endpoint gap",
  self_intersection: "Self-intersection",
  duplicate_geometry: "Duplicate geometry",
};
const maps = [$("source-map"), $("review-map")];
let meta,
  saved,
  asset,
  analysis,
  selected,
  queue = [],
  roads = [],
  selectedRoad;
let center = [285174, 5659633],
  metresPerPixel = 2,
  ready = false,
  busy = false,
  dirty = false;
let assetEpoch = 0,
  previewEpoch = 0,
  mapEpoch = 0,
  mapAbort,
  mapTimer,
  publicationTimer;
let publicationStatusEpoch = 0,
  publicationRequestEpoch = 0,
  activePublication;

function publicationStatus(text, publicationId = null) {
  publicationStatusEpoch++;
  activePublication = publicationId;
  $("publish-status").textContent = text;
}

function message(text, error = false) {
  $("status").textContent = text;
  $("status").classList.toggle("error", error);
}
function html(text) {
  return String(text).replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
}
function fmt(value, digits = 2) {
  return Number(value).toLocaleString("en-CA", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}
async function api(path, body, signal) {
  const response = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || `HTTP ${response.status}`);
  return value;
}
function envelope() {
  return {
    request_id: crypto.randomUUID().replaceAll("-", ""),
    expected_revision: saved.revision,
    snapshot: meta.snapshot,
  };
}
function enable() {
  for (const node of document.querySelectorAll(
    ".command-bar button,.command-bar input,.command-bar select,#source-open,#handoff-open,#reload,#review-toggle",
  ))
    node.disabled = !ready || busy;
  for (const id of [
    "decision",
    "note",
    "save",
    "discard",
    "record-open",
    "nudge",
    "preview-proposal",
    "easting",
    "northing",
  ])
    $(id).disabled = !ready || busy || !asset;
  $("publish").disabled = !ready || busy;
}
function markDraft() {
  dirty = true;
  $("draft-state").textContent = "Unsaved draft";
  $("proposal-inputs").hidden = $("decision").value !== "propose";
}
function setInspection(open) {
  $("inspection").hidden = !open;
  $("review-toggle").setAttribute("aria-expanded", String(open));
  $("review-toggle").textContent = open
    ? "Close asset review"
    : "Review selected asset";
}
function refreshQueue() {
  const filter = $("filter").value;
  queue = meta.signals.filter(
    (row) =>
      filter === "all" ||
      (filter === "reviewed"
        ? !!saved.decisions[row.id]
        : row.flags.includes(filter)),
  );
  const at = queue.findIndex((row) => row.id === selected);
  $("queue-count").textContent =
    `${at < 0 ? "—" : at + 1} / ${queue.length.toLocaleString("en-CA")}`;
}
function renderAnalysis() {
  if (!asset || !analysis) return;
  const row = meta.signals.find((v) => v.id === selected);
  $("asset-id").textContent = `SIGNAL ${selected}`;
  $("asset-heading").textContent = row.name;
  $("selected-number").textContent = `SIGNAL ${selected}`;
  $("selected-name").textContent = row.name;
  $("flags").innerHTML =
    analysis.flags
      .map((flag) => `<span class="flag">${html(labels[flag] || flag)}</span>`)
      .join("") ||
    '<span class="scope-note">No configured proximity or attribute flags.</span>';
  $("source-coordinates").textContent =
    `${fmt(analysis.source_xy[0])} E / ${fmt(analysis.source_xy[1])} N`;
  $("review-coordinates").textContent =
    `${fmt(analysis.review_xy[0])} E / ${fmt(analysis.review_xy[1])} N`;
  const proposed = $("decision").value === "propose";
  $("movement").textContent = proposed
    ? `${fmt(analysis.movement_m)} m authored movement · ${dirty ? "draft" : "saved"}`
    : "Publisher coordinate retained";
  $("review-marker").textContent = proposed
    ? `Authored proposal${dirty ? " · draft" : ""}`
    : "Publisher location";
  $("gap-caption").textContent = proposed
    ? "Review coordinate"
    : "Source coordinate";
  $("candidates").innerHTML = analysis.candidates
    .map(
      (candidate) =>
        `<tr class="${candidate.id === selectedRoad ? "highlight" : ""}"><td><button data-road="${html(candidate.id)}"><small>${html(candidate.id)}</small>${html(candidate.name)}</button></td><td>${fmt(candidate.distance_m)} m</td><td>${candidate.flags.map((flag) => html(labels[flag] || flag)).join(", ") || "No configured flags"}</td></tr>`,
    )
    .join("");
  drawMaps();
}
async function selectAsset(identifier, open = true, force = false) {
  if (!ready || busy) return;
  if (dirty && !force) {
    message(
      "Save or discard the current draft before selecting another asset.",
      true,
    );
    setInspection(true);
    return;
  }
  const epoch = ++assetEpoch;
  ++previewEpoch;
  busy = true;
  enable();
  try {
    const result = await api(`/api/asset?id=${encodeURIComponent(identifier)}`);
    if (epoch !== assetEpoch) return;
    selected = identifier;
    asset = result;
    analysis = result.analysis;
    const decision = saved.decisions[identifier] || {
      status: "unreviewed",
      note: "",
      proposed: null,
    };
    $("decision").value = decision.status;
    $("note").value = decision.note;
    const coordinate = decision.proposed || analysis.source_xy;
    $("easting").value = coordinate[0];
    $("northing").value = coordinate[1];
    $("proposal-inputs").hidden = decision.status !== "propose";
    if (decision.proposed)
      analysis = await api("/api/inspect", {
        asset_id: identifier,
        proposed: decision.proposed,
      });
    dirty = false;
    $("draft-state").textContent = "Saved layer";
    selectedRoad = analysis.candidates[0]?.id;
    center = [...analysis.source_xy];
    metresPerPixel = 1.25;
    refreshQueue();
    renderAnalysis();
    requestMap();
    if (open) setInspection(true);
    message(
      `Signal ${identifier} · ${analysis.candidates.length} contextual road candidates`,
    );
  } catch (error) {
    message(error.message, true);
  } finally {
    if (epoch === assetEpoch) {
      busy = false;
      enable();
    }
  }
}
async function previewProposal() {
  if (!asset || busy) return;
  const identifier = selected,
    epoch = ++previewEpoch;
  const proposed =
    $("decision").value === "propose"
      ? [Number($("easting").value), Number($("northing").value)]
      : null;
  if (proposed && (!$("easting").value.trim() || !$("northing").value.trim())) {
    message("Enter both projected coordinates.", true);
    return;
  }
  try {
    const result = await api("/api/inspect", {
      asset_id: identifier,
      proposed,
    });
    if (selected !== identifier || epoch !== previewEpoch) return;
    analysis = result;
    selectedRoad = result.candidates[0]?.id;
    renderAnalysis();
    message(
      proposed
        ? "Proposal inspected. Save review to include it in a handoff."
        : "Publisher coordinate retained in this draft.",
    );
  } catch (error) {
    if (epoch === previewEpoch) message(error.message, true);
  }
}
function boundsFor(canvas) {
  const box = canvas.getBoundingClientRect();
  return [
    center[0] - (box.width * metresPerPixel) / 2,
    center[1] - (box.height * metresPerPixel) / 2,
    center[0] + (box.width * metresPerPixel) / 2,
    center[1] + (box.height * metresPerPixel) / 2,
  ];
}
function requestMap() {
  clearTimeout(mapTimer);
  const epoch = ++mapEpoch;
  mapAbort?.abort();
  drawMaps();
  mapTimer = setTimeout(async () => {
    mapAbort = new AbortController();
    const all = maps.map(boundsFor);
    const bounds = [
      Math.min(...all.map((v) => v[0])),
      Math.min(...all.map((v) => v[1])),
      Math.max(...all.map((v) => v[2])),
      Math.max(...all.map((v) => v[3])),
    ];
    const margin = metresPerPixel * 100;
    bounds[0] -= margin;
    bounds[1] -= margin;
    bounds[2] += margin;
    bounds[3] += margin;
    try {
      const value = await api(
        `/api/map?bounds=${bounds.join(",")}`,
        undefined,
        mapAbort.signal,
      );
      if (epoch !== mapEpoch) return;
      roads = value.roads;
      $("map-status").textContent =
        `${roads.length.toLocaleString("en-CA")} major-road segments in map window`;
      drawMaps();
    } catch (error) {
      if (error.name !== "AbortError" && epoch === mapEpoch) {
        roads = [];
        $("map-status").textContent = error.message;
        drawMaps();
      }
    }
  }, 90);
}
function mapPoint(canvas, xy) {
  const box = canvas.getBoundingClientRect();
  return [
    (xy[0] - center[0]) / metresPerPixel + box.width / 2,
    (center[1] - xy[1]) / metresPerPixel + box.height / 2,
  ];
}
function drawMaps() {
  for (const [index, canvas] of maps.entries()) {
    const box = canvas.getBoundingClientRect(),
      ratio = Math.min(devicePixelRatio || 1, 2);
    const width = Math.round(box.width * ratio),
      height = Math.round(box.height * ratio);
    if (!width || !height) continue;
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, box.width, box.height);
    const bounds = boundsFor(canvas),
      grid = metresPerPixel > 5 ? 500 : 100;
    ctx.strokeStyle = "#1d2a32";
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let x = Math.ceil(bounds[0] / grid) * grid; x < bounds[2]; x += grid) {
      const p = mapPoint(canvas, [x, center[1]]);
      ctx.moveTo(p[0], 0);
      ctx.lineTo(p[0], box.height);
    }
    for (let y = Math.ceil(bounds[1] / grid) * grid; y < bounds[3]; y += grid) {
      const p = mapPoint(canvas, [center[0], y]);
      ctx.moveTo(0, p[1]);
      ctx.lineTo(box.width, p[1]);
    }
    ctx.stroke();
    const roadPath = (road) => {
      ctx.beginPath();
      for (const [i, coordinate] of road.xy.entries()) {
        const p = mapPoint(canvas, coordinate);
        if (i) ctx.lineTo(...p);
        else ctx.moveTo(...p);
      }
      ctx.stroke();
    };
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.strokeStyle = "#43535e";
    ctx.lineWidth = 1.5;
    for (const road of roads) roadPath(road);
    ctx.strokeStyle = "#b6caca";
    ctx.lineWidth = 2.5;
    for (const road of roads) if (road.id === selectedRoad) roadPath(road);
    if (meta)
      for (const signal of meta.signals) {
        if (signal.id === selected) continue;
        const coordinate =
          (index && saved?.decisions[signal.id]?.proposed) || signal.xy;
        if (
          coordinate[0] < bounds[0] ||
          coordinate[0] > bounds[2] ||
          coordinate[1] < bounds[1] ||
          coordinate[1] > bounds[3]
        )
          continue;
        const p = mapPoint(canvas, coordinate);
        ctx.beginPath();
        ctx.arc(...p, 2.3, 0, Math.PI * 2);
        ctx.fillStyle = "#8f946c";
        ctx.fill();
      }
    if (analysis) {
      const coordinate = index ? analysis.review_xy : analysis.source_xy,
        p = mapPoint(canvas, coordinate),
        color = index ? "#96e5d5" : "#e8d989";
      if (index && analysis.movement_m) {
        const old = mapPoint(canvas, analysis.source_xy);
        ctx.strokeStyle = "#efadbd";
        ctx.lineWidth = 2;
        ctx.setLineDash([5, 4]);
        ctx.beginPath();
        ctx.moveTo(...old);
        ctx.lineTo(...p);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.strokeStyle = "#e8d989";
        ctx.strokeRect(old[0] - 4, old[1] - 4, 8, 8);
      }
      const paneAnalysis = index ? analysis : asset.analysis;
      const candidate = paneAnalysis.candidates.find(
        (v) => v.id === selectedRoad,
      );
      if (candidate) {
        const near = mapPoint(canvas, candidate.nearest_xy);
        ctx.strokeStyle = "#7f9b9e";
        ctx.setLineDash([3, 4]);
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(...p);
        ctx.lineTo(...near);
        ctx.stroke();
        ctx.setLineDash([]);
      }
      ctx.beginPath();
      ctx.arc(...p, 18, 0, Math.PI * 2);
      ctx.fillStyle = index ? "#96e5d51a" : "#e8d9891a";
      ctx.fill();
      ctx.strokeStyle = color;
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(...p, 6, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
      ctx.strokeStyle = "#101e23";
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.font = "13px Cousine";
      const text = `SIGNAL ${selected}`,
        textWidth = ctx.measureText(text).width;
      const left = Math.max(8, Math.min(box.width - textWidth - 22, p[0] + 25));
      const top = Math.max(75, Math.min(box.height - 70, p[1] - 22));
      ctx.fillStyle = "#17282feb";
      ctx.fillRect(left - 8, top - 17, textWidth + 16, 26);
      ctx.fillStyle = color;
      ctx.fillText(text, left, top);
    }
    // Label only a few visible road names, preserving a clear selected asset.
    const names = new Set();
    ctx.font = "12px Epilogue";
    for (const road of roads) {
      if (names.size >= 7 || names.has(road.name) || road.xy.length < 2)
        continue;
      const middle = road.xy[Math.floor(road.xy.length / 2)],
        p = mapPoint(canvas, middle);
      if (
        p[0] < 25 ||
        p[0] > box.width - 170 ||
        p[1] < 90 ||
        p[1] > box.height - 75 ||
        Math.hypot(p[0] - box.width / 2, p[1] - box.height / 2) < 90
      )
        continue;
      names.add(road.name);
      ctx.lineWidth = 4;
      ctx.strokeStyle = "#111c22";
      ctx.strokeText(road.name, ...p);
      ctx.fillStyle = "#9baeb7";
      ctx.fillText(road.name, ...p);
    }
    const scale = metresPerPixel > 5 ? 500 : metresPerPixel > 1.5 ? 100 : 50;
    const pixels = scale / metresPerPixel;
    ctx.strokeStyle = "#bdc8c4";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(box.width - pixels - 18, box.height - 22);
    ctx.lineTo(box.width - 18, box.height - 22);
    ctx.stroke();
    ctx.font = "12px Cousine";
    ctx.fillStyle = "#bdc8c4";
    ctx.fillText(`${scale} m`, box.width - pixels - 18, box.height - 30);
  }
  $("scale").textContent = `${fmt(metresPerPixel, 2)} m / screen px`;
}
function zoom(factor) {
  metresPerPixel = Math.max(0.2, Math.min(25, metresPerPixel * factor));
  requestMap();
}
for (const canvas of maps) {
  let drag;
  canvas.addEventListener("pointerdown", (event) => {
    if (!ready) return;
    drag = {
      x: event.clientX,
      y: event.clientY,
      center: [...center],
      moved: false,
    };
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove", (event) => {
    if (!drag) return;
    const dx = event.clientX - drag.x,
      dy = event.clientY - drag.y;
    drag.moved ||= Math.hypot(dx, dy) > 5;
    center = [
      drag.center[0] - dx * metresPerPixel,
      drag.center[1] + dy * metresPerPixel,
    ];
    drawMaps();
  });
  canvas.addEventListener("pointerup", (event) => {
    if (!drag) return;
    const moved = drag.moved;
    drag = null;
    canvas.releasePointerCapture(event.pointerId);
    if (moved) requestMap();
    else {
      const box = canvas.getBoundingClientRect(),
        point = [event.clientX - box.left, event.clientY - box.top];
      const index = maps.indexOf(canvas);
      const closest = meta.signals
        .map((row) => {
          const xy = (index && saved.decisions[row.id]?.proposed) || row.xy;
          const p = mapPoint(canvas, xy);
          return {
            id: row.id,
            distance: Math.hypot(p[0] - point[0], p[1] - point[1]),
          };
        })
        .sort((a, b) => a.distance - b.distance)[0];
      if (closest?.distance < 16) selectAsset(closest.id);
    }
  });
  canvas.addEventListener("pointercancel", () => {
    drag = null;
    requestMap();
  });
  canvas.addEventListener(
    "wheel",
    (event) => {
      if (!ready) return;
      event.preventDefault();
      zoom(event.deltaY > 0 ? 1.18 : 1 / 1.18);
    },
    { passive: false },
  );
  canvas.addEventListener("keydown", (event) => {
    if (!ready) return;
    const shifts = {
      ArrowLeft: [-1, 0],
      ArrowRight: [1, 0],
      ArrowUp: [0, 1],
      ArrowDown: [0, -1],
    };
    if (shifts[event.key]) {
      event.preventDefault();
      center = center.map(
        (v, i) => v + shifts[event.key][i] * 80 * metresPerPixel,
      );
      requestMap();
    } else if (["+", "=", "-"].includes(event.key)) {
      event.preventDefault();
      zoom(event.key === "-" ? 1.4 : 1 / 1.4);
    }
  });
}
new ResizeObserver(() => {
  if (ready) requestMap();
  else drawMaps();
}).observe($("source-map"));
new ResizeObserver(() => {
  if (ready) requestMap();
  else drawMaps();
}).observe($("review-map"));
$("zoom-in").onclick = () => zoom(1 / 1.4);
$("zoom-out").onclick = () => zoom(1.4);
$("recenter").onclick = () => {
  if (analysis) {
    center = [...analysis.source_xy];
    metresPerPixel = 1.25;
    requestMap();
  }
};
$("review-toggle").onclick = () => setInspection($("inspection").hidden);
$("filter").onchange = () => {
  refreshQueue();
  if (queue.length) selectAsset(queue[0].id, false);
  else message("No signals in this queue.");
};
for (const [id, direction] of [
  ["next", 1],
  ["previous", -1],
])
  $(id).onclick = () => {
    if (!queue.length) return;
    const at = queue.findIndex((v) => v.id === selected);
    selectAsset(
      queue[(Math.max(0, at) + direction + queue.length) % queue.length].id,
      false,
    );
  };
$("search-form").onsubmit = (event) => {
  event.preventDefault();
  if (!ready || busy) return;
  const text = $("search").value.trim().toLowerCase(),
    matches = meta.signals.filter(
      (row) => row.id === text || row.name.toLowerCase().includes(text),
    );
  if (!text) {
    message("Enter a signal ID or road name.");
    return;
  }
  if (matches.length === 1) {
    $("search-results").hidden = true;
    selectAsset(matches[0].id);
    return;
  }
  $("search-results").innerHTML =
    matches
      .slice(0, 40)
      .map(
        (row) =>
          `<button data-asset="${html(row.id)}">Signal ${html(row.id)}<small>${html(row.name)}</small></button>`,
      )
      .join("") || "<p>No matching source signals.</p>";
  $("search-results").hidden = false;
  message(
    `${matches.length} matches${matches.length > 40 ? "; first 40 shown" : ""}. Choose a source record.`,
  );
};
$("search-results").onclick = (event) => {
  const button = event.target.closest("[data-asset]");
  if (button) {
    $("search-results").hidden = true;
    selectAsset(button.dataset.asset);
  }
};
$("decision").onchange = () => {
  markDraft();
  return previewProposal();
};
for (const id of ["note", "easting", "northing"])
  $(id).addEventListener("input", () => {
    markDraft();
    if (id !== "note") {
      ++previewEpoch;
      $("draft-state").textContent = "Uninspected coordinate draft";
      message(
        "Coordinate inputs changed; Inspect proposal to update the review map.",
      );
    }
  });
$("nudge").onclick = () => {
  $("easting").value = Number($("easting").value) + 5;
  markDraft();
  return previewProposal();
};
$("preview-proposal").onclick = previewProposal;
$("discard").onclick = () => {
  dirty = false;
  selectAsset(selected, true, true);
};
$("decision-form").onsubmit = async (event) => {
  event.preventDefault();
  if (!ready || busy || !asset) return;
  const id = selected,
    status = $("decision").value,
    proposed =
      status === "propose"
        ? [Number($("easting").value), Number($("northing").value)]
        : null;
  if (proposed && (!$("easting").value.trim() || !$("northing").value.trim())) {
    message("Enter both projected coordinates.", true);
    return;
  }
  const body = {
    ...envelope(),
    asset_id: id,
    status,
    note: $("note").value,
    proposed,
  };
  busy = true;
  enable();
  ++previewEpoch;
  let committed = false;
  try {
    const result = await api("/api/decision", body);
    committed = true;
    saved.revision = result.revision;
    saved.decisions[id] = result.decision;
    dirty = false;
    $("revision").textContent = `Review revision ${saved.revision}`;
    analysis = await api("/api/inspect", { asset_id: id, proposed });
    $("draft-state").textContent = "Saved layer";
    renderAnalysis();
    refreshQueue();
    message(
      `Review revision ${saved.revision} saved. Publisher geometry remains unchanged.`,
    );
  } catch (error) {
    if (committed) {
      $("draft-state").textContent = "Saved; refresh required";
      $("review-marker").textContent = "Previous map inspection";
      $("gap-caption").textContent = "Previous inspection";
      message(
        `Review revision ${saved.revision} saved, but the map inspection could not refresh. Reload saved review. ${error.message}`,
        true,
      );
    } else {
      message(`${error.message}. Draft retained.`, true);
    }
  } finally {
    busy = false;
    enable();
  }
};
$("reload").onclick = async () => {
  if (!ready || busy) return;
  busy = true;
  enable();
  let reloaded = false;
  try {
    saved = await api("/api/state");
    reloaded = true;
    $("revision").textContent = `Review revision ${saved.revision}`;
    dirty = false;
  } catch (error) {
    message(error.message, true);
  } finally {
    busy = false;
    enable();
  }
  if (reloaded && selected)
    selectAsset(selected, !$("inspection").hidden, true);
};
$("record-open").onclick = () => {
  $("record-title").textContent = `Signal ${selected} · publisher record`;
  $("record-hash").textContent =
    `Decoded record SHA-256 ${asset.source_record_sha256}`;
  $("record-content").textContent = JSON.stringify(asset.source, null, 2);
  $("record-dialog").showModal();
};
$("candidates").onclick = async (event) => {
  const button = event.target.closest("[data-road]");
  if (!button) return;
  selectedRoad = button.dataset.road;
  renderAnalysis();
  const requestedRoad = selectedRoad,
    requestedAsset = selected;
  try {
    const record = await api(
      `/api/road?id=${encodeURIComponent(requestedRoad)}`,
    );
    if (selected !== requestedAsset || selectedRoad !== requestedRoad) return;
    $("topology").textContent =
      `Segment ${requestedRoad}: ${fmt(record.analysis.length_m)} m; exact start node ${record.analysis.start_node}, end node ${record.analysis.end_node}. ${record.analysis.flags.map((v) => labels[v] || v).join(", ") || "No configured geometry flags"}. Endpoint coincidence does not establish at-grade or utility connectivity.`;
  } catch (error) {
    message(error.message, true);
  }
};
for (const close of document.querySelectorAll("[data-close]"))
  close.onclick = () => close.closest("dialog").close();
$("source-open").onclick = () => $("source-dialog").showModal();
async function loadPublications() {
  const statusEpoch = publicationStatusEpoch,
    requestEpoch = ++publicationRequestEpoch;
  let rows;
  try {
    rows = await api("/api/publications");
  } catch (error) {
    if (
      requestEpoch === publicationRequestEpoch &&
      statusEpoch === publicationStatusEpoch
    )
      publicationStatus(error.message);
    return;
  }
  if (requestEpoch !== publicationRequestEpoch) return;
  $("package-count").textContent = rows.length ? `(${rows.length})` : "";
  $("publications").innerHTML =
    rows
      .map(
        (row) =>
          `<article class="publication"><div class="publication-header"><strong>Review revision ${row.revision}</strong><code>${html(row.state)}</code></div><p>${html(row.id)} · ${html(row.detail)}</p>${row.state === "completed" ? `<a href="/api/publications/${row.id}/download">Download GeoPackage / DXF package</a>` : ["queued", "running"].includes(row.state) ? `<button data-cancel="${row.id}">Cancel handoff</button>` : ""}</article>`,
      )
      .join("") || "<p>No published handoffs yet.</p>";
  const active = rows.find((row) => row.id === activePublication);
  if (active && statusEpoch === publicationStatusEpoch) {
    if (active.state === "completed")
      publicationStatus(
        `Saved revision ${active.revision} handoff completed. Download is ready.`,
      );
    else if (["failed", "interrupted", "cancelled"].includes(active.state))
      publicationStatus(
        `Saved revision ${active.revision} handoff ${active.state}: ${active.detail}`,
      );
  }
  clearTimeout(publicationTimer);
  if (rows.some((row) => ["queued", "running"].includes(row.state)))
    publicationTimer = setTimeout(loadPublications, 700);
}
$("handoff-open").onclick = () => {
  $("handoff-dialog").showModal();
  $("publish").textContent = `Build saved revision ${saved.revision}`;
  loadPublications();
};
$("publish").onclick = async () => {
  if (!ready || busy) return;
  busy = true;
  enable();
  try {
    const result = await api("/api/publications", envelope());
    publicationStatus(
      `Building saved revision ${result.revision}. You can continue reviewing; this package keeps its admitted revision.`,
      result.publication_id,
    );
    await loadPublications();
  } catch (error) {
    publicationStatus(error.message);
  } finally {
    busy = false;
    enable();
  }
};
$("publications").onclick = async (event) => {
  const button = event.target.closest("[data-cancel]");
  if (!button) return;
  button.disabled = true;
  try {
    await api(`/api/publications/${button.dataset.cancel}/cancel`, {});
    publicationStatus("Cancellation requested.", button.dataset.cancel);
    await loadPublications();
  } catch (error) {
    publicationStatus(error.message);
    button.disabled = false;
  }
};

async function boot() {
  try {
    [meta, saved] = await Promise.all([api("/api/meta"), api("/api/state")]);
    if (saved.snapshot !== meta.snapshot)
      throw new Error("Review and source snapshots differ");
    $("revision").textContent = `Review revision ${saved.revision}`;
    $("topology").textContent =
      `${meta.summary.exact_endpoint_nodes.toLocaleString("en-CA")} distinct exact endpoints, ${meta.summary.exact_endpoint_components} geometric components. ${meta.summary.road_flags.unshared_endpoint || 0} segments have an unshared endpoint; ${meta.summary.road_flags.duplicate_geometry || 0} have coincident duplicate geometry. These are geometric review flags, not faults in a utility network.`;
    $("source-content").innerHTML =
      `<div class="source-grid"><section><h3>Traffic signals</h3><p>${meta.summary.signals.toLocaleString("en-CA")} publisher records, identified by unitid.</p><a href="https://data.calgary.ca/Health-and-Safety/Traffic-Signals/qr97-4jvx/about_data" target="_blank" rel="noreferrer">City of Calgary dataset</a></section><section><h3>Major-road network</h3><p>${meta.summary.road_segments.toLocaleString("en-CA")} line segments / ${meta.summary.road_vertices.toLocaleString("en-CA")} original vertices.</p><a href="https://data.calgary.ca/Transportation-Transit/Major-Road-Network/tqjs-vnhy" target="_blank" rel="noreferrer">City of Calgary dataset</a></section></div><p>Publisher geometry: EPSG:4326, longitude then latitude. Analysis and handoff: EPSG:32612, WGS 84 / UTM zone 12N, easting then northing in metres. No NAD83 datum inference. This common city-wide projection is not a survey-accuracy claim.</p><p>Exact publisher response pages, stable-key pagination, before/after counts and update markers are frozen. Equipment attributes retain missing values; major-road proximity does not prove a signal is misplaced.</p><p class="hash">Snapshot SHA-256 ${html(meta.snapshot)}</p><p>${html(meta.manifest.attribution)}</p><a href="https://data.calgary.ca/stories/s/u45n-7awa/" target="_blank" rel="noreferrer">Open Government Licence – City of Calgary</a>`;
    ready = true;
    enable();
    refreshQueue();
    // The first viewport uses an actual central-city source signal, not an authored coordinate.
    const central = meta.signals
      .slice()
      .sort(
        (a, b) =>
          Math.hypot(a.xy[0] - 285174, a.xy[1] - 5659633) -
          Math.hypot(b.xy[0] - 285174, b.xy[1] - 5659633),
      )[0];
    await selectAsset(central.id, false);
    await document.fonts.ready;
    drawMaps();
  } catch (error) {
    ready = false;
    enable();
    message(
      `Initialization failed: ${error.message}. Reload the page after checking the local service.`,
      true,
    );
  }
}
boot();
