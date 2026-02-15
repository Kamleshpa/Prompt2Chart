# Contributing

Thanks for your interest in contributing.

## Ways To Contribute

- Report bugs
- Improve docs
- Add dataset/schema examples
- Improve SQL planning and charting
- Add tests and performance improvements

## Local Setup

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server.py
```

Optional (LLM mode):

```bash
export OPENAI_API_KEY="your_key"
export OPENAI_MODEL="gpt-4o-mini"
```

## Development Workflow

1. Fork repository
2. Create a feature branch
3. Make focused changes
4. Verify app works locally
5. Open PR with clear summary and test notes

## Pull Request Guidelines

- Keep PRs small and focused
- Update `README.md` for behavior/config changes
- Avoid breaking existing API routes unless discussed
- Include repro steps for bug fixes
- Include before/after screenshots for UI changes

## Code Guidelines

- Prefer clear, readable code over clever code
- Keep user-facing errors actionable
- Preserve backward compatibility for saved pins/layout when possible
- Do not commit secrets (`OPENAI_API_KEY`, `.env`, tokens)

## Testing Checklist

Before submitting, verify:

- App starts and loads UI
- Chat query works in fallback mode
- Chat query works in LLM mode (if key is configured)
- Pin, remove, drag, and resize widgets work
- Dataset switching works
- Logs are written to `logs/app.log`

## Security

If you discover a security issue, do not open a public issue first.
Please follow `SECURITY.md`.
