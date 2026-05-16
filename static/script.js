/**
 * IntelliParse v2.0 — Frontend Logic
 * Three modes: Image (Agentic), PDF, Batch
 */
document.addEventListener("DOMContentLoaded", () => {

  // ══════════════════════════════════════════════
  //  MODE TOGGLE (3 modes)
  // ══════════════════════════════════════════════
  const modeImageBtn = document.getElementById("mode-image");
  const modePdfBtn = document.getElementById("mode-pdf");
  const modeBatchBtn = document.getElementById("mode-batch");
  const imageMode = document.getElementById("image-mode");
  const pdfMode = document.getElementById("pdf-mode");
  const batchMode = document.getElementById("batch-mode");
  const modeSlider = document.querySelector(".mode-slider");
  const modeBtns = [modeImageBtn, modePdfBtn, modeBatchBtn];
  const modePanels = [imageMode, pdfMode, batchMode];

  function switchMode(mode) {
    modeBtns.forEach(b => b.classList.remove("active"));
    modePanels.forEach(p => p.classList.add("hidden"));
    if (mode === "image") {
      modeImageBtn.classList.add("active"); imageMode.classList.remove("hidden");
      modeSlider.style.transform = "translateX(0)";
    } else if (mode === "pdf") {
      modePdfBtn.classList.add("active"); pdfMode.classList.remove("hidden");
      modeSlider.style.transform = "translateX(100%)";
    } else {
      modeBatchBtn.classList.add("active"); batchMode.classList.remove("hidden");
      modeSlider.style.transform = "translateX(200%)";
    }
  }
  modeImageBtn.addEventListener("click", () => switchMode("image"));
  modePdfBtn.addEventListener("click", () => switchMode("pdf"));
  modeBatchBtn.addEventListener("click", () => switchMode("batch"));

  // ══════════════════════════════════════════════
  //  IMAGE MODE (Agentic)
  // ══════════════════════════════════════════════
  const dropZone = document.getElementById("drop-zone");
  const fileInput = document.getElementById("file-input");
  const previewContainer = document.getElementById("preview-container");
  const previewImage = document.getElementById("preview-image");
  const clearBtn = document.getElementById("clear-btn");
  const analyzeBtn = document.getElementById("analyze-btn");
  const btnText = analyzeBtn.querySelector(".btn-text");
  const btnLoader = analyzeBtn.querySelector(".btn-loader");
  const qualityCard = document.getElementById("quality-card");
  const qualityRing = document.getElementById("quality-ring");
  const qualityScoreValue = document.getElementById("quality-score-value");
  const qualityTier = document.getElementById("quality-tier");
  const qualityIssues = document.getElementById("quality-issues");
  const resultsSection = document.getElementById("results-section");
  const baContainer = document.getElementById("before-after-container");
  const baOriginal = document.getElementById("ba-original");
  const baProcessed = document.getElementById("ba-processed");
  const analysisOutput = document.getElementById("analysis-output");
  const downloadRow = document.getElementById("download-row");
  const downloadBgBtn = document.getElementById("download-bg-btn");
  const copyBtn = document.getElementById("copy-analysis-btn");
  const newAnalysisBtn = document.getElementById("new-analysis-btn");

  let selectedFile = null;
  let lastAnalysisText = "";

  dropZone.addEventListener("click", () => fileInput.click());
  dropZone.addEventListener("dragover", e => { e.preventDefault(); dropZone.classList.add("drag-over"); });
  dropZone.addEventListener("dragleave", () => dropZone.classList.remove("drag-over"));
  dropZone.addEventListener("drop", e => {
    e.preventDefault(); dropZone.classList.remove("drag-over");
    if (e.dataTransfer.files.length) handleImageFile(e.dataTransfer.files[0]);
  });
  fileInput.addEventListener("change", () => { if (fileInput.files.length) handleImageFile(fileInput.files[0]); });

  function handleImageFile(file) {
    if (!file.type.startsWith("image/")) { showToast("Please upload an image file", "error"); return; }
    if (file.size > 16 * 1024 * 1024) { showToast("File too large (max 16 MB)", "error"); return; }
    selectedFile = file;
    const reader = new FileReader();
    reader.onload = e => {
      previewImage.src = e.target.result;
      previewContainer.classList.remove("hidden");
      dropZone.classList.add("hidden");
      analyzeBtn.disabled = false;
    };
    reader.readAsDataURL(file);
  }

  clearBtn.addEventListener("click", () => {
    selectedFile = null; fileInput.value = "";
    previewContainer.classList.add("hidden"); dropZone.classList.remove("hidden");
    analyzeBtn.disabled = true;
  });

  analyzeBtn.addEventListener("click", async () => {
    if (!selectedFile) return;
    btnText.classList.add("hidden"); btnLoader.classList.remove("hidden");
    analyzeBtn.disabled = true;
    qualityCard.classList.add("hidden"); resultsSection.classList.add("hidden");

    const formData = new FormData();
    formData.append("image", selectedFile);

    try {
      const res = await fetch("/api/analyze", { method: "POST", body: formData });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Analysis failed");
      renderQuality(data.quality);
      renderImageResults(data);
    } catch (err) { showToast(err.message, "error"); }
    finally { btnText.classList.remove("hidden"); btnLoader.classList.add("hidden"); analyzeBtn.disabled = false; }
  });

  function renderQuality(q) {
    if (!q || q._parse_error) { qualityCard.classList.add("hidden"); return; }
    qualityCard.classList.remove("hidden");
    const score = parseFloat(q.quality_score) || 0;
    qualityScoreValue.textContent = score.toFixed(1);

    // Animate ring
    const circumference = 2 * Math.PI * 52;
    qualityRing.style.strokeDasharray = circumference;
    qualityRing.style.strokeDashoffset = circumference - (score / 10) * circumference;

    // Color based on tier
    const tier = (q.quality_tier || "unknown").toLowerCase();
    qualityTier.textContent = tier.charAt(0).toUpperCase() + tier.slice(1);
    qualityTier.className = "quality-tier tier-" + tier;

    const ringEl = qualityRing;
    ringEl.classList.remove("ring-excellent","ring-good","ring-acceptable","ring-poor","ring-unusable");
    ringEl.classList.add("ring-" + tier);

    // Issues
    let issuesHtml = "";
    const issues = q.issues || {};
    if (issues.blur?.detected) issuesHtml += `<span class="issue-tag">Blur: ${(issues.blur.severity * 100).toFixed(0)}%</span>`;
    if (issues.noise?.detected) issuesHtml += `<span class="issue-tag">Noise: ${(issues.noise.severity * 100).toFixed(0)}%</span>`;
    if (issues.exposure && issues.exposure !== "normal") issuesHtml += `<span class="issue-tag">${issues.exposure}</span>`;
    if (issues.white_balance && issues.white_balance !== "neutral") issuesHtml += `<span class="issue-tag">${issues.white_balance.replace("_", " ")}</span>`;
    if (!issuesHtml) issuesHtml = '<span class="issue-tag good">No issues detected</span>';
    qualityIssues.innerHTML = issuesHtml;
  }

  function renderImageResults(data) {
    resultsSection.classList.remove("hidden");
    if (data.bg_removed_image) {
      baOriginal.src = `data:image/png;base64,${data.original_image}`;
      baProcessed.src = `data:image/png;base64,${data.bg_removed_image}`;
      baContainer.classList.remove("hidden");
      downloadBgBtn.href = `data:image/png;base64,${data.bg_removed_image}`;
      downloadRow.classList.remove("hidden");
    } else { baContainer.classList.add("hidden"); }
    if (data.analysis) {
      lastAnalysisText = data.analysis;
      analysisOutput.innerHTML = marked.parse(data.analysis);
      downloadRow.classList.remove("hidden");
    } else { analysisOutput.innerHTML = "<p>No analysis returned.</p>"; }
    resultsSection.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  copyBtn.addEventListener("click", () => { navigator.clipboard.writeText(lastAnalysisText).then(() => showToast("Copied!", "success")); });
  newAnalysisBtn.addEventListener("click", () => {
    resultsSection.classList.add("hidden"); qualityCard.classList.add("hidden");
    baContainer.classList.add("hidden"); downloadRow.classList.add("hidden");
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  // ══════════════════════════════════════════════
  //  PDF MODE
  // ══════════════════════════════════════════════
  const pdfDropZone = document.getElementById("pdf-drop-zone");
  const pdfFileInput = document.getElementById("pdf-file-input");
  const pdfPreview = document.getElementById("pdf-preview-container");
  const pdfFilename = document.getElementById("pdf-filename");
  const pdfFilesize = document.getElementById("pdf-filesize");
  const pdfClearBtn = document.getElementById("pdf-clear-btn");
  const pdfAnalyzeBtn = document.getElementById("pdf-analyze-btn");
  const pdfBtnText = pdfAnalyzeBtn.querySelector(".btn-text");
  const pdfBtnLoader = pdfAnalyzeBtn.querySelector(".btn-loader");
  const pdfResultsSection = document.getElementById("pdf-results-section");
  const pdfSummary = document.getElementById("pdf-summary");
  const pdfGroupsContainer = document.getElementById("pdf-groups-container");
  const pdfImageAnalyses = document.getElementById("pdf-image-analyses");
  const pdfCopyBtn = document.getElementById("pdf-copy-btn");
  const pdfNewBtn = document.getElementById("pdf-new-btn");
  let selectedPdf = null, lastPdfResult = null;

  pdfDropZone.addEventListener("click", () => pdfFileInput.click());
  pdfDropZone.addEventListener("dragover", e => { e.preventDefault(); pdfDropZone.classList.add("drag-over"); });
  pdfDropZone.addEventListener("dragleave", () => pdfDropZone.classList.remove("drag-over"));
  pdfDropZone.addEventListener("drop", e => { e.preventDefault(); pdfDropZone.classList.remove("drag-over"); if (e.dataTransfer.files.length) handlePdfFile(e.dataTransfer.files[0]); });
  pdfFileInput.addEventListener("change", () => { if (pdfFileInput.files.length) handlePdfFile(pdfFileInput.files[0]); });

  function handlePdfFile(file) {
    if (file.type !== "application/pdf") { showToast("Please upload a PDF", "error"); return; }
    if (file.size > 10 * 1024 * 1024) { showToast("PDF too large (max 10 MB)", "error"); return; }
    selectedPdf = file;
    pdfFilename.textContent = file.name;
    pdfFilesize.textContent = `(${(file.size / 1024 / 1024).toFixed(1)} MB)`;
    pdfPreview.classList.remove("hidden"); pdfDropZone.classList.add("hidden");
    updatePdfBtn();
  }
  pdfClearBtn.addEventListener("click", () => { selectedPdf = null; pdfFileInput.value = ""; pdfPreview.classList.add("hidden"); pdfDropZone.classList.remove("hidden"); updatePdfBtn(); });

  function getPdfOps() { return [...document.querySelectorAll('#pdf-operations-section .op-card input:checked')].map(cb => cb.value); }
  document.querySelectorAll('#pdf-operations-section .op-card input').forEach(cb => cb.addEventListener("change", updatePdfBtn));
  function updatePdfBtn() { pdfAnalyzeBtn.disabled = !selectedPdf || getPdfOps().length === 0; }

  pdfAnalyzeBtn.addEventListener("click", async () => {
    if (!selectedPdf) return;
    pdfBtnText.classList.add("hidden"); pdfBtnLoader.classList.remove("hidden"); pdfAnalyzeBtn.disabled = true;
    pdfResultsSection.classList.add("hidden");
    const formData = new FormData();
    formData.append("pdf", selectedPdf); formData.append("operations", JSON.stringify(getPdfOps()));
    try {
      const res = await fetch("/api/pdf/analyze", { method: "POST", body: formData });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error); lastPdfResult = data; renderPdfResults(data);
    } catch (err) { showToast(err.message, "error"); }
    finally { pdfBtnText.classList.remove("hidden"); pdfBtnLoader.classList.add("hidden"); pdfAnalyzeBtn.disabled = false; }
  });

  function renderPdfResults(data) {
    pdfResultsSection.classList.remove("hidden");
    pdfSummary.innerHTML = `<div class="pdf-stats"><div class="stat-card"><span class="stat-value">${data.total_images}</span><span class="stat-label">Images Extracted</span></div>${data.grouping && !data.grouping.parse_error ? `<div class="stat-card"><span class="stat-value">${data.grouping.groups ? data.grouping.groups.length : '—'}</span><span class="stat-label">Product Groups</span></div>` : ''}</div>`;
    pdfGroupsContainer.innerHTML = "";
    if (data.grouping && !data.grouping.parse_error && data.grouping.groups) {
      let h = '<h3 class="subsection-title">Product Groups</h3>';
      for (const g of data.grouping.groups) {
        h += `<div class="product-group-card"><div class="group-header"><span class="group-id">Group ${g.group_id}</span><span class="group-name">${g.product_identity}</span><span class="group-confidence">${Math.round((g.confidence||0)*100)}%</span></div><p class="group-description">${g.description||'No description'}</p>${g.description_source?`<span class="desc-source">Source: ${g.description_source}</span>`:''}<div class="group-images">${(g.image_indices||[]).map(idx=>{const img=data.images.find(i=>i.index===idx);const role=g.image_roles?g.image_roles[String(idx)]:'';return img?`<div class="group-image-item"><img src="data:${img.mime};base64,${img.data}" alt=""/>${role?`<span class="image-role-badge">${role}</span>`:''}</div>`:''}).join('')}</div></div>`;
      }
      if (data.grouping.ungrouped_images?.length) {
        h += `<div class="product-group-card ungrouped"><div class="group-header"><span class="group-id">Ungrouped</span><span class="group-name">Review Needed</span></div><div class="group-images">${data.grouping.ungrouped_images.map(idx=>{const img=data.images.find(i=>i.index===idx);return img?`<div class="group-image-item"><img src="data:${img.mime};base64,${img.data}" alt=""/></div>`:''}).join('')}</div></div>`;
      }
      pdfGroupsContainer.innerHTML = h;
    } else if (data.grouping?.parse_error) {
      pdfGroupsContainer.innerHTML = `<h3 class="subsection-title">Product Grouping</h3><div class="analysis-output">${marked.parse(data.grouping.raw_response||'No response')}</div>`;
    }
    if (!data.grouping) {
      let strip = '<h3 class="subsection-title">Extracted Images</h3><div class="extracted-images-strip">';
      for (const img of data.images) strip += `<div class="extracted-thumb"><img src="data:${img.mime};base64,${img.data}" alt=""/><span class="thumb-label">Pg ${img.page} #${img.index}</span></div>`;
      pdfGroupsContainer.innerHTML = strip + '</div>';
    }
    pdfImageAnalyses.innerHTML = "";
    if (data.image_analyses?.length) {
      let ah = '<h3 class="subsection-title">Per-Image Analysis</h3>';
      for (const a of data.image_analyses) {
        const img = data.images.find(i => i.index === a.image_index);
        ah += `<div class="image-analysis-card"><div class="ia-header">${img?`<img class="ia-thumb" src="data:${img.mime};base64,${img.data}" alt=""/>`:''}<span class="ia-title">Image #${a.image_index}</span></div><div class="analysis-output">${a.error?`<p class="error-text">${a.error}</p>`:marked.parse(a.analysis||'')}</div></div>`;
      }
      pdfImageAnalyses.innerHTML = ah;
    }
    pdfResultsSection.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  pdfCopyBtn.addEventListener("click", () => { if (lastPdfResult) navigator.clipboard.writeText(JSON.stringify(lastPdfResult, null, 2)).then(() => showToast("Copied!", "success")); });
  pdfNewBtn.addEventListener("click", () => { pdfResultsSection.classList.add("hidden"); pdfGroupsContainer.innerHTML = ""; pdfImageAnalyses.innerHTML = ""; pdfSummary.innerHTML = ""; window.scrollTo({ top: 0, behavior: "smooth" }); });

  // ══════════════════════════════════════════════
  //  BATCH MODE
  // ══════════════════════════════════════════════
  const batchDropZone = document.getElementById("batch-drop-zone");
  const batchFileInput = document.getElementById("batch-file-input");
  const batchPreview = document.getElementById("batch-preview");
  const batchFilename = document.getElementById("batch-filename");
  const batchFilesize = document.getElementById("batch-filesize");
  const batchClearBtn = document.getElementById("batch-clear-btn");
  const batchProcessBtn = document.getElementById("batch-process-btn");
  const batchBtnText = batchProcessBtn.querySelector(".btn-text");
  const batchBtnLoader = batchProcessBtn.querySelector(".btn-loader");
  const batchResultsSection = document.getElementById("batch-results-section");
  const batchStats = document.getElementById("batch-stats");
  const batchTableContainer = document.getElementById("batch-table-container");
  const batchDownloadBtn = document.getElementById("batch-download-btn");
  const batchNewBtn = document.getElementById("batch-new-btn");
  let selectedCsv = null;

  batchDropZone.addEventListener("click", () => batchFileInput.click());
  batchDropZone.addEventListener("dragover", e => { e.preventDefault(); batchDropZone.classList.add("drag-over"); });
  batchDropZone.addEventListener("dragleave", () => batchDropZone.classList.remove("drag-over"));
  batchDropZone.addEventListener("drop", e => { e.preventDefault(); batchDropZone.classList.remove("drag-over"); if (e.dataTransfer.files.length) handleCsvFile(e.dataTransfer.files[0]); });
  batchFileInput.addEventListener("change", () => { if (batchFileInput.files.length) handleCsvFile(batchFileInput.files[0]); });

  function handleCsvFile(file) {
    if (!file.name.endsWith(".csv")) { showToast("Please upload a CSV file", "error"); return; }
    selectedCsv = file;
    batchFilename.textContent = file.name;
    batchFilesize.textContent = `(${(file.size / 1024).toFixed(1)} KB)`;
    batchPreview.classList.remove("hidden"); batchDropZone.classList.add("hidden");
    batchProcessBtn.disabled = false;
  }
  batchClearBtn.addEventListener("click", () => { selectedCsv = null; batchFileInput.value = ""; batchPreview.classList.add("hidden"); batchDropZone.classList.remove("hidden"); batchProcessBtn.disabled = true; });

  batchProcessBtn.addEventListener("click", async () => {
    if (!selectedCsv) return;
    batchBtnText.classList.add("hidden"); batchBtnLoader.classList.remove("hidden"); batchProcessBtn.disabled = true;
    batchResultsSection.classList.add("hidden");
    const formData = new FormData();
    formData.append("csv", selectedCsv);
    try {
      const res = await fetch("/api/batch/process", { method: "POST", body: formData });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error);
      renderBatchResults(data);
    } catch (err) { showToast(err.message, "error"); }
    finally { batchBtnText.classList.remove("hidden"); batchBtnLoader.classList.add("hidden"); batchProcessBtn.disabled = false; }
  });

  function renderBatchResults(data) {
    batchResultsSection.classList.remove("hidden");
    batchStats.innerHTML = `<div class="stat-card"><span class="stat-value">${data.total_urls}</span><span class="stat-label">Total URLs</span></div><div class="stat-card"><span class="stat-value">${data.processed}</span><span class="stat-label">Successful</span></div><div class="stat-card"><span class="stat-value">${data.failed}</span><span class="stat-label">Failed</span></div>`;
    // Build table
    const cols = ["image_url","quality_score","quality_tier","product_name","brand","category","primary_color","processing_status"];
    const colLabels = ["URL","Score","Tier","Product","Brand","Category","Color","Status"];
    let tbl = '<div class="batch-table-scroll"><table class="batch-table"><thead><tr>';
    colLabels.forEach(c => tbl += `<th>${c}</th>`);
    tbl += '</tr></thead><tbody>';
    for (const r of data.results) {
      const statusClass = r.processing_status === "success" ? "status-ok" : "status-err";
      tbl += '<tr>';
      cols.forEach(c => {
        let val = r[c] || '—';
        if (c === "image_url") val = `<a href="${val}" target="_blank" class="url-link">${val.length > 40 ? val.slice(0,40)+'...' : val}</a>`;
        if (c === "processing_status") val = `<span class="${statusClass}">${val}</span>`;
        if (c === "quality_score" && val !== '—') val = parseFloat(val).toFixed(1);
        tbl += `<td>${val}</td>`;
      });
      tbl += '</tr>';
    }
    tbl += '</tbody></table></div>';
    batchTableContainer.innerHTML = tbl;
    batchDownloadBtn.href = data.csv_download;
    batchResultsSection.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  batchNewBtn.addEventListener("click", () => { batchResultsSection.classList.add("hidden"); batchTableContainer.innerHTML = ""; batchStats.innerHTML = ""; window.scrollTo({ top: 0, behavior: "smooth" }); });

  // ══════════════════════════════════════════════
  //  TOAST
  // ══════════════════════════════════════════════
  function showToast(message, type = "") {
    let toast = document.querySelector(".status-toast");
    if (!toast) { toast = document.createElement("div"); toast.className = "status-toast"; document.body.appendChild(toast); }
    toast.textContent = message; toast.className = `status-toast ${type}`;
    void toast.offsetWidth; toast.classList.add("show");
    setTimeout(() => toast.classList.remove("show"), 3500);
  }
});
