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

## User Story estimation

The `user-story-estimation` skill estimates Jira Stories with the restricted
scale `1, 2, 3, 5`. It analyses repository evidence, dependencies, modification
scope and unit-testing complexity, then compares the result with the persistent
baseline in `config/estimation-baseline.json`.

Estimation is read-only until explicit approval. Story Point updates use
`update_jira_story_points(issue_key, proposed_points, confirmed=false)`; the
tool dynamically discovers the Jira Story Points field and refuses to write
without `confirmed=true` or for completed issues.

## Security

Never commit `.env` or paste Jira API tokens into project configuration.
Configure secrets locally and keep them out of source control.
