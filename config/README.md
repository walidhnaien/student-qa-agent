# Project configuration

`project.yaml` is the active configuration read by the agent and Jira
integrations. Keep `project.key` as the single source of truth for the Jira
project key; do not duplicate it under `jira`.

To configure another project, copy `project.example.yaml` to `project.yaml`
and update the project, requirements, repository, application, automation, and
Jenkins values. Keep credentials in the local `.env` file, never in YAML.

The configured repositories are separate Git repositories. The automation
repository is a sibling of this agent repository in the local `GENAI` folder.
