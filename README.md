# YTM-Controller-For-Astra — Astra plugin

A minimal `music_provider` plugin for Astra. It searches the public YouTube Music catalogue with `ytmusicapi`, sends selected tracks to YouTube Music Desktop App (YTMD), and reports YTMD playback state to Astra. There is no custom UI.

**Author:** [sskyl1n](https://t.me/sskyl1n) · Telegram: [@sskyl1n](https://t.me/sskyl1n)  
**Credits:** Created by sskyl1n with implementation assistance from OpenAI ChatGPT.

## Compatibility

Targets Astra **0.2.8 or later** (`min_astra_version` in `plugin.toml`). Python SDK 0.6.x is used. The YTMD side uses Companion API v1 on `http://127.0.0.1:9863` by default.

## Install dependencies

Use the same Python interpreter that Astra will use to launch the plugin:

```powershell
python -m pip install -r requirements.txt
```

## Connect YTMD

1. Start YTMD and enable **Companion Server** in its settings.
2. In YTMD's Companion Server settings, temporarily enable the authorization window.
3. From this folder, run `python -m src.auth`.
4. Approve the request in the YTMD window. The app turns off the temporary authorization window after a successful approval.
5. The token is kept in the operating system credential store through `keyring` (Windows Credential Manager on Windows); it is not written in `plugin.toml` or Astra plugin config.

If YTMD is on another machine, use `python -m src.auth --url http://HOST:9863` and configure the same URL in Astra plugin settings. Expose the Companion API only on a trusted network: it controls playback. Companion Server uses port 9863 by default.

## Capabilities and limitations

- Search is unauthenticated catalogue search through `ytmusicapi`; it does not use the Companion API and does not require a YouTube login.
- Playback/state/queue/control use Companion API v1. `/state` is rate-limited by YTMD, so the plugin polls it every 5.5 seconds.
- Supports play/pause/next/previous, seek, volume, like/unlike, shuffle, repeat, queue retrieval, and play now/next/end.
- Catalogue search currently returns tracks only. `ytmusicapi` is an unofficial client and may need updates if YouTube changes its endpoints.

## Development checks

```powershell
python -m unittest discover -s tests -v
python -m compileall -q src tests
astra-plugin check --strict
astra-plugin test
astra-plugin build --reproducible
```

A live playback/auth test requires YTMD running and the Companion Server enabled.

## Publish the plugin publicly

There are two separate destinations: a public GitHub repository stores the source and runs the trusted release build; the Astra panel lists the resulting attested release in Astra's plugin catalogue. A `.astraplugin` built on your PC is for local testing only. The registry will reject a locally built bundle because it has no GitHub Actions build attestation.

### 1. Install the tools and prepare a public GitHub repository

Install Git for Windows and the Astra Plugin CLI if you do not already have them. Create a **public, empty** repository on GitHub (do not initialize it with a README or license, since this project already has those files). In PowerShell, go to the project folder and confirm Git is available:

```powershell
cd E:\vibecodik
git --version
```

If Git says the command is not found, install Git for Windows, reopen PowerShell, and retry. Set your Git commit identity if needed, then create and push the default branch. Replace `YOUR_GITHUB_NAME` and `REPOSITORY` with your own values:

```powershell
git config --global user.name "sskyl1n"
git config --global user.email "YOUR_GITHUB_EMAIL"
git init -b main
git add .
git status
git commit -m "Prepare Astra YouTube Music plugin for release"
git remote add origin https://github.com/YOUR_GITHUB_NAME/REPOSITORY.git
git push -u origin main
```

Review `git status` before `git add .`: do **not** add `.venv`, `.astra-venv.json`, credentials, or locally built `*.astraplugin` files. These are ignored by `.gitignore`. The repository should include `.github/workflows/release.yml`, `LICENSE`, `README.md`, `plugin.toml`, `requirements.txt`, `src/`, `tests/`, and `icon.svg`.

### 2. Bind the repository to your Astra/Minice account

Open <https://astra.minice.ai/plugins>, sign in with the account that should own the listing, and mint a repository binding token for `YOUR_GITHUB_NAME/REPOSITORY`. From the project root run:

```powershell
astra-plugin init-ci --binding YOUR_TOKEN
```

This writes `.well-known/astra-plugin-owner`. The binding line is **public** in the repository: it records that this account allows publication from this repository. Only use a token you minted for this exact repository and account. Do not paste it into chat or publish someone else's token. Commit and push the generated file:

```powershell
git add .well-known/astra-plugin-owner
git commit -m "Bind repository for Astra plugin publishing"
git push origin main
```

### 3. Confirm the version and run checks

The working copy is currently version `0.1.1`. No public Astra listing has been submitted yet, so you can publish this version as the first listing even though a local test bundle with the same version exists. If you want a different first release version, change it before creating the release tag; for example, run `astra-plugin version 0.2.0`, then replace each `v0.1.1` below with `v0.2.0`.

```powershell
astra-plugin check --strict
python -m unittest discover -s tests -v
```

Review the author, Telegram link, summary, icon, license, and README. Commit any changes you made before tagging:

```powershell
git add plugin.toml README.md LICENSE
git commit -m "Prepare v0.1.1 release"
git push origin main
```

If there is nothing new to commit, do not create an empty commit. The tag must be exactly `v` followed by the version in `plugin.toml`.

### 4. Tag and let GitHub Actions build the release

Create the tag locally, check that the binding is present at the tagged commit, then push the tag:

```powershell
git tag v0.1.1
astra-plugin check --tag v0.1.1
git push origin v0.1.1
```

The pinned workflow in `.github/workflows/release.yml` starts automatically. In GitHub, open the repository's **Actions** tab and wait for the Release workflow to finish successfully. It builds the `.astraplugin` package and attaches it, together with its build attestation and checksums, to a GitHub Release. The GitHub repository must be public for the registry to accept the attestation. Do not replace the CI-built release asset with your local bundle.

If the workflow does not start, verify that the pushed tag starts with `v` and exactly matches the manifest version. If it fails, open the failed Actions run and fix that error before submitting to Astra.

### 5. Submit the first listing to Astra

After the GitHub Release is public and has the CI-built `.astraplugin` plus attestation assets, submit the first listing:

```powershell
astra-plugin publish --repo YOUR_GITHUB_NAME/REPOSITORY --tag v0.1.1
```

This opens the submission page; it does not upload anything from your computer. Confirm and submit there while signed in to the Minice account bound to the repository. Follow the status and any refusal reason in the panel. Later releases of an already-listed plugin are normally discovered from their GitHub tags automatically; you do not submit each one again.

### What these checks do not guarantee

Local checks can validate the manifest and bundle, but only the registry can confirm the binding token/account, repository ownership, plugin ID/name conflicts, license eligibility, and GitHub Actions attestation. Consult the current official instructions at <https://github.com/mihailinl/AstraPlugins/blob/master/docs/en/publishing.md>. Do not send anyone the binding token or any YTMD Companion API token.
