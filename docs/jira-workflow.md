# Jira workflow

The Jira project key is configured once, at `project.key` in
`config/project.yaml`. The `jira` section controls whether Jira project,
Story, and subtask creation is enabled in the project configuration.

## Requirements and Stories

Use the requirements specification referenced by `requirements.source` as the
source of truth. Preserve requirement and Story identifiers, write
acceptance criteria in Gherkin, and mark unresolved details as
`TO_BE_CLARIFIED`. Never invent requirements to fill gaps.

## Jira writes

Jira reads and Jira writes are separate activities. Before creating or
changing Jira items:

1. The user must explicitly request the operation.
2. Verify the target project or parent issue and check for existing items.
3. Show the planned changes and their count.
4. Obtain explicit confirmation before writing.

For standard Story subtasks, use the list in `subtasks` and create only missing
children under the verified parent Story.

For a Story's automation work, associate the test work with its
`System Test Automation` subtask; do not create another Story.
