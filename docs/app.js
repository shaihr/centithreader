/* ==========================================================================
   Centithreader Client — Offline AES-256-GCM Reader, Search & Date Explorer
   ========================================================================== */

(() => {
  "use strict";

  const STORAGE_KEYS = {
    PASSPHRASE: "centithreader_saved_passphrase_v1",
    THEME: "centithreader_theme_v1",
    FONT_SCALE: "centithreader_font_scale_v1",
    LAST_MSG_ID: "centithreader_last_msg_id_v1",
    DISMISSED_DEMO_NOTE: "centithreader_dismissed_demo_v1",
  };

  const FONT_SIZES_REM = [0.98, 1.05, 1.125, 1.22, 1.32];
  const URL_REGEX = /(https?:\/\/[^\s<>"')]+[^\s<>"'.,;:!?)])/g;

  // Application State
  const state = {
    archiveBuffer: null,
    manifest: null,
    activePassphrase: null,
    archive: null,
    flatMessages: [],
    msgById: new Map(),
    currentGlobalIdx: 0,
    activeHighlightTerms: [],
    searchSortAsc: true,
    threadsNewestFirst: false,
    activeThreadsTab: "current", // "current" | "all"
    fontScaleIdx: 2,
    randomHistory: [],
    sheetHistoryPushed: false,
    suppressHashChange: false,
  };

  // DOM References
  const el = {
    metaThemeColor: document.getElementById("meta-theme-color"),
    unlockScreen: document.getElementById("unlock-screen"),
    unlockCard: document.getElementById("unlock-card"),
    unlockForm: document.getElementById("unlock-form"),
    passphraseInput: document.getElementById("passphrase-input"),
    togglePassphraseBtn: document.getElementById("toggle-passphrase-visibility-btn"),
    rememberCheckbox: document.getElementById("remember-passphrase-checkbox"),
    unlockSubmitBtn: document.getElementById("unlock-submit-btn"),
    unlockSubmitLabel: document.getElementById("unlock-submit-label"),
    unlockError: document.getElementById("unlock-error"),
    archiveStatusText: document.getElementById("archive-status-text"),
    networkBadgeText: document.getElementById("network-badge-text"),

    appShell: document.getElementById("app-shell"),
    openThreadsBtn: document.getElementById("open-threads-btn"),
    topThreadIndicator: document.getElementById("top-thread-indicator"),
    randomEmailBtn: document.getElementById("random-email-btn"),
    openSearchBtn: document.getElementById("open-search-btn"),
    toggleThemeBtn: document.getElementById("toggle-theme-btn"),
    themeIconMoon: document.getElementById("theme-icon-moon"),
    themeIconSun: document.getElementById("theme-icon-sun"),
    lockVaultBtn: document.getElementById("lock-vault-btn"),

    statusStrip: document.getElementById("status-strip"),
    statusBannerText: document.getElementById("status-banner-text"),
    statusBannerActionBtn: document.getElementById("status-banner-action-btn"),

    letterCard: document.getElementById("letter-card"),
    openCurrentThreadListBtn: document.getElementById("open-current-thread-list-btn"),
    threadKickerText: document.getElementById("thread-kicker-text"),
    threadDateSpan: document.getElementById("thread-date-span"),
    threadSubjectHeading: document.getElementById("thread-subject-heading"),
    messageSenderPill: document.getElementById("message-sender-pill"),
    messageSenderName: document.getElementById("message-sender-name"),
    messageDatePrimary: document.getElementById("message-date-primary"),
    messageDateDelta: document.getElementById("message-date-delta"),
    letterBody: document.getElementById("letter-body"),
    archiveSummaryFooter: document.getElementById("archive-summary-footer"),
    shareLetterBtn: document.getElementById("share-letter-btn"),
    shareInviteBtn: document.getElementById("share-invite-btn"),
    fontDecreaseBtn: document.getElementById("font-decrease-btn"),
    fontIncreaseBtn: document.getElementById("font-increase-btn"),

    prevEmailBtn: document.getElementById("prev-email-btn"),
    prevBtnMain: document.getElementById("prev-btn-main"),
    prevBtnSub: document.getElementById("prev-btn-sub"),
    bottomPositionPillBtn: document.getElementById("bottom-position-pill-btn"),
    bottomPositionLabel: document.getElementById("bottom-position-label"),
    nextEmailBtn: document.getElementById("next-email-btn"),
    nextBtnMain: document.getElementById("next-btn-main"),
    nextBtnSub: document.getElementById("next-btn-sub"),

    searchSheetBackdrop: document.getElementById("search-sheet-backdrop"),
    closeSearchSheetBtn: document.getElementById("close-search-sheet-btn"),
    searchQueryInput: document.getElementById("search-query-input"),
    clearSearchQueryBtn: document.getElementById("clear-search-query-btn"),
    filterYearSelect: document.getElementById("filter-year-select"),
    filterMonthSelect: document.getElementById("filter-month-select"),
    filterSenderSelect: document.getElementById("filter-sender-select"),
    filterSenderMeOpt: document.getElementById("filter-sender-me-opt"),
    filterSenderFriendOpt: document.getElementById("filter-sender-friend-opt"),
    filterDateFrom: document.getElementById("filter-date-from"),
    filterDateTo: document.getElementById("filter-date-to"),
    resetSearchFiltersBtn: document.getElementById("reset-search-filters-btn"),
    searchResultsCountText: document.getElementById("search-results-count-text"),
    toggleSearchSortBtn: document.getElementById("toggle-search-sort-btn"),
    searchResultsList: document.getElementById("search-results-list"),

    threadsSheetBackdrop: document.getElementById("threads-sheet-backdrop"),
    closeThreadsSheetBtn: document.getElementById("close-threads-sheet-btn"),
    tabCurrentThreadBtn: document.getElementById("tab-current-thread-btn"),
    tabAllThreadsBtn: document.getElementById("tab-all-threads-btn"),
    threadsSheetSummaryText: document.getElementById("threads-sheet-summary-text"),
    toggleThreadsOrderBtn: document.getElementById("toggle-threads-order-btn"),
    threadsSheetList: document.getElementById("threads-sheet-list"),

    toast: document.getElementById("toast"),
  };

  /* ========================================================================
     Theme & Font Sizing
     ======================================================================== */

  function initPreferences() {
    const savedTheme = localStorage.getItem(STORAGE_KEYS.THEME);
    const prefersDark =
      window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    applyTheme(savedTheme || (prefersDark ? "dark" : "light"), false);

    const savedScale = Number.parseInt(localStorage.getItem(STORAGE_KEYS.FONT_SCALE) || "2", 10);
    if (!Number.isNaN(savedScale) && savedScale >= 0 && savedScale < FONT_SIZES_REM.length) {
      state.fontScaleIdx = savedScale;
    }
    applyFontScale();
  }

  function applyTheme(theme, persist = true) {
    const isDark = theme === "dark";
    document.documentElement.setAttribute("data-theme", isDark ? "dark" : "light");
    el.themeIconMoon.hidden = isDark;
    el.themeIconSun.hidden = !isDark;
    el.metaThemeColor.setAttribute("content", isDark ? "#131520" : "#FDF7FA");
    if (persist) {
      localStorage.setItem(STORAGE_KEYS.THEME, isDark ? "dark" : "light");
    }
  }

  function applyFontScale() {
    const rem = FONT_SIZES_REM[state.fontScaleIdx];
    document.documentElement.style.setProperty("--reader-font-size", `${rem}rem`);
    el.fontDecreaseBtn.disabled = state.fontScaleIdx <= 0;
    el.fontIncreaseBtn.disabled = state.fontScaleIdx >= FONT_SIZES_REM.length - 1;
  }

  let toastTimer = null;
  function showToast(message) {
    el.toast.textContent = message;
    el.toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.toast.hidden = true;
    }, 2600);
  }

  /* ========================================================================
     Encrypted Archive Fetch & Web Crypto AES-256-GCM Decryption
     ======================================================================== */

  async function fetchEncryptedArchive(forceRefresh = false) {
    let manifest = null;
    try {
      const verRes = await fetch("./data/version.json", {
        cache: forceRefresh ? "no-store" : "default",
      });
      if (verRes.ok) {
        manifest = await verRes.json();
      }
    } catch {
      // Offline fallback handled by Service Worker / archive fetch
    }

    const archiveUrl =
      manifest && manifest.hash ? `./data/archive.enc?v=${encodeURIComponent(manifest.hash)}` : "./data/archive.enc";

    const res = await fetch(archiveUrl);
    if (!res.ok) {
      throw new Error(`Could not load encrypted archive (HTTP ${res.status}).`);
    }
    const buffer = await res.arrayBuffer();
    state.archiveBuffer = buffer;
    state.manifest = manifest;

    const kb = (buffer.byteLength / 1024).toFixed(1);
    el.networkBadgeText.textContent = `${navigator.onLine ? "Ready" : "Offline ready"} · ${kb} KB`;
    return { buffer, manifest };
  }

  async function decryptArchiveBuffer(buffer, passphrase) {
    const bytes = new Uint8Array(buffer);
    if (bytes.byteLength < 9 + 16 + 12 + 16) {
      throw new Error("Encrypted archive file is incomplete or corrupted.");
    }

    const magic = new TextDecoder("ascii").decode(bytes.slice(0, 4));
    if (magic !== "CTHR") {
      throw new Error("Unrecognized archive format header.");
    }

    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const version = view.getUint8(4);
    if (version !== 1) {
      throw new Error(`Unsupported archive version (${version}).`);
    }
    const iterations = view.getUint32(5, false);
    if (iterations < 10000 || iterations > 10000000) {
      throw new Error("Invalid key derivation parameters.");
    }

    const header = bytes.slice(0, 9);
    const salt = bytes.slice(9, 25);
    const iv = bytes.slice(25, 37);
    const ciphertext = bytes.slice(37);

    const baseKey = await crypto.subtle.importKey(
      "raw",
      new TextEncoder().encode(passphrase),
      "PBKDF2",
      false,
      ["deriveKey"]
    );

    const aesKey = await crypto.subtle.deriveKey(
      {
        name: "PBKDF2",
        salt,
        iterations,
        hash: "SHA-256",
      },
      baseKey,
      { name: "AES-GCM", length: 256 },
      false,
      ["decrypt"]
    );

    let compressedBuffer;
    try {
      compressedBuffer = await crypto.subtle.decrypt(
        {
          name: "AES-GCM",
          iv,
          additionalData: header,
          tagLength: 128,
        },
        aesKey,
        ciphertext
      );
    } catch {
      const badKeyErr = new Error("Incorrect passphrase — could not unlock archive.");
      badKeyErr.isAuthFailure = true;
      throw badKeyErr;
    }

    const ds = new DecompressionStream("gzip");
    const decompressedStream = new Blob([compressedBuffer]).stream().pipeThrough(ds);
    const jsonText = await new Response(decompressedStream).text();
    return JSON.parse(jsonText);
  }

  /* ========================================================================
     Indexing & Date Helpers
     ======================================================================== */

  const SHORT_MONTHS = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
  ];
  const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

  function parseMessageDateParts(dateIso, ts) {
    // Prefer preserving original local date & clock time from RFC-2822 ISO string (e.g. 2010-03-07T21:40:00+02:00)
    if (typeof dateIso === "string") {
      const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(dateIso);
      if (m) {
        const year = Number(m[1]);
        const month = Number(m[2]);
        const day = Number(m[3]);
        const hour = m[4];
        const minute = m[5];
        const utcDate = new Date(Date.UTC(year, month - 1, day));
        const weekday = WEEKDAYS[utcDate.getUTCDay()];
        return {
          ymd: `${m[1]}-${m[2]}-${m[3]}`,
          year,
          month,
          day,
          timeStr: `${hour}:${minute}`,
          weekday,
          shortDate: `${SHORT_MONTHS[month - 1]} ${day}, ${year}`,
          fullDate: `${weekday}, ${SHORT_MONTHS[month - 1]} ${day}, ${year} · ${hour}:${minute}`,
        };
      }
    }
    const d = new Date(ts * 1000);
    const year = d.getFullYear();
    const month = d.getMonth() + 1;
    const day = d.getDate();
    const hh = String(d.getHours()).padStart(2, "0");
    const mm = String(d.getMinutes()).padStart(2, "0");
    const ymd = `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
    return {
      ymd,
      year,
      month,
      day,
      timeStr: `${hh}:${mm}`,
      weekday: WEEKDAYS[d.getDay()],
      shortDate: `${SHORT_MONTHS[month - 1]} ${day}, ${year}`,
      fullDate: `${WEEKDAYS[d.getDay()]}, ${SHORT_MONTHS[month - 1]} ${day}, ${year} · ${hh}:${mm}`,
    };
  }

  function formatRelativeGap(prevTs, currTs, prevIdx) {
    const diffSec = Math.max(0, currTs - prevTs);
    if (diffSec < 60) return `moments after #${prevIdx}`;
    const mins = Math.round(diffSec / 60);
    if (mins < 60) return `${mins} min after #${prevIdx}`;
    const hours = Math.round(diffSec / 3600);
    if (hours < 36) return `${hours} hr after #${prevIdx}`;
    const days = Math.round(diffSec / 86400);
    if (days < 45) return `${days} day${days === 1 ? "" : "s"} after #${prevIdx}`;
    const months = Math.round(days / 30.44);
    if (months < 24) return `${months} mo after #${prevIdx}`;
    const years = (days / 365.25).toFixed(1);
    return `${years} yr after #${prevIdx}`;
  }

  function formatThreadDateSpan(thread) {
    const first = thread.messages[0]._date;
    const last = thread.messages[thread.messages.length - 1]._date;
    if (first.ymd === last.ymd) return first.shortDate;
    if (first.year === last.year && first.month === last.month) {
      return `${SHORT_MONTHS[first.month - 1]} ${first.day}–${last.day}, ${first.year}`;
    }
    if (first.year === last.year) {
      return `${SHORT_MONTHS[first.month - 1]} – ${SHORT_MONTHS[last.month - 1]} ${first.year}`;
    }
    return `${SHORT_MONTHS[first.month - 1]} ${first.year} – ${SHORT_MONTHS[last.month - 1]} ${last.year}`;
  }

  function hydrateArchive(archive) {
    state.archive = archive;
    state.flatMessages = [];
    state.msgById.clear();

    const yearCounts = new Map();
    const threads = archive.threads || [];

    for (let tIdx = 0; tIdx < threads.length; tIdx++) {
      const thread = threads[tIdx];
      thread._subjectLower = (thread.subject || "").toLowerCase();
      const msgs = thread.messages || [];

      for (let mIdx = 0; mIdx < msgs.length; mIdx++) {
        const msg = msgs[mIdx];
        const dateParts = parseMessageDateParts(msg.dateIso, msg.ts);
        msg._date = dateParts;
        msg._bodyLower = (msg.body || "").toLowerCase();

        const globalIdx = state.flatMessages.length;
        const entry = {
          globalIdx,
          threadIdx: tIdx,
          msgIdxInThread: mIdx,
          thread,
          msg,
        };
        state.flatMessages.push(entry);
        state.msgById.set(String(msg.id), globalIdx);
        yearCounts.set(dateParts.year, (yearCounts.get(dateParts.year) || 0) + 1);
      }
      thread._spanLabel = msgs.length > 0 ? formatThreadDateSpan(thread) : "";
    }

    // Populate sender filter labels
    const meName = archive.participants?.me?.name || "Me";
    const friendName = archive.participants?.friend?.name || "Friend";
    el.filterSenderMeOpt.textContent = `From ${meName}`;
    el.filterSenderFriendOpt.textContent = `From ${friendName}`;

    // Populate year selector chronologically
    const years = Array.from(yearCounts.keys()).sort((a, b) => a - b);
    el.filterYearSelect.innerHTML = "";
    const allOpt = document.createElement("option");
    allOpt.value = "";
    allOpt.textContent = `All years (${state.flatMessages.length})`;
    el.filterYearSelect.appendChild(allOpt);

    for (const yr of years) {
      const opt = document.createElement("option");
      opt.value = String(yr);
      opt.textContent = `${yr} (${yearCounts.get(yr)})`;
      el.filterYearSelect.appendChild(opt);
    }

    if (state.flatMessages.length > 0) {
      const firstDate = state.flatMessages[0].msg._date;
      const lastDate = state.flatMessages[state.flatMessages.length - 1].msg._date;
      el.filterDateFrom.min = firstDate.ymd;
      el.filterDateFrom.max = lastDate.ymd;
      el.filterDateTo.min = firstDate.ymd;
      el.filterDateTo.max = lastDate.ymd;

      const spanYears =
        firstDate.year === lastDate.year
          ? `${firstDate.year}`
          : `${firstDate.year}–${lastDate.year}`;
      el.archiveSummaryFooter.textContent = `${threads.length} threads · ${state.flatMessages.length.toLocaleString()} letters (${spanYears})`;
    }
  }

  /* ========================================================================
     Safe DOM Rendering (Zero innerHTML XSS, Automatic BiDi, Highlights & Links)
     ======================================================================== */

  function escapeRegExp(s) {
    return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  function buildHighlightRegex(terms) {
    const valid = (terms || []).map((t) => t.trim()).filter((t) => t.length >= 2);
    if (valid.length === 0) return null;
    // Sort longest terms first so phrases take precedence over substrings
    const sorted = [...valid].sort((a, b) => b.length - a.length);
    return new RegExp(`(${sorted.map(escapeRegExp).join("|")})`, "gi");
  }

  function appendHighlightedText(container, text, highlightRegex) {
    if (!highlightRegex) {
      container.appendChild(document.createTextNode(text));
      return;
    }
    let lastIndex = 0;
    highlightRegex.lastIndex = 0;
    let match;
    while ((match = highlightRegex.exec(text)) !== null) {
      if (match.index > lastIndex) {
        container.appendChild(document.createTextNode(text.slice(lastIndex, match.index)));
      }
      const mark = document.createElement("mark");
      mark.textContent = match[0];
      container.appendChild(mark);
      lastIndex = match.index + match[0].length;
      if (match[0].length === 0) break;
    }
    if (lastIndex < text.length) {
      container.appendChild(document.createTextNode(text.slice(lastIndex)));
    }
  }

  function renderRichParagraph(text, highlightRegex) {
    const p = document.createElement("p");
    p.setAttribute("dir", "auto");

    let lastIndex = 0;
    URL_REGEX.lastIndex = 0;
    let urlMatch;
    while ((urlMatch = URL_REGEX.exec(text)) !== null) {
      if (urlMatch.index > lastIndex) {
        appendHighlightedText(p, text.slice(lastIndex, urlMatch.index), highlightRegex);
      }
      const url = urlMatch[0];
      const a = document.createElement("a");
      a.href = url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      appendHighlightedText(a, url, highlightRegex);
      p.appendChild(a);
      lastIndex = urlMatch.index + url.length;
    }
    if (lastIndex < text.length) {
      appendHighlightedText(p, text.slice(lastIndex), highlightRegex);
    }
    return p;
  }

  function updateStatusBanner() {
    if (state.activeHighlightTerms.length > 0) {
      el.statusBannerText.textContent = `Highlighting matches for “${state.activeHighlightTerms.join(" ")}”`;
      el.statusBannerActionBtn.textContent = "Clear highlight";
      el.statusBannerActionBtn.onclick = () => {
        state.activeHighlightTerms = [];
        renderCurrentEmail(false);
      };
      el.statusStrip.hidden = false;
      return;
    }

    if (
      state.archive?.demo &&
      localStorage.getItem(STORAGE_KEYS.DISMISSED_DEMO_NOTE) !== "1"
    ) {
      el.statusBannerText.textContent =
        "Sample archive loaded — run `python3 centithread.py sync --friend ...` locally to replace with your real Gmail threads.";
      el.statusBannerActionBtn.textContent = "Dismiss";
      el.statusBannerActionBtn.onclick = () => {
        localStorage.setItem(STORAGE_KEYS.DISMISSED_DEMO_NOTE, "1");
        updateStatusBanner();
      };
      el.statusStrip.hidden = false;
      return;
    }

    el.statusStrip.hidden = true;
  }

  function renderCurrentEmail(scrollToTop = true, pushHash = true) {
    if (state.flatMessages.length === 0) return;

    const entry = state.flatMessages[state.currentGlobalIdx];
    const { thread, msg, msgIdxInThread } = entry;
    const totalInThread = thread.messages.length;
    const posInThread = msgIdxInThread + 1;

    // Top bar indicator
    el.topThreadIndicator.textContent = "Threads";

    // Letter header
    const threadLabel = totalInThread >= 50 ? `Centithread #${thread.num}` : `Thread #${thread.num}`;
    el.threadKickerText.textContent = `${threadLabel} · Email ${posInThread} of ${totalInThread}`;
    el.threadDateSpan.textContent = thread._spanLabel;
    el.threadSubjectHeading.textContent = thread.subject;

    const participants = state.archive.participants || {};
    const senderName =
      msg.from === "me"
        ? participants.me?.name || "Me"
        : participants.friend?.name || "Friend";
    el.messageSenderPill.setAttribute("data-sender", msg.from);
    el.messageSenderName.textContent = senderName;

    el.messageDatePrimary.textContent = msg._date.fullDate;
    el.messageDatePrimary.setAttribute("datetime", msg.dateIso || "");

    if (msgIdxInThread === 0) {
      el.messageDateDelta.textContent =
        totalInThread > 1 ? `Opened this ${totalInThread}-email thread` : "Single-message note";
    } else {
      const prevInThread = thread.messages[msgIdxInThread - 1];
      el.messageDateDelta.textContent = formatRelativeGap(
        prevInThread.ts,
        msg.ts,
        msgIdxInThread
      );
    }

    // Letter body paragraphs with automatic RTL/LTR dir="auto"
    const highlightRegex = buildHighlightRegex(state.activeHighlightTerms);
    el.letterBody.innerHTML = "";
    const paragraphs = (msg.body || "").split(/\n{2,}/);
    for (const para of paragraphs) {
      const trimmed = para.trim();
      if (!trimmed) continue;
      el.letterBody.appendChild(renderRichParagraph(trimmed, highlightRegex));
    }

    // Bottom navigation buttons (seamless in-thread & cross-thread stepping)
    el.bottomPositionLabel.textContent = `${posInThread} / ${totalInThread}`;

    if (state.currentGlobalIdx <= 0) {
      el.prevEmailBtn.disabled = true;
      el.prevBtnMain.textContent = "First letter";
      el.prevBtnSub.textContent = "";
    } else {
      el.prevEmailBtn.disabled = false;
      const prevEntry = state.flatMessages[state.currentGlobalIdx - 1];
      if (prevEntry.thread.id === thread.id) {
        el.prevBtnMain.textContent = "Previous";
        el.prevBtnSub.textContent = `Email #${posInThread - 1}`;
      } else {
        el.prevBtnMain.textContent = "Prev thread";
        el.prevBtnSub.textContent = `Thread #${prevEntry.thread.num} · #${prevEntry.thread.messages.length}`;
      }
    }

    if (state.currentGlobalIdx >= state.flatMessages.length - 1) {
      el.nextEmailBtn.disabled = true;
      el.nextBtnMain.textContent = "Latest letter";
      el.nextBtnSub.textContent = "";
    } else {
      el.nextEmailBtn.disabled = false;
      const nextEntry = state.flatMessages[state.currentGlobalIdx + 1];
      if (nextEntry.thread.id === thread.id) {
        el.nextBtnMain.textContent = "Next";
        el.nextBtnSub.textContent = `Email #${posInThread + 1}`;
      } else {
        el.nextBtnMain.textContent = "Next thread";
        el.nextBtnSub.textContent = `Thread #${nextEntry.thread.num} · #1`;
      }
    }

    updateStatusBanner();

    // Persist reading position locally & in hash for Android back-button history
    localStorage.setItem(STORAGE_KEYS.LAST_MSG_ID, String(msg.id));
    if (pushHash) {
      const targetHash = `#m=${encodeURIComponent(msg.id)}`;
      if (window.location.hash !== targetHash) {
        state.suppressHashChange = true;
        window.history.pushState(null, "", targetHash);
        setTimeout(() => {
          state.suppressHashChange = false;
        }, 0);
      }
    }

    if (scrollToTop) {
      window.scrollTo({ top: 0, behavior: "instant" });
    }
  }

  function navigateToGlobalIndex(idx, { highlightTerms = null, scrollToTop = true } = {}) {
    if (idx < 0 || idx >= state.flatMessages.length) return;
    state.currentGlobalIdx = idx;
    if (highlightTerms !== null) {
      state.activeHighlightTerms = highlightTerms;
    }
    renderCurrentEmail(scrollToTop, true);
  }

  function jumpToRandomEmail() {
    const total = state.flatMessages.length;
    if (total === 0) return;
    if (total === 1) {
      navigateToGlobalIndex(0, { highlightTerms: [] });
      return;
    }

    // Avoid repeating recent random picks
    const recentSet = new Set(state.randomHistory.slice(-Math.min(12, total - 1)));
    recentSet.add(state.currentGlobalIdx);

    let pick = Math.floor(Math.random() * total);
    let guard = 0;
    while (recentSet.has(pick) && guard < 25) {
      pick = Math.floor(Math.random() * total);
      guard++;
    }
    state.randomHistory.push(pick);

    const picked = state.flatMessages[pick];
    navigateToGlobalIndex(pick, { highlightTerms: [] });
    showToast(
      `Random jump · ${picked.msg._date.shortDate} (Thread #${picked.thread.num}, #${picked.msgIdxInThread + 1})`
    );
  }

  /* ========================================================================
     Word & Date Search Engine
     ======================================================================== */

  function parseSearchQuery(raw) {
    const terms = [];
    if (!raw || !raw.trim()) return terms;
    const regex = /"([^"]+)"|(\S+)/g;
    let m;
    while ((m = regex.exec(raw)) !== null) {
      const token = (m[1] || m[2] || "").trim().toLowerCase();
      if (token) terms.push(token);
    }
    return terms;
  }

  function buildSnippetNode(body, terms) {
    const clean = (body || "").replace(/\s+/g, " ").trim();
    const container = document.createElement("div");
    container.className = "result-snippet";
    container.setAttribute("dir", "auto");

    if (!terms.length) {
      container.textContent = clean.slice(0, 175) + (clean.length > 175 ? "…" : "");
      return container;
    }

    const lower = clean.toLowerCase();
    let firstHit = -1;
    for (const term of terms) {
      const idx = lower.indexOf(term);
      if (idx !== -1 && (firstHit === -1 || idx < firstHit)) {
        firstHit = idx;
      }
    }

    const start = firstHit > 48 ? firstHit - 42 : 0;
    const end = Math.min(clean.length, start + 175);
    const slice =
      (start > 0 ? "…" : "") + clean.slice(start, end) + (end < clean.length ? "…" : "");

    appendHighlightedText(container, slice, buildHighlightRegex(terms));
    return container;
  }

  function runSearchAndRender(limit = 200) {
    if (!state.archive) return;

    const rawQuery = el.searchQueryInput.value;
    el.clearSearchQueryBtn.hidden = !rawQuery;
    const terms = parseSearchQuery(rawQuery);

    const yearVal = el.filterYearSelect.value ? Number(el.filterYearSelect.value) : null;
    const monthVal = el.filterMonthSelect.value ? Number(el.filterMonthSelect.value) : null;
    const senderVal = el.filterSenderSelect.value;
    const dateFrom = el.filterDateFrom.value || null;
    const dateTo = el.filterDateTo.value || null;

    const hasAnyCriterion =
      terms.length > 0 || yearVal || monthVal || senderVal || dateFrom || dateTo;

    const matches = [];
    for (let i = 0; i < state.flatMessages.length; i++) {
      const entry = state.flatMessages[i];
      const { msg, thread } = entry;
      const d = msg._date;

      if (yearVal && d.year !== yearVal) continue;
      if (monthVal && d.month !== monthVal) continue;
      if (senderVal && msg.from !== senderVal) continue;
      if (dateFrom && d.ymd < dateFrom) continue;
      if (dateTo && d.ymd > dateTo) continue;

      if (terms.length > 0) {
        let allMatched = true;
        for (const t of terms) {
          if (!msg._bodyLower.includes(t) && !thread._subjectLower.includes(t)) {
            allMatched = false;
            break;
          }
        }
        if (!allMatched) continue;
      }

      matches.push(entry);
    }

    if (!state.searchSortAsc) {
      matches.reverse();
    }

    el.toggleSearchSortBtn.textContent = state.searchSortAsc
      ? "Oldest first ↑"
      : "Newest first ↓";

    if (!hasAnyCriterion) {
      el.searchResultsCountText.textContent = `Showing all ${matches.length.toLocaleString()} letters — type words or filter by date`;
    } else {
      el.searchResultsCountText.textContent = `${matches.length.toLocaleString()} matching letter${matches.length === 1 ? "" : "s"}`;
    }

    el.searchResultsList.innerHTML = "";
    if (matches.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No letters match those words and dates.";
      el.searchResultsList.appendChild(empty);
      return;
    }

    const participants = state.archive.participants || {};
    const slice = matches.slice(0, limit);
    const frag = document.createDocumentFragment();

    for (const entry of slice) {
      const { thread, msg, msgIdxInThread, globalIdx } = entry;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className =
        "list-item-btn" + (globalIdx === state.currentGlobalIdx ? " is-current" : "");
      btn.setAttribute("role", "listitem");

      const top = document.createElement("div");
      top.className = "list-item-top";
      const senderName =
        msg.from === "me"
          ? participants.me?.name || "Me"
          : participants.friend?.name || "Friend";

      const kicker = document.createElement("span");
      kicker.className = "list-item-kicker";
      kicker.textContent = `${senderName} · Thread #${thread.num} (${msgIdxInThread + 1}/${thread.messages.length})`;

      const dateSpan = document.createElement("span");
      dateSpan.textContent = msg._date.shortDate;

      top.appendChild(kicker);
      top.appendChild(dateSpan);

      const title = document.createElement("div");
      title.className = "list-item-title";
      title.setAttribute("dir", "auto");
      appendHighlightedText(title, thread.subject, buildHighlightRegex(terms));

      const snippet = buildSnippetNode(msg.body, terms);

      btn.appendChild(top);
      btn.appendChild(title);
      btn.appendChild(snippet);

      btn.addEventListener("click", () => {
        closeSheets();
        navigateToGlobalIndex(globalIdx, { highlightTerms: terms });
      });

      frag.appendChild(btn);
    }

    if (matches.length > limit) {
      const moreBtn = document.createElement("button");
      moreBtn.type = "button";
      moreBtn.className = "reset-filters-btn";
      moreBtn.style.margin = "12px auto 4px";
      moreBtn.style.display = "block";
      moreBtn.textContent = `Show more (${(matches.length - limit).toLocaleString()} remaining)`;
      moreBtn.addEventListener("click", () => runSearchAndRender(limit + 250));
      frag.appendChild(moreBtn);
    }

    el.searchResultsList.appendChild(frag);
  }

  /* ========================================================================
     Threads & In-Thread Email Switcher Sheet
     ======================================================================== */

  function renderThreadsSheet() {
    if (!state.archive || state.flatMessages.length === 0) return;

    const isCurrentTab = state.activeThreadsTab === "current";
    el.tabCurrentThreadBtn.setAttribute("aria-selected", isCurrentTab ? "true" : "false");
    el.tabAllThreadsBtn.setAttribute("aria-selected", !isCurrentTab ? "true" : "false");
    el.toggleThreadsOrderBtn.hidden = isCurrentTab;

    el.threadsSheetList.innerHTML = "";
    const participants = state.archive.participants || {};

    if (isCurrentTab) {
      const currEntry = state.flatMessages[state.currentGlobalIdx];
      const thread = currEntry.thread;
      el.threadsSheetSummaryText.textContent = `Thread #${thread.num} · ${thread.messages.length} letters (${thread._spanLabel})`;

      const frag = document.createDocumentFragment();
      let activeBtn = null;

      for (let i = 0; i < thread.messages.length; i++) {
        const msg = thread.messages[i];
        const gIdx = state.msgById.get(String(msg.id));
        const isCurrent = gIdx === state.currentGlobalIdx;

        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "list-item-btn" + (isCurrent ? " is-current" : "");
        btn.setAttribute("role", "listitem");

        const top = document.createElement("div");
        top.className = "list-item-top";

        const senderName =
          msg.from === "me"
            ? participants.me?.name || "Me"
            : participants.friend?.name || "Friend";

        const kicker = document.createElement("span");
        kicker.className = "list-item-kicker";
        kicker.textContent = `#${i + 1} · ${senderName}`;

        const dateEl = document.createElement("span");
        dateEl.textContent = `${msg._date.shortDate} · ${msg._date.timeStr}`;

        top.appendChild(kicker);
        top.appendChild(dateEl);

        const snippet = buildSnippetNode(msg.body, []);
        btn.appendChild(top);
        btn.appendChild(snippet);

        btn.addEventListener("click", () => {
          closeSheets();
          navigateToGlobalIndex(gIdx, { highlightTerms: [] });
        });

        if (isCurrent) activeBtn = btn;
        frag.appendChild(btn);
      }

      el.threadsSheetList.appendChild(frag);
      if (activeBtn) {
        requestAnimationFrame(() => {
          activeBtn.scrollIntoView({ block: "center" });
        });
      }
      return;
    }

    // All Threads tab
    const threads = [...(state.archive.threads || [])];
    if (state.threadsNewestFirst) {
      threads.reverse();
    }
    el.toggleThreadsOrderBtn.textContent = state.threadsNewestFirst
      ? "Newest first ↓"
      : "Oldest first ↑";
    el.threadsSheetSummaryText.textContent = `${threads.length} threads · ${state.flatMessages.length.toLocaleString()} total letters`;

    const currThreadId = state.flatMessages[state.currentGlobalIdx].thread.id;
    const frag = document.createDocumentFragment();
    let activeThreadBtn = null;

    for (const thread of threads) {
      const isCurrent = thread.id === currThreadId;
      const count = thread.messages.length;

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "list-item-btn" + (isCurrent ? " is-current" : "");
      btn.setAttribute("role", "listitem");

      const top = document.createElement("div");
      top.className = "list-item-top";

      const leftSpan = document.createElement("span");
      leftSpan.className = "list-item-kicker";
      leftSpan.textContent = `Thread #${thread.num} · ${thread._spanLabel}`;

      const badge = document.createElement("span");
      badge.className = "count-pill" + (count >= 90 ? " is-centi" : "");
      badge.textContent = `${count} ${count === 1 ? "letter" : "letters"}`;

      top.appendChild(leftSpan);
      top.appendChild(badge);

      const title = document.createElement("div");
      title.className = "list-item-title";
      title.setAttribute("dir", "auto");
      title.textContent = thread.subject;

      const firstBody = thread.messages[0]?.body || "";
      const preview = buildSnippetNode(firstBody, []);

      btn.appendChild(top);
      btn.appendChild(title);
      btn.appendChild(preview);

      btn.addEventListener("click", () => {
        const firstMsgId = String(thread.messages[0].id);
        const gIdx = state.msgById.get(firstMsgId) || 0;
        closeSheets();
        navigateToGlobalIndex(gIdx, { highlightTerms: [] });
      });

      if (isCurrent) activeThreadBtn = btn;
      frag.appendChild(btn);
    }

    el.threadsSheetList.appendChild(frag);
    if (activeThreadBtn) {
      requestAnimationFrame(() => {
        activeThreadBtn.scrollIntoView({ block: "center" });
      });
    }
  }

  /* ========================================================================
     Sheet Open/Close Management
     ======================================================================== */

  function isAnySheetOpen() {
    return !el.searchSheetBackdrop.hidden || !el.threadsSheetBackdrop.hidden;
  }

  function openSearchSheet() {
    el.threadsSheetBackdrop.hidden = true;
    el.searchSheetBackdrop.hidden = false;
    runSearchAndRender();
    requestAnimationFrame(() => {
      el.searchQueryInput.focus();
    });
  }

  function openThreadsSheet(tab) {
    state.activeThreadsTab = tab;
    el.searchSheetBackdrop.hidden = true;
    el.threadsSheetBackdrop.hidden = false;
    renderThreadsSheet();
  }

  function closeSheets() {
    el.searchSheetBackdrop.hidden = true;
    el.threadsSheetBackdrop.hidden = true;
  }

  /* ========================================================================
     Unlock & Lock Lifecycle
     ======================================================================== */

  async function attemptUnlock(passphrase, remember) {
    el.unlockError.hidden = true;
    el.unlockSubmitBtn.disabled = true;
    el.unlockSubmitLabel.textContent = "Decrypting…";

    try {
      if (!state.archiveBuffer) {
        await fetchEncryptedArchive(false);
      }
      const archive = await decryptArchiveBuffer(state.archiveBuffer, passphrase);
      state.activePassphrase = passphrase;

      if (remember) {
        localStorage.setItem(STORAGE_KEYS.PASSPHRASE, passphrase);
      } else {
        localStorage.removeItem(STORAGE_KEYS.PASSPHRASE);
      }

      hydrateArchive(archive);

      // Determine starting message: URL hash `#m=...`, saved last position, or first letter
      let initialIdx = 0;
      const hashMatch = /^#m=(.+)$/.exec(window.location.hash);
      if (hashMatch) {
        const wantedId = decodeURIComponent(hashMatch[1]);
        if (state.msgById.has(wantedId)) {
          initialIdx = state.msgById.get(wantedId);
        }
      } else {
        const savedId = localStorage.getItem(STORAGE_KEYS.LAST_MSG_ID);
        if (savedId && state.msgById.has(savedId)) {
          initialIdx = state.msgById.get(savedId);
        }
      }

      state.currentGlobalIdx = initialIdx;
      el.unlockScreen.hidden = true;
      el.appShell.hidden = false;
      el.passphraseInput.value = "";
      renderCurrentEmail(true, false);
    } catch (err) {
      if (err && err.isAuthFailure) {
        localStorage.removeItem(STORAGE_KEYS.PASSPHRASE);
      }
      el.unlockError.textContent = err?.message || "Failed to decrypt archive.";
      el.unlockError.hidden = false;
      el.unlockCard.classList.remove("shake");
      void el.unlockCard.offsetWidth;
      el.unlockCard.classList.add("shake");
      el.unlockScreen.hidden = false;
      el.appShell.hidden = true;
    } finally {
      el.unlockSubmitBtn.disabled = false;
      el.unlockSubmitLabel.textContent = "Unlock Archive";
    }
  }

  function lockVault() {
    localStorage.removeItem(STORAGE_KEYS.PASSPHRASE);
    state.activePassphrase = null;
    state.archive = null;
    state.flatMessages = [];
    state.msgById.clear();
    state.activeHighlightTerms = [];
    closeSheets();
    el.appShell.hidden = true;
    el.unlockScreen.hidden = false;
    el.passphraseInput.value = "";
    el.unlockError.hidden = true;
    el.passphraseInput.focus();
  }

  async function checkForBackgroundArchiveUpdate() {
    if (!navigator.onLine || !state.activePassphrase) return;
    try {
      const verRes = await fetch("./data/version.json", { cache: "no-store" });
      if (!verRes.ok) return;
      const freshManifest = await verRes.json();
      if (
        freshManifest &&
        freshManifest.hash &&
        (!state.manifest || freshManifest.hash !== state.manifest.hash)
      ) {
        const currMsgId = state.flatMessages[state.currentGlobalIdx]?.msg?.id;
        await fetchEncryptedArchive(true);
        const updatedArchive = await decryptArchiveBuffer(
          state.archiveBuffer,
          state.activePassphrase
        );
        hydrateArchive(updatedArchive);
        if (currMsgId && state.msgById.has(String(currMsgId))) {
          state.currentGlobalIdx = state.msgById.get(String(currMsgId));
        }
        renderCurrentEmail(false, false);
        showToast("Correspondence updated with latest emails");
      }
    } catch {
      // Ignore transient network errors
    }
  }

  /* ========================================================================
     Event Listeners & Keyboard Navigation
     ======================================================================== */

  function bindEvents() {
    el.togglePassphraseBtn.addEventListener("click", () => {
      const isPw = el.passphraseInput.type === "password";
      el.passphraseInput.type = isPw ? "text" : "password";
      el.togglePassphraseBtn.setAttribute(
        "aria-label",
        isPw ? "Hide passphrase" : "Show passphrase"
      );
    });

    el.unlockForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const pw = el.passphraseInput.value.trim();
      if (!pw) return;
      attemptUnlock(pw, el.rememberCheckbox.checked);
    });

    el.prevEmailBtn.addEventListener("click", () => {
      if (state.currentGlobalIdx > 0) {
        navigateToGlobalIndex(state.currentGlobalIdx - 1);
      }
    });

    el.nextEmailBtn.addEventListener("click", () => {
      if (state.currentGlobalIdx < state.flatMessages.length - 1) {
        navigateToGlobalIndex(state.currentGlobalIdx + 1);
      }
    });

    el.randomEmailBtn.addEventListener("click", () => {
      closeSheets();
      jumpToRandomEmail();
    });

    el.openSearchBtn.addEventListener("click", openSearchSheet);
    el.closeSearchSheetBtn.addEventListener("click", closeSheets);
    el.searchSheetBackdrop.addEventListener("click", (e) => {
      if (e.target === el.searchSheetBackdrop) closeSheets();
    });

    el.openThreadsBtn.addEventListener("click", () => openThreadsSheet("all"));
    el.openCurrentThreadListBtn.addEventListener("click", () => openThreadsSheet("current"));
    el.bottomPositionPillBtn.addEventListener("click", () => openThreadsSheet("current"));
    el.closeThreadsSheetBtn.addEventListener("click", closeSheets);
    el.threadsSheetBackdrop.addEventListener("click", (e) => {
      if (e.target === el.threadsSheetBackdrop) closeSheets();
    });

    el.tabCurrentThreadBtn.addEventListener("click", () => {
      state.activeThreadsTab = "current";
      renderThreadsSheet();
    });
    el.tabAllThreadsBtn.addEventListener("click", () => {
      state.activeThreadsTab = "all";
      renderThreadsSheet();
    });
    el.toggleThreadsOrderBtn.addEventListener("click", () => {
      state.threadsNewestFirst = !state.threadsNewestFirst;
      renderThreadsSheet();
    });

    // Live Search & Date Filters
    let searchDebounce = null;
    el.searchQueryInput.addEventListener("input", () => {
      clearTimeout(searchDebounce);
      searchDebounce = setTimeout(() => runSearchAndRender(), 80);
    });
    el.clearSearchQueryBtn.addEventListener("click", () => {
      el.searchQueryInput.value = "";
      el.searchQueryInput.focus();
      runSearchAndRender();
    });

    for (const ctrl of [
      el.filterYearSelect,
      el.filterMonthSelect,
      el.filterSenderSelect,
      el.filterDateFrom,
      el.filterDateTo,
    ]) {
      ctrl.addEventListener("change", () => runSearchAndRender());
    }

    el.resetSearchFiltersBtn.addEventListener("click", () => {
      el.searchQueryInput.value = "";
      el.filterYearSelect.value = "";
      el.filterMonthSelect.value = "";
      el.filterSenderSelect.value = "";
      el.filterDateFrom.value = "";
      el.filterDateTo.value = "";
      runSearchAndRender();
    });

    el.toggleSearchSortBtn.addEventListener("click", () => {
      state.searchSortAsc = !state.searchSortAsc;
      runSearchAndRender();
    });

    // Theme, Font Scale & Lock
    el.toggleThemeBtn.addEventListener("click", () => {
      const curr = document.documentElement.getAttribute("data-theme");
      applyTheme(curr === "dark" ? "light" : "dark", true);
    });

    el.fontDecreaseBtn.addEventListener("click", () => {
      if (state.fontScaleIdx > 0) {
        state.fontScaleIdx--;
        localStorage.setItem(STORAGE_KEYS.FONT_SCALE, String(state.fontScaleIdx));
        applyFontScale();
      }
    });

    el.fontIncreaseBtn.addEventListener("click", () => {
      if (state.fontScaleIdx < FONT_SIZES_REM.length - 1) {
        state.fontScaleIdx++;
        localStorage.setItem(STORAGE_KEYS.FONT_SCALE, String(state.fontScaleIdx));
        applyFontScale();
      }
    });

    el.lockVaultBtn.addEventListener("click", () => {
      lockVault();
      showToast("Archive locked");
    });

    el.shareLetterBtn?.addEventListener("click", () => {
      if (!state.flatMessages.length) return;
      const entry = state.flatMessages[state.currentGlobalIdx];
      const base = `${window.location.origin}${window.location.pathname}`;
      const url = `${base}#m=${encodeURIComponent(entry.msg.id)}`;
      const title = `Centithreader · Thread #${entry.thread.num} (#${entry.msgIdxInThread + 1})`;
      shareOrCopyUrl(url, title, "Copied link to this letter");
    });

    el.shareInviteBtn?.addEventListener("click", () => {
      if (!state.activePassphrase) return;
      const base = `${window.location.origin}${window.location.pathname}`;
      const entry = state.flatMessages[state.currentGlobalIdx];
      const msgSuffix = entry ? `&m=${encodeURIComponent(entry.msg.id)}` : "";
      const url = `${base}#key=${encodeURIComponent(state.activePassphrase)}${msgSuffix}`;
      shareOrCopyUrl(
        url,
        "Centithreader",
        "Copied WhatsApp unlock link (passphrase included)"
      );
    });

    // Browser Back/Forward support across visited letters
    window.addEventListener("popstate", () => {
      if (state.suppressHashChange || !state.archive) return;
      if (isAnySheetOpen()) {
        closeSheets();
        return;
      }
      const m = /^#m=(.+)$/.exec(window.location.hash);
      if (m) {
        const id = decodeURIComponent(m[1]);
        if (state.msgById.has(id)) {
          state.currentGlobalIdx = state.msgById.get(id);
          renderCurrentEmail(true, false);
        }
      }
    });

    // Keyboard shortcuts for desktop comfort
    document.addEventListener("keydown", (e) => {
      if (!state.archive) return;

      if (e.key === "Escape" && isAnySheetOpen()) {
        e.preventDefault();
        closeSheets();
        return;
      }

      const tag = (e.target?.tagName || "").toLowerCase();
      const inInput = tag === "input" || tag === "textarea" || tag === "select";

      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openSearchSheet();
        return;
      }

      if (inInput || isAnySheetOpen()) return;

      if (e.key === "/" && !e.metaKey && !e.ctrlKey) {
        e.preventDefault();
        openSearchSheet();
      } else if (e.key === "ArrowLeft" || e.key === "k") {
        if (state.currentGlobalIdx > 0) {
          navigateToGlobalIndex(state.currentGlobalIdx - 1);
        }
      } else if (e.key === "ArrowRight" || e.key === "j") {
        if (state.currentGlobalIdx < state.flatMessages.length - 1) {
          navigateToGlobalIndex(state.currentGlobalIdx + 1);
        }
      } else if (e.key.toLowerCase() === "r" && !e.metaKey && !e.ctrlKey) {
        jumpToRandomEmail();
      } else if (e.key.toLowerCase() === "t" && !e.metaKey && !e.ctrlKey) {
        openThreadsSheet("all");
      }
    });

    window.addEventListener("online", () => {
      checkForBackgroundArchiveUpdate();
    });
  }

  /* ========================================================================
     WhatsApp / URL Fragment Sharing Helpers (`#key=...` never leaves browser)
     ======================================================================== */

  function parseAndScrubUrlFragment() {
    const rawHash = window.location.hash;
    if (!rawHash || rawHash.length <= 1) return { key: null, msgId: null };

    let extractedKey = null;
    let extractedMsgId = null;

    for (const part of rawHash.slice(1).split("&")) {
      const eqIdx = part.indexOf("=");
      if (eqIdx === -1) continue;
      const k = part.slice(0, eqIdx).trim().toLowerCase();
      const rawVal = part.slice(eqIdx + 1);
      let decoded = rawVal;
      try {
        decoded = decodeURIComponent(rawVal);
      } catch {
        decoded = rawVal;
      }
      if ((k === "key" || k === "pw") && decoded) {
        extractedKey = decoded;
      } else if (k === "m" && decoded) {
        extractedMsgId = decoded;
      }
    }

    if (extractedKey) {
      // Immediately scrub `#key=...` from URL bar & browser history before any network call
      const cleanHash = extractedMsgId ? `#m=${encodeURIComponent(extractedMsgId)}` : "";
      const cleanUrl = `${window.location.pathname}${window.location.search}${cleanHash}`;
      window.history.replaceState(null, "", cleanUrl);
    }

    return { key: extractedKey, msgId: extractedMsgId };
  }

  async function shareOrCopyUrl(url, title, copiedMessage) {
    const isTouchDevice = navigator.maxTouchPoints > 0;
    if (isTouchDevice && typeof navigator.share === "function") {
      try {
        await navigator.share({ title, url });
        return;
      } catch (err) {
        if (err && err.name === "AbortError") return;
      }
    }
    try {
      await navigator.clipboard.writeText(url);
      showToast(copiedMessage);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = url;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
      showToast(copiedMessage);
    }
  }

  /* ========================================================================
     Boot Sequence & Service Worker Registration
     ======================================================================== */

  async function boot() {
    const { key: hashPassphrase } = parseAndScrubUrlFragment();
    initPreferences();
    bindEvents();

    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("./sw.js").catch(() => {
        // Service worker unavailable (e.g. non-secure file:// preview)
      });
    }

    try {
      await fetchEncryptedArchive(false);
    } catch (err) {
      el.networkBadgeText.textContent = "Archive unavailable";
      el.unlockError.textContent =
        err?.message ||
        "No encrypted archive found at docs/data/archive.enc. Run `python3 centithread.py sync` first.";
      el.unlockError.hidden = false;
      return;
    }

    const initialPassphrase = hashPassphrase || localStorage.getItem(STORAGE_KEYS.PASSPHRASE);
    if (initialPassphrase) {
      await attemptUnlock(initialPassphrase, true);
      checkForBackgroundArchiveUpdate();
    } else {
      el.passphraseInput.focus();
    }
  }

  boot();
})();
