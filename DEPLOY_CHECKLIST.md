# Owner Deployment Checklist — `privacy.rippaxlabs.com`

Zero secrets or API tokens are stored in this repository. After reviewing and merging the `feat/shared-privacy-hub` PR into `main`, run the steps below as the Cloudflare account owner (`rippaxlabs.com` DNS & Pages).

## 1. Authenticate Wrangler (Owner Session)
```powershell
npm i -g wrangler
wrangler login
# Verify active Cloudflare account (expected: RippaX Labs account)
wrangler whoami
```

## 2. Create & Deploy Cloudflare Pages Project
Run from the root of `simple-privacy-hider-site` (checked out on `main`):
```powershell
npx wrangler pages project create rippax-privacy-hub --production-branch=main
npx wrangler pages deploy . --project-name=rippax-privacy-hub --branch=main
```

## 3. Bind Custom Domain (`privacy.rippaxlabs.com`)
1. Open **Cloudflare Dashboard -> Workers & Pages -> `rippax-privacy-hub` -> Custom domains**.
2. Click **Set up a custom domain** and enter `privacy.rippaxlabs.com`.
3. Confirm Cloudflare creates the proxied `CNAME` record (`privacy` -> `rippax-privacy-hub.pages.dev`) in the `rippaxlabs.com` DNS zone and wait for Active SSL status.

## 4. Enable Cloudflare Email Routing (`privacy@rippaxlabs.com` & `support@rippaxlabs.com`)
1. Open **Cloudflare Dashboard -> `rippaxlabs.com` -> Email -> Email Routing**.
2. Ensure `privacy@rippaxlabs.com` and `support@rippaxlabs.com` route to the owner's verified destination inbox.
3. Send a test message to `privacy@rippaxlabs.com` and confirm delivery.

## 5. Post-Deploy HTTP Verification
Run after DNS & SSL show Active:
```powershell
$urls = @(
  "https://privacy.rippaxlabs.com/",
  "https://privacy.rippaxlabs.com/llms.txt",
  "https://privacy.rippaxlabs.com/sitemap.xml",
  "https://privacy.rippaxlabs.com/robots.txt",
  "https://privacy.rippaxlabs.com/data/apps-manifest.json",
  "https://privacy.rippaxlabs.com/privacy.html",
  "https://privacy.rippaxlabs.com/support.html",
  "https://privacy.rippaxlabs.com/terms.html",
  "https://privacy.rippaxlabs.com/apps/simple-vibrator-ai/",
  "https://privacy.rippaxlabs.com/apps/simple-visual-noise/",
  "https://privacy.rippaxlabs.com/apps/simple-privacy-hider/",
  "https://privacy.rippaxlabs.com/apps/simple-video-editor/",
  "https://privacy.rippaxlabs.com/apps/simple-pattern/",
  "https://privacy.rippaxlabs.com/apps/simple-math/"
)
foreach ($u in $urls) {
  $resp = Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 10
  Write-Output "$($resp.StatusCode) $u"
}
# Verify real 404 (not soft-200)
try {
  Invoke-WebRequest -Uri "https://privacy.rippaxlabs.com/does-not-exist-check" -UseBasicParsing -TimeoutSec 10
  Write-Error "Expected 404!"
} catch {
  Write-Output "404 verified: $($_.Exception.Response.StatusCode.value__)"
}
```

## 6. Optional Follow-Up (Outside This Repo)
- Once `privacy.rippaxlabs.com` is live and returning HTTP 200, update Play Console / App Store Connect privacy policy URLs and (in separate app PRs) update in-app policy URLs to `https://privacy.rippaxlabs.com/apps/<slug>/` while keeping `/privacy.html` alive for backward compatibility.
- Keep `williamjiamin/SimplePattern-android#3` on `HOLD` until physical phone + Wear OS captures (`C1..C8`) are ready.
