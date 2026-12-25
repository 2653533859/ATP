# Dependency Hygiene (Q13-06)

> Updated 2026-12-25
> Covers frontend and desktop npm install scripts and dependency audits.

## Install-Script Allowlist

Review every install script and record the decision in the relevant
`package.json` under `allowScripts`. The first three entries apply to the
frontend and the last to the desktop build.

| Package | Script | Purpose | Verdict |
|---------|--------|---------|---------|
| `fsevents` | (native binding) | macOS FSEvents native addon used by Vite/Playwright file watching; `os: ["darwin"]` only | Trusted — standard optional native dep, no-op off macOS |
| `core-js` | `postinstall` prints a funding notice, wrapped in `try/catch` | Pulled by `ant-design-vue > @simonwep/pickr` | Trusted — notice only, no filesystem/network side effects |
| `vue-demi` | `postinstall` selects the Vue 2 vs Vue 3 entry | Required by `pinia` to target the installed Vue major | Trusted — must run so Pinia binds to Vue 3 |
| `electron-winstaller` | `node ./script/select-7z-arch.js` | Copies the host 7-Zip binary and DLL for Squirrel.Windows | Disabled. ATP builds NSIS and MSI installers on Windows. Review again before enabling Squirrel. |

The security jobs use `npm ci --ignore-scripts`. Build jobs run ordinary
`npm ci`. Check install warnings when changing npm or updating either lockfile.

## Audit Posture

- Both lockfiles reported 0 vulnerabilities in full and production-only audits.
- The frontend overrides `glob` to 14.0.6 or later and `editorconfig`'s
  `minimatch` to 11.0.8 or later to keep affected versions out of the build.
- Desktop packaging overrides `tar@7` with 8.0.2 or later, `minimatch@9 || 10`
  with 11.0.8 or later and the `app-builder-lib` copy of `semver` with 7.8.6
  or later. Remove each override once its parent resolves a patched version.
  Older packaging dependencies still emit deprecation warnings. Verify the
  installer builds after changing the packaging tools.

## Refresh Policy

- Re-run `npm ci` and `npm audit` each quarter; any new deprecation or
  script-approval warning is triaged before merge.
- New install-script dependencies are added to the `allowScripts` map only after
  reading the script and recording its purpose in the table above.
- Version overrides live in `package.json` `overrides` with a one-line rationale
  in the relevant roadmap/baseline doc.

## Verification

```bash
npm --prefix frontend ci    # expect: no allow-scripts, no deprecated warnings
npm --prefix frontend audit --audit-level=high    # expect: 0 vulnerabilities
npm --prefix desktop ci
npm --prefix desktop audit --audit-level=high
npm --prefix desktop test
```
