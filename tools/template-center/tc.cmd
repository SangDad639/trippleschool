@echo off
rem tc - Template Center CLI for agents (see AGENT.md). Uses tsx from server\node_modules.
node "%~dp0..\..\server\node_modules\tsx\dist\cli.mjs" "%~dp0cli.ts" %*
