# LG C5 Homebrew — stable personal catalog

A free, no-root-first catalog for an LG C5 (webOS TV 25). It polls official
GitHub stable Releases every six hours and links to the original, versioned
IPKs. It does not host third-party binaries, include content/credentials, or
install apps without your participation.

## Quick setup (GitHub website, no terminal)

1. Log in to GitHub and create a **public** repository named
   `lg-c5-homebrew` under your personal account. Initialize it with a README
   to create the default `main` branch. Free GitHub Pages requires a public
   repository. No personal data, Developer Mode session keys or IPTV accounts
   should be added.
2. Upload the contents of this folder (not the enclosing folder) to the
   repository. Use GitHub's Add file > Upload files and include folders.
   Hidden `.github` is essential; if your file picker hides it, create
   `.github/workflows/update.yml` through Add file > Create new file and
   paste the provided workflow exactly. If you have ChatGPT's GitHub
   connector enabled, ask it to populate the new repo after granting access.
3. In repository Settings > Pages, choose **GitHub Actions** as the source.
   In Settings > Actions > General, ensure actions and official GitHub actions
   are allowed. The workflow explicitly requests limited job permissions;
   policies can still prevent it from pushing metadata or deploying Pages.
4. Open Actions > Verify and publish Homebrew catalog > Run workflow > main.
   Wait for both verify and deploy jobs to succeed. The first run may take
   several minutes. If a security/release check fails, read the run log
   rather than weakening checks.
5. Your feed (for the requested name and account) is:
   `https://abishek1109.github.io/lg-c5-homebrew/apps.json`
   Open it in your browser first. You should see a JSON object with a
   nonempty `packages` array. The human-friendly site is
   `https://abishek1109.github.io/lg-c5-homebrew/`.
   These addresses work only after Pages is deployed. If using another
   repository name/account, adapt the URL accordingly.
6. On the TV, open Homebrew Channel > Settings (gear) > Repositories >
   Add Repository. Enter that apps.json URL, return to its main screen and
   refresh. Remove/disable duplicate *third-party* feeds if they show
   conflicting CSWeb or YouTube variants; keep the trusted default source.
   If a duplicate still appears, inspect its source and version before
   choosing it. Do not select Legacy, Full, or the general YouTube package
   if you want the variants in this feed.
7. For existing apps choose Update, not Uninstall then Install. The catalog
   keeps actual package IDs. This helps preserve app data, though it cannot
   guarantee an app's own migration behavior. Back up or export any
   important settings available in the app before a first major upgrade.
   In particular, Slim needs a writable install (Developer Mode or a
   developer-area Homebrew install). Start it and allow runtime download.
   YouTube already at 0.8.5 may not indicate an update until a newer stable
   release, because both variants have the same installed ID/version.

## How the feed works

- `apps.json` is an allowlist, not the public feed. Exact filename templates
  select the expected IPK; no picking the first release asset.
- `scripts/update.py` fetches /releases/latest from the configured upstream
  repository and rejects prerelease/draft, invalid versions, versions below
  the reviewed minimum, or releases crossing the permitted major version.
- Downloads are limited to HTTPS GitHub release assets, checked against the
  release API SHA-256 and (if provided) the release manifest SHA-256. The script
  inspects the archive's package control and appinfo.json without unpacking
  executable code or running the application. It checks matching package ID,
  version, app type and architecture. Changing rootRequired to true in a
  developer manifest is rejected. An absent rootRequired field in a known
  rootless app's manifest is treated as false.
- The catalog uses the Homebrew repository format: paging, packages,
  inline manifest, actual app ID, version, type, title, source/icon URL,
  rootRequired, version-specific IPK URL, size and sha256.
- Refuse a downgrade or mutated same-version release. New major versions
  require updating the review ceiling only after reviewing release notes.
  This deliberately prioritizes safety over publishing every release.
- If any source fails a check or is temporarily unavailable, fail the workflow
  and keep the last published catalog unchanged. A missing upstream asset may
  still become unavailable since IPKs are not mirrored. If a persistent
  failure is legitimate, edit only that application's allowlist entry after
  review or remove it. Never turn off verification just to make a run green.
- The checked-in feed is a baseline generated from inspected release packages.
  `docs/status.json` records successful validation once per UTC day. The
  workflow commits actual changed feed/status and deploys through official
  pinned Pages actions. Schedule: 00:17, 06:17, 12:17, 18:17 UTC; exact timing
  is not guaranteed by GitHub. Manual Run workflow is always available when
  enabled. Public scheduled workflows can be disabled after 60 days without
  activity; check Actions if updates stop.
- GitHub Actions on standard hosted runners and public Pages are free within
  GitHub's applicable service limits. This repository does not require a
  paid API, personal access token or server.

## App selection (baseline verified on 2026-12-19)

| Application | Package ID | Baseline | Notes |
|---|---|---|---|
| CSWeb TV Slim | org.csweb.tv | 1.1.0 | No legacy/full package; no content/plugins bundled |
| YouTube AdFree (webOS 22+) | youtube.leanback.v4 | 0.8.5 | Both 0.8.5 IPKs contain same actual app ID |
| Moonlight | com.limelight.webos | 1.6.36 | Gaming via Sunshine |
| Aurora | com.aurora.gamestream | 1.6.0 | C5-specific recommendations from developer |
| Moonfin | org.moonfin.webos | 3.2.0 | Jellyfin/Plex/Emby/Silo client |
| Qoder IPTV Player | com.qoder.iptv | 1.1.62 | Only authorized playlists; no channels provided |

These are independently maintained projects, not LG-certified products.
Official releases and archive checks do not prove physical-TV compatibility
or guarantee a developer's code is safe. The tested host is not an LG TV.
Install/update one app at a time; don't remove working apps or disable OLED
protections. Use the official LG app store for Crunchyroll, Plex and Jellyfin
if you prefer their vendor-supported clients. Use authorized content only.

## Developer Mode

Check remaining time in the LG Developer Mode app and extend before the
session expires. LG can remove sideloaded applications when Developer Mode
expires. Keep your session token out of GitHub. Do not root, change the
service menu, disable TPC/GSR or install an update blocker for this setup.

Useful official resources:
- https://www.webosbrew.org/devmode/
- https://webostv.developer.lge.com/develop/getting-started/developer-mode-app
- https://repo.webosbrew.org/submit
- https://github.com/webosbrew/docs/blob/main/test/repo.json
- https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages

## Local development (optional)

Python 3.10+ standard library only:
```sh
python3 -m unittest discover -s tests -v
python3 scripts/update.py --check-only
python3 scripts/update.py
```

To add another application, identify its release repository, its real IPK
package ID, type, architecture, root requirement, exact stable release
tag pattern and asset filename, published digest and manifest (if available).
Confirm support on webOS 25; don't copy arbitrary repositories.
Add one allowlist record and run both checks. Changing the ID is equivalent
to installing another app and may lose data continuity.

## Caution

The manifest SHA-256 detects changed or corrupted package bytes relative to
the selected upstream release, not whether the code is trustworthy. Maintain
an explicit allowlist, review release changes, and use only software and
content you trust. This project does not modify firmware, disable protections,
or automatically install any packages.
