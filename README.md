# TempoLab

TempoLab is a verification-first chess study copilot. Stockfish generates deterministic evals, candidate moves, and decisive principal variations; versioned RAG retrieves chess context; an LLM produces structured coaching. Every chess claim traces to engine output or verified sources.

# Project Philosophy

TempoLab never treats an LLM as an authoritative chess engine. It builds a response using the quantatative evaluation retrieved from stockfish, and instructional reasoning originated from cited sources, or otherwise explicitly labeled as generated guidance.

## Engine evaluation suite

The analyzer includes ten synthetic mate-in-one positions: five for White and five for Black. Each has one checkmating move, which is independently checked using python-chess before Stockfish is evaluated. The suite checks the engine's move and mate score at depth 8; it does not measure general chess strength or coaching quality.

From `services/analyzer`, run:

```powershell
uv run python -m evaluation.run
```

The command prints each result and exits with a nonzero status if any position fails. It requires the Stockfish executable configured in `app/engine.py`. The regular Python tests validate the positions without starting Stockfish.

## AI coaching

Every analyzed move gets a label from Stockfish's numbers alone (`app/classify.py`): **blunder**, **mistake**, **good**, **great** (the only good move) or **brilliant** (a sound piece sacrifice). Selecting any move offers coaching with a preset for its label. Blunders and mistakes explain what went wrong; good, great and brilliant moves explain why the move works.

The coach is DeepSeek, and it never decides what is true. Code builds the prompt from Stockfish's lines, and a verifier (`app/coaching/verifier.py`) checks every move and citation in the reply. The recommended move must be Stockfish's, lines must follow Stockfish's lines, moves named in the text must come from those lines, and citations must match the sources given. A reply that fails is sent back once with the problems; if it fails again, it is withheld.

Each note can cite three kinds of evidence, all picked by code:

- **Teaching passages** from public-domain books and Wikibooks, retrieved with BM25 by the position's themes (`app/coaching/retriever.py`).
- **Master games** that reached the same position, from Lumbra's Gigabase (`app/coaching/master_games.py`).
- **Practice puzzles** on the mistake's theme near the player's rating, from the Lichess puzzle database (`app/coaching/puzzles.py`).

The web app remembers recently shown sources so later lessons pick different ones.

### Setup

From `services/analyzer`:

1. Create `.env` with your key from platform.deepseek.com (`.env` is git-ignored):

   ```
   DEEPSEEK_API_KEY=sk-...
   ```

2. Optional data, all saved under `data/raw/` (git-ignored). Coaching works without it, minus that kind of evidence.

   - **Master games:** download "OTB Elite - ELO > 2400" from Lumbra's Gigabase, extract the `.7z` into `data/raw/`, then build the index (about 3 minutes):

     ```powershell
     uv run python -m app.coaching.master_games data/raw/LumbrasGigabase_OTB_ELO2400.pgn
     ```

   - **Puzzles:** download `lichess_db_puzzle.csv.zst` from database.lichess.org into `data/raw/`, then:

     ```powershell
     uv run python -m app.coaching.puzzles data/raw/lichess_db_puzzle.csv.zst
     ```

3. Start the backend with the key loaded:

   ```powershell
   uv run --env-file .env fastapi dev app/main.py
   ```

The teaching passages ship with the repo in `data/library/`. To rebuild them, put the source files listed in `data/sources.json` into `data/raw/` and run `uv run python -m app.coaching.ingest`.

### Coaching accuracy check

To see how often the coach's notes pass the verifier, save an analysis from the web app and run:

```powershell
uv run --env-file .env python -m evaluation.coaching path/to/tempolab-analysis.json --limit 10
```

It coaches each move through the real pipeline and prints the pass rate, first-try rate and citation rate per label. Each move costs one or two DeepSeek calls.

### Sources and licenses

| Source                                              | License                       | Used for                  |
| --------------------------------------------------- | ----------------------------- | ------------------------- |
| Capablanca, Lasker and Staunton (Project Gutenberg) | Public domain in the USA      | Teaching passages         |
| Chess, Wikibooks contributors                       | CC BY-SA 4.0                  | Teaching passages         |
| Lumbra's Gigabase, OTB Elite 2400+                  | CC BY-NC 4.0 (non-commercial) | Master games (moves only) |
| Lichess puzzle database                             | CC0                           | Practice puzzles          |

The web app shows the credit for each source next to what it cites.
