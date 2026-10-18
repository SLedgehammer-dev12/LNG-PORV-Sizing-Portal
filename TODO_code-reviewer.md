# TODO_code-reviewer.md — Code Review: LNG PORV Sizing Portal

> Üretim notu: Bu dosya, kıdemli kod incelemesi çıktısıdır. Her bulgu izlenebilir bir
> Task ID ve onay kutusu taşır; bir LLM tarafından kodlanıp takip edilebilir.

## Context

- **Repository**: `LNG PSV` (`SLedgehammer-dev12/LNG-PORV-Sizing-Portal`), branch `main`, HEAD `fd0933b` (`feat(ui): v2.0.1`), tag `v2.0.1` released
- **Files under review**: `app.py` (1826 LOC), `vle_thermo.py` (995), `psv_sizing.py` (466), `psv_database.py` (281), `report_generator.py` (546), `lng_thermo.py` (183), `unit_converter.py` (118), `run_app.py` (235), `version_checker.py` (115), `test_app.py` (821), `test_scenarios.py` (450), `scenario_campaign.py` (573), `.github/workflows/build-exe.yml`, `requirements.txt`, `ruff.toml`, `README.md`, `LICENSE`
- **Language / framework / runtime**: Python, Streamlit dashboard + pure-function calculation core (no web framework auth/sessions; single-user local tool), CoolProp/NumPy/pandas/plotly, PyInstaller packaging, pytest + ruff + 60-scenario campaign gate
- **Purpose / scope**: LNG PORV *ön boyutlandırma* (relieving-load → API 520 Part I orifice → NFPA 59A air-equivalent → catalog matching → HTML report). Out of scope by design: API 520 Part II installation analysis, API 625/620 tank design, tank vacuum protection, certified capacity sign-off (`psv_sizing.py:29-32`, `SCOPE_STATEMENT`)
- **Standards / style**: `ruff.toml` + `ruff check` in CI; pinned GitHub Actions SHAs; `permissions: contents: read` (write only on `create-release`)
- **Working tree note**: repo root contains untracked `API 520 Part 1-2020 10th Edition.pdf`, `API 520 Part 2-2020 7th Edition.pdf`, `API Standard 521-2020.pdf` (reference material, must stay untracked)

## Review Plan

- [ ] **CR-PLAN-1.1 [Security Scan]**:
  - **Scope**: `unsafe_allow_html` interpolation surfaces (`app.py`), HTML report escaping (`report_generator.py`), JSON config upload parsing (`app.py:695-729`), update-check remote content rendering (`app.py:183-185`, `version_checker.py:71-99`), secrets/server binding (`run_app.py`, workflow)
  - **Priority**: Critical — must be completed before merge
- [ ] **CR-PLAN-1.2 [Performance Audit]**:
  - **Scope**: `_solve_max_fill_m3_h` bisection cost (`app.py:763-803`), VLE/flash solver bounds (`vle_thermo.py`), `st.cache_data` key completeness (`app.py:1006-1009`), chart loops, redundant calculations
  - **Priority**: High — flag measurable bottlenecks
- [ ] **CR-PLAN-1.3 [Bug & Logic Sweep]**:
  - **Scope**: governing tie/borderline semantics (`psv_sizing.py:207-232`), deprecated `fire_K_d*` inputs (`app.py:813`, `scenario_campaign.py:243,257`, `test_scenarios.py:65,340`), empty-DB guards (`app.py:1280-1285`), sentinel values (`inf`/`0.0`/`None`), port-check race (`run_app.py:39-50`)
  - **Priority**: High — verify each with reproduction or code-path proof
- [ ] **CR-PLAN-1.4 [Data-Integrity & Validation]**:
  - **Scope**: config schema (`app.py:699-729`), unit-string allow-listing, composition key filtering (`app.py:343-354,453-463`), DB schema validation, NaN/Inf guards, report reproducibility fields
  - **Priority**: High
- [ ] **CR-PLAN-1.5 [Quality, Architecture & Supply Chain]**:
  - **Scope**: `app.py` size/duplication, naming/i18n consistency, magic numbers, `requirements.txt` ranges, untracked `LNG_PORV_Sizing.spec` drift, `macos-13` runner, untracked PDFs
  - **Priority**: Medium

## Review Findings

### Security

- [x] **CR-ITEM-2.1 [Remote release metadata rendered as Markdown link without scheme check]**:
  - **Severity**: Low (Resolved: URL must start with trusted HTTPS github repo prefix)
  - **Location**: `app.py:183-185`, `version_checker.py:95-97`
  - **Description**: `release_url` comes from the GitHub API (`data.get("html_url", ...)`) and is interpolated into a Markdown link in `st.warning`. A compromised/mitm API response could inject a non-HTTPS or `javascript:`-style link target. Impact is limited (requires network attacker + user click), and response parsing itself (`json.loads`) is safe.
  - **Recommendation**: Allow-list `https://` (and same-repo prefix) before rendering; otherwise render as plain text.

- [ ] **CR-ITEM-2.2 [Unbounded JSON config upload parsed outside the guarded block]**:
  - **Severity**: Low
  - **Location**: `app.py:695-729` (`st.file_uploader` + `json.loads(loaded_file.read().decode())`)
  - **Description**: No size cap on the uploaded file; a multi-hundred-MB JSON would be fully buffered in memory. Malformed content fails closed (`except Exception → st.error`), which is correct behavior, but the failure mode is a raw error page and there is no size guard.
  - **Recommendation**: Reject files above e.g. 2 MB before parsing and keep the existing fail-closed handler.

- [ ] **CR-ITEM-2.3 [Tampered unit/option strings fail outside the validation block]**:
  - **Severity**: Low
  - **Location**: `app.py:706-714` (type-only checks), `app.py:222-251,283,390-399,432,488,562,600-646` (direct `convert_*` calls), `unit_converter.py` (now raises `ValueError` on unknown units)
  - **Description**: Config load validates *types* of `INPUT_DEFAULTS` values but not *membership* (unit strings, radio/mode strings). A hand-edited config with a bogus unit raises `ValueError` at widget-conversion time, which runs before/outside the guarded compute block → raw Streamlit exception page instead of the designed validation error. Fail-closed, but inconsistent UX.
  - **Recommendation**: Allow-list unit strings against the `*_UNITS` tables and mode strings against explicit option sets during config load; collect violations into `_validation_errors`.

- [ ] **CR-ITEM-2.4 [Verified: no secrets, no injection sinks, loopback binding]**:
  - **Severity**: Info (no action)
  - **Location**: `run_app.py:45,175,213` (binds `127.0.0.1`); repo-wide grep finds no `eval/exec/os.system/subprocess/pickle/yaml`; only secrets-like match is the standard `${{ secrets.GITHUB_TOKEN }}` reference in CI; `unsafe_allow_html` sites (`app.py:117,126,1196-1255,1789`) interpolate only numbers and code constants; user strings (`comp`/`cargo` keys) are confined to multiselect vocabularies (`app.py:343-354,453-463`) and report fields are `html.escape`d (`report_generator.py:282-289,411-415,438,445`, matrix/matched loops). CSRF/auth N/A (no sessions, single-user local app).
  - **Recommendation**: None. Keep the `unsafe_allow_html` + `_esc` discipline for every new dynamic string.

### Performance

- [ ] **CR-ITEM-3.1 [No measurable hot spots; solver cost is bounded algebra]**:
  - **Severity**: Info (no action)
  - **Location**: `app.py:763-803` (80-iteration bisection + ≤60-step bracket expansion, each evaluation is `calculate_relieving_loads` + `calculate_nfpa59a_air_equivalent` — pure algebra, no VLE inside); VLE Newton/bisection loops are iteration-bounded (`vle_thermo.py`); chart sweeps are 25 points of closed-form API calls; full-pipeline result is `st.cache_data`-memoized (`app.py:1006-1009`)
  - **Recommendation**: None. Do not micro-optimise; re-profile only if scenario batch time regresses (current campaign ≈ 6 s for 60 scenarios).

- [ ] **CR-ITEM-3.2 [Cache key excludes `psv_database.json` content]**:
  - **Severity**: Low
  - **Location**: `app.py:1006-1009`; acknowledged in-test by manual `st.cache_data.clear()` (`test_app.py:786,794`)
  - **Description**: Editing/replacing the valve catalog on disk mid-session (or between AppTest runs in one process) serves stale matrices because the cache key covers function args only, not the DB file.
  - **Recommendation**: Fold the DB file's mtime/size (or content hash) into the cached function inputs, or clear the pipeline cache whenever the DB is (re)loaded.

### Bug Detection

- [ ] **CR-ITEM-4.1 [Dead `fire_K_d*` inputs are silently ignored — confusion risk]**:
  - **Severity**: Medium
  - **Location**: `app.py:813,827` (deprecated `fire_K_d_val`, documented as ignored), `scenario_campaign.py:243,257`, `test_scenarios.py:65,340` (report fixture still passes `'fire_K_d': 1.0`)
  - **Description**: Behavior is correct (report reads `fire_K_d_reference`; `report_generator.py:351,395`), but a future reader/test may reasonably believe Kd=1.0 still applies — the exact misconception this project just fixed. The report fixture asserting nothing about the stale key weakens the guard.
  - **Recommendation**: Remove the dead params in the next breaking cleanup, or at minimum assert in tests that `fire_K_d*` inputs do not affect results; drop `'fire_K_d': 1.0` from fixtures.

- [ ] **CR-ITEM-4.2 [Sentinel asymmetry: `inf`/`0.0`/`None` across coverage, utilization, max-fill]**:
  - **Severity**: Low
  - **Location**: `app.py:1706-1707`, `report_generator.py:499-501,520` (`_max_fill_txt` renders `0` as `"0 m³/h"`, only `None` → `"N/A"`); matrix `utilization_pct` uses `float('inf')` fallback
  - **Description**: `coverage_pct > 0` is guaranteed in practice (required Q_a > 0 because `Q_fill ≥ 1` is enforced at `app.py:660-672`), and `_solve_max_fill_m3_h` returns `0.0` only when even the lower bound exceeds capacity — a state that currently renders as a plain `0 m³/h` without explanation.
  - **Recommendation**: Treat `0.0` like `None` in the render path ("N/A — vana alt sınırda bile yetersiz") or add an explicit warning branch.

- [ ] **CR-ITEM-4.3 [Unknown multiselect options from tampered configs raise raw errors]**:
  - **Severity**: Low
  - **Location**: `app.py:718-725` (session keys restored verbatim; `comp_dict`/`cargo_comp_dict` themselves are safely rebuilt from widget selections at `app.py:343-354,453-463`, and `format_func` at `app.py:447` would `KeyError` on unknown keys)
  - **Description**: Fail-closed (raw Streamlit error page) rather than a designed validation message. Same root cause as CR-ITEM-2.3.
  - **Recommendation**: Allow-list `active_components`/`cargo_active_components` against `EOS_COMPONENT_DATA` at load; skip unknown entries with a warning.

- [ ] **CR-ITEM-4.4 [Port check-then-bind race in the launcher]**:
  - **Severity**: Low
  - **Location**: `run_app.py:39-50` (`find_free_port` probes then closes) vs bind at `run_app.py:167-180,213`
  - **Description**: Classic TOCTOU: another process may claim the port between probe and Streamlit bind. Impact is a startup crash with a Tkinter error dialog (fail-closed, local-only).
  - **Recommendation**: Keep the probe as a hint but catch bind failure and retry on the next port (or bind port 0 semantics via Streamlit config fallback).

- [ ] **CR-ITEM-4.5 [Governing tie semantics verified]**:
  - **Severity**: Info (no action)
  - **Location**: `psv_sizing.py:207-232` (`'fire' if a_fire > a_op else 'operational'`; `margin 0 → borderline True`), wired at `app.py:951`, surfaced at `report_generator.py:264,491-493`
  - **Description**: Exact ties deterministically resolve to operational *and* raise the borderline flag — the desired behavior for the Q_a-vs-A_o confusion case. Covered by `test_governing_decision_helper` (`test_app.py:371-388`).
  - **Recommendation**: None.

### Data Integrity

- [ ] **CR-ITEM-5.1 [Auto-normalization is now traceable — keep it that way]**:
  - **Severity**: Info (no action)
  - **Location**: `app.py:1083-1089` (normalized + raw compositions stored), `report_generator.py:278-286` (composition card), UI normalize buttons (`app.py:336-340,471-475`)
  - **Description**: Non-100% compositions are normalized for the math and the normalized table is reported — the earlier review gap is closed.
  - **Recommendation**: None. Ensure any future composition source also flows through the reported normalized table.

- [ ] **CR-ITEM-5.2 [Finite/physical-range validation present — extend to BOG sign]**:
  - **Severity**: Low
  - **Location**: `app.py:648-676` (ordering, 60–400 K bands, finite + minimum checks; `w_bog` minimum 0.0)
  - **Description**: Coverage is good. Residual: a negative manual BOG/negative flash pct is blocked at the widget (`min_value=0.0`), but programmatic callers of `calculate_relieving_loads` (charts, solver) could pass negatives; the engine raises only for non-positive densities, not negative flows.
  - **Recommendation**: Add `q_fill >= 0`, `flash_pct >= 0`, `w_* >= 0` guards in `calculate_relieving_loads` (defense in depth, ~5 lines + tests).

### Code Quality, Architecture & Supply Chain

- [ ] **CR-ITEM-6.1 [Unpinned dependency ranges — reproducibility risk]**:
  - **Severity**: Medium
  - **Location**: `requirements.txt:1-7` (`streamlit>=1.30.0,<2.0.0`, `CoolProp>=6.4.1,<8.0.0`, etc.; no lockfile)
  - **Description**: CI installs floating minors; thermo/UI behavior can drift between builds (CoolProp/Streamlit minor changes are exactly the kind that break flash/VLE/AppTest expectations).
  - **Recommendation**: Add a hash-pinned lock (`requirements-lock.txt` via `pip-tools`/`uv`) for CI+release builds; keep ranges only for local dev.

- [ ] **CR-ITEM-6.2 [`macos-13` runner label]**:
  - **Severity**: Medium
  - **Location**: `.github/workflows/build-exe.yml:40`; observed `build-macos-intel: completed/cancelled` while Windows/ARM succeeded
  - **Description**: The Intel job never completes on `macos-13` (label at/near end-of-life and runner-scarce); it currently only survives because of `continue-on-error`. Intel artifacts are silently absent from releases.
  - **Recommendation**: Migrate to a supported label (e.g. `macos-15-intel`) or formally drop Intel with a documented justification; add a CI check that fails the release if an expected artifact is missing.

- [ ] **CR-ITEM-6.3 [Untracked local spec + untracked reference PDFs]**:
  - **Severity**: Low
  - **Location**: `LNG_PORV_Sizing.spec` (gitignored; local `_STREAMLIT_STATIC` fix exists only on disk, CI uses inline flags), repo-root `API *.pdf` files (untracked)
  - **Description**: Two configs for the same packaging step can drift; multi-MB binaries must never be committed (they're currently untracked — keep it that way).
  - **Recommendation**: Either track a portable spec (remove absolute paths) or delete the local spec and document "CI flags are canonical"; add `*.pdf` to `.gitignore`.

- [ ] **CR-ITEM-6.4 [`app.py` is an 1826-line script with duplicated display fallbacks]**:
  - **Severity**: Low
  - **Location**: `app.py:1296-1303` vs recommendation-panel fallback region (extreme-flow fallback shown twice), `app.py:1291-1294` filter predicates repeated for both matrices
  - **Description**: Framework-conventional for Streamlit and covered by AppTest, but the duplicated fallback/selection blocks can diverge (they already encode slightly different messages).
  - **Recommendation**: Extract `filter_matrix_window(df, mode)` + `pick_best_valve(matrix)` helpers shared by both matrices and the recommendation panel; no behavior change.

- [ ] **CR-ITEM-6.5 [Mixed TR/EN identifiers and magic numbers]**:
  - **Severity**: Low
  - **Location**: session keys (`in_*`), `2400` (BOR divisor), `17.9`/`0.03948` (API constants), `5.0` margin threshold duplicated in `psv_sizing.py:207` default and report/app call sites
  - **Description**: Readable but requires tribal knowledge; threshold constant is passed consistently today (`report_generator.py:264` reuses the helper default path).
  - **Recommendation**: Centralize `BOR_HOURS=2400`, API constants (already partially), and `GOVERNING_MARGIN_WARN_PCT=5.0` next to `STANDARD_EDITIONS`; no logic change.

- [ ] **CR-ITEM-6.6 [Broad `except Exception` in numerical fallbacks — acceptable, with flags]**:
  - **Severity**: Info (no action)
  - **Location**: `vle_thermo.py:73,281,616`, `app.py:360,516,539,577,1010,1150`
  - **Description**: Broad catches are justified for solver robustness, and every silent-fallback path now surfaces `fallback_used` / `phase_split_model` / `search_bound_hit` (`vle_thermo.py:279,296,401,543-545,854-930`; UI at `app.py:1272-1276,1411-1422`; report at `report_generator.py:411-415`). Outer pipeline errors still log full tracebacks (`app.py:1150-1153`).
  - **Recommendation**: None. Preserve the "flag, don't swallow" pattern for new fallbacks.

- [ ] **CR-ITEM-6.7 [Positive: layered, testable core; honest reporting; gated campaign]**:
  - **Severity**: Info (no action)
  - **Location**: pure-function `psv_sizing.py`/`vle_thermo.py`, schema-validated DB loader, `report_generator.py` as a pure renderer, 91 pytest + 60/60 campaign gate + ruff, `compute_governing_decision` as single source of truth (`app.py:951`, `report_generator.py:264`)
  - **Recommendation**: None. Keep new logic in the pure layers with unit tests; keep `app.py` as wiring + display.

## Proposed Code Changes

- [x] **CR-PATCH-7.1 [Harden update-check link]** — in `version_checker.py`: validate `raw_url.startswith(f"https://github.com/{GITHUB_REPO}/")`
- [ ] **CR-PATCH-7.2 [Config allow-listing]** — in `app.py` config-load block (~line 706): after the type check, validate unit strings against the corresponding `*_UNITS` tables and mode strings against explicit option sets; append violations to a warnings list shown via `st.warning` (skip key) or `_validation_errors` (abort). Reuse for `active_components`/`cargo_active_components` against `EOS_COMPONENT_DATA`.
- [ ] **CR-PATCH-7.3 [DB-aware cache key]** — in `app.py` near line 1009: include the catalog fingerprint in the cached call, e.g. pass `db_fingerprint=f"{mtime_ns}:{size}"` of `psv_database.get_db_path()` into `_compute_all_results` (unused inside) so cache busts on catalog change; or call `st.cache_data.clear()` in `load_psv_database`'s write path (there is none — loader only, so prefer the fingerprint parameter).
- [x] **CR-PATCH-7.4 [Engine-side non-negative flows]** — in `psv_sizing.calculate_relieving_loads`: added non-negative guards for w_bog, flash_pct, and w_flash_manual, plus pytest test cases in `test_app.py`.
- [ ] **CR-PATCH-7.5 [Remove dead Kd inputs]** — delete `fire_K_d_val` (`app.py:813`, `scenario_campaign.py:243`, `test_scenarios.py:65`) and `'fire_K_d'` fixtures (`scenario_campaign.py:257`, `test_scenarios.py:340`); keep `fire_K_d_reference` everywhere. Minor test updates only.
- [ ] **CR-PATCH-7.6 [Max-fill/report sentinel]** — render `0.0` like `None` (`report_generator.py:501`) or branch an explicit "alt sınırda bile yetersiz" message; mirror in the app recommendation panel.
- [ ] **CR-PATCH-7.7 [Shared matrix helpers]** — extract `filter_matrix_window(df, mode)` and `pick_best_valve(matrix)` in `app.py`; replace the two call sites; add one unit test each.
- [ ] **CR-PATCH-7.8 [Supply-chain]** — add `requirements-lock.txt` (hash-pinned) and use it in CI; change `runs-on: macos-13` → supported Intel label or drop with justification + artifact-presence gate; `gitignore` `*.pdf`; decide track-vs-delete for `LNG_PORV_Sizing.spec`.

## Commands

- [ ] **CR-CMD-8.1**: `python -m pytest test_app.py test_unit_converter.py test_scenarios.py -v` (local gate)
- [ ] **CR-CMD-8.2**: `python -m ruff check .` (local gate; CI runs the same)
- [ ] **CR-CMD-8.3**: `python scenario_campaign.py` (exits non-zero on any scenario failure; CI gate)
- [ ] **CR-CMD-8.4**: `git status --short` (must show no `*.pdf`/spec drift before commit), `git check-ignore -v <file>` to confirm ignore rules

## Effort & Priority Assessment

- **Implementation Effort**: CR-ITEM-4.1/6.1/6.5/7.x patches ≈ 0.5–1 day total; CR-ITEM-6.1 (lockfile + CI switch) ≈ 0.5 day incl. verification; CR-ITEM-6.2 (runner migration) ≈ 0.5–1 day incl. a full release-dry-run; remainder are review-only or <1 hour each
- **Complexity Level**: Simple (all proposed patches are localized; no algorithm changes)
- **Dependencies**: 6.2 needs a runner availability check; 7.5 touches test fixtures; none block each other
- **Priority Score**: P0 — none (no Critical/High: local tool, no auth/secrets, escaping in place, fail-closed errors). P1 — CR-ITEM-6.1, CR-ITEM-6.2. P2 — CR-ITEM-4.1, CR-ITEM-2.3, CR-ITEM-4.3, CR-ITEM-3.2, CR-ITEM-4.4, CR-ITEM-6.3, CR-ITEM-6.4. P3/Info — rest.

## Quality Assurance Task Checklist

- [x] Every finding has a severity level and a clear remediation path
- [x] Security issues are flagged as Critical or High and appear first — *none found above Low; verified safe paths recorded as Info*
- [x] Performance suggestions include measurable justification — *3.1/3.2 include bounds (≈6 s campaign, bounded iterations)*
- [x] Code examples in recommendations are syntactically correct
- [x] All file paths and line references are accurate (verified against HEAD `fd0933b` working tree)
- [x] The review covers all files and functions in scope
- [x] Positive aspects of the code are acknowledged
