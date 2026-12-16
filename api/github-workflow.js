// Vercel Serverless Function: /api/github-workflow
// Handles chunked uploads (safely under Vercel's 4.5 MB body limit), paginated GitHub Release
// staging ('smali-staging-v1'), workflow_dispatch with prev_run_id tracking, status polling,
// 302 artifact download redirects, chunked staged downloads, and automatic stale-asset cleanup.

const GH_API = 'https://api.github.com';
const GH_UPLOADS = 'https://uploads.github.com';
const RELEASE_TAG = 'smali-staging-v1';
const STALE_ASSET_MS = 45 * 60 * 1000; // 45 minutes

async function fetchWithTimeout(url, options = {}, timeoutMs = 25000) {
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
    'User-Agent': 'Framework-Patcher-Vercel',
    ...extra
  };
}

function getConfig() {
  return {
    owner: (process.env.GITHUB_OWNER || 'dravyyyy').trim(),
    repo: (process.env.GITHUB_REPO || 'Framework-Patcher').trim(),
    workflow: (process.env.GITHUB_WORKFLOW || 'patch-framework.yml').trim(),
    ref: (process.env.GITHUB_REF || 'main').trim(),
    token: (process.env.GITHUB_TOKEN || '').trim()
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

async function parseJsonBody(req) {
  if (req.body && typeof req.body === 'object' && !Buffer.isBuffer(req.body)) {
    return req.body;
  }
  if (typeof req.body === 'string' && req.body.trim()) {
    try { return JSON.parse(req.body); } catch (_) { return {}; }
  }
  if (Buffer.isBuffer(req.body)) {
    try { return JSON.parse(req.body.toString('utf8')); } catch (_) { return {}; }
  }
  if (req.readableEnded) {
    return {};
  }
  return await new Promise((resolve) => {
    let raw = '';
    req.on('data', chunk => { raw += chunk; });
    req.on('end', () => {
      try { resolve(raw ? JSON.parse(raw) : {}); } catch (_) { resolve({}); }
    });
    req.on('error', () => resolve({}));
  });
}

async function readBinaryBody(req) {
  if (Buffer.isBuffer(req.body)) {
    return req.body;
  }
  if (typeof req.body === 'string') {
    return Buffer.from(req.body, 'binary');
  }
  if (req.body && typeof req.body === 'object' && req.body.type === 'Buffer' && Array.isArray(req.body.data)) {
    return Buffer.from(req.body.data);
  }
  if (req.readableEnded) {
    return Buffer.alloc(0);
  }
  return await new Promise((resolve, reject) => {
    const chunks = [];
    req.on('data', c => chunks.push(Buffer.isBuffer(c) ? c : Buffer.from(c)));
    req.on('end', () => resolve(Buffer.concat(chunks)));
    req.on('error', reject);
  });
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

// Paginate /releases/{id}/assets (GitHub truncates rel.assets at 30 items on tag lookup!)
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
  // Delete in small parallel batches to stay fast
  for (let i = 0; i < stale.length; i += 8) {
    await Promise.all(stale.slice(i, i + 8).map(a => deleteAssetById(cfg, a.id)));
  }
}

async function uploadBufferToReleaseAsset(cfg, releaseId, assetName, buf, contentType = 'application/octet-stream') {
  const uploadBase = `${GH_UPLOADS}/repos/${cfg.owner}/${cfg.repo}/releases/${releaseId}/assets?name=${encodeURIComponent(assetName)}`;
  const upRes = await fetchWithTimeout(uploadBase, {
    method: 'POST',
    headers: {
      'Authorization': `Bearer ${cfg.token}`,
      'Accept': 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
      'User-Agent': 'Framework-Patcher-Vercel',
      'Content-Type': contentType,
      'Content-Length': String(buf.length)
    },
    body: buf
  });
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
        'User-Agent': 'Framework-Patcher-Vercel'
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
      headers: { 'User-Agent': 'Framework-Patcher-Vercel' },
      redirect: 'follow'
    });
    if (!dlRes.ok) {
      const txt = await dlRes.text();
      throw new Error(`Release asset blob fetch failed (${dlRes.status}): ${txt.slice(0, 200)}`);
    }
    return Buffer.from(await dlRes.arrayBuffer());
  }

  if (!metaRes.ok) {
    const txt = await metaRes.text();
    throw new Error(`Release asset fetch failed (${metaRes.status}): ${txt.slice(0, 200)}`);
  }
  return Buffer.from(await metaRes.arrayBuffer());
}

module.exports = async (req, res) => {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
  res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');

  if (req.method === 'OPTIONS') {
    return res.status(204).end();
  }

  const cfg = getConfig();
  if (!cfg.token) {
    return res.status(500).json({
      ok: false,
      configured: false,
      repo: `${cfg.owner}/${cfg.repo}`,
      error: 'GITHUB_TOKEN is not set in Vercel Environment Variables.'
    });
  }

  try {
    if (req.method === 'GET') {
      const action = String((req.query && req.query.action) || 'health');

      // 1. Health check: confirm token & workflow file exist
      if (action === 'health') {
        const r = await fetchWithTimeout(
          `${GH_API}/repos/${cfg.owner}/${cfg.repo}/actions/workflows/${encodeURIComponent(cfg.workflow)}`,
          { headers: ghHeaders(cfg.token) }
        );
        if (!r.ok) {
          const txt = await r.text();
          return res.status(r.status).json({
            ok: false,
            configured: true,
            repo: `${cfg.owner}/${cfg.repo}`,
            workflow: cfg.workflow,
            error: `GitHub API ${r.status}: ${txt.slice(0, 200)}`
          });
        }
        const wf = await r.json();
        return res.status(200).json({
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
        const directRunId = Number((req.query && req.query.run_id) || 0);
        const isStagedRun = String((req.query && req.query.staged) || '') === '1';
        const prevRunId = Number((req.query && req.query.prev_run_id) || 0);
        const since = Number((req.query && req.query.since) || 0);
        let run = null;
        if (directRunId > 0) {
          const r = await fetchWithTimeout(
            `${GH_API}/repos/${cfg.owner}/${cfg.repo}/actions/runs/${directRunId}`,
            { headers: ghHeaders(cfg.token) }
          );
          if (!r.ok) {
            const txt = await r.text();
            return res.status(r.status).json({ ok: false, error: `GitHub API ${r.status}: ${txt.slice(0, 200)}` });
          }
          run = await r.json();
        } else {
          const r = await fetchWithTimeout(
            `${GH_API}/repos/${cfg.owner}/${cfg.repo}/actions/workflows/${encodeURIComponent(cfg.workflow)}/runs?event=workflow_dispatch&per_page=10`,
            { headers: ghHeaders(cfg.token) }
          );
          if (!r.ok) {
            const txt = await r.text();
            return res.status(r.status).json({ ok: false, error: `GitHub API ${r.status}: ${txt.slice(0, 200)}` });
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
          return res.status(200).json({
            ok: true,
            found: false,
            status: 'queued',
            actions_url: `https://github.com/${cfg.owner}/${cfg.repo}/actions`
          });
        }

        let artifact = null;
        if (!isStagedRun && run.status === 'completed' && run.conclusion === 'success') {
          try {
            const relRes = await fetchWithTimeout(
              `${GH_API}/repos/${cfg.owner}/${cfg.repo}/releases/tags/run-${run.id}`,
              { headers: ghHeaders(cfg.token) }
            );
            if (relRes.ok) {
              const relData = await relRes.json();
              const relAsset = (relData.assets || []).find(a => a && a.browser_download_url);
              if (relAsset) {
                artifact = {
                  id: relAsset.id,
                  name: relAsset.name,
                  size_in_bytes: relAsset.size,
                  download_url: relAsset.browser_download_url,
                  release_url: relData.html_url || ''
                };
              }
            }
          } catch (_) {}

          if (!artifact) {
            const ar = await fetchWithTimeout(
              `${GH_API}/repos/${cfg.owner}/${cfg.repo}/actions/runs/${run.id}/artifacts`,
              { headers: ghHeaders(cfg.token) }
            );
            if (ar.ok) {
              const ad = await ar.json();
              const valid = (ad.artifacts || []).find(a => !a.expired);
              if (valid) {
                artifact = {
                  id: valid.id,
                  name: valid.name,
                  size_in_bytes: valid.size_in_bytes,
                  download_url: `/api/github-workflow?action=download&artifact_id=${valid.id}`
                };
              }
            }
          }
        }

        return res.status(200).json({
          ok: true,
          found: true,
          run_id: run.id,
          status: run.status,
          conclusion: run.conclusion,
          html_url: run.html_url,
          created_at: run.created_at,
          artifact
        });
      }

      // 3. Download GitHub Actions artifact ZIP via 302 redirect (avoids Vercel 4.5 MB limit)
      if (action === 'download') {
        const artifactId = String((req.query && req.query.artifact_id) || '').replace(/[^0-9]/g, '');
        if (!artifactId) {
          return res.status(400).json({ ok: false, error: 'Missing artifact_id' });
        }
        const r = await fetchWithTimeout(
          `${GH_API}/repos/${cfg.owner}/${cfg.repo}/actions/artifacts/${artifactId}/zip`,
          { headers: ghHeaders(cfg.token), redirect: 'manual' }
        );
        if (r.status >= 300 && r.status < 400) {
          const loc = r.headers.get('location');
          if (loc) {
            res.setHeader('Location', loc);
            return res.status(302).end();
          }
        }
        if (!r.ok) {
          const txt = await r.text();
          return res.status(r.status || 502).json({ ok: false, error: `Artifact download failed (${r.status}): ${txt.slice(0, 200)}` });
        }
        const buf = Buffer.from(await r.arrayBuffer());
        res.setHeader('Content-Type', 'application/zip');
        res.setHeader('Content-Disposition', `attachment; filename="patched-framework-${artifactId}.zip"`);
        res.setHeader('Content-Length', String(buf.length));
        return res.status(200).send(buf);
      }

      // 4. Staged asset metadata (paginated) & chunked download
      if (action === 'staged-meta') {
        const assetName = String((req.query && req.query.asset) || '').replace(/[^a-zA-Z0-9._-]/g, '');
        if (!assetName) {
          return res.status(400).json({ ok: false, error: 'Missing asset name' });
        }
        const rel = await getOrCreateStagingRelease(cfg);
        const assets = await listAllReleaseAssets(cfg, rel.id);
        const parts = assets
          .filter(a => a && typeof a.name === 'string' && a.name.startsWith(`${assetName}.part`))
          .sort((a, b) => a.name.localeCompare(b.name));
        if (parts.length > 0) {
          return res.status(200).json({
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
          return res.status(404).json({ ok: false, error: `Staged asset '${assetName}' not found on release '${RELEASE_TAG}'.` });
        }
        return res.status(200).json({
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
        const assetIdParam = String((req.query && req.query.asset_id) || '').replace(/[^0-9]/g, '');
        const assetName = String((req.query && req.query.asset) || '').replace(/[^a-zA-Z0-9._-]/g, '');
        let targetId = assetIdParam ? Number(assetIdParam) : 0;
        if (!targetId) {
          if (!assetName) {
            return res.status(400).json({ ok: false, error: 'Missing asset name or asset_id' });
          }
          const rel = await getOrCreateStagingRelease(cfg);
          const assets = await listAllReleaseAssets(cfg, rel.id);
          const asset = assets.find(a => a && a.name === assetName);
          if (!asset || !asset.id) {
            return res.status(404).json({ ok: false, error: `Staged asset '${assetName}' not found on release '${RELEASE_TAG}'.` });
          }
          targetId = asset.id;
        }
        const buf = await fetchReleaseAssetBytes(cfg, targetId);
        const dlName = (assetName || `asset_${targetId}.bin`).replace(/^out_/, '');
        res.setHeader('Content-Type', 'application/octet-stream');
        res.setHeader('Content-Disposition', `attachment; filename="${dlName}"`);
        res.setHeader('Content-Length', String(buf.length));
        return res.status(200).send(buf);
      }

      return res.status(400).json({ ok: false, error: `Unknown action: ${action}` });
    }

    if (req.method === 'POST') {
      const qAction = String((req.query && req.query.action) || '').trim();

      // A. Upload a small chunk (~3.5 MB) to GitHub Release staging asset
      if (qAction === 'stage-chunk') {
        const rawAsset = String((req.query && req.query.asset) || 'in_framework.jar').replace(/[^a-zA-Z0-9._-]/g, '');
        const idx = Number((req.query && req.query.idx) || 0);
        const total = Number((req.query && req.query.total) || 1);
        const isRetry = String((req.query && req.query.retry) || '') === '1';
        const passedRelId = Number((req.query && req.query.release_id) || 0);
        const partName = `${rawAsset}.part${String(idx).padStart(4, '0')}`;

        const chunkBuf = await readBinaryBody(req);
        if (!chunkBuf || chunkBuf.length === 0) {
          return res.status(400).json({ ok: false, error: 'Empty chunk payload.' });
        }
        if (chunkBuf.length > 4 * 1024 * 1024) {
          return res.status(413).json({ ok: false, error: 'Chunk exceeds 4 MB limit.' });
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

        const upJson = await uploadBufferToReleaseAsset(cfg, releaseId, partName, chunkBuf, 'application/octet-stream');

        return res.status(200).json({
          ok: true,
          release_id: releaseId,
          part_name: partName,
          idx,
          total,
          asset_id: upJson.id,
          size: chunkBuf.length
        });
      }

      // B. Clean up temporary staged release assets (paginated, including any .partXXXX chunks)
      if (qAction === 'stage-cleanup') {
        const body = await parseJsonBody(req);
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
        return res.status(200).json({ ok: true, cleaned: assetsToDelete, deleted_count: toRemove.length });
      }

      // C. Dispatch workflow_dispatch (recording prev_run_id first to eliminate race conditions)
      const body = await parseJsonBody(req);
      const useStaged = !!body.staged;
      const stagedChunked = !!body.chunked;
      const stagedAsset = String(body.staged_asset || 'in_framework.jar').replace(/[^a-zA-Z0-9._-]/g, '') || 'in_framework.jar';
      const frameworkUrl = useStaged
        ? (stagedChunked ? `gh-release-parts://${stagedAsset}` : `gh-release://${stagedAsset}`)
        : normalizeUrl(body.framework_url);
      const validKits = new Set(['gphotos', 'gphotos_120fps', 'root_hide', 'gphotos+root_hide', 'gphotos_120fps+root_hide', 'suslabs_framework', 'ffp_pif', 'ffp_pif+root_hide', 'ffp_pif+gphotos_120fps', 'ffp_pif+gphotos_120fps+root_hide', 'ffp_settings', 'suslabs_settings+ffp', 'suslabs_settings', 'suslabs_services', 'suslabs_miui_services']);
      const kit = validKits.has(String(body.kit || '').trim()) ? String(body.kit).trim() : 'gphotos_120fps';
      const apiLevel = String(body.api_level || '37').replace(/[^0-9]/g, '') || '37';

      if (!frameworkUrl || (!useStaged && !/^https?:\/\//i.test(frameworkUrl))) {
        return res.status(400).json({ ok: false, error: 'A valid https:// direct download URL or staged asset is required.' });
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
              kit,
              api_level: apiLevel
            }
          })
        }
      );

      if (ghRes.status === 204) {
        return res.status(200).json({
          ok: true,
          triggered_at: Date.now(),
          prev_run_id: prevRunId,
          staged: useStaged,
          chunked: stagedChunked,
          staged_asset: stagedAsset,
          kit,
          api_level: apiLevel,
          actions_url: `https://github.com/${cfg.owner}/${cfg.repo}/actions`
        });
      }

      const errText = await ghRes.text();
      let hint = '';
      if (ghRes.status === 403) hint = ' (Verify GITHUB_TOKEN has Actions: Read & Write and Contents: Read & write permissions.)';
      else if (ghRes.status === 404) hint = ` (Verify ${cfg.owner}/${cfg.repo}/.github/workflows/${cfg.workflow} exists on branch '${cfg.ref}'.)`;
      return res.status(ghRes.status).json({
        ok: false,
        error: `GitHub dispatch failed (${ghRes.status}): ${errText.slice(0, 260)}${hint}`
      });
    }

    return res.status(405).json({ ok: false, error: 'Method not allowed' });
  } catch (err) {
    return res.status(500).json({ ok: false, error: err && err.message ? err.message : 'Internal server error' });
  }
};
