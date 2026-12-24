import re
import time
import os
import json
import base64
import requests
import cv2
import numpy as np
import pytesseract
from flask import Flask, jsonify, render_template_string, request
from dotenv import load_dotenv
import nutri_accounts
import basket_scoring
from nutri_serving import scanner_nutrition
load_dotenv()

app = Flask(__name__, static_folder="public/static", static_url_path="/static")


HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NutriScanner | Know what you eat</title>
<link rel="icon" type="image/png" href="/static/favicon.png?v=3">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@700;800;900&family=DM+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/static/scanner.css">
<link rel="stylesheet" href="/static/brand.css">
<link rel="stylesheet" href="/static/nutri_upgrade.css">
<script src="/static/nutri_upgrade.js"></script>
</head>
<body id="top">
<div id="loadingBar" aria-hidden="true"><div class="progress"></div></div>

{% include 'nutri_nav.html' %}
<header class="brand-hero" id="home"><div class="hero-food" aria-hidden="true"><img src="/static/assets/images/bakery.webp" alt="" class="food f0" fetchpriority="high" decoding="async"><img src="/static/assets/images/fruit.webp" alt="" class="food f1" fetchpriority="high" decoding="async"><img src="/static/assets/images/avocado.webp" alt="" class="food f2" fetchpriority="high" decoding="async"><img src="/static/assets/images/vegetables.webp" alt="" class="food f3" fetchpriority="high" decoding="async"><img src="/static/assets/images/snack.webp" alt="" class="food f4" fetchpriority="high" decoding="async"><img src="/static/assets/images/chocolate.webp" alt="" class="food f5" fetchpriority="high" decoding="async"></div><nav class="brand-nav" aria-label="Main navigation"><a class="wordmark" href="#top" aria-label="NutriScanner home">nutri<span>scanner</span><i aria-hidden="true"></i></a></nav><div class="hero-copy"><p class="hero-kicker">NUTRISCANNER <span> / </span> FOOD INTELLIGENCE</p><h1>KNOW WHAT YOU EAT.<br>OWN WHAT YOU CHOOSE.</h1><p class="hero-desc">Scan labels. Shop smarter.</p><a class="brand-cta" href="#scannerSection" data-scan-entry>SCAN PRODUCT LABEL <span aria-hidden="true">↓</span></a></div><div class="hero-bottom"><span>REAL FOOD. REAL FACTS.</span><span>01 / THE LABEL IS JUST THE BEGINNING</span></div></header>
<main class="scanner-main">
<div id="scanProgressStatus" class="scan-status" role="status" aria-live="polite">Connecting to AI and analyzing the nutrition label…</div>
<div class="layout">
<section class="card" id="scannerSection">
    <div class="section-intro"><span class="sticker">SCAN &amp; DISCOVER</span><h2>Scan a label</h2><p>Point at the nutrition table.</p></div><div class="scanner-console"><div class="console-top"><span class="console-kicker">01 / LIVE CAMERA SCANNER</span><span class="console-dot">LIVE VIEW</span></div>
    <div class="video-stage" id="videoStage">
        <video id="cameraVideo" autoplay playsinline muted aria-label="Live camera feed"></video>
        <canvas id="detectOverlay" aria-hidden="true"></canvas>
        <div class="detect-hud mode-search" id="detectHud" role="status" aria-live="polite" hidden><span class="hud-dot"></span><span id="detectHudText">Looking for a nutrition label…</span></div>
    </div>
    <div class="auto-controls">
        <label class="toggle" id="autoDetectLabel"><input type="checkbox" id="autoDetectToggle" checked><span class="track"></span><span>Auto-detect label</span></label>
        <label class="toggle" id="autoScanLabel"><input type="checkbox" id="autoScanToggle" checked><span class="track"></span><span>Auto-scan when steady</span></label>
    </div>
    <p class="status" id="status">Select Start camera when you are ready.</p><button id="startCameraBtn" type="button" data-camera-start>Start camera</button>
    <button onclick="openCropTool()">Crop label</button>
    <button class="secondary" onclick="scanFullFrame()">Scan frame</button>
    <button class="secondary" onclick="location.hash='scannerSection'; location.reload()">Restart feed</button>
    <button class="secondary" id="scanDetectedBtn" onclick="scanDetectedNow()" disabled>Scan detected label</button>
    <p class="status">Keep the label flat and avoid glare.</p>
</div></section>
<section class="card" id="dashboardSection">
    <div class="section-intro"><span class="sticker">YOUR RESULTS</span><h2>Nutrition</h2></div>
    <p class="status">Values are extracted from the visible label. Always verify them against the original packaging.</p>
    <div class="score-panel" id="scorePanel" hidden></div>
    <div id="ns-current-nutrition"></div><p id="ns-scan-save" class="ns-scan-save" aria-live="polite"></p><details class="ns-disclosure"><summary>Original label readings</summary><div class="metrics" id="dynamicMetrics">
        <div class="empty-state">Scan a nutrition label to display the readings found on that package. Each scan replaces these cards with the new label's contents.</div>
    </div></details>
</section>
</div>
</main>
<section class="brand-about" id="about"><div class="section-intro"><span class="sticker">FOOD FOR THOUGHT</span><h2>EVERY LABEL<br>TELLS A STORY.</h2><p>From everyday snacks to breakfast staples, get to know what goes into your food.</p></div><div class="food-categories"><div class="food-category"><img src="/static/assets/images/chips.webp" alt="" class="" loading="lazy" decoding="async"><span>Snacks</span></div><div class="food-category"><img src="/static/assets/images/beverage.webp" alt="" class="" loading="lazy" decoding="async"><span>Beverages</span></div><div class="food-category"><img src="/static/assets/images/dairy.webp" alt="" class="" loading="lazy" decoding="async"><span>Dairy</span></div><div class="food-category"><img src="/static/assets/images/fruit.webp" alt="" class="" loading="lazy" decoding="async"><span>Fruits</span></div><div class="food-category"><img src="/static/assets/images/cereal.webp" alt="" class="" loading="lazy" decoding="async"><span>Cereals</span></div><div class="food-category"><img src="/static/assets/images/bakery.webp" alt="" class="" loading="lazy" decoding="async"><span>Bakery</span></div><div class="food-category"><img src="/static/assets/images/chocolate.webp" alt="" class="" loading="lazy" decoding="async"><span>Chocolate</span></div></div><div class="feature-grid"><article><img src="/static/assets/images/snack.webp" alt="" class="" loading="lazy" decoding="async"><h3>READ THE LABEL.</h3><p>Discover nutrition facts from the visible table.</p><a class="brand-cta" href="#scannerSection" data-scan-entry>Scan a label</a></article><article><img src="/static/assets/images/basket.webp" alt="" class="" loading="lazy" decoding="async"><h3>BUILD YOUR BASKET.</h3><p>Explore real products and analyse your grocery choices together.</p><a class="brand-cta" href="/basket">Smart Basket</a></article><article><img src="/static/assets/images/avocado.webp" alt="" class="" loading="lazy" decoding="async"><h3>KNOW YOUR SCORE.</h3><p>See the nutritional breakdown and health score from your scan.</p><a class="brand-cta" href="#dashboardSection">View dashboard</a></article></div></section>
<footer class="brand-footer" id="team"><img src="/static/assets/images/bakery.webp" alt="" class="footer-food left" loading="lazy" decoding="async"><img src="/static/assets/images/fruit.webp" alt="" class="footer-food right" loading="lazy" decoding="async"><div class="footer-inner"><span class="sticker">A LITTLE BETTER EVERY DAY</span><h2>GOOD FOOD.<br>BETTER CHOICES.<br>A HEALTHIER YOU.</h2><a class="brand-cta" href="#scannerSection" data-scan-entry>Scan a product</a><div class="footer-links"><a href="#top">NutriScanner</a><a href="#about">About</a><a href="/basket">Smart Basket</a><a href="#dashboardSection">Nutrition dashboard</a></div>
<section class="developer-credits" aria-labelledby="developerCreditsTitle">
  <h3 id="developerCreditsTitle">DESIGNED &amp; DEVELOPED BY</h3>
  <div class="developer-grid">
    <div class="developer-profile">
      <p class="developer-name">Anahita Singh</p>
      <div class="developer-socials">
        <a class="developer-social" href="https://www.instagram.com/anahitawho/" target="_blank" rel="noopener noreferrer" aria-label="Anahita Singh on Instagram (opens in a new tab)" title="Anahita Singh on Instagram (opens in a new tab)"><svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true" focusable="false"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.7" r="1" fill="currentColor" stroke="none"/></svg></a>
        <a class="developer-social" href="https://www.linkedin.com/in/anahita-singh-629883371/" target="_blank" rel="noopener noreferrer" aria-label="Anahita Singh on LinkedIn (opens in a new tab)" title="Anahita Singh on LinkedIn (opens in a new tab)"><svg viewBox="0 0 24 24" width="21" height="21" fill="currentColor" aria-hidden="true" focusable="false"><path d="M20.45 2H3.55C2.69 2 2 2.68 2 3.52v16.96c0 .84.69 1.52 1.55 1.52h16.9c.86 0 1.55-.68 1.55-1.52V3.52C22 2.68 21.31 2 20.45 2ZM7.94 19H4.97V9.45h2.97V19ZM6.46 8.14a1.72 1.72 0 1 1 0-3.44 1.72 1.72 0 0 1 0 3.44ZM19 19h-2.96v-4.64c0-1.11-.02-2.54-1.55-2.54-1.55 0-1.79 1.21-1.79 2.46V19H9.74V9.45h2.84v1.31h.04a3.11 3.11 0 0 1 2.8-1.54c3 0 3.58 1.98 3.58 4.55V19Z"/></svg></a>
      </div>
    </div>
    <div class="developer-profile">
      <p class="developer-name">Aryan Dutta Purkayastha</p>
      <div class="developer-socials">
        <a class="developer-social" href="https://www.instagram.com/ary4.nn_/" target="_blank" rel="noopener noreferrer" aria-label="Aryan Dutta Purkayastha on Instagram (opens in a new tab)" title="Aryan Dutta Purkayastha on Instagram (opens in a new tab)"><svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true" focusable="false"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.7" r="1" fill="currentColor" stroke="none"/></svg></a>
        <a class="developer-social" href="https://www.linkedin.com/in/aryan-dutta/" target="_blank" rel="noopener noreferrer" aria-label="Aryan Dutta Purkayastha on LinkedIn (opens in a new tab)" title="Aryan Dutta Purkayastha on LinkedIn (opens in a new tab)"><svg viewBox="0 0 24 24" width="21" height="21" fill="currentColor" aria-hidden="true" focusable="false"><path d="M20.45 2H3.55C2.69 2 2 2.68 2 3.52v16.96c0 .84.69 1.52 1.55 1.52h16.9c.86 0 1.55-.68 1.55-1.52V3.52C22 2.68 21.31 2 20.45 2ZM7.94 19H4.97V9.45h2.97V19ZM6.46 8.14a1.72 1.72 0 1 1 0-3.44 1.72 1.72 0 0 1 0 3.44ZM19 19h-2.96v-4.64c0-1.11-.02-2.54-1.55-2.54-1.55 0-1.79 1.21-1.79 2.46V19H9.74V9.45h2.84v1.31h.04a3.11 3.11 0 0 1 2.8-1.54c3 0 3.58 1.98 3.58 4.55V19Z"/></svg></a>
      </div>
    </div>
  </div>
</section>
</div></footer>

<div class="modal" id="cropModal" role="dialog" aria-modal="true" aria-labelledby="cropTitle">
  <div class="modal-panel">
    <h2 id="cropTitle">Crop the nutrition table</h2>
    <p class="status">Drag across the image to draw a rectangle around the nutrition facts table. Include the text and numbers, but exclude surrounding packaging where possible.</p>
    <div class="canvas-wrap"><canvas id="cropCanvas"></canvas></div>
    <p class="status" id="cropStatus">Take a snapshot, then drag to select the label.</p>
    <div class="modal-actions">
      <button onclick="scanCrop()">Scan selected area</button>
      <button class="secondary" onclick="clearSelection()">Clear selection</button>
      <button class="secondary" onclick="closeCropTool()">Cancel</button>
    </div>
  </div>
</div>

<script>
const cameraVideo = document.getElementById("cameraVideo");
const cropCanvas = document.getElementById("cropCanvas");
const cropCtx = cropCanvas.getContext("2d");
const cropStatus = document.getElementById("cropStatus");
const cropModal = document.getElementById("cropModal");
let snapshotCanvas = document.createElement("canvas");
let selection = null;
let dragStart = null;
let isDragging = false;

function setStatus(message) {
    document.getElementById("status").textContent = message;
}


async function startCamera() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        setStatus("Camera access is not supported here. Open NutriScan over HTTPS in a modern browser.");
        return;
    }
    try {
        setStatus("Requesting camera permission…");
        const stream = await navigator.mediaDevices.getUserMedia({
            audio: false,
            video: {
                facingMode: { ideal: "environment" },
                width: { ideal: 1920 },
                height: { ideal: 1080 }
            }
        });
        cameraVideo.srcObject = stream;
        await cameraVideo.play();
        setStatus("Camera ready. Position the nutrition label inside the frame.");
    } catch (error) {
        console.error("Camera start failed:", error);
        setStatus("Could not start the camera. Allow camera permission in your browser and make sure the site uses HTTPS.");
    }
}
window.addEventListener("beforeunload", () => {
    if (cameraVideo.srcObject) {
        cameraVideo.srcObject.getTracks().forEach(track => track.stop());
    }
});

function openCropTool() {
    if (!cameraVideo.videoWidth || !cameraVideo.videoHeight) {
        setStatus("Camera frame is not ready yet. Wait a moment and try again.");
        return;
    }

    // Freeze the currently displayed camera frame into a snapshot.
    snapshotCanvas.width = cameraVideo.videoWidth;
    snapshotCanvas.height = cameraVideo.videoHeight;
    snapshotCanvas.getContext("2d").drawImage(
        cameraVideo, 0, 0, snapshotCanvas.width, snapshotCanvas.height
    );

    cropCanvas.width = snapshotCanvas.width;
    cropCanvas.height = snapshotCanvas.height;
    cropCtx.drawImage(snapshotCanvas, 0, 0);
    selection = null;
    dragStart = null;
    isDragging = false;
    cropStatus.textContent = "Drag a rectangle around only the nutrition facts table.";
    cropModal.classList.add("open");
}

function closeCropTool() {
    cropModal.classList.remove("open");
}

function canvasPoint(event) {
    const rect = cropCanvas.getBoundingClientRect();
    return {
        x: Math.max(0, Math.min(cropCanvas.width,
            (event.clientX - rect.left) * cropCanvas.width / rect.width)),
        y: Math.max(0, Math.min(cropCanvas.height,
            (event.clientY - rect.top) * cropCanvas.height / rect.height))
    };
}

function redrawSelection(currentPoint = null) {
    cropCtx.clearRect(0, 0, cropCanvas.width, cropCanvas.height);
    cropCtx.drawImage(snapshotCanvas, 0, 0);

    const box = selection || (dragStart && currentPoint ? {
        x: Math.min(dragStart.x, currentPoint.x),
        y: Math.min(dragStart.y, currentPoint.y),
        w: Math.abs(currentPoint.x - dragStart.x),
        h: Math.abs(currentPoint.y - dragStart.y)
    } : null);

    if (box && box.w > 0 && box.h > 0) {
        cropCtx.fillStyle = "rgba(0, 0, 0, 0.35)";
        cropCtx.fillRect(0, 0, cropCanvas.width, cropCanvas.height);
        cropCtx.clearRect(box.x, box.y, box.w, box.h);
        cropCtx.drawImage(
            snapshotCanvas, box.x, box.y, box.w, box.h,
            box.x, box.y, box.w, box.h
        );
        cropCtx.strokeStyle = "#39e079";
        cropCtx.lineWidth = Math.max(3, cropCanvas.width / 500);
        cropCtx.strokeRect(box.x, box.y, box.w, box.h);
    }
}

cropCanvas.addEventListener("pointerdown", event => {
    event.preventDefault();
    cropCanvas.setPointerCapture(event.pointerId);
    dragStart = canvasPoint(event);
    selection = null;
    isDragging = true;
});

cropCanvas.addEventListener("pointermove", event => {
    if (!isDragging) return;
    redrawSelection(canvasPoint(event));
});

cropCanvas.addEventListener("pointerup", event => {
    if (!isDragging) return;
    const end = canvasPoint(event);
    selection = {
        x: Math.round(Math.min(dragStart.x, end.x)),
        y: Math.round(Math.min(dragStart.y, end.y)),
        w: Math.round(Math.abs(end.x - dragStart.x)),
        h: Math.round(Math.abs(end.y - dragStart.y))
    };
    isDragging = false;
    dragStart = null;
    redrawSelection();
    cropStatus.textContent = selection.w > 30 && selection.h > 30
        ? "Crop selected. Click “Scan selected area”."
        : "Selection is too small. Drag a larger rectangle around the table.";
});

function clearSelection() {
    selection = null;
    dragStart = null;
    isDragging = false;
    cropCtx.clearRect(0, 0, cropCanvas.width, cropCanvas.height);
    cropCtx.drawImage(snapshotCanvas, 0, 0);
    cropStatus.textContent = "Selection cleared. Drag around the nutrition table.";
}

async function scanCrop() {
    if (!selection || selection.w < 30 || selection.h < 30) {
        cropStatus.textContent = "First drag a rectangle around the nutrition table.";
        return;
    }

    const crop = document.createElement("canvas");
    crop.width = selection.w;
    crop.height = selection.h;
    crop.getContext("2d").drawImage(
        snapshotCanvas,
        selection.x, selection.y, selection.w, selection.h,
        0, 0, selection.w, selection.h
    );

    cropStatus.textContent = "Scanning cropped label...";
    const blob = await new Promise(resolve => crop.toBlob(resolve, "image/png"));
    if (!blob) {
        cropStatus.textContent = "Could not create the crop. Please try again.";
        return;
    }

    const formData = new FormData();
    formData.append("image", blob, "nutrition-crop.png");
    await sendScanRequest(formData);
    closeCropTool();
}

async function scanFullFrame() {
    if (!cameraVideo.videoWidth || !cameraVideo.videoHeight) {
        setStatus("Camera frame is not ready yet. Wait a moment and try again.");
        return;
    }
    const canvas = document.createElement("canvas");
    canvas.width = cameraVideo.videoWidth;
    canvas.height = cameraVideo.videoHeight;
    canvas.getContext("2d").drawImage(cameraVideo, 0, 0);
    const blob = await new Promise(resolve => canvas.toBlob(resolve, "image/png"));
    const formData = new FormData();
    formData.append("image", blob, "full-frame.png");
    await sendScanRequest(formData);
}

function renderDynamicDashboard(rows, category = null) {
    const container = document.getElementById("dynamicMetrics");
    container.replaceChildren();
    if (!rows.length) {
        const empty = document.createElement("div");
        empty.className = "empty-state";
        empty.textContent = "No clear label/value rows were detected. Try a tighter crop, better lighting, or a straighter angle. Try a tighter crop, better lighting, or a straighter angle.";
        container.appendChild(empty);
    }
    rows.forEach((row, index) => {
        const card = document.createElement("div");
        card.className = "metric";
        const label = document.createElement("span");
        label.textContent = row.label || `Recognized line ${index + 1}`;
        const value = document.createElement("strong");
        value.textContent = row.value || row.text;
        card.append(label, value);
        container.appendChild(card);
    });
    // Show the AI food classification after the extracted nutrient readings.
    if (category && category.label) {
        const categoryCard = document.createElement("div");
        categoryCard.className = "metric category-card";
        const categoryLabel = document.createElement("span");
        categoryLabel.textContent = "AI food classification";
        const categoryValue = document.createElement("strong");
        categoryValue.textContent = category.label;
        categoryCard.append(categoryLabel, categoryValue);
        if (category.reason) {
            const reason = document.createElement("small");
            reason.textContent = category.reason;
            categoryCard.appendChild(reason);
        }
        container.appendChild(categoryCard);
    }
}

function setScanLoading(isLoading) {
    const bar = document.getElementById("loadingBar");
    const status = document.getElementById("scanProgressStatus");
    bar.classList.toggle("active", isLoading);
    document.body.classList.toggle("is-loading", isLoading);
    status.classList.toggle("visible", isLoading);
    if (isLoading) {
        status.textContent = "Analyzing label with AI… This can take a few seconds.";
        setStatus("Sending the selected label to the AI service…");
    }
}

async function sendScanRequest(formData, options = {}) {
    setScanLoading(true);
    try {
        const response = await fetch("/scan", {method: "POST", body: formData, headers: NutriAccount.headers()});
        let data;
        try {
            data = await response.json();
        } catch (_) {
            throw new Error("The server returned an invalid response.");
        }
        if (!response.ok) {
            throw new Error(data.error || `Scan request failed (${response.status}).`);
        }
        if (options.quiet && !(Array.isArray(data.rows) && data.rows.length)) {
            // Automatic scan of a frame without a readable label: leave the dashboard and scroll position alone.
            setStatus("No readable nutrition label found in the camera frame. Show the label and hold it steady.");
            return false;
        }
        renderDynamicDashboard(data.rows || [], data.category || null);
        renderScorePanel(data.score || null);
        NutriServing.render(document.getElementById("ns-current-nutrition"), data.nutrition);
        const saveMsg = document.getElementById("ns-scan-save");
        saveMsg.replaceChildren();
        if (data.history_id) { const a = document.createElement("a"); a.href = "/history/" + encodeURIComponent(data.history_id); a.textContent = "Saved to history"; saveMsg.append(a); }
        else if (document.querySelector('meta[name="ns-authenticated"]').content === "1") saveMsg.textContent = "This result was not saved. You can still view it here.";
        else { const a = document.createElement("a"); a.href = "/account/login"; a.textContent = "Log in to save future scans"; saveMsg.append(a); }
        setStatus(data.error || "Scan complete. Please verify the extracted text against the package.");
        document.getElementById("dashboardSection").scrollIntoView({behavior: "smooth", block: "start"});
        return Array.isArray(data.rows) && data.rows.length > 0;
    } catch (error) {
        setStatus(error.message || "Could not scan. Check that the Flask server is running.");
        return false;
    } finally {
        setScanLoading(false);
    }
}

/* =====================================================================
   NEW: live label auto-detection, auto-scan and nutrition score graph
   (everything above this block is the original scanner, unchanged)
   ===================================================================== */
const detectOverlay = document.getElementById("detectOverlay");
const overlayCtx = detectOverlay.getContext("2d");
const detectHud = document.getElementById("detectHud");
const detectHudText = document.getElementById("detectHudText");
const autoDetectToggle = document.getElementById("autoDetectToggle");
const autoScanToggle = document.getElementById("autoScanToggle");
const autoScanLabel = document.getElementById("autoScanLabel");
const scanDetectedBtn = document.getElementById("scanDetectedBtn");
const detectFrame = document.createElement("canvas");

const DETECT_INTERVAL_MS = 120;      // how often a camera frame is checked
const STABLE_FRAMES_NEEDED = 2;      // consecutive verified detections before auto-scan
const MIN_CROP_PIXELS = 40;
let detectBox = null;                // latest detection, normalised 0..1
let drawnBox = null;                 // smoothed box that is actually drawn
let stableFrames = 0;
let stableAnchor = null;
let missedFrames = 0;
let scannedBox = null;               // label already scanned (prevents re-scan loops)
let autoScanPending = false;
let detectFailures = 0;
let verifiedFrame = null;
let scannedSignature = null;
let currentSignature = null;
let failedBox = null;
let failedSignature = null;
let detectGeneration = 0;
let detectLoopStarted = false;
let overlayAlpha = 0;
let hudMode = "";
let unreadyFrames = 0;               // consecutive detections the server called "not ready" (blurry / small / dark)
let failedAt = 0;                    // when the last automatic scan of the current label failed
let failedAttempts = 0;              // automatic attempts on the current label (max 2: protects the Groq quota)
const MISS_RESET_FRAMES = 3;         // consecutive empty detections before the scanner treats the label as removed
const RETRY_AFTER_MS = 8000;         // one automatic retry of a failed scan if the label is still in the same place
const READY_FORCE_FRAMES = 2;        // ...after this many we scan anyway so a real label is never blocked forever
const HINT_TEXT = {
    closer: "Move closer to the nutrition label",
    light: "Improve lighting",
    blur: "Hold steady — the label looks blurry",
    partial: "Nutrition table spotted — move closer and hold steady"
};
let lastDetectLog = "";
let lastFound = null;                // last verified detection, sent back so the server can follow the label cheaply
let trackedRun = 0;                  // consecutive cheap (tracked) answers; a full OCR re-check is forced every 4th frame
const MAX_TRACKED_RUN = 3;

// Debug trace for the automatic scanner (open the browser console, filter on "NutriScan auto").
function dlog(...args) { console.info("[NutriScan auto]", ...args); }
function logDetection(data) {
    const d = data || {};
    const key = d.found ? "label:" + (d.nutrients || []).join(",") + ":" + (d.hint || "ready") : "none:" + (d.hint || "-");
    if (key === lastDetectLog) return;
    lastDetectLog = key;
    dlog("detector ->", key, {box: d.box, confidence: d.confidence, quality: d.quality, debug: d.debug});
}

function isScanBusy() {
    return document.body.classList.contains("is-loading");
}

function boxIou(a, b) {
    if (!a || !b) return 0;
    const ix = Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x));
    const iy = Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));
    const inter = ix * iy;
    const union = a.w * a.h + b.w * b.h - inter;
    return union > 0 ? inter / union : 0;
}

function setHud(mode, text) {
    if (hudMode === mode && detectHudText.textContent === text) return;
    hudMode = mode;
    detectHud.className = "detect-hud mode-" + mode;
    detectHudText.textContent = text;
    detectHud.hidden = false;
}

function refreshDetectControls() {
    const on = autoDetectToggle.checked;
    autoScanToggle.disabled = !on;
    autoScanLabel.classList.toggle("is-disabled", !on);
    scanDetectedBtn.disabled = !(on && cameraVideo.videoWidth);
}

autoDetectToggle.addEventListener("change", () => {
    detectGeneration += 1;
    verifiedFrame = null;
    currentSignature = null;
    scannedSignature = null;
    failedBox = null;
    failedSignature = null;
    lastScanThumb = null; prevThumb = null; steadyChecks = 0; changedChecks = 0;
    detectBox = null;
    stableFrames = 0;
    stableAnchor = null;
    missedFrames = 0;
    unreadyFrames = 0;
    failedAttempts = 0;
    scannedBox = null;
    refreshDetectControls();
    if (autoDetectToggle.checked) {
        setHud("search", "Looking for a nutrition label…");
    } else {
        setHud("off", "Auto-detect is off");
    }
});

// Whole-frame scan: the AI finds the nutrition table itself, so no table/row detection is needed.
async function grabScanFrame() {
    const vw = cameraVideo.videoWidth, vh = cameraVideo.videoHeight;
    const scale = Math.min(1, 1600 / Math.max(vw, vh));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(vw * scale));
    canvas.height = Math.max(1, Math.round(vh * scale));
    canvas.getContext("2d").drawImage(cameraVideo, 0, 0, canvas.width, canvas.height);
    // JPEG is ~10x smaller than PNG, so the upload to the server and on to the AI is much quicker.
    const blob = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", 0.9));
    return {blob, width: canvas.width, height: canvas.height};
}

async function scanFrame(source) {
    if (autoScanPending || isScanBusy()) return;
    autoScanPending = true;
    const generation = detectGeneration;
    const quiet = source === "auto";
    const t0 = performance.now();
    try {
        const {blob, width, height} = await grabScanFrame();
        dlog("capture", {source, frame: [width, height], jpegBytes: blob ? blob.size : 0});
        if (!blob) { setStatus("Could not capture the camera frame. Please try again."); return; }
        if (generation !== detectGeneration || !autoDetectToggle.checked && source === "auto" || isScanBusy() || cropModal.classList.contains("open") || document.hidden) return;
        lastScanThumb = lastThumb;                       // remember what was in view, so this scene is not scanned twice
        const formData = new FormData();
        formData.append("image", blob, "camera-frame.jpg");
        setHud("scan", "Scanning nutritional information…");
        const success = await sendScanRequest(formData, {quiet});
        lastScanOk = success;
        dlog("scan result", success ? "rows extracted" : "no rows extracted", Math.round(performance.now() - t0) + " ms");
        if (generation !== detectGeneration) return;
        setHud(success ? "done" : "found", success ? "Scan completed successfully ✓ — show another label to scan again"
                                                    : "Unable to read label. Please reposition the product.");
    } catch (error) {
        dlog("scan error", error);
        lastScanOk = false;
        setHud("found", "Unable to read label. Please reposition the product.");
    } finally {
        autoScanPending = false;
    }
}

async function scanDetectedNow() {
    await scanFrame("manual");
}

function detectionReady() {
    return autoDetectToggle.checked && cameraVideo.videoWidth && cameraVideo.videoHeight
        && !document.hidden && !cropModal.classList.contains("open") && !isScanBusy() && !autoScanPending;
}

// ---- Lightweight "is something sharp and steady in front of the camera?" check (no server, ~1 ms) ----
const ANALYSIS_W = 320, ANALYSIS_H = 240;
const STEADY_MOTION = 5.0;           // mean brightness change between two checks (0-255) that still counts as steady
const STEADY_CHECKS = 3;             // consecutive steady checks before the frame is sent to the AI (~0.4 s)
const MIN_DETAIL = 0.012;            // share of pixels with fine detail; blank walls and blurred frames fall below
const SCENE_CHANGE = 9.0;            // how different the view must be before another scan is allowed
const FULL_FRAME_BOX = {x: 0.015, y: 0.02, w: 0.97, h: 0.96};
const analysisCanvas = document.createElement("canvas");
analysisCanvas.width = ANALYSIS_W; analysisCanvas.height = ANALYSIS_H;
const analysisCtx = analysisCanvas.getContext("2d", {willReadFrequently: true});
let prevThumb = null, lastThumb = null, lastScanThumb = null, lastScanOk = false, steadyChecks = 0, changedChecks = 0;

function sampleFrame() {
    analysisCtx.drawImage(cameraVideo, 0, 0, ANALYSIS_W, ANALYSIS_H);
    const d = analysisCtx.getImageData(0, 0, ANALYSIS_W, ANALYSIS_H).data;
    const gray = new Uint8Array(ANALYSIS_W * ANALYSIS_H);
    for (let i = 0, j = 0; i < d.length; i += 4, j++) gray[j] = (d[i] * 77 + d[i + 1] * 150 + d[i + 2] * 29) >> 8;
    const tw = ANALYSIS_W / 8, th = ANALYSIS_H / 8, thumb = new Float32Array(tw * th);
    for (let y = 0; y < ANALYSIS_H; y++) {
        const row = y * ANALYSIS_W, trow = (y >> 3) * tw;
        for (let x = 0; x < ANALYSIS_W; x++) thumb[trow + (x >> 3)] += gray[row + x] / 64;
    }
    let strong = 0;
    for (let y = 1; y < ANALYSIS_H - 1; y++) {
        for (let x = 1; x < ANALYSIS_W - 1; x++) {
            const i = y * ANALYSIS_W + x;
            if (Math.abs(gray[i + 1] - gray[i - 1]) + Math.abs(gray[i + ANALYSIS_W] - gray[i - ANALYSIS_W]) > 48) strong++;
        }
    }
    return {thumb, detail: strong / ((ANALYSIS_W - 2) * (ANALYSIS_H - 2))};
}

function thumbDiff(a, b) {            // brightness-independent difference between two thumbnails
    let ma = 0, mb = 0;
    for (let i = 0; i < a.length; i++) { ma += a[i]; mb += b[i]; }
    ma /= a.length; mb /= b.length;
    let sum = 0;
    for (let i = 0; i < a.length; i++) sum += Math.abs((a[i] - ma) - (b[i] - mb));
    return sum / a.length;
}

function cameraOnScreen() {           // do not scan while the user has scrolled down to the results
    const r = cameraVideo.getBoundingClientRect();
    const visible = Math.min(r.bottom, innerHeight) - Math.max(r.top, 0);
    return r.height > 0 && visible > r.height * 0.35;
}

function handleFrame(f) {
    const motion = prevThumb ? thumbDiff(f.thumb, prevThumb) : 99;
    prevThumb = f.thumb; lastThumb = f.thumb;
    if (lastScanThumb) {
        // The scanned view counts as "gone" once the picture has stayed different for ~0.5 s (label lowered or swapped),
        // so the next label is scanned even if it looks similar. A brief hand shake does not release it.
        changedChecks = thumbDiff(f.thumb, lastScanThumb) >= SCENE_CHANGE ? changedChecks + 1 : 0;
        if (changedChecks >= 4) { lastScanThumb = null; changedChecks = 0; }
    }
    const sameScene = !!lastScanThumb;
    if (sameScene) {                                       // this exact view was already scanned
        steadyChecks = 0; detectBox = null;
        setHud(lastScanOk ? "done" : "found", lastScanOk ? "Scan completed ✓ — show another label to scan again"
                                                         : "Unable to read label. Please reposition the product.");
    } else if (motion > STEADY_MOTION) {
        steadyChecks = 0; detectBox = null; stableFrames = 0;
        setHud("search", "Looking for a nutrition label… hold it steady");
    } else if (f.detail < MIN_DETAIL) {
        steadyChecks = 0; detectBox = null; stableFrames = 0;
        setHud("search", "Move closer or improve lighting");
    } else {
        steadyChecks += 1;
        detectBox = FULL_FRAME_BOX; stableFrames = steadyChecks;       // drives the existing overlay + progress bar
        if (steadyChecks < STEADY_CHECKS) {
            setHud("found", "Hold steady…");
        } else if (autoScanToggle.checked && cameraOnScreen() && !autoScanPending) {
            setHud("found", "Label locked");
            dlog("auto-scan triggered", {steadyChecks, detail: +f.detail.toFixed(3)});
            scanFrame("auto");
        } else if (!cameraOnScreen()) {
            setHud("search", "Scroll back up to the camera to scan another label");
        } else {
            setHud("found", "Nutrition label in view — tap “Scan detected label”");
        }
    }
    refreshDetectControls();
}

async function detectTick() {
    try {
        if (detectionReady()) {
            handleFrame(sampleFrame());
        } else if (!autoScanPending && !isScanBusy()) {
            steadyChecks = 0; stableFrames = 0; prevThumb = null; detectBox = null; refreshDetectControls();
        }
    } catch (error) {
        console.warn("Nutrition auto-detection:", error);
        dlog("frame check failed", error);
    }
    setTimeout(detectTick, DETECT_INTERVAL_MS);
}

function startDetection() {
    if (detectLoopStarted) return;
    detectLoopStarted = true;
    setHud(autoDetectToggle.checked ? "search" : "off", autoDetectToggle.checked ? "Looking for a nutrition label…" : "Auto-detect is off");
    refreshDetectControls();
    detectTick();
}
cameraVideo.addEventListener("playing", startDetection);
cameraVideo.addEventListener("loadeddata", startDetection);
startDetection(); // Poll readiness even if a camera event is missed.

function roundedRectPath(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
}

function drawOverlay(time) {
    requestAnimationFrame(drawOverlay);
    const cssW = cameraVideo.clientWidth, cssH = cameraVideo.clientHeight;
    if (!cssW || !cssH) return;
    // Keep the canvas exactly on top of the video's content area (inside its border).
    const left = cameraVideo.offsetLeft + cameraVideo.clientLeft;
    const top = cameraVideo.offsetTop + cameraVideo.clientTop;
    const dpr = window.devicePixelRatio || 1;
    const pw = Math.round(cssW * dpr), ph = Math.round(cssH * dpr);
    if (detectOverlay.width !== pw || detectOverlay.height !== ph) {
        detectOverlay.width = pw;
        detectOverlay.height = ph;
    }
    detectOverlay.style.left = left + "px";
    detectOverlay.style.top = top + "px";
    detectOverlay.style.width = cssW + "px";
    detectOverlay.style.height = cssH + "px";
    const ctx = overlayCtx;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cssW, cssH);

    const vw = cameraVideo.videoWidth, vh = cameraVideo.videoHeight;
    if (!vw || !vh) return;
    const wanted = detectBox && autoDetectToggle.checked ? 1 : 0;
    overlayAlpha += (wanted - overlayAlpha) * 0.25;
    if (detectBox) {
        drawnBox = drawnBox
            ? {
                x: drawnBox.x + (detectBox.x - drawnBox.x) * 0.35,
                y: drawnBox.y + (detectBox.y - drawnBox.y) * 0.35,
                w: drawnBox.w + (detectBox.w - drawnBox.w) * 0.35,
                h: drawnBox.h + (detectBox.h - drawnBox.h) * 0.35
            }
            : { x: detectBox.x, y: detectBox.y, w: detectBox.w, h: detectBox.h };
    }
    if (overlayAlpha < 0.02 || !drawnBox) {
        if (!wanted) drawnBox = null;
        return;
    }

    // Map normalised video coordinates to the letter-boxed (object-fit: contain) display.
    const fit = Math.min(cssW / vw, cssH / vh);
    const dispW = vw * fit, dispH = vh * fit;
    const offX = (cssW - dispW) / 2, offY = (cssH - dispH) / 2;
    const bx = offX + drawnBox.x * dispW, by = offY + drawnBox.y * dispH;
    const bw = drawnBox.w * dispW, bh = drawnBox.h * dispH;

    const busy = isScanBusy();
    const done = !busy && scannedBox && boxIou(scannedBox, detectBox || drawnBox) >= 0.45;
    const color = busy || done ? "#39e079" : "#ffffff";

    ctx.save();
    ctx.globalAlpha = overlayAlpha;

    // Soft dimming outside the label so it stands out.
    ctx.fillStyle = "rgba(12, 22, 66, 0.34)";
    ctx.beginPath();
    ctx.rect(0, 0, cssW, cssH);
    ctx.rect(bx, by, bw, bh);
    ctx.fill("evenodd");

    // Outline + corner brackets.
    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.strokeRect(bx, by, bw, bh);
    const arm = Math.max(12, Math.min(30, bw * 0.2, bh * 0.2));
    ctx.lineWidth = 5;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.beginPath();
    ctx.moveTo(bx, by + arm); ctx.lineTo(bx, by); ctx.lineTo(bx + arm, by);
    ctx.moveTo(bx + bw - arm, by); ctx.lineTo(bx + bw, by); ctx.lineTo(bx + bw, by + arm);
    ctx.moveTo(bx + bw, by + bh - arm); ctx.lineTo(bx + bw, by + bh); ctx.lineTo(bx + bw - arm, by + bh);
    ctx.moveTo(bx + arm, by + bh); ctx.lineTo(bx, by + bh); ctx.lineTo(bx, by + bh - arm);
    ctx.stroke();

    // Sweeping scan line while the label is being analysed.
    if (busy) {
        const sweep = by + ((time / 1100) % 1) * bh;
        const grad = ctx.createLinearGradient(0, sweep - 14, 0, sweep + 14);
        grad.addColorStop(0, "rgba(57, 224, 121, 0)");
        grad.addColorStop(0.5, "rgba(57, 224, 121, 0.55)");
        grad.addColorStop(1, "rgba(57, 224, 121, 0)");
        ctx.fillStyle = grad;
        ctx.fillRect(bx, sweep - 14, bw, 28);
    }

    // Hold-steady progress bar along the bottom edge.
    if (!busy && !done && autoScanToggle.checked) {
        const progress = Math.min(1, stableFrames / STABLE_FRAMES_NEEDED);
        ctx.fillStyle = "rgba(255, 255, 255, 0.4)";
        roundedRectPath(ctx, bx + 8, by + bh - 14, Math.max(0, bw - 16), 6, 3);
        ctx.fill();
        if (progress > 0) {
            ctx.fillStyle = progress >= 1 ? "#39e079" : "#ffffff";
            roundedRectPath(ctx, bx + 8, by + bh - 14, Math.max(6, (bw - 16) * progress), 6, 3);
            ctx.fill();
        }
    }

    // Caption chip.
    const caption = busy ? "Scanning label…" : done ? "Label scanned ✓" : "Nutrition label";
    ctx.font = "700 12px 'DM Sans', sans-serif";
    const chipW = ctx.measureText(caption).width + 20, chipH = 24;
    const chipX = Math.min(Math.max(bx, 4), Math.max(4, cssW - chipW - 4));
    const chipY = by - chipH - 6 >= 2 ? by - chipH - 6 : by + 6;
    ctx.fillStyle = color;
    roundedRectPath(ctx, chipX, chipY, chipW, chipH, 12);
    ctx.fill();
    ctx.fillStyle = "#1b2f78";
    ctx.textBaseline = "middle";
    ctx.fillText(caption, chipX + 10, chipY + chipH / 2 + 1);
    ctx.restore();
}
requestAnimationFrame(drawOverlay);

/* ---------- Nutrition score panel (gauge + breakdown chart) ---------- */
const GRADE_COLORS = [["A", "#2e8b3d"], ["B", "#7fae2f"], ["C", "#e0a820"], ["D", "#e9822b"], ["E", "#d4433a"]];

function mk(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

function svgEl(tag, attrs) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.keys(attrs || {}).forEach(key => node.setAttribute(key, attrs[key]));
    return node;
}

function barColor(value) {
    if (value >= 80) return "#2e8b3d";
    if (value >= 60) return "#7fae2f";
    if (value >= 40) return "#e0a820";
    if (value >= 20) return "#e9822b";
    return "#d4433a";
}

function afterPaint(fn) {
    requestAnimationFrame(() => requestAnimationFrame(fn));
}

function buildGauge(score) {
    const radius = 88, circumference = 2 * Math.PI * radius;
    const svg = svgEl("svg", {
        viewBox: "0 0 220 220", class: "gauge-svg", role: "img",
        "aria-label": "Nutrition score " + score.score + " out of 100, grade " + score.grade
    });
    svg.appendChild(svgEl("circle", { cx: 110, cy: 110, r: radius, fill: "none", stroke: "#dfe6f7", "stroke-width": 18 }));
    const arc = svgEl("circle", {
        cx: 110, cy: 110, r: radius, fill: "none", stroke: score.color, "stroke-width": 18,
        "stroke-linecap": "round", transform: "rotate(-90 110 110)"
    });
    arc.style.strokeDasharray = "0 " + circumference;
    arc.style.transition = "stroke-dasharray 1.3s cubic-bezier(.2,.8,.2,1)";
    svg.appendChild(arc);
    const number = svgEl("text", { x: 110, y: 120, "text-anchor": "middle", class: "gauge-num" });
    number.textContent = "0";
    const caption = svgEl("text", { x: 110, y: 146, "text-anchor": "middle", class: "gauge-sub" });
    caption.textContent = "OUT OF 100";
    svg.append(number, caption);

    afterPaint(() => { arc.style.strokeDasharray = (circumference * score.score / 100) + " " + circumference; });
    const started = performance.now(), duration = 1300;
    function tick(now) {
        const t = Math.min(1, (now - started) / duration);
        number.textContent = String(Math.round(score.score * (1 - Math.pow(1 - t, 3))));
        if (t < 1) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
    return svg;
}

function buildBreakdown(components) {
    const box = mk("div", "breakdown");
    box.appendChild(mk("h4", null, "Nutrient breakdown"));
    box.appendChild(mk("p", "chart-hint", "Each bar shows how favourable that nutrient is (0–100). Longer is better."));
    components.forEach(item => {
        const row = mk("div", "bar-row" + (item.found ? "" : " is-missing") + (item.counted ? "" : " not-counted"));
        const name = mk("div", "bar-name");
        name.append(mk("strong", null, item.label), mk("small", null, item.value));
        const track = mk("div", "bar-track");
        const fill = mk("div", "bar-fill");
        fill.style.background = barColor(item.sub_score);
        track.appendChild(fill);
        row.append(name, track, mk("div", "bar-val", item.found ? String(item.sub_score) : "–"));
        box.appendChild(row);
        if (item.found) afterPaint(() => { fill.style.width = item.sub_score + "%"; });
    });
    const axis = mk("div", "bar-axis");
    const ticks = mk("div");
    ["0", "25", "50", "75", "100"].forEach(t => ticks.appendChild(mk("span", null, t)));
    axis.append(mk("div"), ticks, mk("div"));
    box.appendChild(axis);

    const good = components.filter(c => c.found && c.counted && c.sub_score >= 80).map(c => c.label);
    const watch = components.filter(c => c.found && c.kind === "limit" && c.sub_score <= 40).map(c => c.label);
    if (good.length || watch.length) {
        const chips = mk("div", "score-chips");
        if (good.length) chips.appendChild(mk("span", "score-chip good", "Works in its favour: " + good.join(", ")));
        if (watch.length) chips.appendChild(mk("span", "score-chip watch", "Watch out for: " + watch.join(", ")));
        box.appendChild(chips);
    }
    return box;
}

function renderScorePanel(score) {
    const panel = document.getElementById("scorePanel");
    try {
        panel.replaceChildren();
        if (!score) {
            panel.hidden = true;
            return;
        }
        panel.hidden = false;
        const head = mk("div", "score-head");
        head.appendChild(mk("h3", null, "Nutrition score"));
        if (score.available && score.basis) head.appendChild(mk("span", "score-basis", "Scored on: " + score.basis));
        panel.appendChild(head);

        if (!score.available) {
            panel.appendChild(mk("p", "score-unavailable", score.reason || "A score could not be calculated for this scan."));
            return;
        }

        const body = mk("div", "score-body");
        const gaugeWrap = mk("div", "gauge-wrap");
        gaugeWrap.appendChild(buildGauge(score));
        const verdict = mk("div", "gauge-grade", "Grade " + score.grade + " · " + score.verdict);
        verdict.style.color = score.color;
        gaugeWrap.appendChild(verdict);
        const strip = mk("div", "grade-strip");
        GRADE_COLORS.forEach(pair => {
            const cell = mk("span", pair[0] === score.grade ? "active" : "", pair[0]);
            cell.style.background = pair[1];
            strip.appendChild(cell);
        });
        gaugeWrap.appendChild(strip);
        body.append(gaugeWrap);
        const breakdown = mk("details", "ns-disclosure");
        breakdown.append(mk("summary", null, "Score breakdown"), buildBreakdown(score.components || []));
        body.append(breakdown);
        panel.appendChild(body);

        if (score.notes && score.notes.length) {
            const list = mk("ul", "score-notes");
            score.notes.forEach(note => list.appendChild(mk("li", null, note)));
            panel.appendChild(list);
        }
    } catch (error) {
        console.error("Could not draw the score panel:", error);
        panel.hidden = true;
    }
}

let cameraRequested = false;
function enterScanner() {
    if (cameraRequested) return;
    cameraRequested = true;
    const btn = document.getElementById("startCameraBtn");
    btn.disabled = true;
    startCamera().finally(() => {
        if (cameraVideo.srcObject) btn.hidden = true;
        else { cameraRequested = false; btn.disabled = false; }
    });
}
document.querySelectorAll("[data-scan-entry], [data-camera-start]").forEach(el => el.addEventListener("click", enterScanner));
if (location.hash === "#scannerSection") enterScanner();
</script>
<script src="/static/brand.js" defer></script>
</body>
</html>
"""

def parse_nutrition(text):
    result = {
        "calories": "",
        "protein": "",
        "carbs": "",
        "fat": "",
        "sugar": "",
        "sodium": "",
    }

    normalized = text.lower().replace(",", ".")
    normalized = normalized.replace("—", "-").replace("–", "-")

    patterns = {
        "calories": (
            r"(?:energy|calories|kcal)\s*[:\-]?\s*"
            r"(\d+(?:\.\d+)?)\s*(?:kcal|cal)?"
        ),
        "protein": (
            r"protein(?:s)?\s*[:\-]?\s*"
            r"(\d+(?:\.\d+)?)\s*(?:g|gm|grams?)?\b"
        ),
        "carbs": (
            r"(?:total\s+)?carbohydrates?"
            r"\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(?:g|gm)?\b"
        ),
        "fat": (
            r"(?:total\s+)?fat\s*[:\-]?\s*"
            r"(\d+(?:\.\d+)?)\s*(?:g|gm)?\b"
        ),
        "sugar": (
            r"(?:total\s+)?sugars?"
            r"\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(?:g|gm)?\b"
        ),
        "sodium": (
            r"sodium\s*[:\-]?\s*"
            r"(\d+(?:\.\d+)?)\s*(?:mg|g)?\b"
        ),
    }

    for key, pattern in patterns.items():
        match = re.search(pattern, normalized, re.IGNORECASE)
        if match:
            result[key] = match.group(1)

    return result



def extract_dynamic_rows(text):
    """Turn OCR lines into flexible label/value cards without fixed nutrient categories."""
    rows = []
    seen = set()
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip(" |\t:;-")
        if len(line) < 2:
            continue
        # Keep only meaningful rows; nutrition labels often put several values on a line.
        numbers = list(re.finditer(r"(?<![A-Za-z])\d+(?:[.,]\d+)?%?", line))
        if numbers:
            first_number = numbers[0]
            label = line[:first_number.start()].strip(" :|-=\t")
            value = line[first_number.start():].strip(" :|-=\t")
            # If OCR starts a row with a number, keep the complete row instead of guessing a label.
            if not label or not re.search(r"[A-Za-z]{2}", label):
                label = "Nutrition reading"
                value = line
        else:
            # Include headings (e.g. Vitamins, Minerals, Per serving) as readable text cards too.
            label = line[:70]
            value = line
        key = (label.lower(), value.lower())
        if key in seen:
            continue
        seen.add(key)
        rows.append({"label": label[:100], "value": value[:220], "text": line[:220]})
    return rows[:80]


def run_ocr(image):
    """Run several OCR passes and choose the result most likely to contain label text."""
    if image is None or image.size == 0:
        return ""

    # Upscale the selected crop; a tight crop gives OCR less irrelevant detail.
    height, width = image.shape[:2]
    scale = max(2, min(4, 1800 // max(width, height, 1)))
    enlarged = cv2.resize(
        image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC
    )

    gray = cv2.cvtColor(enlarged, cv2.COLOR_BGR2GRAY) if len(enlarged.shape) == 3 else enlarged
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray)
    sharpened = cv2.addWeighted(
        enhanced, 1.6, cv2.GaussianBlur(enhanced, (0, 0), 2), -0.6, 0
    )
    _, otsu = cv2.threshold(
        sharpened, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
    )
    adaptive = cv2.adaptiveThreshold(
        sharpened, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY, 31, 11
    )

    candidates = []
    # Nutrition labels are usually table-like; psm 6, 11 and  a single text line mode
    # can produce different useful results.
    for processed in (gray, enhanced, sharpened, otsu, adaptive):
        for psm in (6, 11, 12):
            try:
                result = pytesseract.image_to_string(
                    processed, config=f"--oem 3 --psm {psm}"
                ).strip()
                if result:
                    candidates.append(result)
            except Exception as exc:
                print("Optional Tesseract OCR unavailable:", exc)
                break

    keywords = (
        "energy", "calories", "protein", "carbohydrate", "carbohydrates",
        "fat", "sugar", "sodium", "nutrition", "serving", "kcal",
        "nutritional", "saturated", "cholesterol"
    )

    def score(text):
        lower = text.lower()
        words = re.findall(r"[a-zA-Z]{2,}", lower)
        digits = re.findall(r"\d+(?:\.\d+)?", lower)
        keyword_hits = sum(lower.count(word) for word in keywords)
        # Reward nutrition terms and numeric values, not just lots of random letters.
        return keyword_hits * 30 + len(digits) * 8 + len(words) * 1.2

    return max(candidates, key=score) if candidates else ""




def analyze_with_groq(image):
    """Read a nutrition-label image with Groq's vision-capable chat API."""
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not set. Set it in the terminal before starting NutriScan.")
    if image is None or image.size == 0:
        raise ValueError("The image is empty.")

    ok, encoded = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    if not ok:
        raise RuntimeError("Could not encode the captured image.")
    image_b64 = base64.b64encode(encoded.tobytes()).decode("ascii")
    prompt = """
Read only the nutrition facts table visible in this image. Return ONLY valid JSON in this shape:
{"product_name":"","serving_size":"","rows":[{"label":"Energy","value":"120 kcal"}],"category":{"label":"High-fat profile","reason":"Fat is relatively prominent in the visible nutrition information."},"recognized_text":"","notes":""}
Include every legible row, including calories/energy, fats and subtypes, carbohydrates and sugars, fibre, protein, salt/sodium, vitamins, minerals, and percentages. Preserve units and printed values. If multiple columns exist, label them (per serving/per 100 g). Never invent or calculate values. Ignore background objects and every other printed area of the pack (ingredient list, allergen text, brand claims, addresses, dates, barcodes). If unclear, say so in notes and omit guessed rows. If no nutrition table is readable, return rows as an empty array and set category.label to "Unable to classify" with a brief reason.

Also classify the food's nutrition profile from the readable label values. Choose one concise category label from these options where supported: "High-fat profile", "High-sugar profile", "High-sodium profile", "Protein-rich profile", "Higher-fibre profile", "More balanced profile", or "Unable to classify". You may use a similarly clear category only if the evidence strongly supports it. In the reason, briefly explain which visible label values support the category; do not invent numbers or calculate missing values. Consider whether values are shown per serving or per 100 g when stated. Do not call a food simply "healthy" or "unhealthy" from one nutrient alone, and do not give medical advice. If the label does not provide enough context to make a reasonable classification, choose "Unable to classify".
"""
    response = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": "qwen/qwen3.8-27b",
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}}
            ]}],
            "temperature": 0.1,
            "max_completion_tokens": 3000,
            "response_format": {"type": "json_object"}
        },
        timeout=60
    )
    if not response.ok:
        try:
            detail = response.json().get("error", {}).get("message", response.text)
        except (ValueError, AttributeError):
            detail = response.text
        raise RuntimeError(f"Groq API error ({response.status_code}): {detail}")
    try:
        result = json.loads(response.json()["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise RuntimeError("Groq returned an unexpected response format.") from exc

    category_data = result.get("category", {})
    if not isinstance(category_data, dict):
        category_data = {}
    category = {
        "label": str(category_data.get("label", "Unable to classify")).strip()[:80] or "Unable to classify",
        "reason": str(category_data.get("reason", "The visible label did not provide enough information for a confident classification.")).strip()[:400],
    }

    rows = result.get("rows", [])
    if not isinstance(rows, list):
        rows = []
    clean_rows, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        label, value = str(row.get("label", "")).strip(), str(row.get("value", "")).strip()
        if not label and not value:
            continue
        key = (label.lower(), value.lower())
        if key in seen:
            continue
        seen.add(key)
        clean_rows.append({"label": label[:100] or "Nutrition reading", "value": value[:220] or "Value not clearly readable", "text": f"{label}: {value}".strip(": ")[:320]})
    return {
        "product_name": str(result.get("product_name", "")).strip()[:150],
        "serving_size": str(result.get("serving_size", "")).strip()[:150],
        "category": category,
        "rows": clean_rows[:100],
        "recognized_text": str(result.get("recognized_text", "")).strip()[:12000],
        "notes": str(result.get("notes", "")).strip()[:1000]
    }


# ---------------------------------------------------------------------------
# Automatic nutrition-label detection (live camera only).
# Geometry proposes regions; only aligned, measured nutrient rows can verify one.
# ---------------------------------------------------------------------------
_AUTO_LABEL_RE = re.compile(
    r"^(?:[-•*|:]+\s*)?(?P<label>"
    r"(?:total\s+)?energy(?:\s+value)?|calories|calorie|"
    r"(?:total\s+)?carbo(?:hydrate|hydrates|hydrat[e3]s?|s)|"
    r"(?:includes?\s+)?(?:total\s+|added\s+|of\s+which\s+)?sugars?|"
    r"(?:total\s+|saturated\s+|trans\s+|mono(?:unsaturated)?\s+|poly(?:unsaturated)?\s+)?fat(?:s|ty\s+acids)?|"
    r"(?:of\s+which\s+)?saturat(?:ed(?:\s+fat)?|es)|prot[e3][i1l]ns?|"
    r"sodium|salt|(?:total\s+|dietary\s+)?fib(?:re|er)s?|"
    r"cholesterol|calcium|iron|potassium|magnesium|zinc|vitamin\s+[a-z0-9]+)\b"
    r"\s*(?:[\[(]\s*(?:kcal|kj|mg|mcg|g|gm|grams?|%)\s*[\])]|\b(?:kcal|kj|mg|mcg|gm|g)\b)?\s*[:|=–—. -]*\s*",
    re.I,
)
_AUTO_VALUE_RE = re.compile(r"(?:[<≤~]?\s*\d+(?:[.,]\d+)*(?:\s*(?:kcal|kj|mcg|[µμu]g|mg|gm|grams?|g|%))?|\b(?:nil|trace)\b)", re.I)
_AUTO_HEADER_RE = re.compile(r"\b(?:nutrition(?:al)?\s+(?:facts|information|info|values?|data|declaration)|nutritional\s+composition|typical\s+values|nutrients?\b|per\s*100\s*(?:g|ml)\b|per\s*serving|serving\s*size|servings?\s+per|amount\s+per|%\s*(?:rda|dv|daily\s+value)|daily\s+value)\b", re.I)
_AUTO_BAD_RE = re.compile(r"\b(?:ingredients?|allergens?|manufactur\w*|marketed|mfd|mfg|expiry|expires?|batch|fssai|mrp|net\s*(?:wt|weight|qty|quantity)|customer|helpline|barcode|storage|directions|best\s+before|contains|www)\b", re.I)


def _auto_key(label):
    s = label.lower()
    if 'sugar' in s: return 'added_sugar' if 'added' in s else 'sugar'
    if 'carbo' in s: return 'carbs'
    if 'prot' in s: return 'protein'
    if 'saturat' in s and 'unsaturat' not in s: return 'satfat'
    if 'trans' in s: return 'transfat'
    if 'fat' in s: return 'fat'
    if 'fib' in s: return 'fibre'
    if s in ('salt', 'sodium'): return 'sodium'
    if s.startswith(('energy', 'total energy', 'calori')): return 'energy'
    return s


# Geometry helper kept from the original detector, but never used as a veto or
# as proof of a nutrition table. It is only used for a second OCR attempt.
def _geometric_label_candidates(frame):
    """Stage 1: propose dense text blocks (normalised boxes) using OpenCV only.

    Returns (candidates, text_items). `candidates` is a list of dicts with a
    normalised box, row_count, coverage and score, best first. `text_items` is
    the number of text-like line components found (0 means there is no text at all).
    """
    if frame is None or frame.size == 0:
        return [], 0

    orig_h, orig_w = frame.shape[:2]
    longest = max(orig_h, orig_w)
    img = frame
    if longest > 800:
        factor = 800.0 / longest
        img = cv2.resize(frame, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
    h, w = img.shape[:2]
    if h < 60 or w < 60:
        return [], 0

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    gray = cv2.GaussianBlur(gray, (3, 3), 0)

    # Text strokes = strong local gradients (works for dark and light text).
    grad = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    otsu_value, _ = cv2.threshold(grad, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    _, ink = cv2.threshold(grad, max(28, float(otsu_value)), 255, cv2.THRESH_BINARY)

    # Remove long thin lines (table borders, divider rules, package edges).
    h_lines = cv2.morphologyEx(
        ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(25, int(w * 0.12)), 1))
    )
    v_lines = cv2.morphologyEx(
        ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(25, int(h * 0.10))))
    )
    lines = cv2.dilate(cv2.bitwise_or(h_lines, v_lines), np.ones((3, 3), np.uint8))
    ink = cv2.bitwise_and(ink, cv2.bitwise_not(lines))

    # Characters -> words/rows (horizontal merge only).
    row_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(7, int(w * 0.022)), 1))
    rows_mask = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, row_kernel)
    count, _, stats, _ = cv2.connectedComponentsWithStats(rows_mask, connectivity=8)

    items = []
    max_text_h = max(10, int(h * 0.09))
    for i in range(1, count):
        x, y, cw, ch, area = stats[i]
        if ch < 4 or ch > max_text_h or cw < 9:
            continue
        if cw / float(ch) < 1.4:
            continue
        if area / float(cw * ch) < 0.22:
            continue
        items.append((int(x), int(y), int(cw), int(ch)))
    if len(items) < 5:
        return [], len(items)

    block_mask = np.zeros((h, w), np.uint8)
    for x, y, cw, ch in items:
        cv2.rectangle(block_mask, (x, y), (x + cw, y + ch), 255, -1)
    text_h = float(np.median([it[3] for it in items]))
    cluster_kernel = cv2.getStructuringElement(
        cv2.MORPH_RECT, (max(9, int(text_h * 3.0)), max(9, int(text_h * 2.6)))
    )
    block_mask = cv2.morphologyEx(block_mask, cv2.MORPH_CLOSE, cluster_kernel)
    contours, _ = cv2.findContours(block_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    candidates = []
    frame_area = float(w * h)
    for contour in contours:
        bx, by, bw, bh = cv2.boundingRect(contour)
        if bw * bh < frame_area * 0.035 or bw * bh > frame_area * 0.97:
            continue
        aspect = bw / float(bh)
        if aspect < 0.22 or aspect > 4.5:
            continue
        members = [
            it for it in items
            if bx <= it[0] + it[2] / 2.0 <= bx + bw and by <= it[1] + it[3] / 2.0 <= by + bh
        ]
        if len(members) < 5:
            continue

        centers = sorted(it[1] + it[3] / 2.0 for it in members)
        median_h = float(np.median([it[3] for it in members]))
        row_count, last = 1, centers[0]
        for c in centers[1:]:
            if c - last > max(3.0, median_h * 0.6):
                row_count += 1
                last = c
        if row_count < 5:
            continue

        x0 = min(it[0] for it in members)
        y0 = min(it[1] for it in members)
        x1 = max(it[0] + it[2] for it in members)
        y1 = max(it[1] + it[3] for it in members)

        # Pull in the value column (rows lined up with the block, just beside it).
        row_centers = [it[1] + it[3] / 2.0 for it in members]
        member_set = set(members)
        for _ in range(3):
            grew = False
            for it in items:
                if it in member_set:
                    continue
                cy = it[1] + it[3] / 2.0
                if min(abs(cy - rc) for rc in row_centers) > max(3.0, median_h * 0.7):
                    continue
                gap_right, gap_left = it[0] - x1, x0 - (it[0] + it[2])
                if 0 <= gap_right <= (x1 - x0) * 0.5 + 12 or 0 <= gap_left <= (x1 - x0) * 0.5 + 12 \
                        or (it[0] < x1 and it[0] + it[2] > x0):
                    member_set.add(it)
                    members.append(it)
                    x0, x1 = min(x0, it[0]), max(x1, it[0] + it[2])
                    y0, y1 = min(y0, it[1]), max(y1, it[1] + it[3])
                    grew = True
            if not grew:
                break
        tight_area = float((x1 - x0) * (y1 - y0))
        if tight_area <= 0:
            continue
        mass = sum(it[2] * it[3] for it in members)
        coverage = mass / tight_area
        if coverage < 0.10:
            continue

        score = mass * min(1.0, row_count / 10.0) * min(1.0, coverage / 0.30 + 0.4)
        pad_x, pad_y = (x1 - x0) * 0.08 + 6, (y1 - y0) * 0.04 + 4
        bx0, by0 = max(0, x0 - pad_x), max(0, y0 - pad_y)
        bx1, by1 = min(w, x1 + pad_x), min(h, y1 + pad_y)
        candidates.append({
            "x0": bx0 / w, "y0": by0 / h, "x1": bx1 / w, "y1": by1 / h,
            "rows": int(row_count), "coverage": float(coverage), "score": float(score),
        })
    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates, len(items)


def _auto_read_words(gray, psm, offset=(0, 0), resize=1.0, timeout=4):
    """OCR with coordinates, not unrestricted plain text. All coordinates are in gray's parent image."""
    data = pytesseract.image_to_data(gray, config=f'--oem 3 --psm {psm}',
                                     output_type=pytesseract.Output.DICT, timeout=timeout)
    words = []
    ox, oy = offset
    for i, raw in enumerate(data.get('text', [])):
        t = str(raw or '').strip()
        try:
            conf = float(data['conf'][i])
            x, y, w, h = (int(data[k][i]) for k in ('left','top','width','height'))
        except (ValueError, TypeError, KeyError, IndexError):
            continue
        if t and conf >= 8 and w >= 2 and h >= 4:
            words.append({'t': t, 'x0': x/resize+ox, 'x1': (x+w)/resize+ox,
                          'y0': y/resize+oy, 'y1': (y+h)/resize+oy,
                          'h': h/resize, 'cy': (y+h/2)/resize+oy})
    return words


def _auto_lines(words):
    """Rejoin independently recognised label/value columns by their baselines."""
    lines = []
    for word in sorted(words, key=lambda v: (v['cy'], v['x0'])):
        near = [line for line in lines if abs(line['cy']-word['cy']) <= max(3, .78*max(line['h'],word['h']))]
        if near:
            line = min(near, key=lambda v: abs(v['cy']-word['cy']))
            line['words'].append(word)
            line['cy'] = float(np.median([v['cy'] for v in line['words']]))
            line['h'] = float(np.median([v['h'] for v in line['words']]))
        else:
            lines.append({'cy':word['cy'],'h':word['h'],'words':[word]})
    return sorted(lines, key=lambda v:v['cy'])


def _auto_bounds(words):
    return dict(x0=min(v['x0'] for v in words), x1=max(v['x1'] for v in words),
                y0=min(v['y0'] for v in words), y1=max(v['y1'] for v in words),
                h=float(np.median([v['h'] for v in words])))


def _auto_evidence(words, img_w):
    rows, headers = [], []
    for line in _auto_lines(words):
        # Split distant panels, but keep a table's widely spaced numeric columns.
        chunks = []
        for wd in sorted(line['words'], key=lambda v:v['x0']):
            if not chunks or wd['x0']-chunks[-1][-1]['x1'] > max(22*line['h'], .25*img_w) or (wd['x0']-chunks[-1][-1]['x1'] > 6*line['h'] and not re.match(r'[<≤~\dIlO]|nil|trace',wd['t'],re.I)):
                chunks.append([])
            chunks[-1].append(wd)
        for chunk in chunks:
            text = ' '.join(v['t'] for v in chunk)
            # A header is contextual evidence only, never sufficient on its own.
            if _AUTO_HEADER_RE.search(text) and not _AUTO_BAD_RE.search(text):
                headers.append({**_auto_bounds(chunk), 'text': text})
            i = 0
            while i < len(chunk):
                # Nutrient labels must begin a row/column, not occur inside prose.
                if i and chunk[i]['x0']-chunk[i-1]['x1'] < 2.2*line['h']:
                    i += 1; continue
                tail = ' '.join(v['t'] for v in chunk[i:])
                # OCR can confuse 1/I/l and 0/O in small numbers; this is detection
                # evidence only, never passed as nutrition values to the scanner.
                tail = re.sub(r'(?<![a-zA-Z0-9])[IlO]+(?=\s*(?:mg|g|kcal|kj|%)\b)', lambda m:m.group().translate(str.maketrans('IlO','110')), tail)
                m = _AUTO_LABEL_RE.match(tail)
                if not m:
                    i += 1; continue
                value = _AUTO_VALUE_RE.match(tail, m.end())
                if not value:
                    i += 1; continue
                end = value.end()
                # Extra numeric columns (per serving, %RDA, etc.) are retained.
                while True:
                    sep = re.match(r'[\s|]+', tail[end:])
                    if not sep: break
                    nxt = _AUTO_VALUE_RE.match(tail, end+sep.end())
                    if not nxt: break
                    end = nxt.end()
                # If a value runs directly into an unrelated word, it is prose.
                if end < len(tail) and tail[end].isalnum():
                    i += 1; continue
                used, length = [], 0
                for wd in chunk[i:]:
                    if length >= end: break
                    used.append(wd); length += len(wd['t'])+1
                if not used:
                    i += 1; continue
                # Reject phrases such as 'Protein 10 g per pack' or 'Sugar 20% less'.
                # A neighbouring independent panel is allowed only across a clear gap.
                j = i+len(used)
                if j < len(chunk) and chunk[j]['x0']-used[-1]['x1'] < 2.2*line['h']:
                    suffix = chunk[j]['t'].strip('|:-*†')
                    if suffix and not re.fullmatch(r'[%*†]+', suffix):
                        i += 1; continue
                key = _auto_key(m.group('label'))
                # Column of values must align across rows; keep its first x coordinate.
                # Character offsets also handle e.g. 'Fat:5g' in one OCR word.
                pos = 0; value_x = used[-1]['x0']
                for wd in used:
                    if pos+len(wd['t']) > value.start():
                        value_x = wd['x0']; break
                    pos += len(wd['t'])+1
                rows.append({**_auto_bounds(used), 'key':key, 'vx':value_x,
                             'text':tail[:end], 'value':value.group(0).strip()})
                i = j
    return rows, headers


def _auto_group_rows(rows, headers, w, h):
    if len(rows)<3: return None
    core = {'energy','protein','carbs','sugar','added_sugar','fat','satfat','transfat','sodium','fibre'}
    best = None
    for anchor in rows:
        # Use an anchored left column instead of transitive overlapping groups.
        ref = max(6., anchor['h'])
        same = [r for r in rows if abs(r['x0']-anchor['x0']) <= 3.0*max(ref,r['h'])
                and .45*ref <= r['h'] <= 2.4*ref]
        same.sort(key=lambda r:r['y0'])
        groups = []
        for r in same:
            if not groups or r['y0']-groups[-1][-1]['y1'] > 6.0*max(ref,r['h']):
                groups.append([])
            groups[-1].append(r)
        for group in groups:
            distinct = {r['key'] for r in group}
            if len(distinct & core)<3: continue
            rh = max(6.,float(np.median([r['h'] for r in group])))
            # Values can be left- or right-aligned. Require one repeated value column.
            aligned = max(sum(abs(r['vx']-a['vx'])<=4.0*rh or abs(r['x1']-a['x1'])<=4.0*rh for r in group) for a in group)
            if aligned < 3: continue
            bounds = _auto_bounds(group)
            # A title/basis must be directly above this table, not elsewhere on the pack.
            above = [r for r in headers if -rh <= bounds['y0']-r['y1'] <= 8.0*rh
                     and r['x0'] < bounds['x1']+rh and r['x1'] > bounds['x0']-rh
                     and r['x0'] >= bounds['x0']-3*rh and r['x1'] <= bounds['x1']+3*rh]
            if len(distinct & core)<4 and not above: continue
            # Require real vertical rows (not a single front-of-pack claim strip).
            if bounds['y1']-bounds['y0'] < 3.0*rh: continue
            # Keep header(s) and actual measured rows only. Never snap to package borders.
            for _ in range(2):
                top = min([bounds['y0']] + [r['y0'] for r in above])
                extra = [r for r in headers if r not in above and 0 <= top-r['y1'] <= 3*rh
                         and r['x0'] >= bounds['x0']-3*rh and r['x1'] <= bounds['x1']+3*rh]
                above.extend(extra)
            extent = _auto_bounds(group+above)
            score = len(distinct & core)*10+len(distinct)*2+aligned+bool(above)*5
            if best is None or score>best['score']:
                best={**extent,'h':rh,'score':score,'keys':sorted(distinct),'rows':len(group),
                      'signature':'|'.join(sorted({r['key']+':'+re.sub(r'\s+','',r['value'].lower()) for r in group}))}
    return best


def _auto_relaxed_evidence(words, img_w):
    """Pair printed nutrient names with nearby numbers on the same baseline.
    This is a detection-only fallback; never manufacture or return OCR readings to scoring.
    """
    rows, headers = [], []
    for line in _auto_lines(words):
        ws = sorted(line['words'], key=lambda r:r['x0'])
        rh = max(4.,line['h'])
        for i, word in enumerate(ws):
            # A nutrient can start a separate column, but not a phrase inside ingredients.
            if i and word['x0']-ws[i-1]['x1'] < 1.3*rh and re.search(r'[A-Za-z]',ws[i-1]['t']):
                continue
            # Limit label matching to the local row; stop before independent panels.
            used=[]
            for wd in ws[i:]:
                if used and wd['x0']-used[-1]['x1'] > max(30*rh, .30*img_w): break
                used.append(wd)
            if not used: continue
            text=' '.join(v['t'] for v in used)
            if _AUTO_BAD_RE.search(text[:45]) and not _AUTO_HEADER_RE.search(text[:45]): continue
            # Ignore grid artifacts and common leading punctuation. Keep offsets in word coordinates.
            text=re.sub(r'^[|:;.,*•–—-]+\s*','',text)
            m=_AUTO_LABEL_RE.match(text)
            if not m: continue
            tail=text[m.end():]
            # Tolerate OCR pipes, dotted leaders, standalone units and footnote marks.
            value=re.match(r"^[\s|:;=.,*†()\[\]–—-]*(?:(?:kcal|kj|mg|gm|g)\b[\s|:;()–—-]*)?([<≤~]?\s*(?:\d+(?:[.,]\d+)*|nil|trace)(?:\s*(?:kcal|kj|mg|mcg|gm|g|%))?)",tail,re.I)
            if not value: continue
            end=m.end()+value.end()
            # Include additional numeric columns but never adjacent text or marketing claims.
            while True:
                nxt=re.match(r'[\s|;*†]+(?:[<≤~]?\s*\d+(?:[.,]\d+)*(?:\s*(?:kcal|kj|mg|mcg|gm|g|%))?|nil|trace)',text[end:],re.I)
                if not nxt: break
                end+=nxt.end()
            suffix=text[end:].lstrip(' |;:*†.,')
            if re.match(r'(?:less|more|free|only|per\s+pack|of\s+your|daily\s+needs|added\s+to|rich\s+in)\b',suffix,re.I): continue
            # Derive crop extent from the matching text, not an adjacent paragraph.
            clean_prefix=' '.join(v['t'] for v in used)
            lead=len(clean_prefix)-len(text)
            pos=0; matched=[]; vx=word['x0']
            for wd in used:
                if pos>=end+lead: break
                if pos<=m.end()+value.start(1)+lead<pos+len(wd['t'])+1: vx=wd['x0']
                matched.append(wd);pos+=len(wd['t'])+1
            if not matched: continue
            rows.append({**_auto_bounds(matched),'key':_auto_key(m.group('label')),'vx':vx,'value':value.group(1).strip()})
        # Headers are restricted to spatially local chunks.
        for i, wd in enumerate(ws):
            chunk=[wd]
            for nxt in ws[i+1:]:
                if nxt['x0']-chunk[-1]['x1'] > 5*rh: break
                chunk.append(nxt)
                if len(chunk)>=12: break
            txt=' '.join(v['t'] for v in chunk)
            if _AUTO_HEADER_RE.match(txt) and not _AUTO_BAD_RE.search(txt):
                headers.append({**_auto_bounds(chunk),'text':txt})
                break
    return rows,headers


def _auto_find_block(words, w, h):
    rows,headers=_auto_evidence(words,w)
    strict=_auto_group_rows(rows,headers,w,h)
    extra,extra_headers=_auto_relaxed_evidence(words,w)
    # Keep the strict path when equally good; avoid double-counting same printed row.
    combined=list(rows)
    for r in extra:
        if not any(r['key']==q['key'] and abs(r['y0']-q['y0'])<max(r['h'],q['h']) and abs(r['x0']-q['x0'])<max(r['h'],q['h'])*2 for q in combined):
            combined.append(r)
    relaxed=_auto_group_rows(combined,headers+extra_headers,w,h)
    return max((v for v in (strict,relaxed) if v),key=lambda v:v['score'],default=None)


# ---------------------------------------------------------------------------
# Nutrition-label auto-detection v3.
#
# Why v2 failed: it only accepted a label when Tesseract could parse several
# aligned "name  number" rows. On ordinary webcam frames Tesseract reads nutrient
# NAMES well but small NUMBERS badly, so nothing was ever verified (and each frame
# burned 5-10 s of OCR). The manual crop works because /scan sends the crop to Groq
# vision, which does not have that limitation.
#
# v3 stages (cheap -> expensive):
#   1. geometry   : text-like blobs (table rules removed) -> table-shaped blocks
#   2. keywords   : OCR only the best blocks and require NUTRIENT NAMES that start
#                   several stacked rows (+ numbers / a header) - prose never does
#   3. box        : evidence rows, extended only through directly adjoining rows
#   4. quality    : text size, sharpness, contrast -> "ready to scan" + hint
# ---------------------------------------------------------------------------
import difflib

_V3_EXACT = {'fat': 'fat', 'fats': 'fat', 'salt': 'sodium', 'carbs': 'carbs', 'trans': 'transfat', 'kcal': 'energy'}
_V3_FUZZY = (('energy', 'energy'), ('calories', 'energy'), ('calorie', 'energy'), ('protein', 'protein'),
             ('proteins', 'protein'), ('carbohydrate', 'carbs'), ('carbohydrates', 'carbs'), ('sugar', 'sugar'),
             ('sugars', 'sugar'), ('sodium', 'sodium'), ('fibre', 'fibre'), ('fiber', 'fibre'),
             ('saturated', 'satfat'), ('saturates', 'satfat'), ('cholesterol', 'cholesterol'))
_V3_PREFIX = {'total', 'of', 'which', 'added', 'dietary', 'includes', 'include', 'incl', 'trans', 'saturated', 'sat', 'mono',
              'monounsaturated', 'poly', 'polyunsaturated', 'unsaturated', 'and', 'from', 'per', 'the', 'less', 'than',
              'vit', 'vitamin', 'natural', 'free', 'intrinsic', 'approx', 'value', 'values', 'fatty', 'acids'}
_V3_HEAD_WORDS = ('nutrition', 'nutritional', 'facts', 'information', 'serving', 'composition')
_V3_HEAD_RE = re.compile(r'per\s*100\s*(?:g|ml)|per\s*serv|%\s*(?:rda|dv)|daily\s*value|amount\s*per|approx', re.I)
_V3_DEBUG = os.environ.get('NUTRISCAN_DEBUG_DETECT', '').strip().lower() in ('1', 'true', 'yes', 'on')
_v3_last_state = [None]


def _v3_log(state, text):
    """Server-side trace: prints when the detector's state changes (every frame with NUTRISCAN_DEBUG_DETECT=1)."""
    if _V3_DEBUG or state != _v3_last_state[0]:
        print('[detect v3]', text)
    _v3_last_state[0] = state


def _v3_key(tok):
    if len(tok) < 3:
        return None
    if tok in _V3_EXACT:
        return _V3_EXACT[tok]
    if len(tok) >= 4:
        for word, key in _V3_FUZZY:
            if tok == word or (abs(len(tok) - len(word)) <= 2 and len(word) >= 5
                               and difflib.SequenceMatcher(None, tok, word).ratio() >= 0.82):
                return key
    return None


def _v3_is_header(pieces, text):
    if _V3_HEAD_RE.search(text):
        return True
    return any(len(p) >= 5 and any(difflib.SequenceMatcher(None, p, k).ratio() >= 0.82 for k in _V3_HEAD_WORDS)
               for p in pieces[:6])


def _v3_skew(gray):
    """Tilt of long printed lines / baselines in degrees (0 when unsure)."""
    h, w = gray.shape
    edges = cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0), 50, 150)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 720, threshold=50, minLineLength=int(w * 0.10), maxLineGap=int(w * 0.02))
    if lines is None:
        return 0.0
    ang, wt = [], []
    for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
        a = float(np.degrees(np.arctan2(y2 - y1, x2 - x1)))
        if abs(a) <= 15:
            ang.append(a); wt.append(float(np.hypot(x2 - x1, y2 - y1)))
    if len(ang) < 3:
        return 0.0
    order = np.argsort(ang); ang = np.array(ang)[order]; cum = np.cumsum(np.array(wt)[order])
    return float(ang[int(np.searchsorted(cum, cum[-1] / 2))])


def _v3_proposals(gray, light_text=False, max_n=4):
    """Table-shaped text blocks. Printed rules/borders are removed first so they cannot glue
    characters into one giant blob, and a border is never required."""
    h, w = gray.shape
    src = 255 - gray if light_text else gray
    blur = cv2.GaussianBlur(src, (3, 3), 0)
    block = max(15, int(max(h, w) * 0.018) | 1)
    ink = cv2.adaptiveThreshold(blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, block, 9)
    hl = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(25, int(w * 0.06)), 1)))
    vl = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(25, int(h * 0.06)))))
    ink = cv2.bitwise_and(ink, cv2.bitwise_not(cv2.dilate(cv2.bitwise_or(hl, vl), np.ones((3, 3), np.uint8))))
    count, _, st, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    comps = []
    for i in range(1, count):
        x, y, cw, ch, area = (int(v) for v in st[i])
        if 5 <= ch <= h * 0.07 and 2 <= cw <= w * 0.06 and area >= 8 and 0.08 <= cw / ch <= 4.5 and area / float(cw * ch) >= 0.12:
            comps.append((x, y, cw, ch))
    if len(comps) < 25:
        return [], comps, 0.0
    th = float(np.median([c[3] for c in comps]))
    mask = np.zeros((h, w), np.uint8)
    for x, y, cw, ch in comps:
        cv2.rectangle(mask, (x, y), (x + cw, y + ch), 255, -1)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(5, int(3.2 * th)), max(3, int(1.0 * th))))
    count, _, st, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel), connectivity=8)
    blocks = [[int(st[i][0]), int(st[i][1]), int(st[i][0] + st[i][2]), int(st[i][1] + st[i][3])]
              for i in range(1, count) if st[i][2] >= 6 * th and st[i][3] >= 4 * th]
    # A table's name column and number column are separate blobs; rejoin side-by-side blobs.
    merged = True
    while merged:
        merged = False
        for i in range(len(blocks)):
            for j in range(i + 1, len(blocks)):
                a, b = blocks[i], blocks[j]
                overlap = min(a[3], b[3]) - max(a[1], b[1])
                if overlap >= 0.6 * min(a[3] - a[1], b[3] - b[1]) and max(a[0], b[0]) - min(a[2], b[2]) <= 9 * th:
                    blocks[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    del blocks[j]; merged = True; break
            if merged:
                break
    out = []
    for x0, y0, x1, y1 in blocks:
        inside = [c for c in comps if x0 <= c[0] + c[2] / 2 <= x1 and y0 <= c[1] + c[3] / 2 <= y1]
        area = (x1 - x0) * (y1 - y0)
        if len(inside) < 20 or area < 0.02 * w * h or area > 0.95 * w * h:
            continue
        lines = []
        for c in sorted(inside, key=lambda c: c[1] + c[3] / 2):
            cy = c[1] + c[3] / 2
            if lines and cy - lines[-1][0] <= 0.7 * th:
                lines[-1][1].append(c); lines[-1][0] = (lines[-1][0] + cy) / 2
            else:
                lines.append([cy, [c]])
        lines = [ln for ln in lines if len(ln[1]) >= 2]
        if len(lines) < 4:
            continue
        # name/number rows have one wide gap in the middle; running prose does not
        split = 0
        for _, cs in lines:
            xs = sorted(cs, key=lambda c: c[0])
            if max(xs[i + 1][0] - (xs[i][0] + xs[i][2]) for i in range(len(xs) - 1)) >= 1.8 * th:
                split += 1
        out.append({'rect': (x0, y0, x1, y1), 'th': th, 'rows': len(lines), 'n': len(inside),
                    'table_like': split / float(len(lines))})
    out.sort(key=lambda p: p['n'] * (0.3 + p['table_like']), reverse=True)
    return out[:max_n], comps, th


def _v3_clean_roi(roi):
    """Paint out printed table rules/borders (they confuse Tesseract's layout analysis) without
    touching characters. Measured: reads nutrient names on all test variants vs ~60% without it."""
    h, w = roi.shape
    _, ink = cv2.threshold(cv2.GaussianBlur(255 - roi, (3, 3), 0), 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    hl = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(25, w // 5), 1)))
    vl = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(25, h // 4))))
    rules = cv2.dilate(cv2.bitwise_or(hl, vl), np.ones((3, 3), np.uint8))
    if not rules.any():
        return roi
    return cv2.inpaint(roi, rules, 3, cv2.INPAINT_TELEA)


def _v3_header_strip(mode_gray, light_text, ext, th, started):
    """OCR the strip just above a verified table for a title / serving-size line that the geometric
    block did not include. Returns a new top edge, or None."""
    h, w = mode_gray.shape
    x0, y0, x1, y1 = ext
    top = int(max(0, y0 - 11 * th))
    if y0 - top < 2.5 * th or time.monotonic() - started > 6.5:
        return None
    lx0, lx1 = int(max(0, x0 - 2 * th)), int(min(w, x1 + 2 * th))
    strip = mode_gray[top:int(y0 + 0.5 * th), lx0:lx1]
    if strip.size == 0:
        return None
    strip = _v3_clean_roi(255 - strip if light_text else strip)
    s = float(np.clip(22. / th, 1., 3.))
    zoom = cv2.resize(strip, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC) if s > 1.05 else strip
    try:
        words = _auto_read_words(zoom, 6, (lx0, top), s if s > 1.05 else 1., timeout=2.5)
    except RuntimeError:
        return None
    new_top = None
    for line in sorted(_auto_lines(words), key=lambda v: v['cy'], reverse=True):     # nearest line first
        ws = sorted(line['words'], key=lambda v: v['x0'])
        text = ' '.join(v['t'] for v in ws)
        b = _auto_bounds(ws)
        pieces = re.findall(r'[a-z]+', text.lower())
        is_head = _v3_is_header(pieces, text) or bool(re.search(r'calor|energy|serving|nutri', text, re.I))
        if _AUTO_BAD_RE.search(text) or b['x1'] - b['x0'] > 1.3 * (x1 - x0) + 4 * th:
            break
        if y0 - b['y1'] > 5 * th and new_top is None:
            break
        if is_head or new_top is not None:
            new_top = min(b['y0'], new_top if new_top is not None else b['y0'])
        if new_top is not None and b['y0'] - top < 1.5 * th:
            break
    return new_top


def _v3_read_block(words, lenient=False):
    """Find stacked rows that START with nutrient names. Numbers raise confidence but are optional
    because small numerals are exactly what the OCR reads worst."""
    rows, headers = [], []
    for line in _auto_lines(words):
        ws = sorted(line['words'], key=lambda v: v['x0'])
        text = ' '.join(v['t'] for v in ws)
        pieces = [(p, wd) for wd in ws for p in re.findall(r'[a-z]+', wd['t'].lower())]
        if _v3_is_header([p for p, _ in pieces], text) and not _AUTO_BAD_RE.search(text):
            headers.append({**_auto_bounds(ws), 'text': text})
        # A nutrient name must START the row (after words such as Total / of which / Added).
        # "HIGH PROTEIN", "ZERO SUGAR", "LOW FAT" claims and prose therefore never count.
        key = None
        for i, (p, _) in enumerate(pieces[:4]):
            k = _v3_key(p)
            if k:
                if all(q in _V3_PREFIX or len(q) <= 2 for q, _ in pieces[:i]):
                    key = k
                break
        if key and len(ws) <= 12 and not _AUTO_BAD_RE.search(text[:40]):
            rows.append({**_auto_bounds(ws), 'key': key, 'words': len(ws), 'cy': line['cy'],
                         'digit': any(re.search(r'\d', v['t']) for v in ws), 'text': text})
    if len(rows) < (2 if lenient else 3):
        return None
    rows.sort(key=lambda r: r['cy'])
    med_h = max(6., float(np.median([r['h'] for r in rows])))
    groups = []
    for r in rows:
        if groups and r['cy'] - groups[-1][-1]['cy'] <= 7. * med_h:
            groups[-1].append(r)
        else:
            groups.append([r])
    best = None
    for g in groups:
        keys = {r['key'] for r in g}
        digit_rows = sum(r['digit'] for r in g)
        if len(keys) < (2 if lenient else 3) or len(g) < (2 if lenient else 3):
            continue
        if sum(r['words'] >= 9 for r in g) > len(g) / 2.:      # sentences, not table rows
            continue
        b = _auto_bounds(g)
        head = [x for x in headers if -2 * med_h <= b['y0'] - x['y1'] <= 14 * med_h and x['x1'] > b['x0'] - 3 * med_h and x['x0'] < b['x1'] + 3 * med_h]
        # Four+ distinct nutrient names are conclusive; with three, numbers or a header must back them up.
        if not (len(keys) >= 4 or digit_rows >= 2 or head or (lenient and digit_rows >= 1)):
            continue
        score = 10 * len(keys) + 3 * digit_rows + 8 * bool(head) + 2 * len(g)
        if best is None or score > best['score']:
            nums = sorted({r['key'] + ':' + re.sub(r'\s+', '', m.group(0).lower())
                           for r in g for m in [re.search(r'\d+(?:[.,]\d+)?', r['text'])] if m})
            best = {**b, 'h': float(np.median([r['h'] for r in g])), 'score': score, 'keys': sorted(keys),
                    'rows': len(g), 'digit_rows': digit_rows, 'header': bool(head),
                    'head_box': _auto_bounds(head) if head else None,
                    'signature': '|'.join(['k:' + k for k in sorted(keys)] + nums)}
    return best


def _v3_extend(block, comps, th, w, h):
    """Grow the evidence box through directly adjoining rows (title, vitamins, footnote) only.
    A row is refused if its text continues sideways past the table (neighbouring paragraph)."""
    x0, y0, x1, y1 = block['x0'], block['y0'], block['x1'], block['y1']
    if block.get('head_box'):
        hb = block['head_box']; x0, y0, x1, y1 = min(x0, hb['x0']), min(y0, hb['y0']), max(x1, hb['x1']), max(y1, hb['y1'])
    lo, hi = x0 - 1.5 * th, x1 + 1.5 * th
    band = [c for c in comps if lo <= c[0] + c[2] / 2 <= hi]
    rows = []
    for c in sorted(band, key=lambda c: c[1] + c[3] / 2):
        cy = c[1] + c[3] / 2
        if rows and cy - rows[-1]['cy'] <= 0.7 * th:
            r = rows[-1]; r['cs'].append(c); r['cy'] = (r['cy'] + cy) / 2
        else:
            rows.append({'cy': cy, 'cs': [c]})
    for r in rows:
        r['y0'] = min(c[1] for c in r['cs']); r['y1'] = max(c[1] + c[3] for c in r['cs'])
        r['x0'] = min(c[0] for c in r['cs']); r['x1'] = max(c[0] + c[2] for c in r['cs'])

    def continues_sideways(r):
        near = [c for c in comps if r['y0'] <= c[1] + c[3] / 2 <= r['y1']
                and (lo - 2.6 * th <= c[0] + c[2] / 2 < lo or hi < c[0] + c[2] / 2 <= hi + 2.6 * th)]
        return len(near) > 3

    def is_table_row(r):
        xs = sorted(r['cs'], key=lambda c: c[0])
        return len(xs) >= 3 and max(xs[i + 1][0] - (xs[i][0] + xs[i][2]) for i in range(len(xs) - 1)) >= 1.8 * th

    for direction in (-1, 1):
        plain = 0                                   # titles / footnotes (no name-number gap): at most 2
        cand = [r for r in rows if r['y1'] <= y0 + 1] if direction < 0 else [r for r in rows if r['y0'] >= y1 - 1]
        cand.sort(key=lambda r: r['cy'], reverse=(direction < 0))
        edge = y0 if direction < 0 else y1
        for r in cand[:18]:
            gap = (edge - r['y1']) if direction < 0 else (r['y0'] - edge)
            if gap > 3.0 * th or len(r['cs']) < 2 or continues_sideways(r):
                break
            if not is_table_row(r):
                plain += 1
                if plain > 3:
                    break
            x0, x1 = min(x0, r['x0']), max(x1, r['x1'])
            if direction < 0:
                y0 = min(y0, r['y0']); edge = r['y0']
            else:
                y1 = max(y1, r['y1']); edge = r['y1']
    return x0, y0, x1, y1


def _v3_quality(gray, box, th_orig, scale_orig):
    x0, y0, x1, y1 = (int(v) for v in box)
    roi = gray[max(0, y0):y1, max(0, x0):x1]
    if roi.size == 0:
        return {'text_px': round(th_orig, 1)}, 'unclear'
    norm = cv2.resize(roi, (400, max(40, int(400. * roi.shape[0] / max(1, roi.shape[1])))), interpolation=cv2.INTER_AREA)
    sharp = float(cv2.Laplacian(norm, cv2.CV_64F).var())
    lo_p, hi_p = np.percentile(roi, (5, 95))
    contrast, brightness = float(hi_p - lo_p), float(np.mean(roi))
    q = {'text_px': round(th_orig, 1), 'sharpness': round(sharp, 1), 'contrast': round(contrast, 1), 'brightness': round(brightness, 1)}
    hint = None
    if brightness < 45 or contrast < 40:
        hint = 'light'
    elif th_orig < 8.0:
        hint = 'closer'
    elif sharp < 25.0:
        hint = 'blur'
    return q, hint


def _v3_norm_rect(x0, y0, x1, y1, Minv, w, h):
    """Rectangle in the (possibly de-skewed) working image -> normalised box in the original frame."""
    if Minv is not None:
        pts = cv2.transform(np.array([[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]], np.float32), Minv)[0]
        x0, y0, x1, y1 = float(pts[:, 0].min()), float(pts[:, 1].min()), float(pts[:, 0].max()), float(pts[:, 1].max())
    x0, y0, x1, y1 = max(0., x0), max(0., y0), min(float(w), x1), min(float(h), y1)
    return {'x': round(x0 / w, 5), 'y': round(y0 / h, 5), 'w': round((x1 - x0) / w, 5), 'h': round((y1 - y0) / h, 5)}


def _v3_box_iou(a, b):
    ix = max(0., min(a['x'] + a['w'], b['x'] + b['w']) - max(a['x'], b['x']))
    iy = max(0., min(a['y'] + a['h'], b['y'] + b['h']) - max(a['y'], b['y']))
    inter = ix * iy
    union = a['w'] * a['h'] + b['w'] * b['h'] - inter
    return inter / union if union > 0 else 0.


def _v3_try_track(props, th, track, gray, Minv, f, w, h, started):
    """Cheap path (no OCR, ~0.1 s): a label that was verified moments ago is still where it was and still
    looks like a table. Verified again by OCR every few frames (the client stops sending `track`)."""
    tb = track.get('box') or {}
    try:
        tb = {k: float(tb[k]) for k in ('x', 'y', 'w', 'h')}
    except (KeyError, TypeError, ValueError):
        return None
    for p in props:
        if p['table_like'] < 0.45 or p['rows'] < 5:
            continue
        x0, y0, x1, y1 = p['rect']
        rect = (max(0., x0 - 1.3 * th), max(0., y0 - 1.0 * th), min(float(w), x1 + 1.3 * th), min(float(h), y1 + 1.0 * th))
        nb = _v3_norm_rect(*rect, Minv, w, h)
        if _v3_box_iou(nb, tb) < 0.5:
            continue
        ix = max(0., min(nb['x'] + nb['w'], tb['x'] + tb['w']) - max(nb['x'], tb['x']))
        iy = max(0., min(nb['y'] + nb['h'], tb['y'] + tb['h']) - max(nb['y'], tb['y']))
        if ix * iy >= 0.9 * nb['w'] * nb['h']:
            box = {k: round(tb[k], 5) for k in tb}                  # still inside the verified box: keep it (no jitter)
        else:
            ux0, uy0 = min(nb['x'], tb['x']), min(nb['y'], tb['y'])
            ux1, uy1 = max(nb['x'] + nb['w'], tb['x'] + tb['w']), max(nb['y'] + nb['h'], tb['y'] + tb['h'])
            box = {'x': round(ux0, 5), 'y': round(uy0, 5), 'w': round(ux1 - ux0, 5), 'h': round(uy1 - uy0, 5)} \
                if _v3_box_iou(nb, tb) >= 0.7 else nb
        quality, hint = _v3_quality(gray, rect, th / f, f)
        return {'found': True, 'verified': True, 'tracked': True, 'detector': 'v3', 'box': box,
                'confidence': float(track.get('confidence') or 0.8), 'rows': p['rows'],
                'nutrients': list(track.get('nutrients') or []), 'signature': track.get('signature') or '',
                'ready': hint is None, 'hint': hint, 'quality': quality,
                'debug': {'tracked': True, 'ms': int((time.monotonic() - started) * 1000)}}
    return None


def _v3_detect(frame, track=None):
    """Locate, verify and tightly box a genuine nutrition table in a live camera frame."""
    started = time.monotonic()
    empty = {'found': False, 'box': None, 'confidence': 0., 'rows': 0, 'verified': False, 'detector': 'v3', 'hint': None}
    if frame is None or frame.size == 0 or min(frame.shape[:2]) < 40:
        return empty
    H0, W0 = frame.shape[:2]
    f = min(1., 1400. / max(H0, W0))
    img = cv2.resize(frame, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else frame
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    h, w = gray.shape
    dbg = {'frame': [W0, H0], 'work': [w, h], 'passes': 0, 'timeouts': 0, 'proposals': 0, 'ocr_keys': 0}
    M = Minv = None
    angle = _v3_skew(gray)
    if 0.6 <= abs(angle) <= 14:
        M = cv2.getRotationMatrix2D((w / 2., h / 2.), angle, 1.0)
        gray = cv2.warpAffine(gray, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        Minv = cv2.invertAffineTransform(M)
    dbg['skew'] = round(angle, 2)
    mean_all, std_all = float(np.mean(gray)), float(np.std(gray))
    BUDGET = 2.0                       # seconds of OCR per frame at most: the live loop must stay responsive
    cand = None                         # best table-shaped block that named >=3 nutrients but failed strict row checks
    best = None; seen_table = False; seen_strong = False; seen_th = 0.; seen_kw = 0

    clahe_gray = cv2.createCLAHE(clipLimit=3., tileGridSize=(8, 8)).apply(gray)
    for mode_gray, light_text in ((gray, False), (clahe_gray, False), (gray, True)):
        props, comps, th = _v3_proposals(mode_gray, light_text)
        dbg['proposals'] += len(props)
        if track and mode_gray is gray and not light_text:
            tracked = _v3_try_track(props, th, track, gray, Minv, f, w, h, started)
            if tracked:
                return tracked
        for p in props[:3]:
            if time.monotonic() - started > BUDGET or dbg['passes'] + dbg['timeouts'] >= 5:
                break
            if p['table_like'] < 0.2:                # running prose / paragraphs: never worth OCR time
                continue
            seen_table = True; seen_th = max(seen_th, th)
            seen_strong = seen_strong or (p['table_like'] >= 0.5 and p['rows'] >= 6)
            x0, y0, x1, y1 = p['rect']
            px, py = 0.04 * (x1 - x0) + 1.0 * th, 0.05 * (y1 - y0) + 1.2 * th
            rx0, ry0, rx1, ry1 = int(max(0, x0 - px)), int(max(0, y0 - py)), int(min(w, x1 + px)), int(min(h, y1 + py))
            roi = mode_gray[ry0:ry1, rx0:rx1]
            roi = 255 - roi if light_text else roi
            roi = _v3_clean_roi(roi)
            s = float(np.clip(22. / th, 1., 3.))
            zoom = cv2.resize(roi, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC) if s > 1.05 else roi
            s = s if s > 1.05 else 1.
            strong_shape = p['table_like'] >= 0.45 and p['rows'] >= 6
            for psm in (6, 11):
                remaining = BUDGET + 0.8 - (time.monotonic() - started)
                if remaining < 0.5 or dbg['passes'] + dbg['timeouts'] >= 5 or (psm == 11 and mode_gray is not gray):
                    break
                try:
                    words = _auto_read_words(zoom, psm, (rx0, ry0), s, timeout=min(2.5, remaining))
                except pytesseract.TesseractNotFoundError:
                    raise
                except RuntimeError as exc:
                    if 'timeout' not in str(exc).lower():
                        raise
                    dbg['timeouts'] += 1
                    continue
                dbg['passes'] += 1
                kws = {k for wd in words for k in [_v3_key(t) for t in re.findall(r'[a-z]+', wd['t'].lower())] if k}
                seen_kw = max(seen_kw, len(kws))
                lines_ = _auto_lines(words)
                prose = sum(len(ln['words']) >= 8 for ln in lines_) / float(max(1, len(lines_)))     # sentences, not table rows
                if strong_shape and len(kws) >= 3 and prose < 0.2 and (cand is None or len(kws) > len(cand['keys'])):
                    cand = {'keys': sorted(kws), 'rect': (rx0, ry0, rx1, ry1), 'th': th, 'light': light_text, 'mode_gray': mode_gray,
                            'rows': p['rows'], 'digit_rows': 0, 'header': False, 'score': 5 * len(kws), 'signature': 'k:' + '|k:'.join(sorted(kws))}
                block = _v3_read_block(words, lenient=strong_shape)
                # The older numeric-row verifier remains as an extra confirmation, never a requirement.
                if block:
                    strict = None
                    try:
                        strict = _auto_find_block(words, w, h)
                    except Exception:
                        pass
                    if strict:
                        block['score'] += 15
                    block['ext'] = _v3_extend(block, comps, th, w, h)
                    block['th'] = th; block['light'] = light_text; block['mode_gray'] = mode_gray
                    if best is None or block['score'] > best['score']:
                        best = block
                    break                       # this block is verified; no need for the second layout pass
            if best and len(best['keys']) >= 5:
                break
        if best:
            break

    if not best and cand:       # fallback: a table-shaped block that names several nutrients is a label; Groq makes the final call
        cand['ext'] = cand['rect']; best = cand; dbg['promoted'] = True
    dbg['ocr_keys'] = seen_kw
    dbg['ms'] = int((time.monotonic() - started) * 1000)
    if not best:
        hint = None
        if mean_all < 45:
            hint = 'light'
        elif seen_table and seen_kw >= 3:
            hint = 'partial'
        elif seen_strong and seen_th / f < 8.0:       # clearly table-shaped but too small to read
            hint = 'closer'
        _v3_log(('none', hint), 'no label  hint=%s  %s' % (hint, dbg))
        return {**empty, 'hint': hint, 'debug': dbg}

    th = best['th']
    ex0, ey0, ex1, ey1 = best['ext']
    if not best['header']:
        top = _v3_header_strip(best['mode_gray'], best['light'], best['ext'], th, started)
        if top is not None and top < ey0:
            ey0 = top
    padx, pady = 1.3 * th, 1.0 * th
    ex0, ey0, ex1, ey1 = max(0., ex0 - padx), max(0., ey0 - pady), min(float(w), ex1 + padx), min(float(h), ey1 + pady)
    quality, hint = _v3_quality(gray, (ex0, ey0, ex1, ey1), th / f, f)
    if Minv is not None:
        pts = cv2.transform(np.array([[[ex0, ey0], [ex1, ey0], [ex1, ey1], [ex0, ey1]]], np.float32), Minv)[0]
        ex0, ey0 = float(pts[:, 0].min()), float(pts[:, 1].min()); ex1, ey1 = float(pts[:, 0].max()), float(pts[:, 1].max())
        ex0, ey0, ex1, ey1 = max(0., ex0), max(0., ey0), min(float(w), ex1), min(float(h), ey1)
    confidence = min(1., 0.45 + 0.07 * len(best['keys']) + 0.04 * best['digit_rows'] + 0.10 * best['header'])
    _v3_log(('label', tuple(best['keys']), hint), 'LABEL keys=%s digits=%d header=%s %dms hint=%s quality=%s' % (
        ','.join(best['keys']), best['digit_rows'], best['header'], dbg['ms'], hint, quality))
    return {'found': True, 'verified': True, 'detector': 'v3',
            'box': {'x': round(ex0 / w, 5), 'y': round(ey0 / h, 5), 'w': round((ex1 - ex0) / w, 5), 'h': round((ey1 - ey0) / h, 5)},
            'confidence': round(confidence, 3), 'rows': best['rows'], 'nutrients': best['keys'],
            'signature': best['signature'], 'ready': hint is None, 'hint': hint, 'quality': quality, 'debug': dbg}


_V3_SAVE = os.environ.get('NUTRISCAN_SAVE_DETECT_FRAMES', '').strip().lower() in ('1', 'true', 'yes', 'on')


def detect_label_region(frame, track=None):
    """Public entry point. Set NUTRISCAN_SAVE_DETECT_FRAMES=1 to keep the last frames the detector saw
    (annotated with its verdict) in ./detect_debug/ so a failure can be diagnosed from real camera images."""
    try:
        result = _v3_detect(frame, track)
    except Exception as exc:
        import traceback
        print('[detect v3] CRASH:', repr(exc)); traceback.print_exc()
        raise
    if _V3_SAVE and frame is not None:
        try:
            os.makedirs('detect_debug', exist_ok=True)
            img = frame.copy(); H, W = img.shape[:2]
            if result.get('box'):
                b = result['box']
                cv2.rectangle(img, (int(b['x'] * W), int(b['y'] * H)), (int((b['x'] + b['w']) * W), int((b['y'] + b['h']) * H)), (0, 0, 255), max(2, W // 400))
            note = 'found=%s hint=%s %s' % (result.get('found'), result.get('hint'), (result.get('debug') or {}).get('ms', ''))
            cv2.putText(img, note, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, max(.6, W / 1600.), (0, 0, 255), 2)
            stamp = time.strftime('%H%M%S') + '_%03d' % int((time.time() % 1) * 1000)
            cv2.imwrite(os.path.join('detect_debug', 'frame_%s_%s.jpg' % (stamp, 'FOUND' if result.get('found') else 'none')), img, [cv2.IMWRITE_JPEG_QUALITY, 88])
            old = sorted(f for f in os.listdir('detect_debug') if f.startswith('frame_'))
            for f in old[:-14]:
                os.remove(os.path.join('detect_debug', f))
        except Exception as exc:
            print('[detect v3] could not save debug frame:', exc)
    return result


# ---------------------------------------------------------------------------
# NEW: nutrition score (0-100) built from the rows that were already extracted
# ---------------------------------------------------------------------------
# The method follows the logic of the public Nutri-Score algorithm (points for
# energy, sugars, saturated fat and sodium; credit for fibre and protein) and maps
# the result onto 0-100. It is an informational estimate, not an official grade.

_ENERGY_KJ = [335, 670, 1005, 1340, 1675, 2010, 2345, 2680, 3015, 3350]
_SUGAR_G = [4.5, 9, 13.5, 18, 22.5, 27, 31, 36, 40, 45]
_SATFAT_G = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
_SODIUM_MG = [90, 180, 270, 360, 450, 540, 630, 720, 810, 900]
_FIBRE_G = [0.9, 1.9, 2.8, 3.7, 4.7]
_PROTEIN_G = [1.6, 3.2, 4.8, 6.4, 8.0]

_NUM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(kcal|cal|kj|mg|mcg|µg|μg|ug|gm|g|ml|%)?", re.IGNORECASE)


def _points(value, thresholds):
    return sum(1 for t in thresholds if value > t)


def _clean_numbers(text):
    text = str(text).lower().replace("\u2013", "-").replace("\u2014", "-")
    text = re.sub(r"(\d),(\d{3})(?!\d)", r"\1\2", text)   # 1,200 -> 1200
    return re.sub(r"(\d),(\d)", r"\1.\2", text)            # 1,5 -> 1.5


def _nutrient_key(label):
    """Map a printed row label to the nutrient we score (or None)."""
    l = re.sub(r"[^a-z ]", " ", str(label).lower())
    l = re.sub(r"\s+", " ", l).strip()
    if not l:
        return None
    if "added" in l and "sugar" in l:
        return None
    if "from fat" in l:
        return None
    if re.search(r"\b(trans|cholesterol|polyunsat|monounsat|unsaturated)", l):
        return None
    if "saturat" in l:
        return "satfat"
    if "sugar" in l:
        return "sugar"
    if "fibre" in l or "fiber" in l:
        return "fibre"
    if "protein" in l:
        return "protein"
    if "sodium" in l:
        return "sodium"
    if re.search(r"\bsalt\b", l):
        return "salt"
    if re.search(r"\b(energy|calories|kcal)\b", l):
        return "energy"
    if re.search(r"\b(total )?fat\b", l) and "fatty" not in l:
        return "fat"
    return None


def _serving_grams(serving_text):
    text = _clean_numbers(serving_text)
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:g|gm|ml)\b", text)
    if m:
        grams = float(m.group(1))
        if 0 < grams <= 1000:
            return grams
    return None


def _row_basis(text):
    t = text.lower()
    if re.search(r"100\s*(?:g|gm|ml)\b", t):
        return "per100"
    if re.search(r"serv|portion|per\s*(?:pack|piece|biscuit|bar|can|bottle)", t):
        return "serving"
    return None


def _first_value(key, value_text):
    """Return the first usable reading for this nutrient in the nutrient's own unit."""
    text = _clean_numbers(value_text)
    tokens = [(float(n), (u or "").lower()) for n, u in _NUM_RE.findall(text)]
    if not tokens:
        return None
    if key == "energy":
        for number, unit in tokens:
            if unit == "kcal" or unit == "cal":
                return number
        for number, unit in tokens:
            if unit == "kj":
                return number / 4.184
        number, unit = tokens[0]
        return number if unit in ("", "kcal", "cal") else None
    for number, unit in tokens:
        if unit == "%":
            continue
        if key == "sodium":
            if unit == "mg":
                return number
            if unit in ("g", "gm"):
                return number * 1000.0
            if unit == "":
                return number          # label printed "Sodium 120" – assume mg
            continue
        if key == "salt":
            if unit in ("g", "gm", ""):
                return number
            if unit == "mg":
                return number / 1000.0
            continue
        if unit in ("g", "gm", ""):
            return number
        if unit == "mg" and key in ("fibre", "protein", "sugar", "satfat", "fat"):
            return number / 1000.0
    return None


def _grade_for(score):
    if score >= 80:
        return "A", "Excellent", "#2e8b3d"
    if score >= 65:
        return "B", "Good", "#7fae2f"
    if score >= 50:
        return "C", "Average", "#e0a820"
    if score >= 35:
        return "D", "Poor", "#e9822b"
    return "E", "Very poor", "#d4433a"


def compute_nutrition_score(rows, serving_size="", context_text=""):
    """Score the scanned label from 0-100 (higher = more favourable)."""
    candidates = {}   # nutrient -> {"per100": v, "serving": v, "plain": v}
    ctx = (context_text or "").lower() + " " + " ".join(
        f"{r.get('label', '')} {r.get('value', '')}" for r in rows
    ).lower()

    for row in rows or []:
        label, value = str(row.get("label", "")), str(row.get("value", ""))
        key = _nutrient_key(label)
        if not key:
            continue
        reading = _first_value(key, value)
        if reading is None:
            continue
        slot = _row_basis(f"{label} {value}") or "plain"
        candidates.setdefault(key, {}).setdefault(slot, reading)

    serving_g = _serving_grams(serving_size)
    if not serving_g:
        m = re.search(r"serving size[^\n]{0,30}?(\d+(?:\.\d+)?)\s*(?:g|gm|ml)\b",
                      _clean_numbers(context_text or ""))
        serving_g = float(m.group(1)) if m else None

    # Work out what an untagged column means on this label.
    mentions_100 = bool(re.search(r"per\s*100\s*(?:g|gm|ml)\b", ctx))
    mentions_serving = bool(re.search(r"per\s*(?:serv|portion)|amount per", ctx))
    if mentions_100 and not mentions_serving:
        plain_basis = "per100"
    elif mentions_serving and not mentions_100:
        plain_basis = "serving"
    elif mentions_100 and mentions_serving:
        first_100 = re.search(r"per\s*100\s*(?:g|gm|ml)\b", ctx).start()
        first_serv = re.search(r"per\s*(?:serv|portion)|amount per", ctx).start()
        plain_basis = "per100" if first_100 <= first_serv else "serving"
    elif "nutrition facts" in ctx and serving_g:
        plain_basis = "serving"
    else:
        plain_basis = "asis"

    notes, values, basis_used = [], {}, set()
    for key, slots in candidates.items():
        if "per100" in slots:
            values[key] = slots["per100"]
            basis_used.add("per100")
            continue
        raw, slot = None, None
        if "serving" in slots:
            raw, slot = slots["serving"], "serving"
        elif "plain" in slots:
            raw, slot = slots["plain"], plain_basis
        if raw is None:
            continue
        if slot == "serving":
            if serving_g:
                values[key] = raw * 100.0 / serving_g
                basis_used.add("converted")
            else:
                values[key] = raw
                basis_used.add("asis")
        else:
            values[key] = raw
            basis_used.add("per100" if slot == "per100" else "asis")

    # Fold salt into sodium (1 g salt ~ 400 mg sodium).
    if "sodium" not in values and "salt" in values:
        values["sodium"] = values["salt"] * 400.0
        notes.append("Sodium estimated from salt (1 g salt ≈ 400 mg sodium).")

    # Plausibility: values per 100 g cannot exceed 100 g / ~900 kcal.
    for key in ("sugar", "satfat", "fat", "fibre", "protein"):
        if key in values and values[key] > 100:
            del values[key]
    if values.get("energy", 0) > 950:
        del values["energy"]
    if values.get("sodium", 0) > 40000:
        del values["sodium"]

    used_fat_proxy = False
    if "satfat" not in values and "fat" in values:
        values["satfat"] = values["fat"] / 3.0
        used_fat_proxy = True
        notes.append("Saturated fat is not on the label, so about one third of total fat was used as a proxy.")

    limit_keys = ("energy", "sugar", "satfat", "sodium")
    found_limits = [k for k in limit_keys if k in values]
    if len(found_limits) < 3:
        return {
            "available": False,
            "reason": "Not enough readable nutrients to score this label. Energy, sugars, saturated fat (or total fat) "
                      "and sodium (or salt) are needed – try a tighter crop or better lighting.",
        }

    energy_pts = _points(values["energy"] * 4.184, _ENERGY_KJ) if "energy" in values else 0
    sugar_pts = _points(values["sugar"], _SUGAR_G) if "sugar" in values else 0
    sat_pts = _points(values["satfat"], _SATFAT_G) if "satfat" in values else 0
    sodium_pts = _points(values["sodium"], _SODIUM_MG) if "sodium" in values else 0
    fibre_pts = _points(values.get("fibre", 0.0), _FIBRE_G)
    protein_pts = _points(values.get("protein", 0.0), _PROTEIN_G)

    negative = energy_pts + sugar_pts + sat_pts + sodium_pts
    protein_counted = negative < 11
    positive = fibre_pts + (protein_pts if protein_counted else 0)
    if not protein_counted and protein_pts:
        notes.append("Protein is not credited because the 'limit' points are high (as in the Nutri-Score method).")

    raw = negative - positive
    score = float(np.interp(raw, [-10, -1, 2, 10, 18, 40], [100, 80, 65, 50, 35, 0]))
    score = int(round(max(0.0, min(100.0, score))))
    grade, verdict, color = _grade_for(score)

    def comp(key, label, amount, unit, pts, max_pts, kind, counted=True, found=True):
        sub = (1 - pts / float(max_pts)) * 100 if kind == "limit" else pts / float(max_pts) * 100
        return {
            "key": key, "label": label, "kind": kind,
            "value": (f"{amount:.0f} {unit}" if amount >= 10 else f"{amount:.1f} {unit}") if found else "not found",
            "amount": round(amount, 2), "points": pts, "max_points": max_pts,
            "sub_score": int(round(sub)), "counted": counted, "found": found,
        }

    components = [
        comp("energy", "Energy", values.get("energy", 0.0), "kcal", energy_pts, 10, "limit", found="energy" in values),
        comp("sugar", "Sugars", values.get("sugar", 0.0), "g", sugar_pts, 10, "limit", found="sugar" in values),
        comp("satfat", "Saturated fat" + (" (est.)" if used_fat_proxy else ""), values.get("satfat", 0.0), "g",
             sat_pts, 10, "limit", found="satfat" in values),
        comp("sodium", "Sodium", values.get("sodium", 0.0), "mg", sodium_pts, 10, "limit", found="sodium" in values),
        comp("fibre", "Fibre", values.get("fibre", 0.0), "g", fibre_pts, 5, "benefit", found="fibre" in values),
        comp("protein", "Protein", values.get("protein", 0.0), "g", protein_pts, 5, "benefit",
             counted=protein_counted, found="protein" in values),
    ]
    missing = [c["label"] for c in components if not c["found"]]
    if missing:
        notes.append("Not found on the scan (counted as zero): " + ", ".join(missing) + ".")

    if "converted" in basis_used:
        basis = f"per 100 g (converted from the per-serving values, serving size ≈ {serving_g:g} g)"
    elif basis_used == {"per100"} or "per100" in basis_used and "asis" not in basis_used:
        basis = "per 100 g / 100 ml"
    else:
        basis = "values as printed (the label basis could not be confirmed)"
        notes.append("Could not confirm whether the values are per 100 g or per serving – they were scored as printed.")

    notes.append("Informational estimate based on the Nutri-Score method for general foods. "
                 "Drinks, oils and cheese are rated differently, and it is not medical advice.")
    return {
        "available": True,
        "score": score, "grade": grade, "verdict": verdict, "color": color,
        "basis": basis, "components": components, "notes": notes,
        "limit_points": negative, "benefit_points": positive,
    }


def safe_nutrition_score(rows, serving_size="", context_text=""):
    """Never let scoring problems break an otherwise successful scan."""
    try:
        return compute_nutrition_score(rows, serving_size, context_text)
    except Exception as exc:
        print("Nutrition score failed:", exc)
        return {"available": False, "reason": "The score could not be calculated for this scan."}


@app.route("/")
def index():
    return render_template_string(HTML)


@app.route("/detect", methods=["POST"])
def detect():
    """Live label detection using spatial nutrient-row verification."""
    uploaded = request.files.get("image")
    if not uploaded:
        return jsonify({"found": False, "error": "No frame was uploaded."}), 400
    frame = cv2.imdecode(np.frombuffer(uploaded.read(), np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        return jsonify({"found": False, "error": "Could not read the frame."}), 400
    track = None
    try:                      # optional: the label verified moments ago, so it can be followed cheaply
        track = json.loads(request.form.get("track") or "null")
        if not isinstance(track, dict):
            track = None
    except ValueError:
        track = None
    try:
        return jsonify(detect_label_region(frame, track))
    except pytesseract.TesseractNotFoundError:
        return jsonify({"found": False, "error": "Tesseract not found — check its installation and PATH."}), 503
    except Exception as exc:
        print("Label detection failed:", exc)
        return jsonify({"found": False, "error": "Label detector failed — check the Python terminal."}), 500


def _scan_response(payload, frame):
    try:
        payload["nutrition"] = scanner_nutrition(payload)
        # Keep the original point tables and grading, but do not score an unconfirmed basis.
        nutrition = payload["nutrition"]
        if nutrition["basis_confirmed"]:
            canonical = [{"label": x["label"], "value": f"{x['per100']:.8f} {x['unit']} per 100 {nutrition['unit']}"} for x in nutrition["items"] if x["per100"] is not None]
            payload["score"] = safe_nutrition_score(canonical, "", "per 100 " + nutrition["unit"])
            if nutrition["unit"] == "ml" and payload["score"].get("available"):
                payload["score"].setdefault("notes", []).append("Existing general-food thresholds are used per 100 ml as an approximation; this is not a mass conversion or beverage-specific score.")
        elif payload.get("rows"):
            payload["score"] = {"available": False, "reason": "A confirmed per-100 basis is needed for a comparable score."}
        if payload.get("rows") and (nutrition["items"] or any(basket_scoring.map_label(str(r.get('label',''))) for r in payload['rows'])):
            # A bounded thumbnail of the submitted label only; no external storage needed.
            thumbnail = None
            if nutri_accounts.user():
                h, w = frame.shape[:2]
                factor = min(1.0, 360.0 / max(h, w))
                small = cv2.resize(frame, (max(1, int(w*factor)), max(1, int(h*factor)))) if factor < 1 else frame
                ok, jpg = cv2.imencode(".jpg", small, [int(cv2.IMWRITE_JPEG_QUALITY), 65])
                if ok and len(jpg) <= 120000:
                    thumbnail = base64.b64encode(jpg.tobytes()).decode("ascii")
            payload["history_id"] = nutri_accounts.save_scan(payload, thumbnail)
    except Exception:
        app.logger.exception("Serving presentation or history could not be saved")
    return jsonify(payload)


@app.route("/scan", methods=["POST"])
def scan():
    # The browser sends the captured crop (recommended) or the full camera frame.
    uploaded = request.files.get("image")
    if uploaded:
        file_bytes = np.frombuffer(uploaded.read(), np.uint8)
        frame = cv2.imdecode(file_bytes, cv2.IMREAD_COLOR)
        if frame is None:
            return jsonify({
                "text": "",
                "rows": [],
                "ai_used": False,
                "error": "Could not read the uploaded image. Please capture it again.",
            }), 400
    else:
        return jsonify({
            "text": "",
            "rows": [],
            "ai_used": False,
            "error": "No image was uploaded. Capture a frame or select a crop and try again.",
        }), 400

    # Local OCR is only a fallback (API unavailable / AI returned no text). Running it first cost several
    # seconds on every scan, so it now runs lazily, only when its text is actually needed.
    ocr_cache = []

    def get_ocr_text():
        if not ocr_cache:
            ocr_cache.append(run_ocr(frame))
        return ocr_cache[0]

    try:
        ai_result = analyze_with_groq(frame)
        rows = ai_result["rows"]
        recognized_text = ai_result["recognized_text"] or get_ocr_text()
        details = []
        if ai_result["product_name"]:
            details.append(f"Product: {ai_result['product_name']}")
        if ai_result["serving_size"]:
            details.append(f"Serving size: {ai_result['serving_size']}")
        if ai_result["notes"]:
            details.append(f"AI note: {ai_result['notes']}")
        if recognized_text:
            details.append(recognized_text)
        full_text = "\n".join(details) if details else "AI could not read clear text from this image."

        error = ""
        if not rows:
            error = "AI could not identify clear nutrient rows. Try a tighter crop, better lighting, or a straighter angle."
        elif ai_result["notes"]:
            error = f"AI scan complete. Please verify the label. Note: {ai_result['notes']}"
        else:
            error = "AI scan complete. Please verify all values against the original packaging."

        return _scan_response({
            "text": full_text,
            "rows": rows,
            "ai_used": True,
            "product_name": ai_result["product_name"],
            "serving_size": ai_result["serving_size"],
            "category": ai_result["category"],
            "score": safe_nutrition_score(rows, ai_result["serving_size"], full_text),
            "error": error,
        }, frame)

    except Exception as exc:
        print("Groq analysis failed; using OCR fallback:", exc)
        ocr_text = get_ocr_text()
        rows = extract_dynamic_rows(ocr_text)
        if not os.environ.get("GROQ_API_KEY", "").strip():
            message = "Groq API key not configured; showing OCR-only results. Set GROQ_API_KEY to enable AI."
        else:
            message = "AI scan unavailable; showing OCR-only results. Please verify the label."
        return _scan_response({
            "text": ocr_text,
            "rows": rows,
            "ai_used": False,
            "score": safe_nutrition_score(rows, "", ocr_text),
            "error": message if ocr_text else message + " No readable OCR text was found; try a tighter crop and better lighting.",
        }, frame)


# ---- Swiggy MCP OAuth 2.1 / PKCE (independent of scanner and basket) ----
# Production callback must be registered exactly with Swiggy. Redis keeps
# one-time OAuth state and bearer tokens server-side across Vercel instances.
import hashlib as _oauth_hashlib
import secrets as _oauth_secrets
from urllib.parse import urlencode as _oauth_urlencode, urlsplit as _oauth_urlsplit
from flask import redirect as _oauth_redirect, make_response as _oauth_make_response

_SWIGGY_AUTH_BASE = "https://mcp.swiggy.com"
_SWIGGY_REDIRECT_URI = "https://nutriscanner-sigma.vercel.app/auth/callback"
_SWIGGY_STATE_COOKIE = "__Host-nutri_swiggy_state"
_SWIGGY_SESSION_COOKIE = "__Host-nutri_swiggy_session"
_SWIGGY_STATE_TTL = 600
_SWIGGY_KEY_PREFIX = "nutriscanner:swiggy:production:v1:"


class _SwiggyAuthError(Exception):
    pass


def _swiggy_redis(*command):
    """Upstash Redis REST, no additional Python dependencies required."""
    url = os.environ.get("UPSTASH_REDIS_REST_URL", "").strip().rstrip("/")
    token = os.environ.get("UPSTASH_REDIS_REST_TOKEN", "").strip()
    if not url or not token:
        raise _SwiggyAuthError("Swiggy authentication storage is not configured.")
    parsed = _oauth_urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise _SwiggyAuthError("Swiggy authentication storage URL is invalid.")
    try:
        response = requests.post(url, json=list(command),
                                 headers={"Authorization": "Bearer " + token},
                                 timeout=8, allow_redirects=False)
        if response.status_code != 200:
            raise ValueError("Redis response failed")
        data = response.json()
        if not isinstance(data, dict) or "error" in data or "result" not in data:
            raise ValueError("Redis command failed")
        return data["result"]
    except (requests.RequestException, ValueError, TypeError):
        # Do not log credentials, command bodies or OAuth tokens.
        raise _SwiggyAuthError("Swiggy authentication storage is temporarily unavailable.") from None


def _swiggy_post(path, payload):
    try:
        response = requests.post(_SWIGGY_AUTH_BASE + path, json=payload,
                                 headers={"Accept": "application/json"},
                                 timeout=12, allow_redirects=False)
        if not 200 <= response.status_code < 300:
            raise ValueError("Swiggy request failed")
        data = response.json()
        if not isinstance(data, dict) or data.get("error"):
            raise ValueError("Swiggy returned an error")
        return data
    except (requests.RequestException, ValueError, TypeError):
        raise _SwiggyAuthError("Swiggy rejected or could not complete the authentication request. Check redirect approval and try again.") from None


def _swiggy_client_id():
    # Optional: reuse an already registered public client ID.
    configured = os.environ.get("SWIGGY_CLIENT_ID", "").strip()
    if configured:
        return configured
    key = _SWIGGY_KEY_PREFIX + "client_id"
    saved = _swiggy_redis("GET", key)
    if isinstance(saved, str) and saved:
        return saved
    data = _swiggy_post("/auth/register", {
        "client_name": "NutriScanner",
        "redirect_uris": [_SWIGGY_REDIRECT_URI],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    })
    client_id = data.get("client_id")
    if not isinstance(client_id, str) or not client_id:
        raise _SwiggyAuthError("Swiggy did not return a public client ID.")
    if data.get("token_endpoint_auth_method", "none") != "none" or data.get("client_secret"):
        raise _SwiggyAuthError("Swiggy returned a confidential client; this public-client flow needs different configuration.")
    # Retain one registration across serverless invocations.
    _swiggy_redis("SET", key, client_id, "NX")
    saved = _swiggy_redis("GET", key)
    if not isinstance(saved, str) or not saved:
        raise _SwiggyAuthError("Could not save the Swiggy client registration.")
    return saved


def _swiggy_response(body, status=200, clear_state=False):
    response = _oauth_make_response(jsonify(body), status)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    if clear_state:
        response.delete_cookie(_SWIGGY_STATE_COOKIE, path="/", secure=True,
                               httponly=True, samesite="Lax")
    return response


def _swiggy_valid_id(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", value) is not None


def _swiggy_read_session():
    """Internal helper for future MCP calls; never returns tokens to the browser."""
    session_id = request.cookies.get(_SWIGGY_SESSION_COOKIE)
    if not _swiggy_valid_id(session_id):
        return None
    raw = _swiggy_redis("GET", _SWIGGY_KEY_PREFIX + "session:" + session_id)
    if not raw:
        return None
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or not isinstance(data.get("access_token"), str):
            return None
        if float(data.get("expires_at", 0)) <= time.time():
            return None
        return data
    except (ValueError, TypeError, OverflowError):
        return None


@app.route("/auth/swiggy", methods=["GET"])
def swiggy_auth_start():
    """Open this URL to connect a Swiggy account via Swiggy's consent UI."""
    try:
        client_id = _swiggy_client_id()
        state = _oauth_secrets.token_urlsafe(32)
        verifier = _oauth_secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(
            _oauth_hashlib.sha256(verifier.encode("ascii")).digest()
        ).decode("ascii").rstrip("=")
        _swiggy_redis("SET", _SWIGGY_KEY_PREFIX + "state:" + state,
                      verifier, "EX", _SWIGGY_STATE_TTL)
        params = {
            "response_type": "code", "client_id": client_id,
            "redirect_uri": _SWIGGY_REDIRECT_URI,
            "code_challenge": challenge, "code_challenge_method": "S256",
            "state": state, "scope": "mcp:tools",
        }
        response = _oauth_redirect(_SWIGGY_AUTH_BASE + "/auth/authorize?" + _oauth_urlencode(params))
        response.set_cookie(_SWIGGY_STATE_COOKIE, state, max_age=_SWIGGY_STATE_TTL,
                            secure=True, httponly=True, samesite="Lax", path="/")
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response
    except _SwiggyAuthError as exc:
        return _swiggy_response({"connected": False, "error": str(exc)}, 503)


@app.route("/auth/callback", methods=["GET"])
def swiggy_auth_callback():
    """Registered production redirect URI for the Swiggy OAuth flow."""
    state = request.args.get("state", "")
    cookie_state = request.cookies.get(_SWIGGY_STATE_COOKIE, "")
    code = request.args.get("code", "")
    if not state and not code and not request.args.get("error"):
        return _swiggy_response({
            "connected": False,
            "message": "NutriScanner Swiggy callback is active. Start authentication at /auth/swiggy.",
        }, 400)
    if (len(request.args.getlist("state")) != 1 or
            not _swiggy_valid_id(state) or not _swiggy_valid_id(cookie_state) or
            not _oauth_secrets.compare_digest(state, cookie_state)):
        return _swiggy_response({"connected": False, "error": "Invalid OAuth state. Start authentication again."}, 400)
    try:
        # GETDEL atomically consumes state; replayed callbacks cannot exchange again.
        verifier = _swiggy_redis("GETDEL", _SWIGGY_KEY_PREFIX + "state:" + state)
        if not isinstance(verifier, str) or not verifier:
            return _swiggy_response({"connected": False, "error": "Authentication expired or was already used. Start again."}, 400, True)
        if request.args.get("error"):
            return _swiggy_response({"connected": False, "error": "Swiggy authentication was denied or cancelled."}, 400, True)
        if len(request.args.getlist("code")) != 1 or not code or len(code) > 4096:
            return _swiggy_response({"connected": False, "error": "Missing or invalid authorization code."}, 400, True)
        data = _swiggy_post("/auth/token", {
            "grant_type": "authorization_code", "code": code,
            "code_verifier": verifier, "redirect_uri": _SWIGGY_REDIRECT_URI,
        })
        access_token = data.get("access_token")
        try:
            ttl = int(data.get("expires_in", 0))
        except (TypeError, ValueError, OverflowError):
            ttl = 0
        if (not isinstance(access_token, str) or not access_token or
                str(data.get("token_type", "")).lower() != "bearer" or ttl <= 0):
            raise _SwiggyAuthError("Swiggy returned an invalid token response.")
        ttl = min(ttl, 30 * 24 * 60 * 60)
        session_id = _oauth_secrets.token_urlsafe(32)
        record = {"access_token": access_token,
                  "refresh_token": data.get("refresh_token"),
                  "expires_at": time.time() + ttl}
        _swiggy_redis("SET", _SWIGGY_KEY_PREFIX + "session:" + session_id,
                      json.dumps(record), "EX", ttl)
        old_id = request.cookies.get(_SWIGGY_SESSION_COOKIE)
        if _swiggy_valid_id(old_id):
            _swiggy_redis("DEL", _SWIGGY_KEY_PREFIX + "session:" + old_id)
        # Strip authorization code and state from the visible URL.
        response = _oauth_redirect("/auth/swiggy/status", code=303)
        response.set_cookie(_SWIGGY_SESSION_COOKIE, session_id, max_age=ttl,
                            secure=True, httponly=True, samesite="Lax", path="/")
        response.delete_cookie(_SWIGGY_STATE_COOKIE, path="/", secure=True,
                               httponly=True, samesite="Lax")
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response
    except _SwiggyAuthError as exc:
        return _swiggy_response({"connected": False, "error": str(exc)}, 503, True)


@app.route("/auth/swiggy/status", methods=["GET"])
def swiggy_auth_status():
    """Reports local token availability, not live MCP access or token validity."""
    try:
        connected = _swiggy_read_session() is not None
        return _swiggy_response({
            "connected": connected,
            "message": ("Swiggy authentication completed. You can return to NutriScanner."
                        if connected else "No active Swiggy authentication session."),
        })
    except _SwiggyAuthError as exc:
        return _swiggy_response({"connected": False, "error": str(exc)}, 503)


# ---- NutriScan Smart Basket (separate module; reuses run_ocr / analyze_with_groq above) ----
import sys as _sys
import smart_basket
smart_basket.register(app, scanner=_sys.modules[__name__])
nutri_accounts.register(app)

import nutri_mobile
nutri_mobile.register(app)


if __name__ == "__main__":
    app.run(debug=False, threaded=True)
