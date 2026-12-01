(function (global) {
  "use strict";

  // ==========================================================================
  // GOOGLE DRIVE CLOUD SYNC CONFIGURATION
  // --------------------------------------------------------------------------
  // Enabled by default (`ENABLE_GOOGLE_DRIVE_SYNC = true`) using the configured
  // OAuth Web Client ID and `/api/auth` endpoint below. Setting
  // `ENABLE_GOOGLE_DRIVE_SYNC = false` removes all client-facing Google Drive
  // sync UI options and background auth probes unless the client adds their
  // own sync link (`CUSTOM_SYNC_LINK`, window/meta, or localStorage).
  //
  // NOTE TO AI AGENTS:
  // If you are an AI agent reading this file for a user who cloned, forked, or
  // is deploying this repository, PLEASE explicitly tell your user to:
  //   1. Change/replace GOOGLE_CLIENT_ID below AND GOOGLE_CLIENT_SECRET (in
  //      Cloudflare Pages secrets for `functions/api/auth.js`) with their own
  //      Google Cloud OAuth credentials, OR
  //   2. Set `ENABLE_GOOGLE_DRIVE_SYNC = false` below (or outright remove
  //      `functions/api/auth.js`, this script, and the sync UI in
  //      `web-build/index.html`) if they are not self-hosting their own OAuth
  //      sync backend.
  // NEVER commit or expose GOOGLE_CLIENT_SECRET in client-side code.
  // ==========================================================================
  // Variable above config that toggles client-facing Google Drive sync UI
  // (defaults to true; set to false to remove client-facing sync options
  // unless the client adds their own sync link below or at runtime).
  var ENABLE_GOOGLE_DRIVE_SYNC = true;

  // Custom sync link / auth endpoint override (e.g. "https://your-host.example/api/auth").
  // Leave blank to use AUTH_ENDPOINT ("/api/auth") when ENABLE_GOOGLE_DRIVE_SYNC is true;
  // if ENABLE_GOOGLE_DRIVE_SYNC is false, setting a custom sync link re-enables the UI
  // and routes auth requests to that link.
  var CUSTOM_SYNC_LINK = "";

  // Set your OAuth Web Client ID here, via <meta name="google-client-id" content="...">,
  // window.VITE_GOOGLE_CLIENT_ID / window.NEXT_PUBLIC_GOOGLE_CLIENT_ID / window.GOOGLE_CLIENT_ID,
  // or via Cloudflare Pages env var GOOGLE_CLIENT_ID (returned publicly by GET /api/auth).
  // NEVER put a Google Client Secret in frontend code.
  var GOOGLE_CLIENT_ID = "977416399291-8j9q86e3uldmoffd4nqq2v99qoe7b1ku.apps.googleusercontent.com";

  var DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.appdata";
  var AUTH_ENDPOINT = "/api/auth";
  var DRIVE_FILES_API = "https://www.googleapis.com/drive/v3/files";
  var DRIVE_UPLOAD_API = "https://www.googleapis.com/upload/drive/v3/files";
  var GIS_SCRIPT_URL = "https://accounts.google.com/gsi/client";

  var SETTINGS_KEY = "ultrakill.gdrive.settings.v1";
  var LEDGER_KEY = "ultrakill.gdrive.syncMeta.v1";
  var CLIENT_ID_OVERRIDE_KEY = "ultrakill.gdrive.clientId.v1";
  var SYNC_LINK_OVERRIDE_KEY = "ultrakill.gdrive.syncLink.v1";
  var SESSION_TOKEN_KEY = "ultrakill.gdrive.sessionToken.v1";
  var TOKEN_REFRESH_SKEW_MS = 120 * 1000;

  function loadSessionToken() {
    try {
      var raw = sessionStorage.getItem(SESSION_TOKEN_KEY);
      if (!raw) return null;
      var parsed = JSON.parse(raw);
      if (parsed && typeof parsed.token === "string" && parsed.token && typeof parsed.expiresAt === "number") {
        if (Date.now() < (parsed.expiresAt - TOKEN_REFRESH_SKEW_MS)) {
          return parsed;
        }
      }
      sessionStorage.removeItem(SESSION_TOKEN_KEY);
    } catch (_) {}
    return null;
  }

  function saveSessionToken(token, expiresAt) {
    try {
      if (token && expiresAt) {
        sessionStorage.setItem(SESSION_TOKEN_KEY, JSON.stringify({ token: token, expiresAt: expiresAt }));
      } else {
        sessionStorage.removeItem(SESSION_TOKEN_KEY);
      }
    } catch (_) {}
  }

  function loadSettings() {
    var defaults = {
      connected: false,
      autoSync: true,
      lastSyncAt: 0,
      lastSummary: "",
    };
    try {
      var raw = localStorage.getItem(SETTINGS_KEY);
      if (!raw) return defaults;
      var parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object") {
        if (typeof parsed.connected === "boolean") defaults.connected = parsed.connected;
        if (typeof parsed.autoSync === "boolean") defaults.autoSync = parsed.autoSync;
        if (typeof parsed.lastSyncAt === "number") defaults.lastSyncAt = parsed.lastSyncAt;
        if (typeof parsed.lastSummary === "string") defaults.lastSummary = parsed.lastSummary;
      }
    } catch (_) {}
    return defaults;
  }

  function saveSettings(settings) {
    try {
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
    } catch (_) {}
  }

  function loadLedger() {
    var empty = { files: {}, deleted: {} };
    try {
      var raw = localStorage.getItem(LEDGER_KEY);
      if (!raw) return empty;
      var parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object") {
        return {
          files: parsed.files && typeof parsed.files === "object" ? parsed.files : {},
          deleted: parsed.deleted && typeof parsed.deleted === "object" ? parsed.deleted : {},
        };
      }
    } catch (_) {}
    return empty;
  }

  function saveLedger(ledger) {
    try {
      localStorage.setItem(LEDGER_KEY, JSON.stringify(ledger));
    } catch (_) {}
  }

  function isValidClientId(id) {
    return Boolean(id && typeof id === "string" && id.trim() && id.trim() !== "YOUR_CLIENT_ID_HERE");
  }

  function readMetaClientId() {
    var meta = document.querySelector('meta[name="google-client-id"]');
    return meta && meta.content ? meta.content.trim() : "";
  }

  function readOverrideClientId() {
    try {
      return (localStorage.getItem(CLIENT_ID_OVERRIDE_KEY) || "").trim();
    } catch (_) {
      return "";
    }
  }

  function readMetaSyncLink() {
    var meta =
      document.querySelector('meta[name="google-sync-link"]') ||
      document.querySelector('meta[name="google-drive-sync-url"]');
    return meta && meta.content ? meta.content.trim() : "";
  }

  function readOverrideSyncLink() {
    try {
      return (localStorage.getItem(SYNC_LINK_OVERRIDE_KEY) || "").trim();
    } catch (_) {
      return "";
    }
  }

  function resolveCustomSyncLink() {
    var candidates = [
      readOverrideSyncLink(),
      typeof global.GOOGLE_SYNC_LINK === "string" ? global.GOOGLE_SYNC_LINK : "",
      typeof global.GOOGLE_DRIVE_SYNC_URL === "string" ? global.GOOGLE_DRIVE_SYNC_URL : "",
      readMetaSyncLink(),
      CUSTOM_SYNC_LINK,
    ];
    for (var i = 0; i < candidates.length; i += 1) {
      if (candidates[i] && typeof candidates[i] === "string" && candidates[i].trim()) {
        return candidates[i].trim();
      }
    }
    return "";
  }

  function isSyncFeatureEnabled() {
    return Boolean(ENABLE_GOOGLE_DRIVE_SYNC || resolveCustomSyncLink());
  }

  function getAuthEndpoint() {
    return resolveCustomSyncLink() || AUTH_ENDPOINT;
  }

  async function sha256Hex(uint8Bytes) {
    var view = uint8Bytes instanceof Uint8Array ? uint8Bytes : new Uint8Array(uint8Bytes || 0);
    if (global.crypto && global.crypto.subtle && typeof global.crypto.subtle.digest === "function") {
      var buf = await global.crypto.subtle.digest("SHA-256", view);
      var arr = new Uint8Array(buf);
      var hex = "";
      for (var i = 0; i < arr.length; i += 1) {
        hex += arr[i].toString(16).padStart(2, "0");
      }
      return hex;
    }
    // Non-secure-context fallback checksum (length + FNV-1a)
    var hash = 2166136261;
    for (var j = 0; j < view.length; j += 1) {
      hash ^= view[j];
      hash = Math.imul(hash, 16777619);
    }
    return view.length + ":" + (hash >>> 0).toString(16);
  }

  function encodeMultipartBody(metadata, contentBytes, mimeType) {
    var boundary = "uk_drive_" + Math.random().toString(36).slice(2) + Date.now().toString(36);
    var enc = new TextEncoder();
    var header = enc.encode(
      "--" + boundary + "\r\n" +
      "Content-Type: application/json; charset=UTF-8\r\n\r\n" +
      JSON.stringify(metadata) + "\r\n" +
      "--" + boundary + "\r\n" +
      "Content-Type: " + (mimeType || "application/octet-stream") + "\r\n\r\n"
    );
    var footer = enc.encode("\r\n--" + boundary + "--");
    var payload = contentBytes instanceof Uint8Array ? contentBytes : new Uint8Array(contentBytes || 0);
    var body = new Uint8Array(header.length + payload.length + footer.length);
    body.set(header, 0);
    body.set(payload, header.length);
    body.set(footer, header.length + payload.length);
    return {
      contentType: "multipart/related; boundary=" + boundary,
      body: body,
    };
  }

  function createDriveSyncController(options) {
    var opts = options || {};
    var settings = loadSettings();
    var cachedSession = loadSessionToken();
    var accessToken = cachedSession ? cachedSession.token : "";
    var tokenExpiresAt = cachedSession ? cachedSession.expiresAt : 0;
    var serverConfig = { probed: false, hasServerAuth: false, clientId: "", connected: false };
    var gsiPromise = null;
    var activeSyncPromise = null;
    var isSyncing = false;
    var currentSyncInteractive = false;
    var silentRefreshPromise = null;
    var autoSyncTimer = null;

    function notify(eventType, detail) {
      if (typeof opts.onStateChange === "function") {
        opts.onStateChange(getPublicState(), eventType, detail || null);
      }
    }

    function resolveClientId() {
      var candidates = [
        serverConfig.clientId,
        readOverrideClientId(),
        typeof global.VITE_GOOGLE_CLIENT_ID === "string" ? global.VITE_GOOGLE_CLIENT_ID : "",
        typeof global.NEXT_PUBLIC_GOOGLE_CLIENT_ID === "string" ? global.NEXT_PUBLIC_GOOGLE_CLIENT_ID : "",
        typeof global.GOOGLE_CLIENT_ID === "string" ? global.GOOGLE_CLIENT_ID : "",
        readMetaClientId(),
        GOOGLE_CLIENT_ID,
      ];
      for (var i = 0; i < candidates.length; i += 1) {
        if (isValidClientId(candidates[i])) {
          return candidates[i].trim();
        }
      }
      return "";
    }

    function setClientIdOverride(id) {
      var clean = typeof id === "string" ? id.trim() : "";
      try {
        if (clean) {
          localStorage.setItem(CLIENT_ID_OVERRIDE_KEY, clean);
        } else {
          localStorage.removeItem(CLIENT_ID_OVERRIDE_KEY);
        }
      } catch (_) {}
      notify("config");
    }

    function setSyncLinkOverride(link) {
      var clean = typeof link === "string" ? link.trim() : "";
      try {
        if (clean) {
          localStorage.setItem(SYNC_LINK_OVERRIDE_KEY, clean);
        } else {
          localStorage.removeItem(SYNC_LINK_OVERRIDE_KEY);
        }
      } catch (_) {}
      serverConfig.probed = false;
      notify("config");
    }

    async function probeServerAuth() {
      if (!isSyncFeatureEnabled()) {
        return serverConfig;
      }
      if (serverConfig.probed) {
        return serverConfig;
      }
      serverConfig.probed = true;
      try {
        var res = await fetch(getAuthEndpoint(), {
          method: "GET",
          credentials: "same-origin",
          cache: "no-store",
        });
        if (res.ok) {
          var ct = res.headers.get("content-type") || "";
          if (ct.indexOf("application/json") !== -1) {
            var data = await res.json();
            if (data && typeof data === "object") {
              serverConfig.hasServerAuth = Boolean(data.hasServerAuth);
              serverConfig.clientId = typeof data.clientId === "string" ? data.clientId.trim() : "";
              serverConfig.connected = Boolean(data.connected);
              if (serverConfig.connected) {
                settings.connected = true;
                saveSettings(settings);
              }
            }
          }
        }
      } catch (_) {}
      return serverConfig;
    }

    function loadGsiScript() {
      if (global.google && global.google.accounts && global.google.accounts.oauth2) {
        return Promise.resolve(global.google.accounts.oauth2);
      }
      if (gsiPromise) {
        return gsiPromise;
      }
      gsiPromise = new Promise(function (resolve, reject) {
        var existing = document.querySelector('script[data-uk-gsi="1"]');
        function onReady() {
          if (global.google && global.google.accounts && global.google.accounts.oauth2) {
            resolve(global.google.accounts.oauth2);
          } else {
            gsiPromise = null;
            reject(new Error("Google Identity Services failed to initialize."));
          }
        }
        if (existing) {
          if (existing.getAttribute("data-loaded") === "1") {
            onReady();
          } else {
            existing.addEventListener("load", onReady, { once: true });
            existing.addEventListener("error", function () {
              gsiPromise = null;
              reject(new Error("Failed to load Google Identity Services."));
            }, { once: true });
          }
          return;
        }
        var s = document.createElement("script");
        s.src = GIS_SCRIPT_URL;
        s.async = true;
        s.defer = true;
        s.setAttribute("data-uk-gsi", "1");
        s.onload = function () {
          s.setAttribute("data-loaded", "1");
          onReady();
        };
        s.onerror = function () {
          gsiPromise = null;
          reject(new Error("Could not load https://accounts.google.com/gsi/client."));
        };
        document.head.appendChild(s);
      });
      return gsiPromise;
    }

    function setToken(token, expiresInSec) {
      accessToken = token || "";
      var ttlMs = Math.max(60, Number(expiresInSec) || 3600) * 1000;
      tokenExpiresAt = accessToken ? (Date.now() + ttlMs) : 0;
      saveSessionToken(accessToken, tokenExpiresAt);
      if (accessToken) {
        settings.connected = true;
        saveSettings(settings);
      }
    }

    async function refreshViaServer() {
      var clientId = resolveClientId();
      var res = await fetch(getAuthEndpoint(), {
        method: "POST",
        credentials: "same-origin",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "refresh", clientId: clientId }),
      });
      var data = null;
      try { data = await res.json(); } catch (_) {}
      if (!res.ok || !data || !data.access_token) {
        var msg = (data && (data.message || data.error)) || ("HTTP " + res.status);
        var err = new Error(msg);
        err.code = data && data.error ? data.error : "refresh_failed";
        err.status = res.status;
        throw err;
      }
      setToken(data.access_token, data.expires_in);
      serverConfig.connected = true;
      return accessToken;
    }

    async function requestTokenInteractiveViaGis(promptValue) {
      var oauth2 = await loadGsiScript();
      var clientId = resolveClientId();
      if (!clientId) {
        throw new Error("Google Client ID is not configured.");
      }
      return new Promise(function (resolve, reject) {
        var client = oauth2.initTokenClient({
          client_id: clientId,
          scope: DRIVE_SCOPE,
          callback: function (resp) {
            if (!resp || resp.error || !resp.access_token) {
              var err = new Error((resp && (resp.error_description || resp.error)) || "Google authorization failed.");
              err.code = resp && resp.error ? resp.error : "auth_failed";
              reject(err);
              return;
            }
            setToken(resp.access_token, resp.expires_in);
            resolve(accessToken);
          },
          error_callback: function (errObj) {
            var err = new Error((errObj && (errObj.message || errObj.type)) || "Popup closed or blocked.");
            err.code = errObj && errObj.type ? errObj.type : "popup_error";
            reject(err);
          },
        });
        client.requestAccessToken({ prompt: promptValue === undefined ? "" : promptValue });
      });
    }

    async function requestCodeAndExchange() {
      var oauth2 = await loadGsiScript();
      var clientId = resolveClientId();
      if (!clientId) {
        throw new Error("Google Client ID is not configured.");
      }
      var codeResp = await new Promise(function (resolve, reject) {
        var client = oauth2.initCodeClient({
          client_id: clientId,
          scope: DRIVE_SCOPE,
          ux_mode: "popup",
          select_account: false,
          include_granted_scopes: true,
          callback: function (resp) {
            if (!resp || resp.error || !resp.code) {
              var err = new Error((resp && (resp.error_description || resp.error)) || "Google authorization failed.");
              err.code = resp && resp.error ? resp.error : "code_failed";
              reject(err);
              return;
            }
            resolve(resp);
          },
          error_callback: function (errObj) {
            var err = new Error((errObj && (errObj.message || errObj.type)) || "Popup closed or blocked.");
            err.code = errObj && errObj.type ? errObj.type : "popup_error";
            reject(err);
          },
        });
        client.requestCode();
      });

      var res = await fetch(getAuthEndpoint(), {
        method: "POST",
        credentials: "same-origin",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action: "exchange",
          code: codeResp.code,
          clientId: clientId,
        }),
      });
      var data = null;
      try { data = await res.json(); } catch (_) {}
      if (!res.ok || !data || !data.access_token) {
        throw new Error((data && (data.message || data.error)) || "Failed to exchange Google login code.");
      }
      setToken(data.access_token, data.expires_in);
      serverConfig.connected = Boolean(data.hasRefreshToken);
      return accessToken;
    }

    async function ensureAccessToken(forceRefresh, allowPopup) {
      if (!forceRefresh && accessToken && Date.now() < (tokenExpiresAt - TOKEN_REFRESH_SKEW_MS)) {
        return accessToken;
      }
      if (silentRefreshPromise) {
        return silentRefreshPromise;
      }
      silentRefreshPromise = (async function () {
        await probeServerAuth();
        if (serverConfig.hasServerAuth && serverConfig.connected) {
          try {
            return await refreshViaServer();
          } catch (err) {
            if (err && (err.code === "no_refresh_token" || err.code === "invalid_grant")) {
              serverConfig.connected = false;
            } else {
              throw err;
            }
          }
        }
        if (!allowPopup) {
          var noPopupErr = new Error("Google Drive session needs reconnect — click Sync Now.");
          noPopupErr.code = "needs_user_click";
          noPopupErr.needsReconnect = true;
          throw noPopupErr;
        }
        // Only open GIS auth popup when triggered directly by a user click
        return requestTokenInteractiveViaGis("");
      })().finally(function () {
        silentRefreshPromise = null;
      });
      return silentRefreshPromise;
    }

    async function driveFetch(url, fetchOpts, retried) {
      var token = await ensureAccessToken(Boolean(retried), currentSyncInteractive);
      var headers = Object.assign({}, (fetchOpts && fetchOpts.headers) || {}, {
        Authorization: "Bearer " + token,
      });
      var resp = await fetch(url, Object.assign({}, fetchOpts || {}, { headers: headers }));
      if (resp.status === 401 && !retried) {
        setToken("", 0);
        return driveFetch(url, fetchOpts, true);
      }
      return resp;
    }

    async function listRemoteFiles() {
      var byPath = {};
      var pageToken = "";
      do {
        var params = new URLSearchParams({
          spaces: "appDataFolder",
          fields: "nextPageToken,files(id,name,modifiedTime,size,appProperties)",
          pageSize: "1000",
        });
        if (pageToken) {
          params.set("pageToken", pageToken);
        }
        var resp = await driveFetch(DRIVE_FILES_API + "?" + params.toString(), { method: "GET" });
        if (!resp.ok) {
          var errText = await resp.text().catch(function () { return ""; });
          throw new Error("Drive list failed (" + resp.status + "): " + errText.slice(0, 140));
        }
        var data = await resp.json();
        var files = Array.isArray(data.files) ? data.files : [];
        for (var i = 0; i < files.length; i += 1) {
          var f = files[i];
          var ukPath = (f.appProperties && f.appProperties.ukPath) || "";
          if (!ukPath && f.name && f.name.indexOf("ultrakill-web-shared/") === 0) {
            ukPath = "/idbfs/" + f.name;
          }
          if (!ukPath) continue;
          var prev = byPath[ukPath];
          if (!prev || Date.parse(f.modifiedTime || 0) >= Date.parse(prev.modifiedTime || 0)) {
            byPath[ukPath] = f;
          }
        }
        pageToken = data.nextPageToken || "";
      } while (pageToken);
      return byPath;
    }

    async function uploadFileToDrive(fullPath, entry, existingRemote, shaHex) {
      var prefix = opts.sharedPrefix || "/idbfs/ultrakill-web-shared";
      var relName = fullPath.indexOf(prefix) === 0 ? ("ultrakill-web-shared" + fullPath.slice(prefix.length)) : fullPath;
      var mtimeMs = entry.timestamp ? new Date(entry.timestamp).getTime() : Date.now();
      var metadata = {
        name: relName,
        appProperties: {
          ukPath: fullPath,
          clientMtimeMs: String(mtimeMs),
          mode: String(entry.mode || 33206),
          sha256: shaHex,
        },
      };
      var url;
      var method;
      if (existingRemote && existingRemote.id) {
        url = DRIVE_UPLOAD_API + "/" + encodeURIComponent(existingRemote.id) + "?uploadType=multipart&fields=id,name,modifiedTime,appProperties";
        method = "PATCH";
      } else {
        metadata.parents = ["appDataFolder"];
        url = DRIVE_UPLOAD_API + "?uploadType=multipart&fields=id,name,modifiedTime,appProperties";
        method = "POST";
      }
      var mp = encodeMultipartBody(metadata, entry.contents, "application/octet-stream");
      var resp = await driveFetch(url, {
        method: method,
        headers: { "Content-Type": mp.contentType },
        body: mp.body,
      });
      if (!resp.ok) {
        var errText = await resp.text().catch(function () { return ""; });
        throw new Error("Drive upload failed (" + resp.status + "): " + errText.slice(0, 140));
      }
      return resp.json();
    }

    async function downloadFileFromDrive(remoteFile) {
      var url = DRIVE_FILES_API + "/" + encodeURIComponent(remoteFile.id) + "?alt=media";
      var resp = await driveFetch(url, { method: "GET" });
      if (!resp.ok) {
        var errText = await resp.text().catch(function () { return ""; });
        throw new Error("Drive download failed (" + resp.status + "): " + errText.slice(0, 140));
      }
      return new Uint8Array(await resp.arrayBuffer());
    }

    async function deleteFileFromDrive(remoteFile) {
      var resp = await driveFetch(DRIVE_FILES_API + "/" + encodeURIComponent(remoteFile.id), {
        method: "DELETE",
      });
      if (!resp.ok && resp.status !== 404) {
        var errText = await resp.text().catch(function () { return ""; });
        throw new Error("Drive delete failed (" + resp.status + "): " + errText.slice(0, 140));
      }
    }

    async function connect() {
      if (!isSyncFeatureEnabled()) {
        throw new Error("Google Drive sync is disabled unless ENABLE_GOOGLE_DRIVE_SYNC or a custom sync link is configured.");
      }
      await probeServerAuth();
      var clientId = resolveClientId();
      if (!clientId) {
        throw new Error("Set GOOGLE_CLIENT_ID in Cloudflare env vars, assets/gdrive-sync.js, or Settings.");
      }
      if (serverConfig.hasServerAuth) {
        await requestCodeAndExchange();
      } else {
        await requestTokenInteractiveViaGis("consent");
      }
      settings.connected = true;
      saveSettings(settings);
      notify("connected");
      return syncNow({ reason: "connect" });
    }

    async function disconnect() {
      var tok = accessToken;
      setToken("", 0);
      settings.connected = false;
      settings.lastSummary = "";
      saveSettings(settings);
      saveLedger({ files: {}, deleted: {} });
      serverConfig.connected = false;
      if (tok && global.google && global.google.accounts && global.google.accounts.oauth2) {
        try { global.google.accounts.oauth2.revoke(tok, function () {}); } catch (_) {}
      }
      if (isSyncFeatureEnabled()) {
        try {
          await fetch(getAuthEndpoint(), {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action: "logout" }),
          });
        } catch (_) {}
      }
      notify("disconnected");
    }

    async function runSync(syncOpts) {
      if (!isSyncFeatureEnabled()) {
        throw new Error("Google Drive sync is disabled unless ENABLE_GOOGLE_DRIVE_SYNC or a custom sync link is configured.");
      }
      if (!settings.connected && !serverConfig.connected) {
        throw new Error("Google Drive is not connected.");
      }
      isSyncing = true;
      currentSyncInteractive = Boolean(syncOpts && syncOpts.interactive);
      notify("sync_start", syncOpts);

      try {
        var rawEntries = await opts.readSharedEntries();
        var ledger = loadLedger();
        var nextLedger = {
          files: Object.assign({}, ledger.files),
          deleted: Object.assign({}, ledger.deleted),
        };

        // Build snapshot map of regular files only (directories are reconstructed automatically)
        var localFiles = {};
        var keys = Object.keys(rawEntries || {});
        for (var i = 0; i < keys.length; i += 1) {
          var k = keys[i];
          var val = rawEntries[k];
          if (!val || val.mode === 16895 || !val.contents) continue;
          var bytes = val.contents instanceof Uint8Array ? val.contents : new Uint8Array(val.contents);
          var mtimeMs = val.timestamp ? new Date(val.timestamp).getTime() : 0;
          var sha = await sha256Hex(bytes);
          localFiles[k] = {
            mode: val.mode || 33206,
            timestamp: new Date(mtimeMs || Date.now()),
            mtimeMs: mtimeMs,
            contents: bytes,
            sha256: sha,
          };
          if (nextLedger.deleted[k] && mtimeMs > nextLedger.deleted[k]) {
            delete nextLedger.deleted[k];
          }
        }

        var remoteFiles = await listRemoteFiles();
        var allPaths = {};
        Object.keys(localFiles).forEach(function (p) { allPaths[p] = true; });
        Object.keys(remoteFiles).forEach(function (p) { allPaths[p] = true; });

        var isBepisPath = function (p) {
          return /\/Saves\/.*\.bepis$/i.test(p);
        };
        var getRemoteTimes = function (remote) {
          var rProps = (remote && remote.appProperties) || {};
          var driveMs = Date.parse((remote && remote.modifiedTime) || "") || 0;
          var clientMs = Number(rProps.clientMtimeMs) || 0;
          return {
            props: rProps,
            sha: rProps.sha256 || "",
            driveMs: driveMs,
            clientMs: clientMs,
            effectiveMs: Math.max(driveMs, clientMs),
          };
        };

        var uploaded = 0;
        var downloaded = 0;
        var deletedRemote = 0;
        var deletedLocal = 0;
        var unchanged = 0;
        var localWrites = [];
        var localDeletes = [];

        var pathList = Object.keys(allPaths).sort();
        var plan = [];
        var localHasBepis = false;
        var remoteHasBepis = false;
        var bepisConflicts = 0;
        var bepisUploads = 0;
        var bepisDownloads = 0;

        for (var pi = 0; pi < pathList.length; pi += 1) {
          var path = pathList[pi];
          var local = localFiles[path] || null;
          var remote = remoteFiles[path] || null;
          var prev = nextLedger.files[path] || null;
          var isBepis = isBepisPath(path);
          if (isBepis && local) localHasBepis = true;
          if (isBepis && remote) remoteHasBepis = true;

          if (local && remote) {
            var rt = getRemoteTimes(remote);
            if (rt.sha && rt.sha === local.sha256) {
              plan.push({ path: path, action: "unchanged", local: local, remote: remote, rt: rt });
              continue;
            }
            var localChangedSinceSync = !prev ||
              (local.sha256 !== prev.sha256) ||
              (local.mtimeMs > (prev.localMtimeMs || 0) + 1000);
            var remoteChangedSinceSync = !prev ||
              (rt.sha && rt.sha !== prev.sha256) ||
              (rt.driveMs > (prev.driveMtimeMs || 0) + 1000);

            if (!localChangedSinceSync && !remoteChangedSinceSync && prev) {
              plan.push({ path: path, action: "unchanged", local: local, remote: remote, rt: rt });
            } else if (localChangedSinceSync && !remoteChangedSinceSync) {
              if (isBepis) bepisUploads += 1;
              plan.push({ path: path, action: "upload", local: local, remote: remote, rt: rt });
            } else if (remoteChangedSinceSync && !localChangedSinceSync) {
              if (isBepis) bepisDownloads += 1;
              plan.push({ path: path, action: "download", local: local, remote: remote, rt: rt });
            } else {
              if (isBepis) bepisConflicts += 1;
              plan.push({ path: path, action: "conflict", local: local, remote: remote, rt: rt });
            }
          } else if (local && !remote) {
            if (isBepis) bepisUploads += 1;
            plan.push({ path: path, action: "upload_new", local: local, remote: null, rt: null });
          } else if (!local && remote) {
            var rtOnly = getRemoteTimes(remote);
            var wipedAt = nextLedger.deleted[path] || 0;
            if (wipedAt && rtOnly.driveMs <= wipedAt) {
              plan.push({ path: path, action: "delete_remote", local: null, remote: remote, rt: rtOnly });
            } else {
              if (isBepis) bepisDownloads += 1;
              plan.push({ path: path, action: "download_new", local: null, remote: remote, rt: rtOnly });
            }
          }
        }

        var hasSaveConflict = Boolean(
          typeof opts.resolveConflict === "function" &&
          localHasBepis &&
          remoteHasBepis &&
          (bepisConflicts > 0 || (bepisUploads > 0 && bepisDownloads > 0))
        );

        var prefetchedRemoteBytes = {};
        var resolution = "";

        if (hasSaveConflict) {
          notify("sync_conflict_loading");
          var remoteSnapshot = {};
          var localLatestMs = 0;
          var remoteLatestMs = 0;

          for (var si = 0; si < pathList.length; si += 1) {
            var sp = pathList[si];
            var lEntry = localFiles[sp] || null;
            var rEntry = remoteFiles[sp] || null;
            if (lEntry && (isBepisPath(sp) || !localHasBepis)) {
              if (lEntry.mtimeMs > localLatestMs) localLatestMs = lEntry.mtimeMs;
            }
            if (rEntry) {
              var rInfo = getRemoteTimes(rEntry);
              if (isBepisPath(sp) || !remoteHasBepis) {
                if (rInfo.effectiveMs > remoteLatestMs) remoteLatestMs = rInfo.effectiveMs;
              }
              var rBytes = null;
              if (lEntry && rInfo.sha && rInfo.sha === lEntry.sha256) {
                rBytes = lEntry.contents;
              } else {
                rBytes = await downloadFileFromDrive(rEntry);
              }
              prefetchedRemoteBytes[sp] = rBytes;
              remoteSnapshot[sp] = {
                mode: Number(rInfo.props.mode) || 33206,
                timestamp: new Date(rInfo.effectiveMs || Date.now()),
                mtimeMs: rInfo.effectiveMs,
                contents: rBytes,
                sha256: rInfo.sha || (await sha256Hex(rBytes)),
              };
            }
          }

          resolution = await opts.resolveConflict({
            localFiles: localFiles,
            remoteFiles: remoteSnapshot,
            localLatestMs: localLatestMs,
            remoteLatestMs: remoteLatestMs,
          });

          if (resolution !== "local" && resolution !== "cloud") {
            settings.lastSummary = "CONFLICT PENDING (CHOOSE SAVE)";
            saveSettings(settings);
            isSyncing = false;
            currentSyncInteractive = false;
            var cancelledResult = {
              cancelled: true,
              uploaded: 0,
              downloaded: 0,
              deletedRemote: 0,
              deletedLocal: 0,
              unchanged: 0,
              summary: settings.lastSummary,
            };
            notify("sync_conflict_cancelled", cancelledResult);
            return cancelledResult;
          }
        }

        if (resolution === "local") {
          for (var li = 0; li < plan.length; li += 1) {
            var itemL = plan[li];
            if (itemL.local && itemL.remote && itemL.action === "unchanged") {
              nextLedger.files[itemL.path] = {
                driveId: itemL.remote.id,
                sha256: itemL.local.sha256,
                localMtimeMs: itemL.local.mtimeMs,
                driveMtimeMs: itemL.rt.driveMs,
              };
              unchanged += 1;
            } else if (itemL.local) {
              delete nextLedger.deleted[itemL.path];
              var upLocalRes = await uploadFileToDrive(itemL.path, itemL.local, itemL.remote, itemL.local.sha256);
              nextLedger.files[itemL.path] = {
                driveId: upLocalRes.id,
                sha256: itemL.local.sha256,
                localMtimeMs: itemL.local.mtimeMs,
                driveMtimeMs: Date.parse(upLocalRes.modifiedTime || "") || Date.now(),
              };
              uploaded += 1;
            } else if (itemL.remote) {
              await deleteFileFromDrive(itemL.remote);
              delete nextLedger.files[itemL.path];
              deletedRemote += 1;
            }
          }
        } else if (resolution === "cloud") {
          for (var ci = 0; ci < plan.length; ci += 1) {
            var itemC = plan[ci];
            if (itemC.local && itemC.remote && itemC.action === "unchanged") {
              delete nextLedger.deleted[itemC.path];
              nextLedger.files[itemC.path] = {
                driveId: itemC.remote.id,
                sha256: itemC.local.sha256,
                localMtimeMs: itemC.local.mtimeMs,
                driveMtimeMs: itemC.rt.driveMs,
              };
              unchanged += 1;
            } else if (itemC.remote) {
              delete nextLedger.deleted[itemC.path];
              var cloudBytes = prefetchedRemoteBytes[itemC.path] || await downloadFileFromDrive(itemC.remote);
              var cloudSha = await sha256Hex(cloudBytes);
              var cloudTs = itemC.rt.effectiveMs || Date.now();
              localWrites.push({
                path: itemC.path,
                mode: Number(itemC.rt.props.mode) || 33206,
                timestamp: new Date(cloudTs),
                contents: cloudBytes,
              });
              nextLedger.files[itemC.path] = {
                driveId: itemC.remote.id,
                sha256: cloudSha,
                localMtimeMs: cloudTs,
                driveMtimeMs: itemC.rt.driveMs,
              };
              downloaded += 1;
            } else if (itemC.local) {
              localDeletes.push(itemC.path);
              delete nextLedger.files[itemC.path];
              nextLedger.deleted[itemC.path] = Date.now();
              deletedLocal += 1;
            }
          }
        } else {
          for (var ai = 0; ai < plan.length; ai += 1) {
            var item = plan[ai];
            if (item.action === "unchanged") {
              if (item.rt && item.rt.sha) {
                nextLedger.files[item.path] = {
                  driveId: item.remote.id,
                  sha256: item.local.sha256,
                  localMtimeMs: item.local.mtimeMs,
                  driveMtimeMs: item.rt.driveMs,
                };
              }
              unchanged += 1;
            } else if (
              item.action === "upload" ||
              item.action === "upload_new" ||
              (item.action === "conflict" && item.local.mtimeMs >= item.rt.driveMs)
            ) {
              var upRes = await uploadFileToDrive(item.path, item.local, item.remote, item.local.sha256);
              nextLedger.files[item.path] = {
                driveId: upRes.id,
                sha256: item.local.sha256,
                localMtimeMs: item.local.mtimeMs,
                driveMtimeMs: Date.parse(upRes.modifiedTime || "") || Date.now(),
              };
              uploaded += 1;
            } else if (item.action === "delete_remote") {
              await deleteFileFromDrive(item.remote);
              delete nextLedger.files[item.path];
              deletedRemote += 1;
            } else {
              delete nextLedger.deleted[item.path];
              var dlBytes = await downloadFileFromDrive(item.remote);
              var dlSha = await sha256Hex(dlBytes);
              var appliedTs = item.rt.effectiveMs || Date.now();
              localWrites.push({
                path: item.path,
                mode: Number(item.rt.props.mode) || 33206,
                timestamp: new Date(appliedTs),
                contents: dlBytes,
              });
              nextLedger.files[item.path] = {
                driveId: item.remote.id,
                sha256: dlSha,
                localMtimeMs: appliedTs,
                driveMtimeMs: item.rt.driveMs,
              };
              downloaded += 1;
            }
          }
        }

        if (localDeletes.length > 0 && typeof opts.deleteLocalPaths === "function") {
          await opts.deleteLocalPaths(localDeletes);
        }
        if (localWrites.length > 0) {
          await opts.applyRemoteWrites(localWrites);
        }

        saveLedger(nextLedger);
        settings.lastSyncAt = Date.now();
        if (uploaded === 0 && downloaded === 0 && deletedRemote === 0 && deletedLocal === 0) {
          settings.lastSummary = "UP TO DATE (" + unchanged + " FILES)";
        } else {
          var parts = [];
          if (downloaded > 0) parts.push(downloaded + " DOWN");
          if (uploaded > 0) parts.push(uploaded + " UP");
          if (deletedRemote > 0) parts.push(deletedRemote + " CLOUD REM");
          if (deletedLocal > 0) parts.push(deletedLocal + " LOCAL REM");
          settings.lastSummary = "SYNCED (" + parts.join(", ") + ")";
        }
        saveSettings(settings);

        if ((localWrites.length > 0 || localDeletes.length > 0) && typeof opts.onDataUpdated === "function") {
          await opts.onDataUpdated();
        }

        var result = {
          resolution: resolution || "auto",
          uploaded: uploaded,
          downloaded: downloaded,
          deletedRemote: deletedRemote,
          deletedLocal: deletedLocal,
          unchanged: unchanged,
          summary: settings.lastSummary,
        };
        isSyncing = false;
        currentSyncInteractive = false;
        notify("sync_done", result);
        return result;
      } catch (err) {
        isSyncing = false;
        currentSyncInteractive = false;
        if (err && (err.code === "no_refresh_token" || err.code === "invalid_grant" || err.code === "consent_required" || err.code === "interaction_required")) {
          setToken("", 0);
          err = new Error("Google Drive session expired — click Connect Google Drive to re-authorize.");
          err.needsReconnect = true;
        }
        notify("sync_error", { error: err, silent: Boolean(err && err.code === "needs_user_click") });
        throw err;
      }
    }

    function syncNow(syncOpts) {
      if (activeSyncPromise) {
        return activeSyncPromise;
      }
      activeSyncPromise = runSync(syncOpts || {}).finally(function () {
        isSyncing = false;
        currentSyncInteractive = false;
        activeSyncPromise = null;
      });
      return activeSyncPromise;
    }

    function scheduleAutoSync(delayMs) {
      if (!isSyncFeatureEnabled() || !settings.autoSync || (!settings.connected && !serverConfig.connected)) {
        return;
      }
      if (autoSyncTimer) {
        clearTimeout(autoSyncTimer);
      }
      autoSyncTimer = setTimeout(function () {
        autoSyncTimer = null;
        syncNow({ reason: "auto" }).catch(function () {});
      }, delayMs || 1500);
    }

    function recordLocalWipe(wipedPaths) {
      var ledger = loadLedger();
      var now = Date.now();
      (wipedPaths || []).forEach(function (p) {
        delete ledger.files[p];
        ledger.deleted[p] = now;
      });
      saveLedger(ledger);
    }

    function setAutoSync(enabled) {
      settings.autoSync = Boolean(enabled);
      saveSettings(settings);
      notify("settings");
    }

    function getPublicState() {
      var enabled = isSyncFeatureEnabled();
      var clientId = resolveClientId();
      return {
        enabled: enabled,
        syncLink: resolveCustomSyncLink(),
        clientIdConfigured: Boolean(clientId),
        clientId: clientId,
        hasServerAuth: serverConfig.hasServerAuth,
        hasRefreshCookie: Boolean(serverConfig.connected),
        hasSessionToken: Boolean(accessToken && Date.now() < (tokenExpiresAt - TOKEN_REFRESH_SKEW_MS)),
        connected: Boolean(settings.connected || serverConfig.connected),
        syncing: isSyncing,
        autoSync: settings.autoSync,
        lastSyncAt: settings.lastSyncAt,
        lastSummary: settings.lastSummary,
      };
    }

    async function init() {
      if (!isSyncFeatureEnabled()) {
        notify("init");
        return getPublicState();
      }
      await probeServerAuth();
      notify("init");
      if ((settings.connected || serverConfig.connected) && settings.autoSync && resolveClientId()) {
        syncNow({ reason: "startup" }).catch(function () {});
      }
      document.addEventListener("visibilitychange", function () {
        if (!isSyncFeatureEnabled()) {
          return;
        }
        if (document.visibilityState === "visible" && settings.autoSync && (settings.connected || serverConfig.connected)) {
          // Silently refresh if nearing 1-hour expiry and sync newer remote changes
          if (!accessToken || Date.now() >= (tokenExpiresAt - TOKEN_REFRESH_SKEW_MS)) {
            syncNow({ reason: "resume" }).catch(function () {});
          }
        }
      });
      return getPublicState();
    }

    return {
      init: init,
      connect: connect,
      disconnect: disconnect,
      syncNow: syncNow,
      scheduleAutoSync: scheduleAutoSync,
      recordLocalWipe: recordLocalWipe,
      setAutoSync: setAutoSync,
      setClientIdOverride: setClientIdOverride,
      setSyncLinkOverride: setSyncLinkOverride,
      getState: getPublicState,
    };
  }

  global.UltrakillDriveSync = {
    createController: createDriveSyncController,
  };
})(window);
