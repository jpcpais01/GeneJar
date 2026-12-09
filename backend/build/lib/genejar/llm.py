"""Claude API access for GeneJar (the 'why' stories and the sidekick agent).

Credentials resolve the standard way (ANTHROPIC_API_KEY, or a profile from `ant auth login`),
or from a key saved in GeneJar's local settings. Only summaries of results are sent to
Claude (gene names, statistics, gene-set names); raw count matrices never leave the machine.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import anthropic

CONFIG_PATH = Path(os.environ.get("GENEJAR_DATA", Path.home() / ".genejar")) / "config.json"
DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def load_config() -> dict:
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text())
        except json.JSONDecodeError:
            return {}
    return {}


def save_config(**kw) -> dict:
    cfg = load_config()
    cfg.update({k: v for k, v in kw.items() if v is not None})
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, indent=1))
    try:
        os.chmod(CONFIG_PATH, 0o600)
    except OSError:
        pass
    return cfg


def model() -> str:
    return load_config().get("model") or os.environ.get("GENEJAR_MODEL") or DEFAULT_MODEL


_client: anthropic.Anthropic | None = None
_client_key: str | None = None


def client() -> anthropic.Anthropic | None:
    """Return a client, or None when no credentials are configured."""
    global _client, _client_key
    key = load_config().get("api_key")
    if _client is not None and _client_key == key:
        return _client
    try:
        _client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        _client_key = key
    except Exception:  # noqa: BLE001 - missing credentials raise at construction in some SDK versions
        _client = None
    return _client


def available() -> bool:
    if load_config().get("api_key") or os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return client() is not None
    # an `ant auth login` profile also works with the zero-arg client
    prof = Path.home() / ".config" / "anthropic"
    return prof.exists() and client() is not None


def status() -> dict:
    cfg = load_config()
    return {"available": available(), "model": model(),
            "source": "settings" if cfg.get("api_key") else ("environment" if os.environ.get("ANTHROPIC_API_KEY") else
                                                              ("profile" if available() else None))}


class LLMError(RuntimeError):
    pass


def structured(system: str, prompt: str, schema: dict, effort: str = "high", max_tokens: int = 16000) -> dict:
    """One Claude call that must return JSON matching `schema`."""
    c = client()
    if c is None:
        raise LLMError("Claude is not connected. Add an API key in Settings.")
    try:
        with c.beta.messages.stream(
            model=model(),
            max_tokens=max_tokens,
            betas=[FALLBACK_BETA],
            fallbacks="default",
            thinking={"type": "adaptive"},
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            system=system,
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            resp = stream.get_final_message()
    except anthropic.AuthenticationError as e:
        raise LLMError("The Claude API key was rejected. Check it in Settings.") from e
    except anthropic.RateLimitError as e:
        raise LLMError("Claude is rate-limited right now. Try again in a minute.") from e
    except anthropic.APIStatusError as e:
        raise LLMError(f"Claude API error ({e.status_code}): {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise LLMError("Couldn't reach the Claude API. Check the internet connection.") from e
    if resp.stop_reason == "refusal":
        raise LLMError("Claude declined this request.")
    text = next((b.text for b in resp.content if b.type == "text"), None)
    if not text:
        raise LLMError("Claude returned no answer.")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError("Claude's answer was cut off; try again.") from e
