# Building KahanetsWoT

KahanetsWoT is a Python 2.7 and Gameface mod for the EU World of Tanks client on Windows. The Python controller owns one queue, schedule evaluation, reminder delivery and settings. Gameface displays the model and sends user actions. The private battle message goes through the local message view.

## Build and test

Use Python 2.7.18, matching the client's bytecode. No Python packages are required. Set the Python executable and game path to your local installation. The release directory includes the pinned OpenWG dependency.

```powershell
$python = 'C:\Python27\python.exe'
$gameface = 'releases\0.2.0\mods\2.4.2.2\net.openwg\net.openwg.gameface_1.2.2.wotmod'
$env:PYTHONPATH = 'src/python'
& $python -B -O -m unittest discover -s tests -p 'test_*.py'
& $python -B tools/build.py --game-root 'C:\Games\World of Tanks' --gameface $gameface
```

Run the build first to generate `dist/locales.js`, then open `tests/hangar.html` in a desktop browser. It exercises the actual JS and CSS with a simulated Gameface model. The result should say **PASS**. Add `?show=settings`, `?show=languages`, `?show=regions` or `?show=wizard` to inspect a panel. Use `?lang=pl&show=settings` to preview another locale.

Each UTF-8 catalog in `src/locales/` contains the language name, Gameface strings and native alerts. Keep the keys and format placeholders in sync with `en.json`. The build validates them and embeds both translation tables in the mod.

The build writes a standalone mod and installation ZIP to `dist/`. It checks the installed client's Python signatures read-only and verifies the dependency digest and archive contents. With no arguments it builds only the standalone mod without a client check. Neither command installs anything.

For a new game update, verify the statistics presenter, the hangar DOM anchors, the local chat method and the actual Gameface dependency before distributing. Test drag and reset at multiple UI scales, the wizard with a real HTTPS response, and a hangar → battle → hangar reminder cycle. No Wargaming approval is implied.

## Language selection

New installations resolve `auto` from the client on launch. An explicit override survives updates. Regional IDs such as `es_AR`, `pt_BR`, `sr_Latn` and `zh_SG` map to the corresponding catalogs. Unknown IDs fall back to English. The client uses Kyiv time in every locale. The service supplies the available translations of region names, providers and credits.

The build compiles only the native alert table into `kahanets_wot/translations.pyc`. It prepends the UI table to the packaged Gameface script. Both use the same locale sources. No translation service is contacted.
