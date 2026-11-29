// Vercel Serverless Function: /api/github-workflow
// Securely proxies GitHub Actions workflow_dispatch, status polling, and artifact downloads
// so GITHUB_TOKEN stays strictly server-side on Vercel.

const GH_API = 'https://api.github.com';

function ghHeaders(token) {
  return {
    'Authorization': `Bearer ${token}`,
    'Accept': 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28',
    'User-Agent': 'CorePatch-Studio-Vercel'
  };
}

function getConfig() {
  return {
    owner: (process.env.GITHUB_OWNER || 'dravyyyy').trim(),
    repo: (process.env.GITHUB_REPO || 'Framework-patcher').trim(),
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
  if (u.includes('tmpfiles.org/') && !u.includes('tmpfiles.org/dl/')) {
    u = u.replace(/^http:\/\//i, 'https://').replace('tmpfiles.org/', 'tmpfiles.org/dl/');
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
          // Runs are returned newest-first; pick the most recent dispatch at or after our trigger window
          run = runs.find(x => new Date(x.created_at).getTime() >= since - 10000) || null;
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
              const tmpMatch = String(valid.name || '').match(/__tmp_(\d+)$/);
              const cleanName = tmpMatch ? valid.name.replace(/__tmp_\d+$/, '') : valid.name;
              artifact = {
                id: valid.id,
                name: cleanName,
                size_in_bytes: valid.size_in_bytes,
                download_url: `/api/github-workflow?action=download&artifact_id=${valid.id}`,
                direct_url: tmpMatch ? `https://tmpfiles.org/dl/${tmpMatch[1]}/framework.jar` : null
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

      // 3. Redirect directly to GitHub's signed short-lived artifact download URL
      if (action === 'download') {
        const artifactId = String((req.query && req.query.artifact_id) || '').replace(/[^0-9]/g, '');
        if (!artifactId) {
          return res.status(400).json({ ok: false, error: 'Missing artifact_id' });
        }
        const r = await fetch(
          `${GH_API}/repos/${cfg.owner}/${cfg.repo}/actions/artifacts/${artifactId}/zip`,
          { headers: ghHeaders(cfg.token), redirect: 'manual' }
        );
        const location = r.headers.get('location');
        if ((r.status === 301 || r.status === 302 || r.status === 307) && location) {
          res.setHeader('Location', location);
          return res.status(302).end();
        }
        const txt = await r.text();
        return res.status(r.status || 502).json({ ok: false, error: `Artifact download failed (${r.status}): ${txt.slice(0, 200)}` });
      }

      return res.status(400).json({ ok: false, error: `Unknown action: ${action}` });
    }

    if (req.method === 'POST') {
      const body = await parseJsonBody(req);
      const frameworkUrl = normalizeUrl(body.framework_url);
      const kit = body.kit === 'gphotos_120fps' ? 'gphotos_120fps' : 'gphotos';
      const apiLevel = String(body.api_level || '37').replace(/[^0-9]/g, '') || '37';

      if (!frameworkUrl || !/^https?:\/\//i.test(frameworkUrl)) {
        return res.status(400).json({ ok: false, error: 'A valid https:// direct download URL for framework.jar is required.' });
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
          kit,
          api_level: apiLevel,
          actions_url: `https://github.com/${cfg.owner}/${cfg.repo}/actions`
        });
      }

      const errText = await ghRes.text();
      let hint = '';
      if (ghRes.status === 403) hint = ' (Verify GITHUB_TOKEN has Actions: Read & Write permission for this repo.)';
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
