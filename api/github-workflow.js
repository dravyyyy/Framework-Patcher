// Vercel Serverless Function: /api/github-workflow
// Securely proxies GitHub Actions workflow_dispatch, status polling, artifact downloads,
// AND authenticated GitHub Release asset staging for large JARs (bypasses third-party hosts).

const GH_API = 'https://api.github.com';
const GH_UPLOADS = 'https://uploads.github.com';
const RELEASE_TAG = 'smali-staging-v1';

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
  return await new Promise((resolve) => {
    let raw = '';
    req.on('data', chunk => { raw += chunk; });
    req.on('end', () => {
      try { resolve(raw ? JSON.parse(raw) : {}); } catch (_) { resolve({}); }
    });
    req.on('error', () => resolve({}));
  });
}

async function getOrCreateStagingRelease(cfg) {
  const relUrl = `${GH_API}/repos/${cfg.owner}/${cfg.repo}/releases/tags/${encodeURIComponent(RELEASE_TAG)}`;
  let r = await fetch(relUrl, { headers: ghHeaders(cfg.token) });
  if (r.ok) {
    return await r.json();
  }
  if (r.status === 404) {
    const createRes = await fetch(`${GH_API}/repos/${cfg.owner}/${cfg.repo}/releases`, {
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

async function deleteExistingAssetByName(cfg, release, assetName) {
  const assets = Array.isArray(release.assets) ? release.assets : [];
  for (const a of assets) {
    if (a && a.name === assetName && a.id) {
      await fetch(`${GH_API}/repos/${cfg.owner}/${cfg.repo}/releases/assets/${a.id}`, {
        method: 'DELETE',
        headers: ghHeaders(cfg.token)
      }).catch(() => {});
    }
  }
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
        const r = await fetch(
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

      // 2. Poll latest workflow_dispatch run status & artifact info
      if (action === 'status') {
        const since = Number((req.query && req.query.since) || 0);
        const r = await fetch(
          `${GH_API}/repos/${cfg.owner}/${cfg.repo}/actions/workflows/${encodeURIComponent(cfg.workflow)}/runs?event=workflow_dispatch&per_page=5`,
          { headers: ghHeaders(cfg.token) }
        );
        if (!r.ok) {
          const txt = await r.text();
          return res.status(r.status).json({ ok: false, error: `GitHub API ${r.status}: ${txt.slice(0, 200)}` });
        }
        const data = await r.json();
        const runs = data.workflow_runs || [];
        let run = null;
        if (since > 0) {
          run = runs.find(x => new Date(x.created_at).getTime() >= since - 12000) || null;
        } else {
          run = runs[0] || null;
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
        if (run.status === 'completed' && run.conclusion === 'success') {
          const ar = await fetch(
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

      // 3. Download GitHub Actions artifact ZIP
      if (action === 'download') {
        const artifactId = String((req.query && req.query.artifact_id) || '').replace(/[^0-9]/g, '');
        if (!artifactId) {
          return res.status(400).json({ ok: false, error: 'Missing artifact_id' });
        }
        const r = await fetch(
          `${GH_API}/repos/${cfg.owner}/${cfg.repo}/actions/artifacts/${artifactId}/zip`,
          { headers: ghHeaders(cfg.token), redirect: 'follow' }
        );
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

      // 4. Download staged asset from private/public GitHub Release
      if (action === 'staged-download') {
        const assetName = String((req.query && req.query.asset) || '').replace(/[^a-zA-Z0-9._-]/g, '');
        if (!assetName) {
          return res.status(400).json({ ok: false, error: 'Missing asset name' });
        }
        const rel = await getOrCreateStagingRelease(cfg);
        const asset = (rel.assets || []).find(a => a && a.name === assetName);
        if (!asset || !asset.id) {
          return res.status(404).json({ ok: false, error: `Staged asset '${assetName}' not found on release '${RELEASE_TAG}'.` });
        }
        const dlRes = await fetch(
          `${GH_API}/repos/${cfg.owner}/${cfg.repo}/releases/assets/${asset.id}`,
          {
            headers: {
              'Authorization': `Bearer ${cfg.token}`,
              'Accept': 'application/octet-stream',
              'X-GitHub-Api-Version': '2022-11-28',
              'User-Agent': 'Framework-Patcher-Vercel'
            },
            redirect: 'follow'
          }
        );
        if (!dlRes.ok) {
          const txt = await dlRes.text();
          return res.status(dlRes.status || 502).json({ ok: false, error: `Staged asset download failed (${dlRes.status}): ${txt.slice(0, 200)}` });
        }
        const buf = Buffer.from(await dlRes.arrayBuffer());
        res.setHeader('Content-Type', 'application/java-archive');
        res.setHeader('Content-Disposition', `attachment; filename="${assetName.replace(/^out_/, '')}"`);
        res.setHeader('Content-Length', String(buf.length));
        return res.status(200).send(buf);
      }

      return res.status(400).json({ ok: false, error: `Unknown action: ${action}` });
    }

    if (req.method === 'POST') {
      const qAction = String((req.query && req.query.action) || '').trim();

      // A. Direct binary upload of framework.jar into GitHub Release staging asset
      if (qAction === 'stage-upload') {
        const rawAsset = String((req.query && req.query.asset) || 'in_framework.jar').replace(/[^a-zA-Z0-9._-]/g, '');
        const assetName = rawAsset || 'in_framework.jar';

        let binBuf = null;
        if (Buffer.isBuffer(req.body)) {
          binBuf = req.body;
        } else if (req.body && typeof req.body === 'object' && req.body.type === 'Buffer' && Array.isArray(req.body.data)) {
          binBuf = Buffer.from(req.body.data);
        } else {
          binBuf = await new Promise((resolve, reject) => {
            const chunks = [];
            req.on('data', c => chunks.push(Buffer.isBuffer(c) ? c : Buffer.from(c)));
            req.on('end', () => resolve(Buffer.concat(chunks)));
            req.on('error', reject);
          });
        }

        if (!binBuf || binBuf.length < 100 || binBuf[0] !== 0x50 || binBuf[1] !== 0x4B || binBuf[2] !== 0x03 || binBuf[3] !== 0x04) {
          return res.status(400).json({ ok: false, error: 'Uploaded payload is not a valid ZIP/JAR archive.' });
        }

        const rel = await getOrCreateStagingRelease(cfg);
        await deleteExistingAssetByName(cfg, rel, assetName);

        const uploadBase = `${GH_UPLOADS}/repos/${cfg.owner}/${cfg.repo}/releases/${rel.id}/assets?name=${encodeURIComponent(assetName)}`;
        const upRes = await fetch(uploadBase, {
          method: 'POST',
          headers: {
            'Authorization': `Bearer ${cfg.token}`,
            'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28',
            'User-Agent': 'Framework-Patcher-Vercel',
            'Content-Type': 'application/java-archive',
            'Content-Length': String(binBuf.length)
          },
          body: binBuf
        });

        if (!upRes.ok) {
          const errTxt = await upRes.text();
          return res.status(upRes.status).json({
            ok: false,
            error: `GitHub asset upload failed (${upRes.status}): ${errTxt.slice(0, 240)}`
          });
        }

        const upJson = await upRes.json();
        return res.status(200).json({
          ok: true,
          asset_name: assetName,
          asset_id: upJson.id,
          size: binBuf.length
        });
      }

      // B. Clean up temporary staged release assets after build completes
      if (qAction === 'stage-cleanup') {
        const body = await parseJsonBody(req);
        const assetsToDelete = Array.isArray(body.assets) ? body.assets : ['in_framework.jar', 'out_framework.jar'];
        const rel = await getOrCreateStagingRelease(cfg);
        for (const name of assetsToDelete) {
          await deleteExistingAssetByName(cfg, rel, String(name || ''));
        }
        return res.status(200).json({ ok: true, cleaned: assetsToDelete });
      }

      // C. Dispatch workflow_dispatch
      const body = await parseJsonBody(req);
      const useStaged = !!body.staged;
      const stagedAsset = String(body.staged_asset || 'in_framework.jar').replace(/[^a-zA-Z0-9._-]/g, '') || 'in_framework.jar';
      const frameworkUrl = useStaged ? `gh-release://${stagedAsset}` : normalizeUrl(body.framework_url);
      const kit = body.kit === 'gphotos_120fps' ? 'gphotos_120fps' : 'gphotos';
      const apiLevel = String(body.api_level || '37').replace(/[^0-9]/g, '') || '37';

      if (!frameworkUrl || (!useStaged && !/^https?:\/\//i.test(frameworkUrl))) {
        return res.status(400).json({ ok: false, error: 'A valid https:// direct download URL or staged asset is required.' });
      }

      const ghRes = await fetch(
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
          staged: useStaged,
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
