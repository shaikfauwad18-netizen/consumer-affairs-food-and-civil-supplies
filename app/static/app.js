/* Missed Ration AEGIS X — Frontend SPA (No external framework required) */
(() => {
  'use strict';

  const STORAGE_KEY = 'aegis_x_demo_token';
  const STAGE_LIST = [
    'DETECTED',
    'PENDING REVIEW',
    'ASSIGNED',
    'BENEFICIARY CONTACTED',
    'ASSISTANCE INITIATED',
    'RESOLUTION VERIFIED',
  ];

  const REASON_FILTER_OPTIONS = [
    ['ALL', 'All reasons'],
    ['biometric_failure', 'Possible biometric failure'],
    ['epos_fault', 'Possible ePoS / network fault'],
    ['stock_gap', 'Possible stock gap'],
    ['mobility_access', 'Possible mobility / access'],
    ['migration_portability', 'Possible migration / portability'],
    ['unknown_data', 'Unknown / missing records'],
    ['single_month_gap', 'Single missed month'],
    ['irregular_history', 'Irregular earlier history'],
  ];

  const state = {
    meta: null,
    token: localStorage.getItem(STORAGE_KEY) || null,
    user: null,
    view: 'dashboard', // dashboard | households | detail | insights | agents | audit | rules
    districtFilter: 'ALL',
    selectedHouseholdId: 'MR1008',
    detailDraftLang: 'te',
    detailDraftBody: '',
    detailDirty: false,
    hhFilters: {
      search: '',
      district: 'ALL',
      priority: 'ALL',
      stage: 'ALL',
      language: 'ALL',
      reason: 'ALL',
      flagged_only: false,
      unknown_only: false,
      scan_failed_only: false,
    },
    agentFilters: {
      agent_name: 'ALL',
      household_id: '',
      status: 'ALL',
    },
    auditFilters: {
      event_type: 'ALL',
      household_id: '',
    },
    beneLang: null,
    scanning: false,
    sidebarOpen: false,
    modalConfirmCb: null,
    sttRecordingTarget: null,
    sttTranscribingTarget: null,
    sttSeconds: 0,
    sttTimer: null,
    sttRecorder: null,
    sttStream: null,
    sttChunks: [],
    vaStatus: 'idle', // idle | listening | thinking | speaking
    vaLiveCall: false,
    vaAutoSpeak: true,
    vaUseLlm: true,
    vaLang: 'auto',
    vaHouseholdId: 'MR1008',
    vaSeconds: 0,
    vaTimer: null,
    vaRecorder: null,
    vaStream: null,
    vaChunks: [],
    vaAudioEl: null,
    vaVadTimer: null,
    vaAudioCtx: null,
    vaMessages: [],
    dashboardData: null,
    householdsData: null,
    detailData: null,
    insightsData: null,
    agentRunsData: null,
    auditData: null,
    beneData: null,
  };

  // ── Utilities ──────────────────────────────────────────────────────────
  function esc(val) {
    return String(val ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function fmtTime(iso) {
    if (!iso) return '—';
    try {
      const d = new Date(iso);
      if (isNaN(d.getTime())) return iso;
      return d.toLocaleString('en-IN', {
        day: '2-digit',
        month: 'short',
        hour: '2-digit',
        minute: '2-digit',
      });
    } catch {
      return iso;
    }
  }

  function langLabel(code) {
    return { te: 'Telugu', hi: 'Hindi', en: 'English' }[code] || code;
  }

  function priorityBadge(p) {
    const cls = {
      Critical: 'badge-critical',
      High: 'badge-high',
      Medium: 'badge-medium',
      Low: 'badge-low',
    }[p] || 'badge-low';
    return `<span class="badge ${cls}">${esc(p || 'Low')}</span>`;
  }

  function stageBadge(stage) {
    if (!stage) return '<span class="badge badge-low">No case</span>';
    if (stage === 'RESOLUTION VERIFIED') return `<span class="badge badge-ok">${esc(stage)}</span>`;
    if (stage === 'DETECTED') return `<span class="badge badge-info">${esc(stage)}</span>`;
    return `<span class="badge badge-medium">${esc(stage)}</span>`;
  }

  // ── Sarvam AI Speech-to-Text UI Helper ─────────────────────────────────
  function voiceBarHtml({ targetId, lang = 'auto', householdId = '', mode = 'transcribe', labelRecord = 'Speak (Voice)', labelStop = 'Stop Recording', labelUpload = 'Upload Audio', hint = 'Sarvam AI STT (review text before saving).' }) {
    const sttMeta = (state.meta && state.meta.stt) || {};
    const isRec = state.sttRecordingTarget === targetId;
    const isBusy = state.sttTranscribingTarget === targetId;
    const mm = String(Math.floor(state.sttSeconds / 60)).padStart(2, '0');
    const ss = String(state.sttSeconds % 60).padStart(2, '0');
    const statusChip = sttMeta.configured
      ? `<span class="badge badge-ok">${esc(sttMeta.provider || 'Sarvam AI')} · ${esc(sttMeta.model || 'saaras:v4')}</span>`
      : `<span class="badge badge-simulated">Set SERVAM_API_KEY in .env</span>`;
    return `
      <div class="voice-bar" data-voice-bar="${esc(targetId)}">
        <button type="button" class="voice-btn ${isRec ? 'recording' : ''}" data-voice-toggle="${esc(targetId)}" data-voice-lang="${esc(lang)}" data-voice-hh="${esc(householdId)}" data-voice-mode="${esc(mode)}" ${isBusy ? 'disabled' : ''}>
          <span class="voice-dot"></span>
          ${isBusy ? 'Transcribing...' : (isRec ? `${esc(labelStop)} (${mm}:${ss})` : esc(labelRecord))}
        </button>
        <label class="voice-btn" style="font-weight:600;">
          ${esc(labelUpload)}
          <input type="file" accept="audio/*" class="hidden" data-voice-file="${esc(targetId)}" data-voice-lang="${esc(lang)}" data-voice-hh="${esc(householdId)}" data-voice-mode="${esc(mode)}" ${isBusy ? 'disabled' : ''} />
        </label>
        ${statusChip}
        <div class="voice-meta">${esc(hint)}</div>
      </div>
    `;
  }

  function stopSttTimer() {
    if (state.sttTimer) {
      clearInterval(state.sttTimer);
      state.sttTimer = null;
    }
    state.sttSeconds = 0;
  }

  const PRESERVED_FIELDS = [
    'advance-officer',
    'advance-remark',
    'draft-textarea',
    'fb-verdict',
    'fb-comment',
    'bene-help-cat',
    'bene-help-msg',
  ];

  function captureFormValues() {
    const snap = {};
    PRESERVED_FIELDS.forEach(id => {
      const el = document.getElementById(id);
      if (el) snap[id] = el.value;
    });
    return snap;
  }

  function restoreFormValues(snap) {
    if (!snap) return;
    Object.entries(snap).forEach(([id, val]) => {
      const el = document.getElementById(id);
      if (el && el.value !== val) el.value = val;
    });
  }

  async function uploadAudioForTranscription(blobOrFile, filename, targetId, lang, householdId, mode) {
    const snap = captureFormValues();
    state.sttTranscribingTarget = targetId;
    render();
    restoreFormValues(snap);
    try {
      const fd = new FormData();
      fd.append('file', blobOrFile, filename || 'recording.webm');
      fd.append('language', lang || 'auto');
      fd.append('mode', mode || 'transcribe');
      if (householdId) fd.append('household_id', householdId);

      const res = await fetch('/api/stt/transcribe', {
        method: 'POST',
        headers: state.token ? { 'X-Demo-Token': state.token } : {},
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || `Speech-to-text failed (${res.status})`);
      }
      const prev = (snap[targetId] || '').trim();
      if (data.transcript) {
        snap[targetId] = prev ? `${prev} ${data.transcript}` : data.transcript;
      }
      if (targetId === 'draft-textarea' && data.transcript) {
        state.detailDraftBody = snap[targetId];
        state.detailDirty = true;
      }
      toast(
        data.transcript
          ? `Transcribed via ${data.provider} (${data.detected_language_code}, ${data.duration_ms} ms) — please review text.`
          : 'No speech detected in audio clip.',
        data.transcript ? 'ok' : 'warn'
      );
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      state.sttTranscribingTarget = null;
      render();
      restoreFormValues(snap);
      if (targetId === 'draft-textarea') {
        const preview = document.getElementById('phone-preview-text');
        if (preview) preview.textContent = snap[targetId] || 'No draft text yet.';
      }
    }
  }

  async function toggleVoiceRecording(targetId, lang, householdId, mode) {
    if (state.sttRecordingTarget === targetId && state.sttRecorder) {
      try {
        state.sttRecorder.stop();
      } catch {}
      return;
    }
    if (state.sttRecorder && state.sttRecorder.state === 'recording') {
      toast('Please stop the active recording first.', 'warn');
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === 'undefined') {
      toast('Microphone recording is unavailable in this browser. Use Upload Audio instead.', 'warn');
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const preferredTypes = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/ogg'];
      const chosenMime = preferredTypes.find(t => MediaRecorder.isTypeSupported(t)) || '';
      const recorder = chosenMime ? new MediaRecorder(stream, { mimeType: chosenMime }) : new MediaRecorder(stream);
      state.sttStream = stream;
      state.sttRecorder = recorder;
      state.sttChunks = [];
      state.sttRecordingTarget = targetId;
      state.sttSeconds = 0;

      recorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) state.sttChunks.push(ev.data);
      };
      recorder.onstop = async () => {
        stopSttTimer();
        const blobType = (recorder.mimeType || chosenMime || 'audio/webm').split(';')[0];
        const ext = blobType.includes('ogg') ? 'ogg' : 'webm';
        const blob = new Blob(state.sttChunks, { type: blobType });
        state.sttChunks = [];
        if (state.sttStream) {
          state.sttStream.getTracks().forEach(t => t.stop());
          state.sttStream = null;
        }
        state.sttRecorder = null;
        state.sttRecordingTarget = null;
        if (blob.size > 0) {
          await uploadAudioForTranscription(blob, `voice.${ext}`, targetId, lang, householdId, mode);
        } else {
          render();
        }
      };

      recorder.start();
      state.sttTimer = setInterval(() => {
        state.sttSeconds += 1;
        const btn = document.querySelector(`[data-voice-toggle="${targetId}"]`);
        if (btn) {
          const mm = String(Math.floor(state.sttSeconds / 60)).padStart(2, '0');
          const ss = String(state.sttSeconds % 60).padStart(2, '0');
          btn.innerHTML = `<span class="voice-dot"></span> Stop Recording (${mm}:${ss})`;
        }
        if (state.sttSeconds >= 29 && recorder.state === 'recording') {
          toast('Reached 30-second limit for sync Sarvam STT — stopping.', 'warn');
          recorder.stop();
        }
      }, 1000);
      const snap = captureFormValues();
      render();
      restoreFormValues(snap);
    } catch (err) {
      toast(`Could not access microphone: ${err.message}. Use Upload Audio instead.`, 'error');
      stopSttTimer();
      state.sttRecordingTarget = null;
      const snap = captureFormValues();
      render();
      restoreFormValues(snap);
    }
  }

  function toast(msg, type = 'ok') {
    const c = document.getElementById('toast-container');
    const el = document.createElement('div');
    el.className = `toast ${type === 'error' ? 'error' : type === 'warn' ? 'warn' : ''}`;
    el.textContent = msg;
    c.appendChild(el);
    setTimeout(() => {
      el.remove();
    }, 4200);
  }

  function openConfirm(title, bodyHtml, confirmLabel, onConfirm) {
    document.getElementById('modal-title').textContent = title;
    document.getElementById('modal-body').innerHTML = bodyHtml;
    const btn = document.getElementById('modal-confirm');
    btn.textContent = confirmLabel;
    state.modalConfirmCb = onConfirm;
    document.getElementById('modal-root').classList.remove('hidden');
  }

  function closeModal() {
    document.getElementById('modal-root').classList.add('hidden');
    state.modalConfirmCb = null;
  }

  document.getElementById('modal-close').onclick = closeModal;
  document.getElementById('modal-cancel').onclick = closeModal;
  document.getElementById('modal-confirm').onclick = async () => {
    const cb = state.modalConfirmCb;
    closeModal();
    if (cb) await cb();
  };

  async function api(path, options = {}) {
    const headers = Object.assign({ 'Content-Type': 'application/json' }, options.headers || {});
    if (state.token) {
      headers['X-Demo-Token'] = state.token;
    }
    const res = await fetch(path, { ...options, headers });
    if (res.status === 401 && path !== '/api/auth/login') {
      state.token = null;
      state.user = null;
      localStorage.removeItem(STORAGE_KEY);
      render();
      throw new Error('Session expired. Please sign in again.');
    }
    if (!res.ok) {
      let detail = `Request failed (${res.status})`;
      try {
        const data = await res.json();
        detail = data.detail || detail;
      } catch {}
      throw new Error(detail);
    }
    const ct = res.headers.get('content-type') || '';
    if (ct.includes('application/json')) return res.json();
    return res.text();
  }

  // ── Bootstrap & Auth ───────────────────────────────────────────────────
  async function init() {
    state.meta = await api('/api/meta');
    if (state.token) {
      try {
        state.user = await api('/api/auth/me');
        await loadInitialData();
      } catch {
        state.token = null;
        state.user = null;
        localStorage.removeItem(STORAGE_KEY);
      }
    }
    render();
  }

  async function demoLogin(accountKey, keepContext = false) {
    try {
      const data = await api('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ account_key: accountKey }),
      });
      state.token = data.token;
      state.user = data.user;
      localStorage.setItem(STORAGE_KEY, data.token);
      state.beneLang = null;
      state.sidebarOpen = false;
      if (state.user.role === 'beneficiary') {
        await loadBeneficiaryData();
      } else {
        if (!keepContext) {
          state.view = 'dashboard';
        }
        await refreshCurrentView();
      }
      toast(`Signed in as ${state.user.name} (${state.user.role})`);
      render();
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async function logout() {
    try {
      await api('/api/auth/logout', { method: 'POST' });
    } catch {}
    state.token = null;
    state.user = null;
    localStorage.removeItem(STORAGE_KEY);
    state.dashboardData = null;
    state.detailData = null;
    state.beneData = null;
    render();
  }

  async function loadInitialData() {
    if (state.user.role === 'beneficiary') {
      await loadBeneficiaryData();
    } else {
      await refreshCurrentView();
    }
  }

  // ── Data Loaders ───────────────────────────────────────────────────────
  async function loadDashboard() {
    const q = state.districtFilter !== 'ALL' ? `?district=${encodeURIComponent(state.districtFilter)}` : '';
    state.dashboardData = await api(`/api/dashboard${q}`);
  }

  async function loadHouseholds() {
    const f = state.hhFilters;
    const p = new URLSearchParams();
    if (f.search.trim()) p.set('search', f.search.trim());
    if (f.district !== 'ALL') p.set('district', f.district);
    if (f.priority !== 'ALL') p.set('priority', f.priority);
    if (f.stage !== 'ALL') p.set('stage', f.stage);
    if (f.language !== 'ALL') p.set('language', f.language);
    if (f.reason !== 'ALL') p.set('reason', f.reason);
    if (f.flagged_only) p.set('flagged_only', 'true');
    if (f.unknown_only) p.set('unknown_only', 'true');
    if (f.scan_failed_only) p.set('scan_failed_only', 'true');
    p.set('limit', '100');
    state.householdsData = await api(`/api/households?${p.toString()}`);
  }

  async function loadHouseholdDetail(hhId, resetDraft = true) {
    state.selectedHouseholdId = hhId;
    const data = await api(`/api/households/${encodeURIComponent(hhId)}`);
    state.detailData = data;
    if (resetDraft || !state.detailDirty) {
      const pref = data.household.preferred_language || 'te';
      state.detailDraftLang = pref;
      state.detailDraftBody = (data.finding && data.finding.drafts && data.finding.drafts[pref]) || '';
      state.detailDirty = false;
    }
  }

  async function loadInsights() {
    state.insightsData = await api('/api/insights');
  }

  async function loadAgentRuns() {
    const f = state.agentFilters;
    const p = new URLSearchParams();
    if (f.agent_name !== 'ALL') p.set('agent_name', f.agent_name);
    if (f.household_id.trim()) p.set('household_id', f.household_id.trim().toUpperCase());
    if (f.status !== 'ALL') p.set('status', f.status);
    p.set('limit', '120');
    state.agentRunsData = await api(`/api/agent-runs?${p.toString()}`);
  }

  async function loadAudit() {
    const f = state.auditFilters;
    const p = new URLSearchParams();
    if (f.event_type !== 'ALL') p.set('event_type', f.event_type);
    if (f.household_id.trim()) p.set('household_id', f.household_id.trim().toUpperCase());
    p.set('limit', '150');
    state.auditData = await api(`/api/audit?${p.toString()}`);
  }

  async function loadBeneficiaryData() {
    const q = state.beneLang ? `?lang=${encodeURIComponent(state.beneLang)}` : '';
    state.beneData = await api(`/api/beneficiary/me${q}`);
    if (!state.beneLang) {
      state.beneLang = state.beneData.language;
    }
  }

  async function refreshCurrentView() {
    if (state.view === 'dashboard') await loadDashboard();
    else if (state.view === 'households') await loadHouseholds();
    else if (state.view === 'detail') await loadHouseholdDetail(state.selectedHouseholdId, true);
    else if (state.view === 'insights') await loadInsights();
    else if (state.view === 'agents') await loadAgentRuns();
    else if (state.view === 'audit') await loadAudit();
  }

  async function navigate(view, hhId = null) {
    state.view = view;
    state.sidebarOpen = false;
    try {
      if (view === 'detail' && hhId) {
        await loadHouseholdDetail(hhId, true);
      } else {
        await refreshCurrentView();
      }
      render();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  // ── Actions ────────────────────────────────────────────────────────────
  async function runAegisScan() {
    if (state.scanning) return;
    state.scanning = true;
    render();
    try {
      const res = await api('/api/scan', { method: 'POST' });
      toast(
        `Scan #${res.scan_id} complete: ${res.flagged_count} flagged, ${res.cases_created} new case(s), ${res.failed_count} failed (${res.duration_ms} ms)`
      );
      await refreshCurrentView();
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      state.scanning = false;
      render();
    }
  }

  function promptResetDemo() {
    openConfirm(
      'Reset Demo Database',
      `<p>This will erase all scans, cases, simulated messages, feedback, help requests, and restore all <strong>200 synthetic households</strong> to the clean pre-scan starting state.</p>`,
      'Reset Demo',
      async () => {
        try {
          await api('/api/reset', { method: 'POST' });
          toast('Demo reset to clean starting state (200 synthetic households).');
          state.view = 'dashboard';
          await loadDashboard();
          render();
        } catch (err) {
          toast(err.message, 'error');
        }
      }
    );
  }

  async function exportInsightsCsv() {
    try {
      const res = await fetch('/api/insights/export', {
        headers: { 'X-Demo-Token': state.token },
      });
      if (!res.ok) throw new Error('Could not export CSV report.');
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'aegis_x_district_report.csv';
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      toast('District report CSV downloaded.');
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  // ── Views: Login ───────────────────────────────────────────────────────
  function renderLogin() {
    const accounts = state.meta.demo_accounts || [];
    const chain = state.meta.agent_chain || [];
    return `
      <div class="login-shell">
        <div class="login-grid">
          <section class="login-hero">
            <div>
              <div class="brand-mark">
                <div class="brand-shield">AX</div>
                <div>
                  <div style="font-weight:800;font-size:14px;color:#fff;">Consumer Affairs, Food &amp; Civil Supplies</div>
                  <div style="font-size:11.5px;color:#93c5fd;">Synthetic Hackathon Prototype · 29 Dec 2026</div>
                </div>
              </div>
              <h1>Missed Ration AEGIS X</h1>
              <div class="login-tagline">Detect the gap. Understand the barrier. Restore access.</div>
              <p class="login-desc">
                A 7-step rule-based agent monitors 6 months of synthetic ration transactions, explains every alert
                with evidence and missing data gaps, drafts Telugu/Hindi/English outreach, and stops for human review.
              </p>
              <div class="chain-preview">
                ${chain.map(c => `<div class="chain-chip"><span>${c.step}</span><strong>${esc(c.agent)}</strong></div>`).join('')}
              </div>
            </div>
            <div class="login-hero-foot">
              <strong>Agent Boundary:</strong> AI may read records, open a <code>DETECTED</code> case, and draft text.
              Only a Food Supply Officer may approve messages, give feedback, assign, advance, or close a case.
            </div>
          </section>

          <section class="login-panel">
            <div>
              <span class="badge badge-simulated">DEMO AUTH — NOT REAL AUTHENTICATION</span>
              <h2 class="mt-8">Choose a Demo Role</h2>
              <p class="sub mt-8">No password needed. Tokens are synthetic demo sessions stored in local SQLite.</p>
            </div>
            <div class="role-card-list">
              ${accounts.map(a => `
                <button class="role-card" data-login-key="${esc(a.key)}">
                  <div>
                    <div class="role-card-title">${esc(a.name)}</div>
                    <div class="role-card-meta">${esc(a.title)}</div>
                  </div>
                  <span class="badge ${a.role === 'administrator' ? 'badge-navy' : a.role === 'officer' ? 'badge-medium' : 'badge-ok'}">
                    ${esc(a.role)}
                  </span>
                </button>
              `).join('')}
            </div>
            <div class="sub" style="margin-top:4px;">
              <strong>5-Minute Judge Path:</strong> Sign in as Administrator → click <em>Run AEGIS scan</em> →
              inspect <strong>MR1008</strong> (High, score 85) → switch to Officer → approve Telugu draft,
              assign &amp; advance case to <em>RESOLUTION VERIFIED</em>.
            </div>
          </section>
        </div>
      </div>
    `;
  }

  // ── Views: Dashboard (R2) ──────────────────────────────────────────────
  function renderDashboard() {
    const d = state.dashboardData;
    if (!d) return `<div class="card">Loading dashboard...</div>`;
    const c = d.counts;
    const fb = d.feedback_stats;
    const scan = d.latest_scan;

    const maxDistFlag = Math.max(1, ...d.districts.map(x => x.flagged || 0));

    return `
      ${!scan ? `
        <div class="banner banner-demo">
          <div>
            <strong>Clean Pre-Scan Starting State (${c.total_households} synthetic households loaded)</strong>
            <div class="small">Step 1 of the judge demo: run the 7-step AEGIS scan to detect missed collections, generate multilingual drafts, and open <code>DETECTED</code> cases.</div>
          </div>
          ${state.user.role === 'administrator'
            ? `<button class="btn btn-primary" id="banner-scan-btn" ${state.scanning ? 'disabled' : ''}>${state.scanning ? '<span class="spinner"></span> Running scan...' : 'Run AEGIS scan'}</button>`
            : `<button class="btn btn-amber" data-quick-switch="admin">Switch to Admin to Scan</button>`}
        </div>
      ` : `
        <div class="banner banner-info">
          <div>
            <strong>Latest Scan #${scan.id}</strong> · ${scan.total_households} households processed ·
            <strong>${scan.flagged_count} flagged</strong> · ${scan.cases_created} new case(s) opened ·
            ${scan.failed_count} failed · ${scan.duration_ms} ms
            <div class="small">Triggered by ${esc(scan.triggered_by)} at ${fmtTime(scan.created_at)}. Re-running is idempotent (creates zero duplicates).</div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button class="btn btn-amber btn-sm" data-open-hh="MR1008">Open MR1008 Demo Case</button>
            <button class="btn btn-outline btn-sm" data-nav="agents">View Agent Run Log</button>
          </div>
        </div>
      `}

      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">Total Households</div>
          <div class="kpi-value">${c.total_households}</div>
          <div class="kpi-foot">${c.scanned_households} scanned · synthetic only</div>
        </div>
        <div class="kpi-card critical">
          <div class="kpi-label">Flagged Alerts</div>
          <div class="kpi-value">${c.flagged_alerts}</div>
          <div class="kpi-foot">${c.critical} Critical · ${c.high} High · ${c.medium} Medium</div>
        </div>
        <div class="kpi-card amber">
          <div class="kpi-label">Open Cases</div>
          <div class="kpi-value">${c.open_cases}</div>
          <div class="kpi-foot">${c.total_cases} total case(s) opened</div>
        </div>
        <div class="kpi-card teal">
          <div class="kpi-label">Verified Resolutions</div>
          <div class="kpi-value">${c.verified_resolutions}</div>
          <div class="kpi-foot">${c.simulated_messages} simulated msg · ${c.help_requests} help req</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Unknown / Unverified</div>
          <div class="kpi-value">${c.unknown_data}</div>
          <div class="kpi-foot">Not counted as missed</div>
        </div>
        <div class="kpi-card ${c.scan_failed > 0 ? 'critical' : ''}">
          <div class="kpi-label">Scan Failed</div>
          <div class="kpi-value">${c.scan_failed}</div>
          <div class="kpi-foot">Isolated per household</div>
        </div>
      </div>

      <div class="two-col">
        <div class="card">
          <div class="card-header">
            <div>
              <div class="card-title">Priority Alert Queue</div>
              <div class="card-sub">MR1008 pinned first for the judge walkthrough · Click any row to investigate</div>
            </div>
            <button class="btn btn-outline btn-sm" data-nav="households">View All Households</button>
          </div>
          ${d.priority_alerts.length === 0 ? `
            <p class="muted small">No flagged alerts yet${state.districtFilter !== 'ALL' ? ` in ${esc(state.districtFilter)}` : ''}. Run an AEGIS scan to evaluate all households.</p>
          ` : `
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>ID / Household</th>
                    <th>District</th>
                    <th>Priority</th>
                    <th>Score*</th>
                    <th>Possible Barrier</th>
                    <th>Stage</th>
                  </tr>
                </thead>
                <tbody>
                  ${d.priority_alerts.map(a => `
                    <tr class="clickable-row ${a.id === 'MR1008' ? 'mr1008-highlight' : ''}" data-open-hh="${esc(a.id)}">
                      <td>
                        <strong>${esc(a.id)}</strong> ${a.id === 'MR1008' ? '<span class="badge badge-info">DEMO</span>' : ''}
                        <div class="small muted">${esc(a.name)} · ${langLabel(a.preferred_language)}</div>
                      </td>
                      <td>${esc(a.district)}</td>
                      <td>${priorityBadge(a.priority)}</td>
                      <td><strong>${a.evidence_score}</strong><span class="small muted">/90</span></td>
                      <td class="small">${esc(a.possible_reason)}</td>
                      <td>${stageBadge(a.case_stage)}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
            <div class="small muted mt-8">*Evidence score is a rule-based indicator capped at 90 — not a probability.</div>
          `}
        </div>

        <div style="display:flex;flex-direction:column;gap:16px;">
          <div class="card">
            <div class="card-header">
              <div>
                <div class="card-title">Case Workflow Counts</div>
                <div class="card-sub">Strict linear 6-stage pipeline</div>
              </div>
            </div>
            ${STAGE_LIST.map(st => {
              const cnt = d.stage_counts[st] || 0;
              const pct = c.total_cases > 0 ? Math.round((cnt / c.total_cases) * 100) : 0;
              const cls = st === 'RESOLUTION VERIFIED' ? 'teal' : st === 'DETECTED' ? '' : 'amber';
              return `
                <div class="bar-row">
                  <div class="bar-label" title="${esc(st)}">${esc(st)}</div>
                  <div class="bar-track"><div class="bar-fill ${cls}" style="width:${pct}%"></div></div>
                  <div class="bar-val">${cnt}</div>
                </div>
              `;
            }).join('')}
          </div>

          <div class="card">
            <div class="card-header">
              <div>
                <div class="card-title">Officer Alert Feedback (R7)</div>
                <div class="card-sub">Stored in SQLite for pilot alert evaluation</div>
              </div>
            </div>
            <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:8px;text-align:center;">
              <div class="bene-meta-item">
                <div class="lbl">Valid</div>
                <div class="val" style="color:var(--teal);">${fb.valid}</div>
              </div>
              <div class="bene-meta-item">
                <div class="lbl">Needs Info</div>
                <div class="val" style="color:var(--amber);">${fb.needs_info}</div>
              </div>
              <div class="bene-meta-item">
                <div class="lbl">Not Valid</div>
                <div class="val" style="color:var(--crimson);">${fb.invalid}</div>
              </div>
            </div>
            <div class="small muted mt-8">
              ${fb.valid_rate_pct !== null
                ? `Confirmed valid rate: <strong>${fb.valid_rate_pct}%</strong> across ${fb.total} evaluation(s).`
                : 'No officer feedback recorded yet. Submit feedback inside any household investigation view.'}
            </div>
          </div>
        </div>
      </div>

      <div class="two-col">
        <div class="card">
          <div class="card-header">
            <div>
              <div class="card-title">Alerts by District</div>
              <div class="card-sub">Click a district name to filter dashboard counts</div>
            </div>
            <button class="btn btn-outline btn-sm" data-nav="insights">Open Insight Clusters</button>
          </div>
          ${d.districts.map(ds => {
            const pct = Math.round(((ds.flagged || 0) / maxDistFlag) * 100);
            return `
              <div class="bar-row" style="cursor:pointer;" data-filter-district="${esc(ds.district)}">
                <div class="bar-label">${esc(ds.district)}</div>
                <div class="bar-track"><div class="bar-fill ${ds.flagged >= 6 ? 'orange' : 'teal'}" style="width:${pct}%"></div></div>
                <div class="bar-val">${ds.flagged || 0}/${ds.total}</div>
              </div>
            `;
          }).join('')}
        </div>

        <div class="card">
          <div class="card-header">
            <div>
              <div class="card-title">Recent Activity</div>
              <div class="card-sub">Live audit events from SQLite</div>
            </div>
            <button class="btn btn-outline btn-sm" data-nav="audit">Full Audit Log</button>
          </div>
          ${d.recent_activity.map(ev => `
            <div style="padding:8px 0;border-bottom:1px solid #edf2f7;">
              <div style="display:flex;justify-content:space-between;gap:8px;align-items:center;">
                <span class="badge badge-navy">${esc(ev.event_type)}</span>
                <span class="small muted">${fmtTime(ev.created_at)}</span>
              </div>
              <div class="small mt-8">${esc(ev.summary)}</div>
              <div class="small muted">${esc(ev.actor_name)} (${esc(ev.actor_role)})${ev.household_id ? ` · ${esc(ev.household_id)}` : ''}</div>
            </div>
          `).join('')}
        </div>
      </div>
    `;
  }

  // ── Views: Households Search & Filters (R4, R11) ───────────────────────
  function renderHouseholds() {
    const f = state.hhFilters;
    const data = state.householdsData || { total: 0, items: [] };
    return `
      <div class="card">
        <div class="card-header">
          <div>
            <div class="card-title">Search &amp; Filter Households (${data.total} matches)</div>
            <div class="card-sub">Filter by district, priority, workflow stage, preferred language, possible barrier, or unknown records</div>
          </div>
          <button class="btn btn-ghost btn-sm" id="hh-reset-filters">Clear Filters</button>
        </div>
        <div class="filter-bar">
          <div class="form-group">
            <label>Search ID / Name / Shop / Mandal</label>
            <input class="input" id="hh-search" placeholder="e.g. MR1008, Lakshmi, FPS-VSP-042" value="${esc(f.search)}" />
          </div>
          <div class="form-group">
            <label>District</label>
            <select class="select" id="hh-district">
              <option value="ALL">All districts</option>
              ${state.meta.districts.map(d => `<option value="${esc(d)}" ${f.district === d ? 'selected' : ''}>${esc(d)}</option>`).join('')}
            </select>
          </div>
          <div class="form-group">
            <label>Priority</label>
            <select class="select" id="hh-priority">
              <option value="ALL">All priorities</option>
              ${['Critical', 'High', 'Medium', 'Low'].map(p => `<option value="${p}" ${f.priority === p ? 'selected' : ''}>${p}</option>`).join('')}
            </select>
          </div>
          <div class="form-group">
            <label>Case Stage</label>
            <select class="select" id="hh-stage">
              <option value="ALL">All stages</option>
              <option value="NO_CASE" ${f.stage === 'NO_CASE' ? 'selected' : ''}>No case</option>
              ${STAGE_LIST.map(s => `<option value="${esc(s)}" ${f.stage === s ? 'selected' : ''}>${esc(s)}</option>`).join('')}
            </select>
          </div>
          <div class="form-group">
            <label>Language</label>
            <select class="select" id="hh-lang">
              <option value="ALL">All languages</option>
              <option value="te" ${f.language === 'te' ? 'selected' : ''}>Telugu</option>
              <option value="hi" ${f.language === 'hi' ? 'selected' : ''}>Hindi</option>
              <option value="en" ${f.language === 'en' ? 'selected' : ''}>English</option>
            </select>
          </div>
        </div>
        <div class="check-row">
          <label><input type="checkbox" id="hh-flagged" ${f.flagged_only ? 'checked' : ''} /> Flagged alerts only</label>
          <label><input type="checkbox" id="hh-unknown" ${f.unknown_only ? 'checked' : ''} /> Unknown / missing records</label>
          <label><input type="checkbox" id="hh-failed" ${f.scan_failed_only ? 'checked' : ''} /> Scan failed only</label>
          <select class="select" id="hh-reason" style="width:auto;padding:4px 8px;font-size:12px;">
            ${REASON_FILTER_OPTIONS.map(([v, l]) => `<option value="${v}" ${f.reason === v ? 'selected' : ''}>${esc(l)}</option>`).join('')}
          </select>
          <button class="btn btn-primary btn-sm" id="hh-apply-btn">Apply Search</button>
        </div>
      </div>

      <div class="card">
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Household</th>
                <th>District / Shop</th>
                <th>Lang</th>
                <th>Missed</th>
                <th>Unknown</th>
                <th>Priority</th>
                <th>Score*</th>
                <th>Possible Reason</th>
                <th>Case Stage</th>
              </tr>
            </thead>
            <tbody>
              ${data.items.length === 0 ? `
                <tr><td colspan="9" class="muted" style="text-align:center;padding:24px;">No households match these filters.</td></tr>
              ` : data.items.map(h => `
                <tr class="clickable-row ${h.id === 'MR1008' ? 'mr1008-highlight' : ''}" data-open-hh="${esc(h.id)}">
                  <td>
                    <strong>${esc(h.id)}</strong> ${h.id === 'MR1008' ? '<span class="badge badge-info">DEMO</span>' : ''} ${h.is_elderly ? '<span class="badge badge-low">Elderly</span>' : ''}
                    <div class="small muted">${esc(h.name)}</div>
                  </td>
                  <td>
                    ${esc(h.district)}
                    <div class="small muted">${esc(h.shop_code)}</div>
                  </td>
                  <td>${langLabel(h.preferred_language)}</td>
                  <td><strong>${h.missed_months}</strong></td>
                  <td>${h.unknown_months_count > 0 ? `<span class="badge badge-simulated">${h.unknown_months_count} unk</span>` : '0'}</td>
                  <td>${h.scan_status === 'scan failed' ? '<span class="badge badge-critical">scan failed</span>' : priorityBadge(h.priority)}</td>
                  <td><strong>${h.evidence_score}</strong>/90</td>
                  <td class="small">${esc(h.possible_reason)}</td>
                  <td>${stageBadge(h.case_stage)}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  // ── Views: Household Investigation Detail (R4, R5, R6, R7, R10, R11) ──
  function renderDetail() {
    const d = state.detailData;
    if (!d) return `<div class="card">Loading household...</div>`;
    const hh = d.household;
    const f = d.finding;
    const cs = d.case;
    const isOfficer = state.user.role === 'officer';
    const currentStageIdx = cs ? STAGE_LIST.indexOf(cs.stage) : -1;
    const nextStage = d.next_stage;
    const scoreBd = (f && f.score_breakdown) || {};

    return `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
        <button class="btn btn-outline btn-sm" data-nav="households">&larr; Back to Households</button>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          ${hh.id !== 'MR1008' ? `<button class="btn btn-ghost btn-sm" data-open-hh="MR1008">Jump to MR1008</button>` : ''}
          ${!isOfficer ? `<button class="btn btn-amber btn-sm" data-quick-switch="officer">Switch to Officer Role to Take Action</button>` : ''}
        </div>
      </div>

      <!-- Profile Header -->
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:14px;flex-wrap:wrap;">
          <div>
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <h2 style="font-size:22px;font-weight:800;">${esc(hh.id)} — ${esc(hh.name)}</h2>
              ${hh.id === 'MR1008' ? '<span class="badge badge-info">Judge Demo Household</span>' : ''}
              ${hh.is_elderly ? '<span class="badge badge-medium">Elderly Household</span>' : ''}
              <span class="badge badge-navy">${langLabel(hh.preferred_language)}</span>
              <span class="badge badge-low">Synthetic</span>
            </div>
            <div class="muted small mt-8">
              ${esc(hh.district)} · Mandal: ${esc(hh.mandal)} · Shop: <strong>${esc(hh.shop_code)}</strong> ·
              Card: ${esc(hh.card_type)} · Members: ${hh.household_size} · ${esc(hh.accessibility_note)}
            </div>
            <div class="small muted">${esc(hh.synthetic_contact_label)}</div>
          </div>
          <div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap;">
            <div style="text-align:right;">
              <div class="small muted">Priority</div>
              <div style="margin-top:3px;">${f && f.scan_status === 'scan failed' ? '<span class="badge badge-critical">scan failed</span>' : priorityBadge(f ? f.priority : 'Low')}</div>
            </div>
            <div style="text-align:right;border-left:1px solid var(--border);padding-left:12px;">
              <div class="small muted">Evidence Score</div>
              <div style="font-size:24px;font-weight:800;line-height:1;">${f ? f.evidence_score : 0}<span class="small muted">/90</span></div>
              <div class="small muted" style="font-size:10.5px;">Not a probability</div>
            </div>
          </div>
        </div>
      </div>

      <!-- R10: Eight-Stage Story Timeline -->
      <div class="card">
        <div class="card-header">
          <div>
            <div class="card-title">Eight-Stage Household Timeline ${hh.id === 'MR1008' ? '(MR1008 Demo Journey)' : ''}</div>
            <div class="card-sub">Live status updated automatically as the scan runs and officers advance the case</div>
          </div>
          <span class="badge badge-navy">R10</span>
        </div>
        <div class="timeline-grid">
          ${d.eight_stage_timeline.map(st => `
            <div class="tl-item ${esc(st.status)}">
              <div class="tl-head">
                <span class="tl-num">${st.stage}</span>
                <span class="tl-agent">${esc(st.agent)}</span>
              </div>
              <div class="tl-title">${esc(st.title)}</div>
              <div class="tl-detail">${esc(st.detail)}</div>
              <div class="tl-time">${st.timestamp ? fmtTime(st.timestamp) : 'Pending'}</div>
            </div>
          `).join('')}
        </div>
      </div>

      <!-- 6-Month Transaction History -->
      <div class="card">
        <div class="card-header">
          <div>
            <div class="card-title">6-Month Synthetic Transaction History</div>
            <div class="card-sub">Unknown/missing records are NEVER counted as missed collections</div>
          </div>
        </div>
        <div class="tx-strip">
          ${d.transactions.map(t => `
            <div class="tx-box ${esc(t.status)}">
              <div class="tx-month">${esc(state.meta.month_labels[t.month] || t.month)}</div>
              <div class="tx-status">${t.status === 'collected' ? 'Collected' : t.status === 'missed' ? 'Missed' : 'Unknown'}</div>
              <div class="tx-auth">${t.status === 'unknown' ? 'Excluded from gap' : `Auth fails: ${t.auth_failures}`}</div>
              <div class="small muted" style="font-size:10.5px;margin-top:4px;">${esc(t.note)}</div>
            </div>
          `).join('')}
        </div>
      </div>

      <!-- Clear Separation: AI Findings vs Officer Decisions -->
      <div class="equal-two-col">
        <!-- LEFT: AI FINDINGS -->
        <div class="card ai-panel">
          <span class="section-label ai">AI Findings — Read-Only (Rule-Based Agents)</span>
          <div class="card-title">Evidence, Explanation &amp; Unknown Data</div>
          <p class="small muted">AI never decides eligibility, fraud, or benefits. Officers make every decision.</p>

          ${!f || f.scan_status === 'pending' ? `
            <div class="sub-box warn">No scan findings yet for this household. Ask an administrator to run <strong>AEGIS scan</strong>.</div>
          ` : `
            <div class="sub-box">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                <strong>Oracle Verdict</strong>
                ${f.flagged ? '<span class="badge badge-high">FLAGGED FOR REVIEW</span>' : '<span class="badge badge-ok">NOT FLAGGED</span>'}
              </div>
              <p class="small mt-8">${esc(f.explanation)}</p>
            </div>

            <div class="sub-box">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                <strong>Possible Barrier</strong>
                <span class="badge badge-simulated">POSSIBLE — NOT PROOF</span>
              </div>
              <p class="mt-8" style="font-weight:700;">${esc(f.possible_reason)}</p>
              <strong class="small muted" style="display:block;margin-top:10px;">Supporting Evidence:</strong>
              <ul class="bullet-list">
                ${(f.evidence || []).map(e => `<li>${esc(e)}</li>`).join('')}
              </ul>
            </div>

            <div class="sub-box warn">
              <strong>Missing Information / Unknown Data</strong>
              <ul class="bullet-list">
                ${(f.missing_info || []).map(m => `<li>${esc(m)}</li>`).join('')}
              </ul>
            </div>

            <div class="sub-box">
              <strong>Evidence Score Breakdown (Not a Probability)</strong>
              <table class="mt-8" style="font-size:12px;">
                <tbody>
                  <tr><td>Base score (if missed &gt; 0)</td><td style="text-align:right;font-weight:700;">+${scoreBd.base ?? 0}</td></tr>
                  <tr><td>Missed months (${f.missed_months} × 10)</td><td style="text-align:right;font-weight:700;">+${scoreBd.missed_months_points ?? 0}</td></tr>
                  <tr><td>Biometric auth failures (2+ recorded)</td><td style="text-align:right;font-weight:700;">+${scoreBd.biometric_points ?? 0}</td></tr>
                  <tr><td>Regular earlier collection (&ge;75%)</td><td style="text-align:right;font-weight:700;">+${scoreBd.regular_history_points ?? 0}</td></tr>
                  <tr><td><strong>Final score (capped at 90)</strong></td><td style="text-align:right;font-weight:800;">${f.evidence_score}/90</td></tr>
                </tbody>
              </table>
            </div>

            ${d.agent_trace.length > 0 ? `
              <details class="sub-box">
                <summary style="cursor:pointer;font-weight:700;font-size:12.5px;">View Structured 6-Step Agent Trace (${d.agent_trace.length} steps)</summary>
                <div class="mt-8">
                  ${d.agent_trace.map(tr => `
                    <div style="margin-bottom:8px;">
                      <div class="small"><strong>Step ${tr.step_number}: ${esc(tr.agent_name)}</strong> · <span class="badge ${tr.status === 'ok' ? 'badge-ok' : 'badge-critical'}">${esc(tr.status)}</span> (${tr.duration_ms} ms)</div>
                      <pre class="json-pre">${esc(JSON.stringify(tr.output, null, 2))}</pre>
                    </div>
                  `).join('')}
                </div>
              </details>
            ` : ''}
          `}
        </div>

        <!-- RIGHT: OFFICER DECISIONS -->
        <div class="card officer-panel">
          <span class="section-label human">Officer Decisions — Human Review</span>
          <div class="card-title">Case Workflow, Outreach &amp; Feedback</div>
          ${!isOfficer ? `
            <div class="banner banner-warn mt-12">
              <div class="small"><strong>Agent/Admin Boundary:</strong> Signed in as <strong>${esc(state.user.role)}</strong>. Only a Food Supply Officer may approve messages, give feedback, create, assign, or advance cases.</div>
              <button class="btn btn-amber btn-sm" data-quick-switch="officer">Switch to Officer</button>
            </div>
          ` : ''}

          <!-- Case Workflow (R6) -->
          <div class="sub-box">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <strong>Case Workflow (Stages Cannot Be Skipped)</strong>
              ${stageBadge(cs ? cs.stage : null)}
            </div>
            <div class="stage-stepper">
              ${STAGE_LIST.map((st, idx) => {
                const cls = idx < currentStageIdx ? 'done' : idx === currentStageIdx ? 'current' : idx === currentStageIdx + 1 ? 'next' : '';
                return `<div class="stage-step ${cls}">${idx + 1}. ${esc(st)}</div>`;
              }).join('')}
            </div>

            ${!cs ? `
              <p class="small muted">No case exists yet for ${esc(hh.id)}.</p>
              ${isOfficer ? `
                <div class="form-group mt-8">
                  <label>Creation Remark (required)</label>
                  <input class="input" id="case-create-remark" placeholder="Why is this case being opened?" />
                </div>
                <button class="btn btn-primary btn-sm mt-8" id="btn-create-case">Create Case in DETECTED State</button>
              ` : ''}
            ` : `
              <div class="small muted">Case <strong>#${cs.id}</strong> · Assigned Officer: <strong>${esc(cs.assigned_officer || 'Unassigned')}</strong> · Source: ${esc(cs.created_source)}</div>
              ${nextStage && isOfficer ? `
                <div class="form-group mt-12">
                  <label>Officer Name ${nextStage === 'ASSIGNED' ? '(REQUIRED for assignment)' : '(optional update)'}</label>
                  <input class="input" id="advance-officer" value="${esc(cs.assigned_officer || state.user.name)}" placeholder="Enter assigned officer name" />
                </div>
                <div class="form-group mt-8">
                  <label>Action Remark (required for every stage move)</label>
                  <textarea class="textarea" id="advance-remark" style="min-height:60px;" placeholder="Record verification notes or next steps..."></textarea>
                  ${voiceBarHtml({
                    targetId: 'advance-remark',
                    lang: 'auto',
                    householdId: hh.id,
                    mode: 'transcribe',
                    labelRecord: 'Dictate Remark',
                    hint: 'Dictate in Telugu, Hindi, or English (auto-detect). Review before advancing.',
                  })}
                </div>
                <button class="btn btn-accent mt-8" id="btn-advance-case">
                  Advance: ${esc(cs.stage)} &rarr; ${esc(nextStage)}
                </button>
              ` : nextStage ? '' : `
                <div class="banner banner-success mt-12">
                  <strong>Case Verified &amp; Closed:</strong> Household access restored and verified by officer.
                </div>
              `}

              ${d.case_events.length > 0 ? `
                <div class="mt-12">
                  <strong class="small muted">Case Event History</strong>
                  ${d.case_events.slice().reverse().map(ev => `
                    <div style="border-left:3px solid var(--teal);padding:5px 9px;margin-top:6px;background:#fff;border-radius:4px;">
                      <div class="small"><strong>${esc(ev.to_stage)}</strong> · ${esc(ev.actor_name)} (${esc(ev.actor_role)}) · <span class="muted">${fmtTime(ev.created_at)}</span></div>
                      <div class="small muted">${esc(ev.remark)}${ev.assigned_officer ? ` · Officer: <strong>${esc(ev.assigned_officer)}</strong>` : ''}</div>
                    </div>
                  `).join('')}
                </div>
              ` : ''}
            `}
          </div>

          <!-- Samvad Editable Draft & Live Phone Preview (R5 + R11) -->
          <div class="sub-box">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;">
              <strong>Samvad Draft Message (R5 + R11)</strong>
              <span class="badge badge-simulated">SIMULATED — NOT SENT</span>
            </div>
            <div class="small muted mt-8">Telugu and Hindi text should be reviewed by native speakers before pilot use.</div>
            <div class="lang-tabs mt-8">
              ${['te', 'hi', 'en'].map(l => `
                <button class="lang-tab ${state.detailDraftLang === l ? 'active' : ''}" data-draft-lang="${l}">
                  ${langLabel(l)}${hh.preferred_language === l ? ' ★' : ''}
                </button>
              `).join('')}
            </div>
            <textarea class="textarea" id="draft-textarea" ${!isOfficer ? 'readonly' : ''} placeholder="Draft message...">${esc(state.detailDraftBody)}</textarea>
            ${isOfficer ? voiceBarHtml({
              targetId: 'draft-textarea',
              lang: state.detailDraftLang,
              householdId: hh.id,
              mode: 'transcribe',
              labelRecord: `Dictate (${langLabel(state.detailDraftLang)})`,
              hint: 'Appends transcribed speech to draft & updates phone preview. Simulated only.',
            }) : ''}
            ${isOfficer ? `
              <button class="btn btn-primary btn-sm mt-8" id="btn-approve-msg">Approve &amp; Record ${langLabel(state.detailDraftLang)} Draft (Simulated)</button>
            ` : ''}

            <!-- Live Phone Preview -->
            <div class="phone-frame">
              <div class="phone-notch"><span>9:41</span><span>5G · Preview</span></div>
              <div class="phone-header">
                <span>AP Food &amp; Civil Supplies</span>
                <span style="font-size:10px;background:#d97706;padding:1px 6px;border-radius:4px;">SIMULATED</span>
              </div>
              <div class="phone-screen">
                <div class="phone-bubble" id="phone-preview-text">${esc(state.detailDraftBody || 'No draft text yet. Run scan or enter text above.')}</div>
                <div class="phone-bubble-meta">${langLabel(state.detailDraftLang)} · To ${esc(hh.id)} (not actually sent)</div>
              </div>
            </div>

            ${d.messages.length > 0 ? `
              <div class="mt-12">
                <strong class="small muted">Approved Simulated Messages (${d.messages.length})</strong>
                ${d.messages.map(m => `
                  <div style="background:#fff;border:1px solid var(--border);border-radius:7px;padding:8px 10px;margin-top:6px;">
                    <div class="small">
                      <span class="badge badge-simulated">${esc(m.status)}</span>
                      <strong>${langLabel(m.language)}</strong> · Approved by ${esc(m.approved_by)} · ${fmtTime(m.created_at)}
                    </div>
                    <div class="small mt-8">${esc(m.body)}</div>
                  </div>
                `).join('')}
              </div>
            ` : ''}
          </div>

          <!-- Officer Feedback (R7) -->
          <div class="sub-box">
            <strong>Officer Alert Feedback (R7 — Evaluation)</strong>
            <div class="small muted">Persisted to <code>alert_feedback</code> table to measure alert precision in pilot evaluation.</div>
            ${isOfficer ? `
              <div class="form-group mt-8">
                <label>Alert Verdict</label>
                <select class="select" id="fb-verdict">
                  <option value="valid">Confirmed Valid Alert</option>
                  <option value="needs_info">Needs More Field Info</option>
                  <option value="invalid">Not Valid / False Alert</option>
                </select>
              </div>
              <div class="form-group mt-8">
                <label>Evaluation Comment (required)</label>
                <input class="input" id="fb-comment" placeholder="e.g. Verified biometric failure at FPS terminal" />
                ${voiceBarHtml({
                  targetId: 'fb-comment',
                  lang: 'auto',
                  householdId: hh.id,
                  mode: 'transcribe',
                  labelRecord: 'Dictate Feedback',
                  hint: 'Voice-to-text helper for alert evaluation.',
                })}
              </div>
              <button class="btn btn-outline btn-sm mt-8" id="btn-submit-fb">Save Feedback to Evaluation Log</button>
            ` : ''}
            ${d.feedback.length > 0 ? `
              <div class="mt-12">
                ${d.feedback.map(fb => `
                  <div style="padding:6px 9px;background:#fff;border:1px solid var(--border);border-radius:6px;margin-top:5px;" class="small">
                    <span class="badge ${fb.verdict === 'valid' ? 'badge-ok' : fb.verdict === 'invalid' ? 'badge-critical' : 'badge-medium'}">${esc(fb.verdict)}</span>
                    <strong>${esc(fb.officer_name)}</strong> · ${fmtTime(fb.created_at)}
                    <div class="muted mt-8">${esc(fb.comment)}</div>
                  </div>
                `).join('')}
              </div>
            ` : '<div class="small muted mt-8">No feedback recorded yet for this household.</div>'}
          </div>

          ${d.help_requests.length > 0 ? `
            <div class="sub-box">
              <strong>Beneficiary Help Requests (${d.help_requests.length})</strong>
              ${d.help_requests.map(hr => `
                <div style="padding:7px 10px;background:#fff;border:1px solid var(--border);border-radius:6px;margin-top:6px;" class="small">
                  <span class="badge badge-info">${esc(hr.category)}</span>
                  <strong>${langLabel(hr.language)}</strong> · ${fmtTime(hr.created_at)}
                  <div class="mt-8">${esc(hr.message || '(No additional message)')}</div>
                </div>
              `).join('')}
            </div>
          ` : ''}
        </div>
      </div>
    `;
  }

  // ── Views: Insights & District Report (R12) ────────────────────────────
  function renderInsights() {
    const ins = state.insightsData;
    if (!ins) return `<div class="card">Loading insights...</div>`;
    const maxClust = Math.max(1, ...ins.clusters.map(c => c.count));

    return `
      <div class="card">
        <div class="card-header">
          <div>
            <div class="card-title">Step 7 Insight Agent — Clusters &amp; District Report</div>
            <div class="card-sub">${ins.total_open_alerts} open alert(s) analyzed across Andhra Pradesh districts · Generated ${fmtTime(ins.generated_at)}</div>
          </div>
          <div class="no-print" style="display:flex;gap:8px;flex-wrap:wrap;">
            <button class="btn btn-outline btn-sm" id="btn-export-csv">Download CSV Report</button>
            <button class="btn btn-primary btn-sm" id="btn-print-report">Print Report</button>
          </div>
        </div>
        ${ins.repeated_problems.length === 0 ? `
          <div class="banner banner-info">No repeated district clusters detected yet. Run an AEGIS scan first.</div>
        ` : `
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;">
            ${ins.repeated_problems.map(rp => `
              <div class="sub-box" style="margin-top:0;border-left:4px solid var(--orange);">
                <div style="display:flex;justify-content:space-between;align-items:center;">
                  <strong>${esc(rp.district)}</strong>
                  <span class="badge badge-high">${rp.count}/${rp.open_alerts} open</span>
                </div>
                <div class="small mt-8">${esc(rp.summary)}</div>
              </div>
            `).join('')}
          </div>
        `}
      </div>

      <div class="equal-two-col">
        <div class="card">
          <div class="card-header">
            <div>
              <div class="card-title">Barrier Clusters (Open Alerts)</div>
              <div class="card-sub">All categories represent possible barriers, never confirmed causes</div>
            </div>
          </div>
          ${ins.clusters.length === 0 ? '<p class="muted small">No open alert clusters yet.</p>' : ins.clusters.map(cl => `
            <div class="bar-row">
              <div class="bar-label" title="${esc(cl.reason_label)}">${esc(cl.reason_label)}</div>
              <div class="bar-track"><div class="bar-fill orange" style="width:${Math.round((cl.count / maxClust) * 100)}%"></div></div>
              <div class="bar-val">${cl.count} (${cl.share_pct}%)</div>
            </div>
          `).join('')}
        </div>

        <div class="card">
          <div class="card-header">
            <div>
              <div class="card-title">Fair Price Shop Hotspots</div>
              <div class="card-sub">Shops with 2+ open household alerts (check ePoS / stock / connectivity)</div>
            </div>
          </div>
          ${ins.shop_hotspots.length === 0 ? '<p class="muted small">No multi-alert shop hotspots currently open.</p>' : `
            <table>
              <thead><tr><th>Shop Code</th><th>District</th><th>Open Alerts</th></tr></thead>
              <tbody>
                ${ins.shop_hotspots.map(s => `
                  <tr>
                    <td><strong>${esc(s.shop_code)}</strong></td>
                    <td>${esc(s.district)}</td>
                    <td><span class="badge badge-high">${s.open_alerts}</span></td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          `}
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <div class="card-title">District Summary Report</div>
            <div class="card-sub">Complete metrics exported cleanly via CSV or print view</div>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>District</th>
                <th>Households</th>
                <th>Flagged</th>
                <th>Open</th>
                <th>Resolved</th>
                <th>Crit / High / Med</th>
                <th>Biometric</th>
                <th>Unknown</th>
                <th>Avg Score</th>
                <th>Top Possible Barrier</th>
              </tr>
            </thead>
            <tbody>
              ${ins.districts.map(d => `
                <tr>
                  <td><strong>${esc(d.district)}</strong></td>
                  <td>${d.total_households}</td>
                  <td>${d.flagged}</td>
                  <td><strong>${d.open_alerts}</strong></td>
                  <td>${d.resolved}</td>
                  <td>${d.critical} / ${d.high} / ${d.medium}</td>
                  <td>${d.biometric_count}</td>
                  <td>${d.unknown_data_households}</td>
                  <td>${d.avg_evidence_score}</td>
                  <td class="small">${esc(d.top_reason_label)}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  // ── Views: Agent Run Log (R3) ──────────────────────────────────────────
  function renderAgentRuns() {
    const data = state.agentRunsData || { total: 0, scan_id: null, runs: [] };
    const f = state.agentFilters;
    return `
      <div class="card">
        <div class="card-header">
          <div>
            <div class="card-title">Agent Run Log (${data.total} logged step(s) ${data.scan_id ? `in Scan #${data.scan_id}` : ''})</div>
            <div class="card-sub">Structured inputs/outputs logged for every step of the 7-agent orchestrator</div>
          </div>
        </div>
        <div class="filter-bar" style="grid-template-columns:1fr 1fr 1fr auto;">
          <div class="form-group">
            <label>Agent Step</label>
            <select class="select" id="ag-name">
              <option value="ALL">All agents</option>
              ${state.meta.agent_chain.map(a => `<option value="${esc(a.agent)}" ${f.agent_name === a.agent ? 'selected' : ''}>${a.step}. ${esc(a.agent)}</option>`).join('')}
            </select>
          </div>
          <div class="form-group">
            <label>Household ID</label>
            <input class="input" id="ag-hh" placeholder="e.g. MR1008" value="${esc(f.household_id)}" />
          </div>
          <div class="form-group">
            <label>Status</label>
            <select class="select" id="ag-status">
              <option value="ALL">All statuses</option>
              <option value="ok" ${f.status === 'ok' ? 'selected' : ''}>ok</option>
              <option value="scan failed" ${f.status === 'scan failed' ? 'selected' : ''}>scan failed</option>
            </select>
          </div>
          <button class="btn btn-primary" id="ag-apply">Filter</button>
        </div>
      </div>

      <div class="card">
        ${data.runs.length === 0 ? '<p class="muted small">No agent run logs yet. Run an AEGIS scan to populate the orchestrator trace.</p>' : `
          <div class="table-wrap">
            <table>
              <thead>
                <tr><th>Step</th><th>Agent</th><th>Household</th><th>Status</th><th>Time (ms)</th><th>Structured Output</th></tr>
              </thead>
              <tbody>
                ${data.runs.map(r => `
                  <tr>
                    <td><strong>${r.step_number}</strong></td>
                    <td><strong>${esc(r.agent_name)}</strong></td>
                    <td>${r.household_id ? `<button class="btn btn-ghost btn-sm" data-open-hh="${esc(r.household_id)}">${esc(r.household_id)}</button>` : '<span class="muted small">ALL</span>'}</td>
                    <td><span class="badge ${r.status === 'ok' ? 'badge-ok' : 'badge-critical'}">${esc(r.status)}</span></td>
                    <td>${r.duration_ms}</td>
                    <td style="min-width:260px;">
                      ${r.error_message ? `<div class="small" style="color:var(--crimson);">${esc(r.error_message)}</div>` : ''}
                      <details>
                        <summary class="small" style="cursor:pointer;color:var(--navy);font-weight:600;">Inspect JSON</summary>
                        <pre class="json-pre">${esc(JSON.stringify(r.output, null, 2))}</pre>
                      </details>
                    </td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        `}
      </div>
    `;
  }

  // ── Views: Audit Log (R8) ──────────────────────────────────────────────
  function renderAudit() {
    const data = state.auditData || { event_types: [], events: [] };
    const f = state.auditFilters;
    return `
      <div class="card">
        <div class="card-header">
          <div>
            <div class="card-title">System Audit Log (${data.events.length} events shown)</div>
            <div class="card-sub">Immutable chronological record of scans, logins, messages, case moves, feedback, help requests, and resets</div>
          </div>
        </div>
        <div class="filter-bar" style="grid-template-columns:1fr 1fr auto;">
          <div class="form-group">
            <label>Event Type</label>
            <select class="select" id="au-type">
              <option value="ALL">All event types</option>
              ${data.event_types.map(t => `<option value="${esc(t)}" ${f.event_type === t ? 'selected' : ''}>${esc(t)}</option>`).join('')}
            </select>
          </div>
          <div class="form-group">
            <label>Household ID</label>
            <input class="input" id="au-hh" placeholder="e.g. MR1008" value="${esc(f.household_id)}" />
          </div>
          <button class="btn btn-primary" id="au-apply">Filter</button>
        </div>
      </div>

      <div class="card">
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>Time</th><th>Event</th><th>Actor</th><th>Household</th><th>Summary</th></tr>
            </thead>
            <tbody>
              ${data.events.map(e => `
                <tr>
                  <td class="small muted" style="white-space:nowrap;">${fmtTime(e.created_at)}</td>
                  <td><span class="badge badge-navy">${esc(e.event_type)}</span></td>
                  <td class="small"><strong>${esc(e.actor_name)}</strong><div class="muted">${esc(e.actor_role)}</div></td>
                  <td>${e.household_id ? `<button class="btn btn-ghost btn-sm" data-open-hh="${esc(e.household_id)}">${esc(e.household_id)}</button>` : '—'}</td>
                  <td class="small">${esc(e.summary)}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  // ── Live Speech-to-Speech Voice Agent (Sarvam STT + LLM + Bulbul TTS) ──
  const VA_UI = {
    en: {
      title: 'AEGIS X Live Voice Agent',
      sub: 'Speak in Telugu, Hindi, or English — get an instant spoken + text solution and automatic problem classification.',
      idle: 'Tap the orb to speak',
      listening: 'Listening... tap to send',
      thinking: 'Understanding & preparing solution...',
      speaking: 'Speaking... tap to interrupt',
      live_on: 'Live Call: ON (auto-listen)',
      live_off: 'Start Live Call',
      upload: 'Upload Audio',
      clear: 'Clear Chat',
      placeholder: 'Or type your ration issue in Telugu, Hindi, or English...',
      send: 'Send & Speak',
      replay: 'Replay Voice',
      stop_audio: 'Stop Voice',
      submit_help: 'Submit as Help Request',
      solution_heading: 'Recommended Solution Steps',
      empty: 'No conversation yet. Tap the orb or try one of the quick questions above!',
      auto_speak: 'Auto-Speak Reply',
      llm_polish: 'Natural AI Polish',
      samples: [
        ['te', 'నా వేలిముద్ర రెండు సార్లు పనిచేయలేదు'],
        ['hi', 'मेरी राशन दुकान बंद है और स्टॉक नहीं है'],
        ['en', 'I am elderly and cannot walk to the ration shop'],
      ],
    },
    te: {
      title: 'AEGIS X లైవ్ వాయిస్ సహాయకుడు',
      sub: 'తెలుగు, హిందీ లేదా ఇంగ్లీష్‌లో మాట్లాడండి — వెంటనే వాయిస్ + టెక్స్ట్ సమాధానం మరియు సమస్య వర్గీకరణ పొందండి.',
      idle: 'మాట్లాడటానికి బటన్ నొక్కండి',
      listening: 'వింటున్నాను... పంపడానికి నొక్కండి',
      thinking: 'సమస్యను అర్థం చేసుకుంటున్నాను...',
      speaking: 'మాట్లాడుతున్నాను... ఆపడానికి నొక్కండి',
      live_on: 'లైవ్ కాల్: ఆన్ (ఆటో-విను)',
      live_off: 'లైవ్ కాల్ ప్రారంభించండి',
      upload: 'ఆడియో అప్‌లోడ్',
      clear: 'చాట్ క్లియర్',
      placeholder: 'లేదా తెలుగు, హిందీ, ఇంగ్లీష్‌లో ఇక్కడ టైప్ చేయండి...',
      send: 'పంపండి',
      replay: 'వాయిస్ మళ్ళీ వినండి',
      stop_audio: 'వాయిస్ ఆపండి',
      submit_help: 'సహాయ అభ్యర్థనగా పంపండి',
      solution_heading: 'సూచించిన పరిష్కార చర్యలు',
      empty: 'ఇంకా సంభాషణ లేదు. మాట్లాడండి లేదా పై ఉదాహరణ ప్రశ్నను నొక్కండి!',
      auto_speak: 'వాయిస్ సమాధానం',
      llm_polish: 'సహజ AI సమాధానం',
      samples: [
        ['te', 'నా వేలిముద్ర రెండు సార్లు పనిచేయలేదు'],
        ['te', 'షాప్‌లో ఈ-పాస్ యంత్రం పనిచేయడం లేదు'],
        ['te', 'నేను వేరే ఊరికి పని కోసం వెళ్లాను, రేషన్ ఎలా తీసుకోవాలి?'],
      ],
    },
    hi: {
      title: 'AEGIS X लाइव वॉइस सहायक',
      sub: 'तेलुगु, हिंदी या अंग्रेजी में बोलें — तुरंत आवाज़ और टेक्स्ट दोनों में समाधान व समस्या श्रेणी पाएं।',
      idle: 'बोलने के लिए बटन दबाएं',
      listening: 'सुन रहा हूँ... भेजने के लिए दबाएं',
      thinking: 'समस्या समझ रहा हूँ...',
      speaking: 'बोल रहा हूँ... रोकने के लिए दबाएं',
      live_on: 'लाइव कॉल: चालू (ऑटो-सुनें)',
      live_off: 'लाइव कॉल शुरू करें',
      upload: 'ऑडियो अपलोड',
      clear: 'चैट साफ़ करें',
      placeholder: 'या तेलुगु, हिंदी, अंग्रेजी में अपनी समस्या लिखें...',
      send: 'भेजें',
      replay: 'आवाज़ फिर सुनें',
      stop_audio: 'आवाज़ रोकें',
      submit_help: 'सहायता अनुरोध के रूप में भेजें',
      solution_heading: 'सुझाए गए समाधान कदम',
      empty: 'अभी कोई बातचीत नहीं हुई। बोलने के लिए बटन दबाएं या ऊपर दिए गए प्रश्न चुनें!',
      auto_speak: 'आवाज़ में उत्तर',
      llm_polish: 'प्राकृतिक AI उत्तर',
      samples: [
        ['hi', 'मेरा फिंगरप्रिंट दो बार फेल हो गया'],
        ['hi', 'मेरी राशन दुकान बंद है और स्टॉक नहीं है'],
        ['hi', 'मैं बुजुर्ग हूँ और दुकान तक चल नहीं सकता'],
      ],
    },
  };

  function getVaUi() {
    if (state.user && state.user.role === 'beneficiary' && state.beneData) {
      return VA_UI[state.beneData.language] || VA_UI.en;
    }
    return VA_UI[state.vaLang] || VA_UI.en;
  }

  function stopVaAudio() {
    if (state.vaAudioEl) {
      try {
        state.vaAudioEl.pause();
        state.vaAudioEl.currentTime = 0;
      } catch {}
      state.vaAudioEl = null;
    }
    if (window.speechSynthesis) {
      try { window.speechSynthesis.cancel(); } catch {}
    }
  }

  function clearVaTimer() {
    if (state.vaTimer) {
      clearInterval(state.vaTimer);
      state.vaTimer = null;
    }
    if (state.vaVadTimer) {
      clearInterval(state.vaVadTimer);
      state.vaVadTimer = null;
    }
    if (state.vaAudioCtx) {
      try { state.vaAudioCtx.close(); } catch {}
      state.vaAudioCtx = null;
    }
    state.vaSeconds = 0;
  }

  function playVaAudio(audioBase64, audioMime, fallbackText, lang, onEnded) {
    stopVaAudio();
    if (audioBase64) {
      try {
        const audio = new Audio(`data:${audioMime || 'audio/wav'};base64,${audioBase64}`);
        state.vaAudioEl = audio;
        state.vaStatus = 'speaking';
        updateVaVisualState();
        audio.onended = () => {
          state.vaAudioEl = null;
          state.vaStatus = 'idle';
          updateVaVisualState();
          if (onEnded) onEnded();
        };
        audio.onerror = () => {
          state.vaAudioEl = null;
          speakBrowserFallback(fallbackText, lang, onEnded);
        };
        audio.play().catch(() => {
          speakBrowserFallback(fallbackText, lang, onEnded);
        });
        return;
      } catch {}
    }
    speakBrowserFallback(fallbackText, lang, onEnded);
  }

  function speakBrowserFallback(text, lang, onEnded) {
    if (!window.speechSynthesis || !text) {
      state.vaStatus = 'idle';
      updateVaVisualState();
      if (onEnded) onEnded();
      return;
    }
    try {
      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = { te: 'te-IN', hi: 'hi-IN', en: 'en-IN' }[lang] || 'en-IN';
      state.vaStatus = 'speaking';
      updateVaVisualState();
      utter.onend = () => {
        state.vaStatus = 'idle';
        updateVaVisualState();
        if (onEnded) onEnded();
      };
      utter.onerror = () => {
        state.vaStatus = 'idle';
        updateVaVisualState();
        if (onEnded) onEnded();
      };
      window.speechSynthesis.speak(utter);
    } catch {
      state.vaStatus = 'idle';
      updateVaVisualState();
      if (onEnded) onEnded();
    }
  }

  function updateVaVisualState() {
    const orb = document.getElementById('va-orb-btn');
    const st = document.getElementById('va-status-text');
    const L = getVaUi();
    if (orb) {
      orb.className = `va-orb ${state.vaStatus !== 'idle' ? state.vaStatus : ''}`;
      const mm = String(Math.floor(state.vaSeconds / 60)).padStart(2, '0');
      const ss = String(state.vaSeconds % 60).padStart(2, '0');
      if (state.vaStatus === 'listening') orb.innerHTML = `<span style="font-size:24px;">&#9632;</span><span>${mm}:${ss}</span>`;
      else if (state.vaStatus === 'thinking') orb.innerHTML = `<span class="spinner" style="width:26px;height:26px;border-width:3px;"></span><span>AI</span>`;
      else if (state.vaStatus === 'speaking') orb.innerHTML = `<span style="font-size:24px;">&#128266;</span><span>Speaking</span>`;
      else orb.innerHTML = `<span style="font-size:26px;">&#127908;</span><span>Talk</span>`;
    }
    if (st) {
      st.textContent = L[state.vaStatus] || L.idle;
    }
  }

  async function sendVoiceAgentTurn({ audioBlob = null, filename = 'voice.webm', typedText = null, langOverride = null }) {
    const effectiveLang = langOverride || (state.user && state.user.role === 'beneficiary' && state.beneData ? (state.vaLang === 'auto' ? state.beneData.language : state.vaLang) : state.vaLang);
    const targetHh = (state.user && state.user.role === 'beneficiary')
      ? state.user.household_id
      : (state.vaHouseholdId || '');

    state.vaStatus = 'thinking';
    render();
    try {
      const fd = new FormData();
      if (audioBlob) {
        fd.append('file', audioBlob, filename);
      } else if (typedText) {
        fd.append('text', typedText);
      }
      fd.append('language', effectiveLang || 'auto');
      if (targetHh) fd.append('household_id', targetHh);
      fd.append('auto_speak', state.vaAutoSpeak ? 'true' : 'false');
      fd.append('use_llm', state.vaUseLlm ? 'true' : 'false');
      const hist = state.vaMessages.slice(-6).map(m => ({
        role: m.role,
        content: m.role === 'user' ? m.text : m.assistant_text,
      }));
      fd.append('history_json', JSON.stringify(hist));

      const res = await fetch('/api/voice-agent/turn', {
        method: 'POST',
        headers: state.token ? { 'X-Demo-Token': state.token } : {},
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || `Voice agent error (${res.status})`);
      }

      if (data.user_transcript) {
        state.vaMessages.push({
          role: 'user',
          text: data.user_transcript,
          language_code: data.language_code,
          stt_ms: data.timings_ms ? data.timings_ms.stt_ms : 0,
        });
      }
      const msgIdx = state.vaMessages.length;
      state.vaMessages.push({
        role: 'assistant',
        id: msgIdx,
        user_text: data.user_transcript,
        language: data.language,
        language_code: data.language_code,
        category: data.category,
        help_request_category: data.help_request_category,
        category_label: data.category_label,
        confidence: data.confidence,
        assistant_text: data.assistant_text,
        solution_steps: data.solution_steps || [],
        reply_source: data.reply_source,
        disclaimer: data.disclaimer,
        audio_base64: data.audio_base64,
        audio_mime: data.audio_mime,
        tts_error: data.tts_error,
        timings_ms: data.timings_ms || {},
      });

      state.vaStatus = 'idle';
      render();
      const thread = document.getElementById('va-thread');
      if (thread) thread.scrollTop = thread.scrollHeight;

      if (state.vaAutoSpeak && data.assistant_text) {
        playVaAudio(data.audio_base64, data.audio_mime, data.assistant_text, data.language, () => {
          if (state.vaLiveCall) {
            setTimeout(() => {
              if (state.vaLiveCall && state.vaStatus === 'idle') {
                toggleVaOrb();
              }
            }, 450);
          }
        });
      } else if (state.vaLiveCall) {
        toast('Turn complete. Tap orb to speak again.', 'ok');
      }
    } catch (err) {
      state.vaStatus = 'idle';
      state.vaLiveCall = false;
      toast(err.message, 'error');
      render();
    }
  }

  async function toggleVaOrb() {
    // Barge-in if currently speaking
    if (state.vaStatus === 'speaking') {
      stopVaAudio();
      state.vaStatus = 'idle';
      updateVaVisualState();
      // Proceed immediately into listening for simultaneous person-to-person feel
    }
    if (state.vaStatus === 'thinking') {
      return;
    }
    if (state.vaStatus === 'listening' && state.vaRecorder) {
      try { state.vaRecorder.stop(); } catch {}
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === 'undefined') {
      toast('Microphone unavailable in this browser. Type your question or upload an audio clip.', 'warn');
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const preferredTypes = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/ogg'];
      const chosenMime = preferredTypes.find(t => MediaRecorder.isTypeSupported(t)) || '';
      const recorder = chosenMime ? new MediaRecorder(stream, { mimeType: chosenMime }) : new MediaRecorder(stream);
      state.vaStream = stream;
      state.vaRecorder = recorder;
      state.vaChunks = [];
      state.vaStatus = 'listening';
      state.vaSeconds = 0;

      recorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) state.vaChunks.push(ev.data);
      };
      recorder.onstop = async () => {
        clearVaTimer();
        const blobType = (recorder.mimeType || chosenMime || 'audio/webm').split(';')[0];
        const ext = blobType.includes('ogg') ? 'ogg' : 'webm';
        const blob = new Blob(state.vaChunks, { type: blobType });
        state.vaChunks = [];
        if (state.vaStream) {
          state.vaStream.getTracks().forEach(t => t.stop());
          state.vaStream = null;
        }
        state.vaRecorder = null;
        if (blob.size > 0) {
          await sendVoiceAgentTurn({ audioBlob: blob, filename: `call.${ext}` });
        } else {
          state.vaStatus = 'idle';
          updateVaVisualState();
        }
      };
      recorder.start();
      state.vaTimer = setInterval(() => {
        state.vaSeconds += 1;
        updateVaVisualState();
        if (state.vaSeconds >= 28 && recorder.state === 'recording') {
          recorder.stop();
        }
      }, 1000);

      // Hands-free Voice Activity Detection (silence auto-send) when Live Call is active
      if (state.vaLiveCall && (window.AudioContext || window.webkitAudioContext)) {
        try {
          const AudioCtx = window.AudioContext || window.webkitAudioContext;
          const ctx = new AudioCtx();
          const src = ctx.createMediaStreamSource(stream);
          const analyser = ctx.createAnalyser();
          analyser.fftSize = 1024;
          src.connect(analyser);
          state.vaAudioCtx = ctx;

          const buf = new Float32Array(analyser.fftSize);
          let spokeOnce = false;
          let silentSince = null;
          const startedAt = Date.now();

          state.vaVadTimer = setInterval(() => {
            if (!state.vaLiveCall || recorder.state !== 'recording') return;
            analyser.getFloatTimeDomainData(buf);
            let sum = 0;
            for (let i = 0; i < buf.length; i += 1) sum += buf[i] * buf[i];
            const rms = Math.sqrt(sum / buf.length);

            if (rms > 0.022) {
              spokeOnce = true;
              silentSince = null;
            } else if (spokeOnce && Date.now() - startedAt > 1200) {
              if (!silentSince) silentSince = Date.now();
              else if (Date.now() - silentSince >= 1400) {
                recorder.stop();
              }
            }
          }, 120);
        } catch {}
      }

      updateVaVisualState();
    } catch (err) {
      state.vaStatus = 'idle';
      state.vaLiveCall = false;
      toast(`Microphone access failed: ${err.message}. Try typing or uploading audio.`, 'error');
      updateVaVisualState();
    }
  }

  function renderVoiceAgentWidget(isBeneficiary = false) {
    const L = getVaUi();
    const vaMeta = (state.meta && state.meta.voice_agent) || {};
    const statusText = L[state.vaStatus] || L.idle;
    const activeLang = isBeneficiary ? (state.vaLang === 'auto' && state.beneData ? state.beneData.language : state.vaLang) : state.vaLang;

    return `
      <div class="va-card">
        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;">
          <div>
            <div style="font-size:19px;font-weight:800;">${esc(L.title)}</div>
            <div style="font-size:12.5px;color:#cbd5e1;margin-top:3px;">${esc(L.sub)}</div>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
            ${vaMeta.configured
              ? `<span class="badge badge-ok">${esc(vaMeta.provider)} · STT + LLM + TTS</span>`
              : `<span class="badge badge-simulated">Set SERVAM_API_KEY in .env</span>`}
          </div>
        </div>

        <div class="va-controls" style="margin-top:14px;">
          ${[['te', 'తెలుగు'], ['hi', 'हिन्दी'], ['en', 'English'], ['auto', 'Auto']].map(([code, lbl]) => `
            <button type="button" class="va-chip-btn ${activeLang === code ? 'active' : ''}" data-va-lang="${code}">${lbl}</button>
          `).join('')}
          ${!isBeneficiary ? `
            <select class="sidebar-select" id="va-hh-select" style="width:auto;min-width:170px;">
              <option value="">General (no household)</option>
              <option value="MR1008" ${state.vaHouseholdId === 'MR1008' ? 'selected' : ''}>MR1008 · Lakshmi Devi (te)</option>
              <option value="MR1003" ${state.vaHouseholdId === 'MR1003' ? 'selected' : ''}>MR1003 · Subbaiah Naidu (hi)</option>
              <option value="MR1012" ${state.vaHouseholdId === 'MR1012' ? 'selected' : ''}>MR1012 · Padma Reddy (en)</option>
              <option value="MR1015" ${state.vaHouseholdId === 'MR1015' ? 'selected' : ''}>MR1015 · Unknown Record</option>
            </select>
          ` : ''}
        </div>

        <div class="va-orb-wrap">
          <button type="button" id="va-orb-btn" class="va-orb ${state.vaStatus !== 'idle' ? state.vaStatus : ''}">
            <span style="font-size:26px;">${state.vaStatus === 'listening' ? '&#9632;' : state.vaStatus === 'speaking' ? '&#128266;' : '&#127908;'}</span>
            <span>${state.vaStatus === 'listening' ? 'Stop' : state.vaStatus === 'speaking' ? 'Speaking' : 'Talk'}</span>
          </button>
          <div id="va-status-text" class="va-status-text">${esc(statusText)}</div>
          <div class="va-controls">
            <button type="button" class="va-chip-btn ${state.vaLiveCall ? 'active' : ''}" id="va-live-toggle">
              ${esc(state.vaLiveCall ? L.live_on : L.live_off)}
            </button>
            <button type="button" class="va-chip-btn ${state.vaAutoSpeak ? 'active' : ''}" id="va-autospeak-toggle">
              ${esc(L.auto_speak)}: ${state.vaAutoSpeak ? 'ON' : 'OFF'}
            </button>
            <button type="button" class="va-chip-btn ${state.vaUseLlm ? 'active' : ''}" id="va-llm-toggle">
              ${esc(L.llm_polish)}: ${state.vaUseLlm ? 'ON' : 'OFF'}
            </button>
            <label class="va-chip-btn">
              ${esc(L.upload)}
              <input type="file" accept="audio/*" class="hidden" id="va-audio-file" />
            </label>
            <button type="button" class="va-chip-btn" id="va-clear-btn">${esc(L.clear)}</button>
          </div>
        </div>

        <div class="va-samples">
          ${L.samples.map(([sLang, q]) => `
            <button type="button" class="va-chip-btn" data-va-sample="${esc(q)}" data-va-sample-lang="${sLang}">
              &ldquo;${esc(q)}&rdquo;
            </button>
          `).join('')}
        </div>
      </div>

      <div class="card">
        <div class="va-thread" id="va-thread">
          ${state.vaMessages.length === 0 ? `
            <div style="text-align:center;padding:26px 12px;" class="muted">${esc(L.empty)}</div>
          ` : state.vaMessages.map((m, idx) => m.role === 'user' ? `
            <div class="va-msg-user">
              <div style="font-size:10.5px;color:#93c5fd;font-weight:700;margin-bottom:3px;">YOU · ${esc(m.language_code || '')}${m.stt_ms ? ` · STT ${m.stt_ms} ms` : ''}</div>
              <div>${esc(m.text)}</div>
            </div>
          ` : `
            <div class="va-msg-bot">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;">
                <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                  <span class="badge badge-info">${esc(m.category_label)}</span>
                  <span class="badge badge-navy">${esc(m.language_code)}</span>
                  <span class="badge ${m.reply_source === 'sarvam_llm' ? 'badge-ok' : 'badge-low'}">${m.reply_source === 'sarvam_llm' ? 'Sarvam LLM' : 'Rule-based'}</span>
                  <span class="small muted">${Math.round((m.confidence || 0) * 100)}% match</span>
                </div>
                <span class="small muted">${m.timings_ms ? `${m.timings_ms.total_ms || 0} ms` : ''}</span>
              </div>
              <div style="font-size:14px;font-weight:500;line-height:1.55;">${esc(m.assistant_text)}</div>
              ${(m.solution_steps || []).length > 0 ? `
                <div class="va-solution-box">
                  <strong class="small" style="color:var(--navy);">${esc(L.solution_heading)}</strong>
                  <ol>
                    ${m.solution_steps.map(step => `<li>${esc(step)}</li>`).join('')}
                  </ol>
                </div>
              ` : ''}
              <div class="va-msg-actions">
                <button type="button" class="btn btn-outline btn-sm" data-va-replay="${idx}">&#128266; ${esc(L.replay)}</button>
                <button type="button" class="btn btn-ghost btn-sm" data-va-stop="1">${esc(L.stop_audio)}</button>
                ${isBeneficiary ? `
                  <button type="button" class="btn btn-accent btn-sm" data-va-submit-help="${idx}">${esc(L.submit_help)}</button>
                ` : ''}
                ${m.tts_error ? `<span class="small muted">(Using browser voice fallback)</span>` : ''}
              </div>
              <div class="small muted mt-8" style="font-size:11px;">${esc(m.disclaimer || '')}</div>
            </div>
          `).join('')}
        </div>

        <div style="display:flex;gap:8px;margin-top:14px;flex-wrap:wrap;">
          <input class="input" id="va-typed-input" style="flex:1;min-width:220px;" placeholder="${esc(L.placeholder)}" />
          <button type="button" class="btn btn-primary" id="va-send-btn">${esc(L.send)}</button>
        </div>
      </div>
    `;
  }

  function renderVoiceAgentPage() {
    return `
      <div style="display:flex;flex-direction:column;gap:16px;">
        ${renderVoiceAgentWidget(false)}
      </div>
    `;
  }

  // ── Views: Rules & Safety ──────────────────────────────────────────────
  function renderRules() {
    const r = state.meta.rules;
    return `
      <div class="equal-two-col">
        <div class="card">
          <div class="card-title">Configurable Detection Rules</div>
          <div class="card-sub mt-8">${esc(r.disclaimer)}</div>
          <table class="mt-12">
            <tbody>
              <tr><td>Flag: consecutive missed months</td><td><strong>&ge; ${r.min_consecutive_missed_months} months</strong></td></tr>
              <tr><td>Flag: earlier collection baseline</td><td><strong>&ge; ${Math.round(r.min_earlier_collection_rate * 100)}%</strong></td></tr>
              <tr><td>Biometric auth failure indicator</td><td><strong>&ge; ${r.min_auth_failures_for_biometric} failures</strong> (labelled as possible)</td></tr>
              <tr><td>Critical priority missed months</td><td><strong>&ge; ${r.critical_missed_months} months</strong> or elderly + auth failure</td></tr>
              <tr><td>Evidence score formula</td><td><strong>${r.score_base} + ${r.score_per_missed_month}/missed + ${r.score_biometric_bonus} bio + ${r.score_regular_history_bonus} regular</strong> (cap ${r.score_cap}; 0 if 0 missed)</td></tr>
              <tr><td>Unknown data rule</td><td><strong>Never counted as missed</strong>; listed under missing information</td></tr>
            </tbody>
          </table>
        </div>
        <div class="card">
          <div class="card-title">7-Step Agent Pipeline &amp; Boundaries</div>
          <div class="mt-12">
            ${state.meta.agent_chain.map(a => `
              <div style="padding:7px 0;border-bottom:1px solid #edf2f7;" class="small">
                <strong>${a.step}. ${esc(a.agent)}</strong> — ${esc(a.input)} &rarr; <em>${esc(a.output)}</em>
              </div>
            `).join('')}
          </div>
          <div class="banner banner-warn mt-16 small">
            <strong>Non-Goals:</strong> No eligibility decisions, no fraud detection, no benefit suspension, no real Aadhaar/phone PII, and no real outbound SMS/WhatsApp messages in this prototype.
          </div>
        </div>
      </div>
    `;
  }

  // ── Views: Staff Shell ─────────────────────────────────────────────────
  function renderStaffShell() {
    const viewTitles = {
      dashboard: ['Dashboard Overview', 'Monitor synthetic households, alerts, and officer resolution progress'],
      households: ['Households & Alert Search', 'Search 200 synthetic Andhra Pradesh households with multi-facet filters'],
      detail: [`Investigation: ${state.selectedHouseholdId}`, 'AI findings shown separately from officer decisions'],
      insights: ['Insight Clusters & District Report', 'Step 7 repeated-problem analysis by district & barrier'],
      agents: ['Agent Run Log', 'Structured per-step logs from the 7-agent AEGIS orchestrator'],
      voice: ['Live Speech-to-Speech Voice Agent', 'Simultaneous Telugu, Hindi, and English voice + text helpline with problem classification'],
      audit: ['Audit Log', 'Chronological record of system and officer actions'],
      rules: ['Detection Rules & Safety', 'Starting rule thresholds, agent boundaries, and non-goals'],
    };
    const [title, subtitle] = viewTitles[state.view] || viewTitles.dashboard;

    let bodyHtml = '';
    if (state.view === 'dashboard') bodyHtml = renderDashboard();
    else if (state.view === 'households') bodyHtml = renderHouseholds();
    else if (state.view === 'detail') bodyHtml = renderDetail();
    else if (state.view === 'insights') bodyHtml = renderInsights();
    else if (state.view === 'agents') bodyHtml = renderAgentRuns();
    else if (state.view === 'voice') bodyHtml = renderVoiceAgentPage();
    else if (state.view === 'audit') bodyHtml = renderAudit();
    else if (state.view === 'rules') bodyHtml = renderRules();

    const navItems = [
      ['dashboard', 'Dashboard'],
      ['households', 'Households & Alerts'],
      ['voice', 'Voice Agent (Live)'],
      ['insights', 'Insights & Report'],
      ['agents', 'Agent Run Log'],
      ['audit', 'Audit Log'],
      ['rules', 'Rules & Safety'],
    ];

    return `
      <div class="app-shell">
        <aside class="sidebar ${state.sidebarOpen ? 'open' : ''}">
          <div class="sidebar-brand">
            <div class="brand-mark">
              <div class="brand-shield" style="width:32px;height:32px;font-size:14px;">AX</div>
              <div>
                <div class="name">AEGIS X</div>
                <div class="tag">Missed Ration Agent</div>
              </div>
            </div>
          </div>
          <nav class="sidebar-nav">
            ${navItems.map(([key, label]) => `
              <button class="nav-item ${state.view === key || (key === 'households' && state.view === 'detail') ? 'active' : ''}" data-nav="${key}">
                ${esc(label)}
              </button>
            `).join('')}
          </nav>
          <div class="sidebar-foot">
            <div class="user-pill">
              <div class="urole">${esc(state.user.role)}</div>
              <div class="uname">${esc(state.user.name)}</div>
            </div>
            <div>
              <label class="small" style="color:#93c5fd;font-weight:600;display:block;margin-bottom:4px;">Quick Switch Demo Role</label>
              <select class="sidebar-select" id="role-switcher">
                <option value="">Switch account...</option>
                ${state.meta.demo_accounts.map(a => `<option value="${esc(a.key)}">${esc(a.name)} (${esc(a.role)})</option>`).join('')}
              </select>
            </div>
            <button class="btn btn-outline btn-sm" id="btn-logout" style="background:transparent;color:#e2e8f0;border-color:rgba(255,255,255,0.28);">Sign Out</button>
          </div>
        </aside>

        <div class="main-area">
          <header class="topbar">
            <div class="topbar-left">
              <button class="btn btn-outline btn-sm mobile-menu-btn" id="btn-menu">&#9776;</button>
              <div>
                <div class="topbar-title">${esc(title)}</div>
                <div class="topbar-subtitle">${esc(subtitle)}</div>
              </div>
            </div>
            <div class="topbar-actions">
              ${state.view === 'dashboard' ? `
                <select class="select" id="global-district-filter" style="width:auto;padding:6px 10px;font-size:12.5px;">
                  <option value="ALL">All Districts (AP)</option>
                  ${state.meta.districts.map(d => `<option value="${esc(d)}" ${state.districtFilter === d ? 'selected' : ''}>${esc(d)}</option>`).join('')}
                </select>
              ` : ''}
              ${state.user.role === 'administrator' ? `
                <button class="btn btn-primary" id="btn-run-scan" ${state.scanning ? 'disabled' : ''}>
                  ${state.scanning ? '<span class="spinner"></span> Scanning...' : 'Run AEGIS scan'}
                </button>
                <button class="btn btn-outline btn-sm" id="btn-reset-demo">Reset Demo</button>
              ` : `
                <span class="badge badge-medium">Officer Mode</span>
              `}
            </div>
          </header>
          <main class="content">
            ${bodyHtml}
          </main>
        </div>
      </div>
    `;
  }

  // ── Views: Beneficiary Portal (R9 — Full te/hi/en Translation) ─────────
  function renderBeneficiaryPortal() {
    const data = state.beneData;
    if (!data) return `<div class="bene-shell"><div class="card">Loading your household status...</div></div>`;
    const L = data.labels;
    const hh = data.household;
    const st = data.status;

    let statusText = L.status_regular;
    let statusCls = 'badge-ok';
    if (st.scan_status === 'pending') {
      statusText = L.status_pending_scan;
      statusCls = 'badge-low';
    } else if (st.flagged) {
      statusText = L.status_needs_support;
      statusCls = 'badge-high';
    } else if (st.unknown_months && st.unknown_months.length > 0) {
      statusText = L.status_unknown;
      statusCls = 'badge-medium';
    }

    return `
      <div class="bene-shell">
        <div class="bene-header">
          <div>
            <h1>${esc(L.portal_title)}</h1>
            <p>${esc(L.portal_subtitle)}</p>
          </div>
          <div style="display:flex;flex-direction:column;align-items:flex-end;gap:10px;">
            <div class="bene-lang-bar">
              ${[['te', 'తెలుగు'], ['hi', 'हिन्दी'], ['en', 'English']].map(([code, label]) => `
                <button class="bene-lang-btn ${data.language === code ? 'active' : ''}" data-bene-lang="${code}">${label}</button>
              `).join('')}
            </div>
            <div style="display:flex;gap:8px;">
              <button class="btn btn-sm" style="background:rgba(255,255,255,0.16);color:#fff;border:1px solid rgba(255,255,255,0.3);" data-quick-switch="officer">Officer</button>
              <button class="btn btn-sm" style="background:rgba(255,255,255,0.16);color:#fff;border:1px solid rgba(255,255,255,0.3);" id="btn-logout">Sign Out</button>
            </div>
          </div>
        </div>

        <div class="banner banner-warn small">
          <div>
            <div><strong>${esc(L.synthetic_banner)}</strong></div>
            <div class="mt-8">${esc(L.native_review_note)}</div>
          </div>
        </div>

        ${renderVoiceAgentWidget(true)}

        <div class="card">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:14px;">
            <h2 style="font-size:19px;font-weight:800;">${esc(hh.name)} (${esc(hh.id)})</h2>
            <span class="badge ${statusCls}" style="font-size:13px;padding:6px 12px;">${esc(statusText)}</span>
          </div>
          <div class="bene-meta-grid">
            <div class="bene-meta-item"><div class="lbl">${esc(L.household_id)}</div><div class="val">${esc(hh.id)}</div></div>
            <div class="bene-meta-item"><div class="lbl">${esc(L.card_type)}</div><div class="val">${esc(hh.card_type)}</div></div>
            <div class="bene-meta-item"><div class="lbl">${esc(L.district)}</div><div class="val">${esc(hh.district)}</div></div>
            <div class="bene-meta-item"><div class="lbl">${esc(L.mandal)}</div><div class="val">${esc(hh.mandal)}</div></div>
            <div class="bene-meta-item"><div class="lbl">${esc(L.fps_shop)}</div><div class="val">${esc(hh.shop_code)}</div></div>
            <div class="bene-meta-item"><div class="lbl">${esc(L.members)}</div><div class="val">${hh.household_size}</div></div>
          </div>
          ${st.flagged ? `
            <div class="banner banner-info mt-12">
              <strong>${esc(L.possible_barrier_label)}:</strong> ${esc(st.possible_barrier_localized)}
            </div>
          ` : ''}
          <div class="banner banner-success mt-12 small">
            <strong>${esc(L.entitlement_assurance)}</strong>
          </div>
        </div>

        <div class="card">
          <div class="card-title">${esc(L.history_title)}</div>
          <div class="table-wrap mt-12">
            <table>
              <thead>
                <tr>
                  <th>${esc(L.col_month)}</th>
                  <th>${esc(L.col_status)}</th>
                  <th>${esc(L.col_auth)}</th>
                  <th>${esc(L.col_note)}</th>
                </tr>
              </thead>
              <tbody>
                ${data.transactions.map(t => `
                  <tr>
                    <td><strong>${esc(L.months[t.month] || t.month)}</strong></td>
                    <td>
                      <span class="badge ${t.status === 'collected' ? 'badge-ok' : t.status === 'missed' ? 'badge-critical' : 'badge-simulated'}">
                        ${esc(t.status === 'collected' ? L.tx_collected : t.status === 'missed' ? L.tx_missed : L.tx_unknown)}
                      </span>
                    </td>
                    <td>${t.status === 'unknown' ? '—' : t.auth_failures}</td>
                    <td class="small muted">${esc(t.note)}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </div>

        <div class="equal-two-col">
          <div class="card">
            <div class="card-title">${esc(L.case_title)}</div>
            ${!data.case ? `<p class="muted small mt-12">${esc(L.no_case)}</p>` : `
              <div class="sub-box">
                <div class="small muted">${esc(L.stage_label)}</div>
                <div style="font-size:17px;font-weight:800;margin-top:3px;color:var(--navy);">
                  ${esc(L.stages[data.case.stage] || data.case.stage)}
                </div>
                <div class="small muted mt-8">${esc(L.officer_label)}: <strong>${esc(data.case.assigned_officer || L.not_assigned_yet)}</strong></div>
              </div>
            `}

            <div class="card-title mt-16">${esc(L.messages_title)}</div>
            ${data.messages.length === 0 ? `<p class="muted small mt-8">${esc(L.no_messages)}</p>` : data.messages.map(m => `
              <div class="sub-box">
                <span class="badge badge-simulated">${esc(L.simulated_tag)}</span>
                <span class="small muted"> ${fmtTime(m.created_at)}</span>
                <p class="mt-8 small">${esc(m.body)}</p>
              </div>
            `).join('')}
          </div>

          <div class="card">
            <div class="card-title">${esc(L.help_title)}</div>
            <p class="small muted mt-8">${esc(L.help_subtitle)}</p>
            <div class="form-group mt-12">
              <label>${esc(L.help_category)}</label>
              <select class="select" id="bene-help-cat">
                <option value="biometric">${esc(L.cat_biometric)}</option>
                <option value="mobility">${esc(L.cat_mobility)}</option>
                <option value="shop_closed">${esc(L.cat_shop_closed)}</option>
                <option value="portability">${esc(L.cat_portability)}</option>
                <option value="other">${esc(L.cat_other)}</option>
              </select>
            </div>
            <div class="form-group mt-8">
              <label>${esc(L.help_message)}</label>
              <textarea class="textarea" id="bene-help-msg" placeholder="${esc(L.help_placeholder)}"></textarea>
              ${voiceBarHtml({
                targetId: 'bene-help-msg',
                lang: data.language,
                householdId: hh.id,
                mode: 'transcribe',
                labelRecord: L.voice_record || 'Speak (Voice)',
                labelStop: L.voice_stop || 'Stop Recording',
                labelUpload: L.voice_upload || 'Upload Audio',
                hint: L.voice_hint || 'Speak up to 30 sec. Please review the text before submitting.',
              })}
            </div>
            <button class="btn btn-accent mt-12" id="bene-help-submit">${esc(L.help_submit)}</button>

            <div class="mt-16">
              <strong class="small muted">${esc(L.help_history_title)}</strong>
              ${data.help_requests.length === 0 ? `<p class="small muted mt-8">${esc(L.no_help_requests)}</p>` : data.help_requests.map(hr => `
                <div class="sub-box small">
                  <span class="badge badge-info">${esc(hr.category)}</span>
                  <span class="muted"> · ${fmtTime(hr.created_at)}</span>
                  <div class="mt-8">${esc(hr.message || '—')}</div>
                </div>
              `).join('')}
            </div>
          </div>
        </div>
      </div>
    `;
  }

  // ── Render & Event Binding ─────────────────────────────────────────────
  function render() {
    const root = document.getElementById('app');
    if (!state.meta) {
      root.innerHTML = `<div class="login-shell"><div class="card">Loading AEGIS X...</div></div>`;
      return;
    }
    if (!state.user) {
      root.innerHTML = renderLogin();
    } else if (state.user.role === 'beneficiary') {
      root.innerHTML = renderBeneficiaryPortal();
    } else {
      root.innerHTML = renderStaffShell();
    }
    bindEvents();
  }

  function bindEvents() {
    // Login buttons
    document.querySelectorAll('[data-login-key]').forEach(el => {
      el.onclick = () => demoLogin(el.dataset.loginKey);
    });

    // Quick role switch
    document.querySelectorAll('[data-quick-switch]').forEach(el => {
      el.onclick = () => {
        const key = el.dataset.quickSwitch;
        demoLogin(key, state.view === 'detail');
      };
    });

    const switcher = document.getElementById('role-switcher');
    if (switcher) {
      switcher.onchange = () => {
        if (switcher.value) demoLogin(switcher.value, false);
      };
    }

    const logoutBtn = document.getElementById('btn-logout');
    if (logoutBtn) logoutBtn.onclick = logout;

    const menuBtn = document.getElementById('btn-menu');
    if (menuBtn) {
      menuBtn.onclick = () => {
        state.sidebarOpen = !state.sidebarOpen;
        render();
      };
    }

    // Nav links
    document.querySelectorAll('[data-nav]').forEach(el => {
      el.onclick = () => navigate(el.dataset.nav);
    });

    // Open household detail
    document.querySelectorAll('[data-open-hh]').forEach(el => {
      el.onclick = () => navigate('detail', el.dataset.openHh);
    });

    // District filter shortcut on dashboard bars
    document.querySelectorAll('[data-filter-district]').forEach(el => {
      el.onclick = async () => {
        state.districtFilter = el.dataset.filterDistrict;
        await loadDashboard();
        render();
      };
    });

    const gdf = document.getElementById('global-district-filter');
    if (gdf) {
      gdf.onchange = async () => {
        state.districtFilter = gdf.value;
        await loadDashboard();
        render();
      };
    }

    // Scan / Reset
    const scanBtn = document.getElementById('btn-run-scan');
    if (scanBtn) scanBtn.onclick = runAegisScan;
    const bannerScanBtn = document.getElementById('banner-scan-btn');
    if (bannerScanBtn) bannerScanBtn.onclick = runAegisScan;
    const resetBtn = document.getElementById('btn-reset-demo');
    if (resetBtn) resetBtn.onclick = promptResetDemo;

    // Households filters
    const applyHh = async () => {
      state.hhFilters.search = document.getElementById('hh-search').value;
      state.hhFilters.district = document.getElementById('hh-district').value;
      state.hhFilters.priority = document.getElementById('hh-priority').value;
      state.hhFilters.stage = document.getElementById('hh-stage').value;
      state.hhFilters.language = document.getElementById('hh-lang').value;
      state.hhFilters.reason = document.getElementById('hh-reason').value;
      state.hhFilters.flagged_only = document.getElementById('hh-flagged').checked;
      state.hhFilters.unknown_only = document.getElementById('hh-unknown').checked;
      state.hhFilters.scan_failed_only = document.getElementById('hh-failed').checked;
      await loadHouseholds();
      render();
    };
    const hhApplyBtn = document.getElementById('hh-apply-btn');
    if (hhApplyBtn) hhApplyBtn.onclick = applyHh;
    ['hh-district', 'hh-priority', 'hh-stage', 'hh-lang', 'hh-reason', 'hh-flagged', 'hh-unknown', 'hh-failed'].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.onchange = applyHh;
    });
    const hhSearch = document.getElementById('hh-search');
    if (hhSearch) {
      hhSearch.onkeydown = (e) => {
        if (e.key === 'Enter') applyHh();
      };
    }
    const hhReset = document.getElementById('hh-reset-filters');
    if (hhReset) {
      hhReset.onclick = async () => {
        state.hhFilters = {
          search: '', district: 'ALL', priority: 'ALL', stage: 'ALL', language: 'ALL',
          reason: 'ALL', flagged_only: false, unknown_only: false, scan_failed_only: false,
        };
        await loadHouseholds();
        render();
      };
    }

    // Detail: Draft language tabs & live phone preview
    document.querySelectorAll('[data-draft-lang]').forEach(el => {
      el.onclick = () => {
        const l = el.dataset.draftLang;
        state.detailDraftLang = l;
        const drafts = (state.detailData && state.detailData.finding && state.detailData.finding.drafts) || {};
        state.detailDraftBody = drafts[l] || '';
        state.detailDirty = false;
        render();
      };
    });

    const draftArea = document.getElementById('draft-textarea');
    if (draftArea) {
      draftArea.oninput = () => {
        state.detailDraftBody = draftArea.value;
        state.detailDirty = true;
        const prev = document.getElementById('phone-preview-text');
        if (prev) prev.textContent = draftArea.value || 'No draft text yet.';
      };
    }

    const approveMsgBtn = document.getElementById('btn-approve-msg');
    if (approveMsgBtn) {
      approveMsgBtn.onclick = async () => {
        try {
          if (!state.detailDraftBody.trim()) {
            toast('Please enter a draft message first.', 'warn');
            return;
          }
          await api(`/api/households/${encodeURIComponent(state.selectedHouseholdId)}/message`, {
            method: 'POST',
            body: JSON.stringify({
              language: state.detailDraftLang,
              body: state.detailDraftBody,
            }),
          });
          toast(`Approved ${langLabel(state.detailDraftLang)} message (recorded as SIMULATED).`);
          await loadHouseholdDetail(state.selectedHouseholdId, false);
          render();
        } catch (err) {
          toast(err.message, 'error');
        }
      };
    }

    // Detail: Case creation
    const createCaseBtn = document.getElementById('btn-create-case');
    if (createCaseBtn) {
      createCaseBtn.onclick = async () => {
        const remark = (document.getElementById('case-create-remark').value || '').trim();
        if (remark.length < 3) {
          toast('Please enter a short remark to create the case.', 'warn');
          return;
        }
        try {
          await api(`/api/households/${encodeURIComponent(state.selectedHouseholdId)}/case`, {
            method: 'POST',
            body: JSON.stringify({ remark }),
          });
          toast('Case created in DETECTED state.');
          await loadHouseholdDetail(state.selectedHouseholdId, false);
          render();
        } catch (err) {
          toast(err.message, 'error');
        }
      };
    }

    // Detail: Case advance
    const advanceBtn = document.getElementById('btn-advance-case');
    if (advanceBtn) {
      advanceBtn.onclick = async () => {
        const remark = (document.getElementById('advance-remark').value || '').trim();
        const officerName = (document.getElementById('advance-officer').value || '').trim();
        if (remark.length < 3) {
          toast('A remark is required for every officer action.', 'warn');
          return;
        }
        try {
          const res = await api(`/api/households/${encodeURIComponent(state.selectedHouseholdId)}/advance`, {
            method: 'POST',
            body: JSON.stringify({ remark, officer_name: officerName || null }),
          });
          toast(`Case moved to ${res.stage}`);
          await loadHouseholdDetail(state.selectedHouseholdId, false);
          render();
        } catch (err) {
          toast(err.message, 'error');
        }
      };
    }

    // Detail: Officer feedback (R7)
    const fbBtn = document.getElementById('btn-submit-fb');
    if (fbBtn) {
      fbBtn.onclick = async () => {
        const verdict = document.getElementById('fb-verdict').value;
        const comment = (document.getElementById('fb-comment').value || '').trim();
        if (comment.length < 2) {
          toast('Please add a brief comment with your evaluation feedback.', 'warn');
          return;
        }
        try {
          await api(`/api/households/${encodeURIComponent(state.selectedHouseholdId)}/feedback`, {
            method: 'POST',
            body: JSON.stringify({ verdict, comment }),
          });
          toast('Officer feedback saved to evaluation database.');
          await loadHouseholdDetail(state.selectedHouseholdId, false);
          render();
        } catch (err) {
          toast(err.message, 'error');
        }
      };
    }

    // Insights exports
    const csvBtn = document.getElementById('btn-export-csv');
    if (csvBtn) csvBtn.onclick = exportInsightsCsv;
    const printBtn = document.getElementById('btn-print-report');
    if (printBtn) printBtn.onclick = () => window.print();

    // Agent run filters
    const agApply = document.getElementById('ag-apply');
    if (agApply) {
      agApply.onclick = async () => {
        state.agentFilters.agent_name = document.getElementById('ag-name').value;
        state.agentFilters.household_id = document.getElementById('ag-hh').value;
        state.agentFilters.status = document.getElementById('ag-status').value;
        await loadAgentRuns();
        render();
      };
    }

    // Audit filters
    const auApply = document.getElementById('au-apply');
    if (auApply) {
      auApply.onclick = async () => {
        state.auditFilters.event_type = document.getElementById('au-type').value;
        state.auditFilters.household_id = document.getElementById('au-hh').value;
        await loadAudit();
        render();
      };
    }

    // Beneficiary language switcher & help request
    document.querySelectorAll('[data-bene-lang]').forEach(el => {
      el.onclick = async () => {
        state.beneLang = el.dataset.beneLang;
        await loadBeneficiaryData();
        render();
      };
    });

    const beneSubmit = document.getElementById('bene-help-submit');
    if (beneSubmit) {
      beneSubmit.onclick = async () => {
        const category = document.getElementById('bene-help-cat').value;
        const message = document.getElementById('bene-help-msg').value;
        try {
          const res = await api('/api/beneficiary/help-request', {
            method: 'POST',
            body: JSON.stringify({
              language: state.beneData.language,
              category,
              message,
            }),
          });
          toast(res.confirmation);
          await loadBeneficiaryData();
          render();
        } catch (err) {
          toast(err.message, 'error');
        }
      };
    }

    // Sarvam AI Speech-to-Text voice recording & audio file upload
    document.querySelectorAll('[data-voice-toggle]').forEach(btn => {
      btn.onclick = () => {
        toggleVoiceRecording(
          btn.dataset.voiceToggle,
          btn.dataset.voiceLang,
          btn.dataset.voiceHh,
          btn.dataset.voiceMode
        );
      };
    });

    document.querySelectorAll('[data-voice-file]').forEach(inp => {
      inp.onchange = async () => {
        const file = inp.files && inp.files[0];
        if (!file) return;
        await uploadAudioForTranscription(
          file,
          file.name,
          inp.dataset.voiceFile,
          inp.dataset.voiceLang,
          inp.dataset.voiceHh,
          inp.dataset.voiceMode
        );
        inp.value = '';
      };
    });

    // Live Speech-to-Speech Voice Agent bindings
    const vaOrb = document.getElementById('va-orb-btn');
    if (vaOrb) vaOrb.onclick = () => toggleVaOrb();

    const vaLive = document.getElementById('va-live-toggle');
    if (vaLive) {
      vaLive.onclick = () => {
        state.vaLiveCall = !state.vaLiveCall;
        if (state.vaLiveCall && state.vaStatus === 'idle') {
          toggleVaOrb();
        } else if (!state.vaLiveCall) {
          stopVaAudio();
          if (state.vaRecorder && state.vaRecorder.state === 'recording') {
            try { state.vaRecorder.stop(); } catch {}
          }
        }
        render();
      };
    }

    const vaAuto = document.getElementById('va-autospeak-toggle');
    if (vaAuto) {
      vaAuto.onclick = () => {
        state.vaAutoSpeak = !state.vaAutoSpeak;
        render();
      };
    }

    const vaLlm = document.getElementById('va-llm-toggle');
    if (vaLlm) {
      vaLlm.onclick = () => {
        state.vaUseLlm = !state.vaUseLlm;
        render();
      };
    }

    const vaClear = document.getElementById('va-clear-btn');
    if (vaClear) {
      vaClear.onclick = () => {
        stopVaAudio();
        state.vaMessages = [];
        state.vaLiveCall = false;
        render();
      };
    }

    const vaHhSel = document.getElementById('va-hh-select');
    if (vaHhSel) {
      vaHhSel.onchange = () => {
        state.vaHouseholdId = vaHhSel.value;
      };
    }

    document.querySelectorAll('[data-va-lang]').forEach(btn => {
      btn.onclick = () => {
        state.vaLang = btn.dataset.vaLang;
        render();
      };
    });

    document.querySelectorAll('[data-va-sample]').forEach(btn => {
      btn.onclick = () => {
        sendVoiceAgentTurn({
          typedText: btn.dataset.vaSample,
          langOverride: btn.dataset.vaSampleLang,
        });
      };
    });

    const vaSend = document.getElementById('va-send-btn');
    const vaInp = document.getElementById('va-typed-input');
    if (vaSend && vaInp) {
      const doSend = () => {
        const val = (vaInp.value || '').trim();
        if (!val) return;
        vaInp.value = '';
        sendVoiceAgentTurn({ typedText: val });
      };
      vaSend.onclick = doSend;
      vaInp.onkeydown = (e) => {
        if (e.key === 'Enter') doSend();
      };
    }

    const vaAudioFile = document.getElementById('va-audio-file');
    if (vaAudioFile) {
      vaAudioFile.onchange = async () => {
        const file = vaAudioFile.files && vaAudioFile.files[0];
        if (!file) return;
        await sendVoiceAgentTurn({ audioBlob: file, filename: file.name });
        vaAudioFile.value = '';
      };
    }

    document.querySelectorAll('[data-va-replay]').forEach(btn => {
      btn.onclick = () => {
        const msg = state.vaMessages[Number(btn.dataset.vaReplay)];
        if (msg) {
          playVaAudio(msg.audio_base64, msg.audio_mime, msg.assistant_text, msg.language);
        }
      };
    });

    document.querySelectorAll('[data-va-stop]').forEach(btn => {
      btn.onclick = () => {
        stopVaAudio();
        state.vaStatus = 'idle';
        updateVaVisualState();
      };
    });

    document.querySelectorAll('[data-va-submit-help]').forEach(btn => {
      btn.onclick = async () => {
        const msg = state.vaMessages[Number(btn.dataset.vaSubmitHelp)];
        if (!msg) return;
        try {
          const res = await api('/api/beneficiary/help-request', {
            method: 'POST',
            body: JSON.stringify({
              language: msg.language || 'en',
              category: msg.help_request_category || 'other',
              message: msg.user_text || msg.assistant_text.slice(0, 200),
            }),
          });
          toast(res.confirmation);
          await loadBeneficiaryData();
          render();
        } catch (err) {
          toast(err.message, 'error');
        }
      };
    });
  }

  init();
})();
