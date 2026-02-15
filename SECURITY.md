# Security Policy

## Supported Versions

This project currently supports the latest version on the default branch.

## Reporting A Vulnerability

Please do not post security vulnerabilities publicly first.

When reporting, include:

- Vulnerability type and impact
- Reproduction steps / proof of concept
- Affected files/endpoints
- Suggested mitigation (if available)

## Security Notes For Users

- Never commit real secrets (`OPENAI_API_KEY`, credentials, tokens)
- Use environment variables for sensitive configuration
- Validate and review generated SQL in logs when running with LLM mode
- Run behind trusted network controls if exposing beyond localhost

## Scope

Typical in-scope areas:

- Unsafe SQL execution behavior
- Auth/secret leakage in logs or responses
- Dependency risks that enable remote code execution
- Data exposure bugs in API routes
