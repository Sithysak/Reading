(function () {
  if (!window.PDF_READER_INIT || typeof pdfjsLib === "undefined") return;

  pdfjsLib.GlobalWorkerOptions.workerSrc =
    "https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js";

  let currentBookId = window.PDF_READER_INIT.bookId;
  let pdfDoc = null;
  let currentPage = window.PDF_READER_INIT.startPage || 1;
  let scale = window.innerWidth < 640 ? 0.9 : 1.25;
  let renderTask = null;

  // Drawing state
  let activeTool = "read"; // read | highlighter | pen
  let activeColor = "#facc15";
  let isDrawing = false;
  let currentStroke = null;
  let pageStrokes = [];

  // DOM Elements
  const bookSelect = document.getElementById("pdf-book-select");
  const fileInput = document.getElementById("pdf-file-input");
  const fileInputEmpty = document.getElementById("pdf-file-input-empty");
  const emptyState = document.getElementById("pdf-empty-state");
  const stageWrapper = document.getElementById("pdf-stage-wrapper");
  const pdfCanvas = document.getElementById("pdf-canvas");
  const drawCanvas = document.getElementById("draw-canvas");
  const pdfCtx = pdfCanvas.getContext("2d");
  const drawCtx = drawCanvas.getContext("2d");

  const pageNumInput = document.getElementById("page-num-input");
  const pageCountLabel = document.getElementById("page-count-label");
  const zoomLabel = document.getElementById("zoom-label");
  const saveIndicator = document.getElementById("save-indicator");
  const clipFormBar = document.getElementById("clip-form-bar");
  const clipLabelInput = document.getElementById("clip-label-input");
  const clipNoteInput = document.getElementById("clip-note-input");
  const clipsList = document.getElementById("clips-list");
  const clipsCount = document.getElementById("clips-count");

  // --- IndexedDB for local large PDF storage per book ---
  function openPdfDB() {
    return new Promise((resolve, reject) => {
      const req = indexedDB.open("pagepulse_pdfs", 1);
      req.onupgradeneeded = () => {
        if (!req.result.objectStoreNames.contains("files")) {
          req.result.createObjectStore("files");
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  }

  async function savePdfLocally(bookId, arrayBuffer) {
    try {
      const db = await openPdfDB();
      return new Promise((resolve, reject) => {
        const tx = db.transaction("files", "readwrite");
        tx.objectStore("files").put(arrayBuffer, "book_" + bookId);
        tx.oncomplete = () => resolve();
        tx.onerror = () => reject(tx.error);
      });
    } catch (err) {
      console.warn("Could not cache PDF in IndexedDB:", err);
    }
  }

  async function loadPdfLocally(bookId) {
    try {
      const db = await openPdfDB();
      return new Promise((resolve, reject) => {
        const tx = db.transaction("files", "readonly");
        const req = tx.objectStore("files").get("book_" + bookId);
        req.onsuccess = () => resolve(req.result || null);
        req.onerror = () => reject(req.error);
      });
    } catch (err) {
      return null;
    }
  }

  // --- Load & Render PDF ---
  async function loadPdfFromBuffer(buffer, syncTotalPages) {
    const copy = buffer.slice(0);
    pdfDoc = await pdfjsLib.getDocument({ data: copy }).promise;
    pageCountLabel.textContent = pdfDoc.numPages;
    pageNumInput.max = pdfDoc.numPages;

    emptyState.classList.add("hidden");
    stageWrapper.classList.remove("hidden");

    if (currentPage < 1 || currentPage > pdfDoc.numPages) {
      currentPage = 1;
    }

    if (syncTotalPages) {
      fetch(`/api/books/${currentBookId}/pdf/progress`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ total_pages: pdfDoc.numPages, current_page: currentPage }),
      }).catch(() => {});
    }

    await renderPage(currentPage);
  }

  async function renderPage(num) {
    if (!pdfDoc) return;
    currentPage = Math.max(1, Math.min(num, pdfDoc.numPages));
    pageNumInput.value = currentPage;
    zoomLabel.textContent = Math.round(scale * 100) + "%";

    if (renderTask) {
      try {
        renderTask.cancel();
      } catch (e) {}
    }

    const page = await pdfDoc.getPage(currentPage);
    const viewport = page.getViewport({ scale: scale });

    pdfCanvas.width = viewport.width;
    pdfCanvas.height = viewport.height;
    drawCanvas.width = viewport.width;
    drawCanvas.height = viewport.height;

    renderTask = page.render({ canvasContext: pdfCtx, viewport: viewport });
    try {
      await renderTask.promise;
    } catch (e) {
      if (e && e.name === "RenderingCancelledException") return;
    }

    await loadAnnotations(currentPage);

    // Sync current page progress to Flask DB
    fetch(`/api/books/${currentBookId}/pdf/progress`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ current_page: currentPage }),
    }).catch(() => {});
  }

  // --- Annotations (Draw & Highlight) ---
  function redrawStrokes() {
    drawCtx.clearRect(0, 0, drawCanvas.width, drawCanvas.height);
    for (const stroke of pageStrokes) {
      if (!stroke.points || stroke.points.length < 2) continue;
      drawCtx.save();
      drawCtx.beginPath();
      drawCtx.lineCap = "round";
      drawCtx.lineJoin = "round";
      drawCtx.strokeStyle = stroke.color || "#facc15";
      if (stroke.tool === "highlighter") {
        drawCtx.globalAlpha = 0.35;
        drawCtx.lineWidth = Math.max(12, drawCanvas.width * 0.022);
      } else {
        drawCtx.globalAlpha = 0.95;
        drawCtx.lineWidth = Math.max(2.5, drawCanvas.width * 0.0045);
      }
      drawCtx.moveTo(stroke.points[0].x * drawCanvas.width, stroke.points[0].y * drawCanvas.height);
      for (let i = 1; i < stroke.points.length; i++) {
        drawCtx.lineTo(stroke.points[i].x * drawCanvas.width, stroke.points[i].y * drawCanvas.height);
      }
      drawCtx.stroke();
      drawCtx.restore();
    }
  }

  async function loadAnnotations(pageNum) {
    try {
      const res = await fetch(`/api/books/${currentBookId}/annotations/${pageNum}`);
      const data = await res.json();
      pageStrokes = Array.isArray(data.strokes) ? data.strokes : [];
      redrawStrokes();
    } catch (e) {
      pageStrokes = [];
      redrawStrokes();
    }
  }

  async function saveAnnotations() {
    saveIndicator.textContent = "Saving...";
    try {
      await fetch(`/api/books/${currentBookId}/annotations/${currentPage}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ strokes: pageStrokes }),
      });
      saveIndicator.textContent = "✓ Saved";
      setTimeout(() => {
        if (saveIndicator.textContent === "✓ Saved") saveIndicator.textContent = "";
      }, 1500);
    } catch (e) {
      saveIndicator.textContent = "Offline";
    }
  }

  function getNormalizedPoint(e) {
    const rect = drawCanvas.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width)),
      y: Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height)),
    };
  }

  function updateDrawCursor() {
    if (activeTool === "read") {
      drawCanvas.style.pointerEvents = "none";
      drawCanvas.style.touchAction = "auto";
    } else {
      drawCanvas.style.pointerEvents = "auto";
      drawCanvas.style.touchAction = "none";
      drawCanvas.style.cursor = "crosshair";
    }
  }

  drawCanvas.addEventListener("pointerdown", (e) => {
    if (activeTool === "read") return;
    e.preventDefault();
    drawCanvas.setPointerCapture(e.pointerId);
    isDrawing = true;
    const pt = getNormalizedPoint(e);
    currentStroke = {
      tool: activeTool,
      color: activeColor,
      points: [pt, pt],
    };
    pageStrokes.push(currentStroke);
    redrawStrokes();
  });

  drawCanvas.addEventListener("pointermove", (e) => {
    if (!isDrawing || !currentStroke) return;
    e.preventDefault();
    currentStroke.points.push(getNormalizedPoint(e));
    redrawStrokes();
  });

  function finishStroke() {
    if (!isDrawing) return;
    isDrawing = false;
    currentStroke = null;
    saveAnnotations();
  }

  drawCanvas.addEventListener("pointerup", finishStroke);
  drawCanvas.addEventListener("pointercancel", finishStroke);

  // --- Clips / Bookmarks ---
  function renderClips(clips) {
    clipsCount.textContent = `${clips.length} saved`;
    if (!clips.length) {
      clipsList.innerHTML =
        '<p class="text-xs text-slate-400">No clips yet. Tap <strong>📌 Clip Where I Reached</strong> to bookmark your exact spot.</p>';
      return;
    }
    clipsList.innerHTML = clips
      .map(
        (c) => `
        <div class="p-2.5 rounded-xl bg-slate-800/70 border border-slate-700/60 space-y-1">
          <div class="flex items-center justify-between gap-2">
            <button type="button" onclick="jumpToPdfPage(${c.page_number})" class="text-left text-xs font-semibold text-amber-300 hover:underline">
              Page ${c.page_number} · ${escapeHtml(c.label)}
            </button>
            <button type="button" onclick="deleteClip(${c.id})" class="text-[11px] text-slate-500 hover:text-rose-400">✕</button>
          </div>
          ${c.note ? `<p class="text-[11px] text-slate-300">${escapeHtml(c.note)}</p>` : ""}
          <div class="text-[10px] text-slate-500">${c.created_at}</div>
        </div>
      `
      )
      .join("");
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function refreshClips() {
    const res = await fetch(`/api/books/${currentBookId}/clips`);
    const data = await res.json();
    if (data.ok) renderClips(data.clips);
  }

  window.jumpToPdfPage = function (pageNum) {
    if (pdfDoc) {
      renderPage(pageNum);
    } else {
      currentPage = pageNum;
      pageNumInput.value = pageNum;
    }
  };

  window.deleteClip = async function (clipId) {
    await fetch(`/api/clips/${clipId}`, { method: "DELETE" });
    refreshClips();
  };

  // --- UI Event Listeners ---
  async function handleFileSelected(e) {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const buffer = await file.arrayBuffer();
    await savePdfLocally(currentBookId, buffer);
    await loadPdfFromBuffer(buffer, true);
  }

  if (fileInput) fileInput.addEventListener("change", handleFileSelected);
  if (fileInputEmpty) fileInputEmpty.addEventListener("change", handleFileSelected);

  if (bookSelect) {
    bookSelect.addEventListener("change", () => {
      window.location.href = "/books/" + bookSelect.value + "/pdf";
    });
  }

  document.getElementById("btn-prev-page").addEventListener("click", () => {
    if (pdfDoc && currentPage > 1) renderPage(currentPage - 1);
  });

  document.getElementById("btn-next-page").addEventListener("click", () => {
    if (pdfDoc && currentPage < pdfDoc.numPages) renderPage(currentPage + 1);
  });

  pageNumInput.addEventListener("change", () => {
    const val = parseInt(pageNumInput.value, 10);
    if (pdfDoc && !isNaN(val)) renderPage(val);
  });

  document.getElementById("btn-zoom-in").addEventListener("click", () => {
    scale = Math.min(2.5, +(scale + 0.15).toFixed(2));
    if (pdfDoc) renderPage(currentPage);
  });

  document.getElementById("btn-zoom-out").addEventListener("click", () => {
    scale = Math.max(0.5, +(scale - 0.15).toFixed(2));
    if (pdfDoc) renderPage(currentPage);
  });

  document.querySelectorAll(".tool-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeTool = btn.dataset.tool;
      document.querySelectorAll(".tool-btn").forEach((b) => {
        b.classList.remove("bg-indigo-600", "text-white");
        b.classList.add("bg-slate-800", "text-slate-300");
      });
      btn.classList.remove("bg-slate-800", "text-slate-300");
      btn.classList.add("bg-indigo-600", "text-white");
      updateDrawCursor();
    });
  });

  document.querySelectorAll(".color-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeColor = btn.dataset.color;
      document.querySelectorAll(".color-btn").forEach((b) => b.classList.remove("ring-2", "ring-white"));
      btn.classList.add("ring-2", "ring-white");
    });
  });

  document.getElementById("btn-undo-stroke").addEventListener("click", () => {
    if (!pageStrokes.length) return;
    pageStrokes.pop();
    redrawStrokes();
    saveAnnotations();
  });

  document.getElementById("btn-clear-page").addEventListener("click", () => {
    if (!pageStrokes.length) return;
    if (!confirm("Clear all drawings & highlights on this page?")) return;
    pageStrokes = [];
    redrawStrokes();
    saveAnnotations();
  });

  document.getElementById("btn-open-clip").addEventListener("click", () => {
    clipFormBar.classList.toggle("hidden");
    if (!clipFormBar.classList.contains("hidden")) {
      clipLabelInput.value = `Reached page ${currentPage}`;
      clipLabelInput.focus();
    }
  });

  document.getElementById("btn-save-clip").addEventListener("click", async () => {
    const label = clipLabelInput.value.trim() || `Reached page ${currentPage}`;
    const note = clipNoteInput.value.trim();
    const res = await fetch(`/api/books/${currentBookId}/clips`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ page_number: currentPage, label: label, note: note }),
    });
    const data = await res.json();
    if (data.ok) {
      clipNoteInput.value = "";
      clipFormBar.classList.add("hidden");
      saveIndicator.textContent = `📌 Clipped p.${currentPage}`;
      refreshClips();
    }
  });

  // Initial load: check if a PDF is already cached for this book
  updateDrawCursor();
  loadPdfLocally(currentBookId).then((cachedBuffer) => {
    if (cachedBuffer) {
      loadPdfFromBuffer(cachedBuffer, false).catch(() => {});
    }
  });
})();
