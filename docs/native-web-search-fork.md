# Fork: optional OpenAI Responses web search

This fork adds native `web_search` to the OpenAI-compatible provider, based on upstream v0.1.31. The default remains tool-free. Desktop can select the standalone CLI built from this checkout; the Desktop application does not need rebuilding.

## Enable

Use the patched CLI, not the upstream npm launcher:

```powershell
smart-search config set OPENAI_COMPATIBLE_API_MODE responses
smart-search config set OPENAI_COMPATIBLE_SEARCH_TOOLS web_search
smart-search config set OPENAI_COMPATIBLE_SEARCH_TOOL_CHOICE required
smart-search search "Search for the latest stable Python release and cite the official release page." --providers openai-compatible --fallback off --format json
```

Keep your existing URL, key and model. `auto` is the default tool choice; `required` asks the upstream to invoke the tool. Only `web_search` is supported; enabling it in Chat Completions reports a configuration error. Search requests also include `web_search_call.action.sources`. Unsupported tools/include errors are returned, never silently removed and retried. Disabling the feature is `smart-search config unset OPENAI_COMPATIBLE_SEARCH_TOOLS`.

Only `search()` attaches tools. Synthesis, provider fetch, description, ranking and basic connectivity probes do not. Real search-shape and web-capability diagnosis probes use the configured tools. HTTP success alone does not prove a search ran. Completed tool sources are discovery candidates; they do not become fetched/read research evidence.

## Install from source in an isolated environment

```powershell
git clone https://github.com/choneer/smartsearch.git
cd smartsearch
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\smart-search.exe --version
```

Use the full `.venv\Scripts\smart-search.exe` path in Desktop if it accepts Python entry-point launchers. For a self-contained CLI with no Python dependency, use the existing upstream builder:

```powershell
.\.venv\Scripts\python.exe -m pip install "pyinstaller==6.22.3"
.\.venv\Scripts\python.exe desktop/scripts/build_backend.py --smoke --result-file .desktop-artifacts/native-search.json
```

The manifest records the executable and bundle directory. Keep the entire bundle (including `_internal`) together, then select its `smart-search.exe` in Desktop. Point any Skill with a fixed invocation path to the same executable. Keep the old CLI for rollback. Upstream npm updates do not include this fork's patch.

For isolation, set `SMART_SEARCH_CONFIG_DIR` to a dedicated directory before configuration and copy an existing config locally if needed; never commit configuration or keys. Without that override the CLI shares the usual configuration location.

## Verification

Regression coverage: `tests/test_native_search_tools.py`, plus the upstream provider, service, CLI, configuration, i18n and UI metadata tests. Live acceptance on 2026-10-22 used the existing CPA model with explicit required web search: both non-stream and stream returned completed `web_search_call` items and structured sources. This demonstrates that tested channel, not universal upstream compatibility. Grok Build account restrictions remain a separate issue.

### Fork validation record (2026-10-22 to 2026-10-23, Asia/Shanghai)

- Windows Python 3.13, `PYTHONUTF8=1`: **1217 passed, 18 skipped**. The UTF-8 setting is needed by an existing subprocess-output test on this Chinese Windows installation.
- npm launcher tests: passed. Public and packaged Skill parity: 9 files matched. Mock smoke: `ok: true`.
- CPA provider acceptance: non-stream and stream both returned completed native search calls and structured sources (16 and 17 respectively in the recorded probes).
- Full service search: provider `openai-compatible`, mode `responses`, model `gpt-6-luna`, fallback off; `ok: true`, 17 primary sources, local answer check passed.
- Self-contained Windows x64 build: passed asset/metadata checks and Desktop initialize/shutdown protocol smoke. The output is a complete directory bundle; the executable alone is insufficient.
- No changes to the user's installed CLI, Desktop selection, Skill invocation path or production configuration were applied during this implementation.
