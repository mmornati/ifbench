# Models and cost

The API track runs on [Inspect AI](https://inspect.aisi.org.uk/), so any Inspect provider works. Set the provider's key, install its SDK extra and pass the model id.

| Provider | Key | Extra | Example `--model` |
| --- | --- | --- | --- |
| Anthropic | `ANTHROPIC_API_KEY` | `anthropic` | `anthropic/claude-sonnet-5-5` |
| OpenAI | `OPENAI_API_KEY` | `openai` | `openai/gpt-6.1-terra` |
| Google (Gemini API) | `GOOGLE_API_KEY` | `google` | `google/gemini-3.5-flash` |
| OpenRouter (incl. open-weight models) | `OPENROUTER_API_KEY` | – | `openrouter/<vendor>/<model>` |
| Local (Ollama, vLLM) | – | – | `ollama/qwen3.6:27b` |

```bash
uv sync --extra anthropic
uv run ifbench run --pair github --model anthropic/claude-sonnet-5-5 --reps 5
```

## Cost

Cost comes from `src/ifbench/prices.yaml`, a dated price table with a source per model, including cache reads and writes. When a provider reports its own cost (OpenRouter), that value wins. Models missing from the table get no cost rather than a guess. Override the table with `IFBENCH_PRICES=path.yaml`.

On the subscription track the cost is what the same tokens would cost through the API, so arms stay comparable even though the subscription bills differently.
