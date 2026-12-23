# ☀️ Liwanag – Home Energy Guide

**SDG 7: Affordable and Clean Energy** · DS314 Introduction to Generative AI · Final Project

Liwanag ("light") is an AI chatbot that helps Filipino households, students, renters, and sari-sari / small-business owners understand their electricity bills, cut energy waste, and explore rooftop solar, net metering, and government energy programs.

## Selected SDG and use case
- **SDG 7 targets:** 7.1 (affordable access), 7.2 (renewable energy), 7.3 (energy efficiency).
- **Problem:** Philippine electricity is expensive, bills are hard to read, and people don't know which appliances cost the most, whether solar is worth it, or how net metering works.
- **Users:** ordinary households and small businesses with no technical background.
- **Can do:** explain energy concepts and PH rules, estimate appliance costs, estimate solar size/payback, compare appliance upgrades, find programs, remember the user's city/bill/rate during a chat.
- **Cannot do:** give wiring or installation instructions, quote prices, guarantee savings or program eligibility, give legal/financial/engineering advice, or answer non-energy topics.

## Project structure
| File | What it does |
|---|---|
| `app.py` | Gemini model, tool-calling loop, memory, and the web server |
| `tools.py` | `@tool` descriptions and the `TOOLS` list |
| `local_tools.py` | The Python functions that do the work |
| `rag.py`, `data/knowledge/` | Retrieval (9 documents, TF-IDF) |
| `prompts.py`, `guardrails.py` | System prompt and input guardrails |
| `config.py`, `.env` | Settings and your API key |
| `static/index.html` | Web interface |
| `tests/test_tools.py` | 31 offline tests |

## Setup
Requires Python 3.11+.
```bash
pip install -r requirements.txt
```
Open `.env` (or copy `.env.example` to `.env`) and put your Google AI Studio key after `GEMINI_API_KEY=`. `.env` is git-ignored.

## Running the chatbot
```bash
python app.py
# open http://127.0.0.1:8000
```
Run the tests (no API key needed): `python -m pytest -q`

## Deploying on Render
1. Push this folder to GitHub. `.env` is not uploaded.
2. On Render, create a Blueprint from `render.yaml`, or a Web Service with build command `pip install -r requirements.txt` and start command `uvicorn app:app --host 0.0.0.0 --port $PORT`.
3. Under **Environment**, add `GEMINI_API_KEY`.
4. Check that `/api/health` returns `{"status":"ok","llm_configured":true}`.

Free Render services sleep when idle, so open the link a minute before presenting.

## Data sources and honesty about data
- `data/knowledge/*.md`: **team-written summaries (synthetic / self-compiled)** based on general energy knowledge and public information (RA 9513, RA 11285, RA 11646, ERC/DOE news on net metering, IRENA solar capacity). Not official documents; verify with DOE, ERC, or your utility.
- `data/solar_potential_ph.csv`: **approximate planning values, not measurements.**
- `data/appliances.csv`: **approximate typical wattages and extra costs, synthetic.**
- `data/programs.json`: **short self-written program summaries**; always verify with the implementing agency.

## Known limitations
- Retrieval is keyword-based (TF-IDF), so unusual wording can miss relevant text; the bot then says it has no answer.
- Estimates use default assumptions (PHP 12/kWh, PHP 55,000/kW, 4.5 peak sun hours, 50% export credit) unless the user gives better numbers.
- Memory is per browser session and is lost when the server restarts or the chat is reset.
- Behaviour of the LLM (tool choice, refusals) can vary between runs and models.
- Knowledge base is small and may become outdated as rules change.
