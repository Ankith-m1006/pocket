# Pocket

Use Windows programs from your phone as clean, phone-sized screens, instead of a tiny copy of the desktop.

Pocket reads the real buttons, text boxes and menus of a Windows program and rebuilds them as a phone page. Tap a button on the phone and the real button is pressed on the computer.

## Try it

You need a Windows computer, Python 3.12 and a phone on the same Wi-Fi.

```powershell
python -m venv .venv
.venv\Scripts\pip install comtypes
.venv\Scripts\python -m pocket serve --lan
```

Open the address it prints on your phone and type the 6-digit pairing code. If Windows asks about the firewall, allow access. To try it without a phone, leave out `--lan` and open the address in a browser on the same computer.

Good first programs: Calculator, Character Map and Notepad.

## How it works

1. **Reader:** lists one window's controls through Windows UI Automation.
2. **Layout rules:** plain code arranges them for a phone, using where they sit in the real window.
3. **Checker:** rejects any button that is not in the real window, and adds any usable one that was left out.
4. **Phone page:** shows the screen in a Windows-like style, using your Windows dark or light mode and accent colour. Each tap goes back to the real control, then the window is read again.

Pocket makes no AI model calls while it runs. It needs no API key and no paid API.

| Calculator | Character Map |
|---|---|
| ![Calculator on a phone-size screen](docs/screens/009-calculator.png) | ![Character Map on a phone-size screen](docs/screens/009-character-map.png) |

## Safety

- A phone must pair with a one-time code. Five wrong tries lock pairing until Pocket restarts.
- Without `--lan`, only the same computer can connect.
- Buttons that look like delete, send, pay or close ask first.
- Password fields are never read.
- If text changed on the computer since the phone loaded it, Pocket does not overwrite it.
- The connection is plain HTTP, so use it only on a network you trust.

## Limits

- Programs running as administrator cannot be read.
- Some programs expose little. Character Map's character grid, for example, cannot be read.
- One phone can pair at a time.
- The look is close to Windows, not identical: buttons are bigger and some rows wrap.
- Notepad gets slower with many tabs open (about 1.3 seconds a tap with 12 tabs).

## How it was built

Built from 17 December 2026 for the Fireworks Ultra-fast Buildathon.

- **Codex CLI through Fireworks Nexus**, set to open models only, wrote the program code and tests from short briefs.
- **Claude Code** planned the work, wrote the briefs, reviewed the code, tested it on real programs and made some fixes by hand.

The briefs and reviews, including what went wrong, are in [docs/build-log](docs/build-log).

## Tests

```powershell
.venv\Scripts\pip install pytest
.venv\Scripts\python -m pytest -q
```

Set `POCKET_REAL=1` to also run the test that opens and uses the real Calculator.
