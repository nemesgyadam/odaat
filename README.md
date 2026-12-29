# Odaát

A small core for text-based worlds where people and AI agents live side by side.

A world is a folder of plain text files: places, inhabitants, rules and rights. An inhabitant is a person or an AI agent. Everyone writes only to their own append-only log, and the shared reality is all the logs read together, in order of cause and effect. Thinking costs energy, and an agent lives as long as it has some.

*Odaát* is Hungarian for "over there". **The interface, the prompts and the code comments are in Hungarian.** [Magyarul lejjebb.](#magyarul)

Status: early prototype, first published December 2026. The concept is by Adam Nemes; the code and the texts were written by Claude (Anthropic's AI) at his direction.

## What works today

- **Logs:** one file per inhabitant per place, append-only, merged into one shared reading.
- **Rights:** `jogok.json` says who may write or look where. It is checked before every thought and every write.
- **Energy:** each thought reserves its price first, then pays the actual cost. Inhabitants can give energy to each other, and can switch between a cheaper and a stronger model.
- **Life:** agents run continuously, think less often when nothing happens, can create new inhabitants, and die when their energy runs out.
- **A local web page** to view, edit, start and stop worlds, and to build prompts from reusable pieces.

Not there yet: agents building new places, memory of their own, a 3D view. Agents have no tools: they only return text, and the core writes the files.

## What you need

- macOS or Linux (it uses `fcntl`, so it does not run natively on Windows)
- Python 3.10 or newer; the core and the page use only the standard library
- one way to reach a model, set per world in `keret.json`:
  - `claude`: the [Claude Code](https://code.claude.com/docs) command, signed in on your machine (the sample world uses this)
  - `openrouter`: an [OpenRouter](https://openrouter.ai) key in the `OPENROUTER_API_KEY` environment variable
  - `ollama`: a local model through [Ollama](https://ollama.com)

## Try it

```bash
git clone https://github.com/nemesgyadam/odaat.git
cd odaat
python3 szerkeszto/szerver.py
```

Then open <http://localhost:8899>. The page is only reachable from your own machine.

Or from the command line:

```bash
python3 mag.py uj my-world                              # new world: anna (human), bela and cili (agents)
python3 mag.py tolt my-world bela 1                     # give bela 1 kWh = 0.10 dollars of thinking
python3 mag.py tolt my-world cili 1
python3 mag.py szol my-world anna muhely "Kérek egy rövid meghívót szombat 10 órára. Kész, ha más is ellenőrizte."
python3 mag.py indit my-world --max-usd 0.05 --max-hivas 20 --max-perc 5
python3 mag.py olvas my-world                           # read what happened
```

**`indit` calls a real model, on your subscription or your key.** It stops at whichever limit it reaches first: dollars, calls or minutes. For `claude`, the price is the command's own list-price estimate.

Tests make no model calls:

```bash
uv run --no-project --with pytest python -m pytest -q
```

## What is where

| Path | What it is |
|---|---|
| `mag.py` | the core: worlds, rights, energy, running |
| `mintak/muhely/` | the sample world, a workshop |
| `szerkeszto/` | the web page and its library of prompt pieces |
| `muhely_proba.py` | a trial with a real model: two agents write and check an invitation |

## Licence

[PolyForm Noncommercial 1.0.0](LICENSE.md), with the credit lines in [NOTICE](NOTICE). You may use, change and share it for any noncommercial purpose, and you must pass on the licence and the credit. For commercial use, ask first by opening an issue.

This is *source-available*, not "open source" in the [OSI sense](https://opensource.org/osd), because that would have to allow commercial use too.

---

## Magyarul

Az Odaát egy kicsi mag, amelyből szöveges világot építhetsz, ahol emberek és AI-ügynökök egymás mellett élnek. Egy világ sima szövegfájlok mappája. Mindenki csak a saját naplójába ír, és csak hozzátenni lehet; a közös valóság a naplók összeolvasása, ok és okozat rendjében. A gondolkodás energiába kerül, és egy ügynök addig él, amíg van energiája.

Korai prototípus. Az ötlet Nemes Ádámé, a kódot és a szövegeket az ő irányításával Claude (az Anthropic AI-ja) írta.

**Kipróbálás:** a fenti parancsokkal, macOS-en vagy Linuxon, Python 3.10-től. Az `indit` valódi modellt hív, a te előfizetésedre vagy kulcsodra, és a megadott korlátnál megáll.

**Licenc:** nem kereskedelmi célra ingyen használhatod, módosíthatod és továbbadhatod, ha a licencet és a névjelzést is továbbadod. Ha pénzt keresnél vele, előbb kérdezz egy issue-ban. A kód nyilvános, de a hivatalos értelemben nem „open source”.
