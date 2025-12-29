# maan

Maan is a "man" alternative that uses an AI model to answer CLI questions and explain commands. It can pull local man pages for context and works with any OpenAI-compatible API by providing an API key and model name (plus an optional base URL).

## Install (editable)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Build once (zipapp)

Build a single executable file and place it on your PATH (requires Python 3 at runtime):

```bash
./scripts/build.sh
cp dist/maan ~/.local/bin/maan
```

Make sure `~/.local/bin` is on your `PATH`.

## Configure

Set config once:

```bash
maan config set --api-key "$MAAN_API_KEY"
```

Or use environment variables:

```bash
export MAAN_API_KEY="..."
# Optional: override the default model (gpt-4o-mini).
export MAAN_MODEL="gpt-4o-mini"
# Optional for non-OpenAI providers:
export MAAN_API_BASE="https://api.openai.com/v1"
```

Optional settings:

- `MAAN_TEMPERATURE` (float)
- `MAAN_MAX_TOKENS` (int)
- `MAAN_SYSTEM_PROMPT` (string)

Config precedence is CLI flags > environment variables > config file. The only required value is the API key; Maan defaults to `gpt-4o-mini` unless you override it.

## Usage

Ask a question:

```bash
maan "how do I find large files"
```

Ask about a command (Maan will include its man page if available):

```bash
maan git rebase --interactive
```

Skip man page lookup:

```bash
maan --no-man "explain awk basics"
```

Show a sanitized man page directly:

```bash
maan man ls
```

Show current config:

```bash
maan config show
```

## Notes

- The API must be compatible with the OpenAI Chat Completions format (`/chat/completions`).
- To use a different provider, set `MAAN_API_BASE` to that provider's base URL and pick the model name they expose.
