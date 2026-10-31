# Student QA Agent

Agent workspace for analysing Student Management System requirements and
coordinating Jira and test-automation workflows.

## Project layout

- `config/project.yaml` contains the active project configuration.
- `config/project.example.yaml` is a sanitized starting point for another
  project.
- `.github/agents/` and `.github/skills/` contain the agent customizations.
- `MCP/` and `scripts/` contain Jira integrations and utilities.
- `docs/` describes installation and the Jira and automation workflows.
- The application and UI automation tests are separate sibling repositories:
  `student-management-system` and `student-management-tests`.

## Setup

See [docs/installation.md](docs/installation.md) for prerequisites, local
configuration, and how to connect the sibling repositories.

## Workflows

- [Jira workflow](docs/jira-workflow.md)
- [Test automation workflow](docs/automation-workflow.md)

## Security

Never commit `.env` or paste Jira API tokens into project configuration.
Configure secrets locally and keep them out of source control.
