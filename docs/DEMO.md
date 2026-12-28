# SpecTrace demo · Six steps through a failed optimization

[Download SpecTrace](https://github.com/AtharvPS13/SpecTrace/archive/refs/heads/main.zip), extract the ZIP and open [demo/index.html](../demo/index.html) locally in a browser. The HTML contains all CSS, JavaScript and recorded data. No key, model, Docker, network or Python is needed for playback. If file URLs are disabled, run `python -m http.server 8766 --bind 127.0.0.1 --directory demo` and visit http://127.0.0.1:8766/. Serve only this folder.

Select **Missing valve · CH-04**. Review the issue C register and annex in Evidence. The Requirements tab shows the minimum schedule.

1. **Draft** shows four pumps. Download the CSV to inspect the actual rows.
2. **Detect** marks V-402 as missing. The highlighted placeholder is a visual annotation, absent from the CSV.
3. **Repair** restores the two valves. The intact copy passes and both mutations are detected.
4. **Optimize** shows a smaller four-unit proposal. The objective counts installed units as a simple cost proxy.
5. **Reject** explains why four units violate the hard requirements.
6. **Restore** checks byte equality with the approved six-unit schedule.

**Tool trace** shows the full recorded run, including model turns, ledger updates, search hits and promotion decisions. **Compare runs** reports actual elapsed time and scripted usage. Try Wrong zone to show why review matters, or Weak checker to separate output quality from checker quality. Model replies, reviewer decisions and token counts are synthetic. The file operations, HTTP streaming, WebSocket exchanges and comparisons ran locally. The browser replays these records and never launches a model.

To rebuild the page from the historical and revised controllers, run the following from a trusted Git checkout with the development environment activated.

```bash
python -m evaluation workflow --out evaluation/results/workflow
python demo/build.py
```

The generator embeds only the known test scenarios. Avoid substituting arbitrary traces containing private files. When demonstrating to others, observe the competition's private code and data sharing restrictions.

For an optional browser check, install Playwright 1.62.0 into a development environment with Chromium available on PATH, or use Playwright's own Chromium. Run `python demo/check_ui.py` from the repository root. The check serves the demo on loopback, visits each step and tab at two screen sizes, then compares downloaded CSV bytes against the recorded final files. It is separate from the pytest count. Neither dependency is required for normal playback.
