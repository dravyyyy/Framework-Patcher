// Cloudflare Pages Function: /api/github-workflow
// Handles chunked uploads, paginated GitHub Release staging ('smali-staging-v1'),
// workflow_dispatch with prev_run_id tracking, status polling, 302 artifact download
// redirects, chunked staged downloads, and automatic stale-asset cleanup.

const GH_API = 'https://api.github.com';
const GH_UPLOADS = 'https://uploads.github.com';
const RELEASE_TAG = 'smali-staging-v1';
const STALE_ASSET_MS = 45 * 60 * 1000; // 45 minutes

const BASE_HEADERS = {
  // No Access-Control-Allow-Origin: the Studio UI is served from the same Pages origin,
  // so cross-origin pages must not be able to drive this token-backed endpoint.
  'Vary': 'Origin',
  'Cache-Control': 'no-store, no-cache, must-revalidate'
};

function jsonResponse(status, payload, extraHeaders = {}) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      ...BASE_HEADERS,
      'Content-Type': 'application/json; charset=utf-8',
      ...extraHeaders
    }
  });
}

async function fetchWithTimeout(url, options = {}, timeoutMs = 45000) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    return await fetch(url, { ...options, signal: ctrl.signal });
  } catch (err) {
    if (err && err.name === 'AbortError') {
      throw new Error(`Upstream request timed out after ${Math.round(timeoutMs / 1000)}s`);
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

function ghHeaders(token, extra = {}) {
  return {
    'Authorization': `Bearer ${token}`,
    'Accept': 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28',
    'User-Agent': 'Framework-Patcher-Cloudflare',
    ...extra
  };
}

function getConfig(env) {
  const e = env || {};
  return {
    owner: String(e.GITHUB_OWNER || 'dravyyyy').trim(),
    repo: String(e.GITHUB_REPO || 'Framework-Patcher').trim(),
    workflow: String(e.GITHUB_WORKFLOW || 'patch-framework.yml').trim(),
    ref: String(e.GITHUB_REF || 'main').trim(),
    token: String(e.GITHUB_TOKEN || '').trim()
  };
}

function normalizeUrl(rawUrl) {
  let u = String(rawUrl || '').trim();
  if (u.includes('pixeldrain.com/u/')) {
    u = u.replace('/u/', '/api/file/');
  }
  if (u.includes('github.com/') && u.includes('/blob/')) {
    u = u.replace('github.com/', 'raw.githubusercontent.com/').replace('/blob/', '/');
  }
  return u;
}

async function parseJsonBody(request) {
  try {
    const txt = await request.text();
    return txt ? JSON.parse(txt) : {};
  } catch (_) {
    return {};
  }
}

async function readBinaryBody(request) {
  const ab = await request.arrayBuffer();
  return new Uint8Array(ab);
}

async function getOrCreateStagingRelease(cfg) {
  const relUrl = `${GH_API}/repos/${cfg.owner}/${cfg.repo}/releases/tags/${encodeURIComponent(RELEASE_TAG)}`;
  const r = await fetchWithTimeout(relUrl, { headers: ghHeaders(cfg.token) });
  if (r.ok) {
    return await r.json();
  }
  if (r.status === 404) {
    const createRes = await fetchWithTimeout(`${GH_API}/repos/${cfg.owner}/${cfg.repo}/releases`, {
      method: 'POST',
      headers: ghHeaders(cfg.token, { 'Content-Type': 'application/json' }),
      body: JSON.stringify({
        tag_name: RELEASE_TAG,
        target_commitish: cfg.ref,
        name: 'Smali Staging (Temporary)',
        body: 'Automated temporary staging release for framework.jar Smali injection.',
        draft: false,
        prerelease: true
      })
    });
    if (createRes.ok) {
      return await createRes.json();
    }
    const cErr = await createRes.text();
    throw new Error(`Cannot create staging release (${createRes.status}): ${cErr.slice(0, 220)}. Ensure GITHUB_TOKEN has Contents: Read & write.`);
  }
  const errTxt = await r.text();
  throw new Error(`Staging release lookup failed (${r.status}): ${errTxt.slice(0, 220)}`);
}

// Paginate /releases/{id}/assets (GitHub truncates rel.assets at 30 items on tag lookup)
async function listAllReleaseAssets(cfg, releaseId) {
  const all = [];
  for (let page = 1; page <= 10; page++) {
    const url = `${GH_API}/repos/${cfg.owner}/${cfg.repo}/releases/${releaseId}/assets?per_page=100&page=${page}`;
    const r = await fetchWithTimeout(url, { headers: ghHeaders(cfg.token) });
    if (!r.ok) {
      const txt = await r.text();
      throw new Error(`Release assets list failed (${r.status}): ${txt.slice(0, 200)}`);
    }
    const batch = await r.json();
    if (!Array.isArray(batch) || batch.length === 0) break;
    all.push(...batch);
    if (batch.length < 100) break;
  }
  return all;
}

async function deleteAssetById(cfg, assetId) {
  await fetchWithTimeout(`${GH_API}/repos/${cfg.owner}/${cfg.repo}/releases/assets/${assetId}`, {
    method: 'DELETE',
    headers: ghHeaders(cfg.token)
  }).catch(() => {});
}

async function deleteExistingAssetByName(cfg, assets, assetName) {
  for (const a of assets) {
    if (a && a.name === assetName && a.id) {
      await deleteAssetById(cfg, a.id);
    }
  }
}

async function pruneStaleStagingAssets(cfg, assets) {
  const cutoff = Date.now() - STALE_ASSET_MS;
  const stale = assets.filter(a => {
    if (!a || !a.id || typeof a.name !== 'string') return false;
    if (!/^(in|out)_(fw|settings|svc|miui)_/.test(a.name)) return false;
    const ts = new Date(a.updated_at || a.created_at || 0).getTime();
    return ts > 0 && ts < cutoff;
  });
  const batch = stale.slice(0, 12);
  for (let i = 0; i < batch.length; i += 6) {
    await Promise.all(batch.slice(i, i + 6).map(a => deleteAssetById(cfg, a.id)));
  }
}

async function uploadBufferToReleaseAsset(cfg, releaseId, assetName, bytes, contentType = 'application/octet-stream') {
  const uploadBase = `${GH_UPLOADS}/repos/${cfg.owner}/${cfg.repo}/releases/${releaseId}/assets?name=${encodeURIComponent(assetName)}`;
  const upRes = await fetchWithTimeout(uploadBase, {
    method: 'POST',
    headers: {
      'Authorization': `Bearer ${cfg.token}`,
      'Accept': 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
      'User-Agent': 'Framework-Patcher-Cloudflare',
      'Content-Type': contentType,
      'Content-Length': String(bytes.byteLength)
    },
    body: bytes
  }, 90000);
  if (!upRes.ok) {
    const errTxt = await upRes.text();
    throw new Error(`GitHub asset upload failed (${upRes.status}): ${errTxt.slice(0, 240)}`);
  }
  return await upRes.json();
}

// Fetch release asset safely without leaking Authorization header across cross-domain redirect
async function fetchReleaseAssetBytes(cfg, assetId) {
  const metaRes = await fetchWithTimeout(
    `${GH_API}/repos/${cfg.owner}/${cfg.repo}/releases/assets/${assetId}`,
    {
      headers: {
        'Authorization': `Bearer ${cfg.token}`,
        'Accept': 'application/octet-stream',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'Framework-Patcher-Cloudflare'
      },
      redirect: 'manual'
    }
  );

  if (metaRes.status >= 300 && metaRes.status < 400) {
    const loc = metaRes.headers.get('location');
    if (!loc) {
      throw new Error(`Release asset redirect (${metaRes.status}) missing Location header.`);
    }
    const dlRes = await fetchWithTimeout(loc, {
      headers: { 'User-Agent': 'Framework-Patcher-Cloudflare' },
      redirect: 'follow'
    }, 90000);
    if (!dlRes.ok) {
      const txt = await dlRes.text();
      throw new Error(`Release asset blob fetch failed (${dlRes.status}): ${txt.slice(0, 200)}`);
    }
    return new Uint8Array(await dlRes.arrayBuffer());
  }

  if (!metaRes.ok) {
    const txt = await metaRes.text();
    throw new Error(`Release asset fetch failed (${metaRes.status}): ${txt.slice(0, 200)}`);
  }
  return new Uint8Array(await metaRes.arrayBuffer());
}

export async function onRequest(context) {
  const { request, env } = context;
  const method = request.method.toUpperCase();

  if (method === 'OPTIONS') {
    return new Response(null, { status: 204, headers: BASE_HEADERS });
  }

  const cfg = getConfig(env);
  if (!cfg.token) {
    return jsonResponse(500, {
      ok: false,
      configured: false,
      repo: `${cfg.owner}/${cfg.repo}`,
      error: 'GITHUB_TOKEN is not set in Cloudflare Pages Environment Variables.'
    });
  }

  const url = new URL(request.url);
  const query = url.searchParams;

  // Reject cross-site state-changing requests (CSRF / drive-by abuse of the GitHub token).
  if (method === 'POST') {
    const origin = request.headers.get('Origin');
    if (origin && origin !== url.origin) {
      return jsonResponse(403, { ok: false, error: 'Cross-origin requests are not allowed.' });
    }
  }

  try {
    if (method === 'GET') {
      const action = String(query.get('action') || 'health');

      // 1. Health check: confirm token & workflow file exist
      if (action === 'health') {
        const r = await fetchWithTimeout(
          `${GH_API}/repos/${cfg.owner}/${cfg.repo}/actions/workflows/${encodeURIComponent(cfg.workflow)}`,
          { headers: ghHeaders(cfg.token) }
        );
        if (!r.ok) {
          const txt = await r.text();
          return jsonResponse(r.status, {
            ok: false,
            configured: true,
            repo: `${cfg.owner}/${cfg.repo}`,
            workflow: cfg.workflow,
            error: `GitHub API ${r.status}: ${txt.slice(0, 200)}`
          });
        }
        const wf = await r.json();
        return jsonResponse(200, {
          ok: true,
          configured: true,
          repo: `${cfg.owner}/${cfg.repo}`,
          workflow: cfg.workflow,
          workflow_name: wf.name || cfg.workflow,
          state: wf.state || 'active',
          actions_url: `https://github.com/${cfg.owner}/${cfg.repo}/actions`
        });
      }

      // 2. Poll workflow_dispatch run status & artifact info (direct run_id fast-path)
      if (action === 'status') {
        const directRunId = Number(query.get('run_id') || 0);
        const isStagedRun = String(query.get('staged') || '') === '1';
        const prevRunId = Number(query.get('prev_run_id') || 0);
        const since = Number(query.get('since') || 0);
        let run = null;

        if (directRunId > 0) {
          const r = await fetchWithTimeout(
            `${GH_API}/repos/${cfg.owner}/${cfg.repo}/actions/runs/${directRunId}`,
            { headers: ghHeaders(cfg.token) }
          );
          if (!r.ok) {
            const txt = await r.text();
            return jsonResponse(r.status, { ok: false, error: `GitHub API ${r.status}: ${txt.slice(0, 200)}` });
          }
          run = await r.json();
        } else {
          const r = await fetchWithTimeout(
            `${GH_API}/repos/${cfg.owner}/${cfg.repo}/actions/workflows/${encodeURIComponent(cfg.workflow)}/runs?event=workflow_dispatch&per_page=10`,
            { headers: ghHeaders(cfg.token) }
          );
          if (!r.ok) {
            const txt = await r.text();
            return jsonResponse(r.status, { ok: false, error: `GitHub API ${r.status}: ${txt.slice(0, 200)}` });
          }
          const data = await r.json();
          const runs = Array.isArray(data.workflow_runs) ? data.workflow_runs : [];
          if (prevRunId > 0) {
            const newer = runs.filter(x => Number(x.id) > prevRunId).sort((a, b) => Number(a.id) - Number(b.id));
            run = newer[0] || null;
          } else if (since > 0) {
            run = runs.find(x => new Date(x.created_at).getTime() >= since - 12000) || null;
          } else {
            run = runs[0] || null;
          }
        }

        if (!run) {
          return jsonResponse(200, {
            ok: true,
            found: false,
            status: 'queued',
            actions_url: `https://github.com/${cfg.owner}/${cfg.repo}/actions`
          });
        }

        const releasesUrl = `https://github.com/${cfg.owner}/${cfg.repo}/releases`;
        let releaseUrl = '';
        let releaseTag = '';
        let releaseTitle = '';
        if (run.status === 'completed' && run.conclusion === 'success') {
          try {
            const relsRes = await fetchWithTimeout(
              `${GH_API}/repos/${cfg.owner}/${cfg.repo}/releases?per_page=15`,
              { headers: ghHeaders(cfg.token) }
            );
            if (relsRes.ok) {
              const rels = await relsRes.json();
              const match = (Array.isArray(rels) ? rels : []).find(
                r => r && typeof r.tag_name === 'string' && (r.tag_name.endsWith(`-${run.id}`) || r.tag_name === `run-${run.id}`)
              );
              if (match) {
                releaseUrl = match.html_url || '';
                releaseTag = match.tag_name || '';
                releaseTitle = match.name || '';
              }
            }
          } catch (_) {}
        }

        return jsonResponse(200, {
          ok: true,
          found: true,
          run_id: run.id,
          status: run.status,
          conclusion: run.conclusion,
          html_url: run.html_url,
          releases_url: releasesUrl,
          release_url: releaseUrl || releasesUrl,
          release_tag: releaseTag,
          release_title: releaseTitle,
          created_at: run.created_at
        });
      }

      // 3. Download GitHub Actions artifact ZIP via 302 redirect
      if (action === 'download') {
        const artifactId = String(query.get('artifact_id') || '').replace(/[^0-9]/g, '');
        if (!artifactId) {
          return jsonResponse(400, { ok: false, error: 'Missing artifact_id' });
        }
        const r = await fetchWithTimeout(
          `${GH_API}/repos/${cfg.owner}/${cfg.repo}/actions/artifacts/${artifactId}/zip`,
          { headers: ghHeaders(cfg.token), redirect: 'manual' }
        );
        if (r.status >= 300 && r.status < 400) {
          const loc = r.headers.get('location');
          if (loc) {
            return new Response(null, {
              status: 302,
              headers: { ...BASE_HEADERS, 'Location': loc }
            });
          }
        }
        if (!r.ok) {
          const txt = await r.text();
          return jsonResponse(r.status || 502, { ok: false, error: `Artifact download failed (${r.status}): ${txt.slice(0, 200)}` });
        }
        const bytes = new Uint8Array(await r.arrayBuffer());
        return new Response(bytes, {
          status: 200,
          headers: {
            ...BASE_HEADERS,
            'Content-Type': 'application/zip',
            'Content-Disposition': `attachment; filename="patched-framework-${artifactId}.zip"`,
            'Content-Length': String(bytes.byteLength)
          }
        });
      }

      // 4. Staged asset metadata (paginated) & chunked download
      if (action === 'staged-meta') {
        const assetName = String(query.get('asset') || '').replace(/[^a-zA-Z0-9._-]/g, '');
        if (!assetName) {
          return jsonResponse(400, { ok: false, error: 'Missing asset name' });
        }
        const rel = await getOrCreateStagingRelease(cfg);
        const assets = await listAllReleaseAssets(cfg, rel.id);
        const parts = assets
          .filter(a => a && typeof a.name === 'string' && a.name.startsWith(`${assetName}.part`))
          .sort((a, b) => a.name.localeCompare(b.name));
        if (parts.length > 0) {
          return jsonResponse(200, {
            ok: true,
            release_id: rel.id,
            chunked: true,
            part_count: parts.length,
            part_names: parts.map(p => p.name),
            part_ids: parts.map(p => p.id),
            total_size: parts.reduce((acc, p) => acc + (p.size || 0), 0)
          });
        }
        const single = assets.find(a => a && a.name === assetName);
        if (!single) {
          return jsonResponse(404, { ok: false, error: `Staged asset '${assetName}' not found on release '${RELEASE_TAG}'.` });
        }
        return jsonResponse(200, {
          ok: true,
          release_id: rel.id,
          chunked: false,
          part_count: 1,
          part_names: [single.name],
          part_ids: [single.id],
          total_size: single.size || 0
        });
      }

      if (action === 'staged-download') {
        const assetIdParam = String(query.get('asset_id') || '').replace(/[^0-9]/g, '');
        const assetName = String(query.get('asset') || '').replace(/[^a-zA-Z0-9._-]/g, '');
        let targetId = assetIdParam ? Number(assetIdParam) : 0;
        if (!targetId) {
          if (!assetName) {
            return jsonResponse(400, { ok: false, error: 'Missing asset name or asset_id' });
          }
          const rel = await getOrCreateStagingRelease(cfg);
          const assets = await listAllReleaseAssets(cfg, rel.id);
          const asset = assets.find(a => a && a.name === assetName);
          if (!asset || !asset.id) {
            return jsonResponse(404, { ok: false, error: `Staged asset '${assetName}' not found on release '${RELEASE_TAG}'.` });
          }
          targetId = asset.id;
        }
        const bytes = await fetchReleaseAssetBytes(cfg, targetId);
        const dlName = (assetName || `asset_${targetId}.bin`).replace(/^out_/, '');
        return new Response(bytes, {
          status: 200,
          headers: {
            ...BASE_HEADERS,
            'Content-Type': 'application/octet-stream',
            'Content-Disposition': `attachment; filename="${dlName}"`,
            'Content-Length': String(bytes.byteLength)
          }
        });
      }

      return jsonResponse(400, { ok: false, error: `Unknown action: ${action}` });
    }

    if (method === 'POST') {
      const qAction = String(query.get('action') || '').trim();

      // A. Upload a chunk (~3.5 MB) to GitHub Release staging asset
      if (qAction === 'stage-chunk') {
        const rawAsset = String(query.get('asset') || 'in_framework.jar').replace(/[^a-zA-Z0-9._-]/g, '');
        const idx = Number(query.get('idx') || 0);
        const total = Number(query.get('total') || 1);
        if (!Number.isInteger(idx) || idx < 0 || idx > 9999 || !Number.isInteger(total) || total < 1 || total > 10000) {
          return jsonResponse(400, { ok: false, error: 'Invalid idx/total.' });
        }
        const isRetry = String(query.get('retry') || '') === '1';
        const passedRelId = Number(query.get('release_id') || 0);
        const partName = `${rawAsset}.part${String(idx).padStart(4, '0')}`;

        const chunkBytes = await readBinaryBody(request);
        if (!chunkBytes || chunkBytes.byteLength === 0) {
          return jsonResponse(400, { ok: false, error: 'Empty chunk payload.' });
        }
        if (chunkBytes.byteLength > 4 * 1024 * 1024) {
          return jsonResponse(413, { ok: false, error: 'Chunk exceeds 4 MB limit.' });
        }

        let releaseId = passedRelId;
        if (!releaseId || idx === 0 || isRetry) {
          const rel = await getOrCreateStagingRelease(cfg);
          releaseId = rel.id;
          if (idx === 0 || isRetry) {
            const assets = await listAllReleaseAssets(cfg, releaseId);
            if (idx === 0) {
              await pruneStaleStagingAssets(cfg, assets);
            }
            await deleteExistingAssetByName(cfg, assets, partName);
          }
        }

        const upJson = await uploadBufferToReleaseAsset(cfg, releaseId, partName, chunkBytes, 'application/octet-stream');

        return jsonResponse(200, {
          ok: true,
          release_id: releaseId,
          part_name: partName,
          idx,
          total,
          asset_id: upJson.id,
          size: chunkBytes.byteLength
        });
      }

      // B. Clean up temporary staged release assets
      if (qAction === 'stage-cleanup') {
        const body = await parseJsonBody(request);
        const assetsToDelete = Array.isArray(body.assets) ? body.assets : ['in_framework.jar', 'out_framework.jar'];
        const rel = await getOrCreateStagingRelease(cfg);
        const allAssets = await listAllReleaseAssets(cfg, rel.id);

        const toRemove = [];
        for (const rawName of assetsToDelete) {
          const clean = String(rawName || '').replace(/[^a-zA-Z0-9._-]/g, '');
          if (!clean) continue;
          for (const a of allAssets) {
            if (a && a.id && (a.name === clean || a.name.startsWith(`${clean}.part`))) {
              toRemove.push(a.id);
            }
          }
        }
        for (let i = 0; i < toRemove.length; i += 8) {
          await Promise.all(toRemove.slice(i, i + 8).map(id => deleteAssetById(cfg, id)));
        }
        return jsonResponse(200, { ok: true, cleaned: assetsToDelete, deleted_count: toRemove.length });
      }

      // C. Dispatch workflow_dispatch (recording prev_run_id first to eliminate race conditions)
      const body = await parseJsonBody(request);
      const cleanAsset = (s) => String(s || '').replace(/[^a-zA-Z0-9._-]/g, '');
      const cleanMeta = (s, maxLen) => String(s || '').replace(/[\r\n]+/g, ' ').trim().slice(0, maxLen);

      const stagedFiles = (body.staged_files && typeof body.staged_files === 'object') ? body.staged_files : null;
      const useStaged = !!body.staged || !!stagedFiles;
      const stagedChunked = body.chunked !== false;
      const toStagedUri = (asset) => {
        const c = cleanAsset(asset);
        return c ? (stagedChunked ? `gh-release-parts://${c}` : `gh-release://${c}`) : '';
      };

      let frameworkUrl = '';
      let servicesUrl = '';
      let miuiServicesUrl = '';
      let settingsApkUrl = '';

      if (stagedFiles) {
        frameworkUrl = toStagedUri(stagedFiles.framework);
        servicesUrl = toStagedUri(stagedFiles.services);
        miuiServicesUrl = toStagedUri(stagedFiles.miui_services);
        settingsApkUrl = toStagedUri(stagedFiles.settings);
      } else if (body.staged) {
        frameworkUrl = toStagedUri(body.staged_asset || 'in_framework.jar');
      } else {
        frameworkUrl = normalizeUrl(body.framework_url);
        servicesUrl = normalizeUrl(body.services_url);
        miuiServicesUrl = normalizeUrl(body.miui_services_url);
        settingsApkUrl = normalizeUrl(body.settings_apk_url);
      }

      const providedUrls = [frameworkUrl, servicesUrl, miuiServicesUrl, settingsApkUrl].filter(Boolean);
      if (providedUrls.length === 0) {
        return jsonResponse(400, { ok: false, error: 'At least one ROM file (staged or https:// URL) is required.' });
      }
      if (!useStaged && providedUrls.some(u => !/^https:\/\//i.test(u))) {
        return jsonResponse(400, { ok: false, error: 'All direct download URLs must start with https://.' });
      }

      const validKits = new Set([
        'none', 'gphotos', '120fps', 'gphotos_120fps', 'root_hide',
        'gphotos+root_hide', '120fps+root_hide', 'gphotos_120fps+root_hide',
        'suslabs_framework', 'ffp_pif', 'ffp_pif+root_hide', 'ffp_pif+gphotos',
        'ffp_pif+120fps', 'ffp_pif+gphotos_120fps', 'ffp_pif+gphotos+root_hide',
        'ffp_pif+120fps+root_hide', 'ffp_pif+gphotos_120fps+root_hide',
        'ffp_settings', 'suslabs_settings+ffp', 'suslabs_settings',
        'suslabs_services', 'suslabs_miui_services'
      ]);
      const kit = validKits.has(String(body.kit || '').trim()) ? String(body.kit).trim() : 'gphotos_120fps';
      const apiLevel = String(body.api_level || '37').replace(/[^0-9]/g, '') || '37';
      const deviceName = cleanMeta(body.device_name, 80);
      const deviceCodename = cleanMeta(body.device_codename, 40);
      const romVersion = cleanMeta(body.rom_version, 80);
      const releaseNotes = cleanMeta(body.release_notes, 240);
      const appliedPatches = cleanMeta(body.applied_patches, 300);
      const patchSuslabsServers = body.patch_suslabs_servers ? 'true' : 'false';
      const enableCnNotif = body.enable_cn_notif ? 'true' : 'false';
      const validSettingsModes = new Set(['auto', 'none', 'suslabs', 'ffp', 'both']);
      const patchSettingsMode = validSettingsModes.has(String(body.patch_settings_mode || 'auto').trim())
        ? String(body.patch_settings_mode || 'auto').trim()
        : 'auto';

      if (!deviceName || !deviceCodename || !romVersion) {
        return jsonResponse(400, { ok: false, error: 'Device Name, Codename, and ROM Version are required.' });
      }

      let prevRunId = 0;
      try {
        const lr = await fetchWithTimeout(
          `${GH_API}/repos/${cfg.owner}/${cfg.repo}/actions/workflows/${encodeURIComponent(cfg.workflow)}/runs?event=workflow_dispatch&per_page=1`,
          { headers: ghHeaders(cfg.token) }
        );
        if (lr.ok) {
          const ld = await lr.json();
          if (ld && Array.isArray(ld.workflow_runs) && ld.workflow_runs[0] && ld.workflow_runs[0].id) {
            prevRunId = Number(ld.workflow_runs[0].id) || 0;
          }
        }
      } catch (_) {}

      const ghRes = await fetchWithTimeout(
        `${GH_API}/repos/${cfg.owner}/${cfg.repo}/actions/workflows/${encodeURIComponent(cfg.workflow)}/dispatches`,
        {
          method: 'POST',
          headers: { ...ghHeaders(cfg.token), 'Content-Type': 'application/json' },
          body: JSON.stringify({
            ref: cfg.ref,
            inputs: {
              framework_url: frameworkUrl,
              services_url: servicesUrl,
              miui_services_url: miuiServicesUrl,
              settings_apk_url: settingsApkUrl,
              kit,
              api_level: apiLevel,
              patch_suslabs_servers: patchSuslabsServers,
              enable_cn_notif: enableCnNotif,
              patch_settings_mode: patchSettingsMode,
              device_name: deviceName,
              device_codename: deviceCodename,
              rom_version: romVersion,
              release_notes: releaseNotes,
              applied_patches: appliedPatches
            }
          })
        }
      );

      if (ghRes.status === 204) {
        return jsonResponse(200, {
          ok: true,
          triggered_at: Date.now(),
          prev_run_id: prevRunId,
          staged: useStaged,
          kit,
          api_level: apiLevel,
          actions_url: `https://github.com/${cfg.owner}/${cfg.repo}/actions`,
          releases_url: `https://github.com/${cfg.owner}/${cfg.repo}/releases`
        });
      }

      const errText = await ghRes.text();
      let hint = '';
      if (ghRes.status === 403) hint = ' (Verify GITHUB_TOKEN has Actions: Read & Write and Contents: Read & write permissions.)';
      else if (ghRes.status === 404) hint = ` (Verify ${cfg.owner}/${cfg.repo}/.github/workflows/${cfg.workflow} exists on branch '${cfg.ref}'.)`;
      return jsonResponse(ghRes.status, {
        ok: false,
        error: `GitHub dispatch failed (${ghRes.status}): ${errText.slice(0, 260)}${hint}`
      });
    }

    return jsonResponse(405, { ok: false, error: 'Method not allowed' });
  } catch (err) {
    return jsonResponse(500, { ok: false, error: err && err.message ? err.message : 'Internal server error' });
  }
}
