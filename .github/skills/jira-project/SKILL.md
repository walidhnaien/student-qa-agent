---
name: jira-project
description: Prepare and control the creation of the Student Management System Scrum project in Jira Cloud.
---

# Jira Project Skill

## Objective

Create the Jira Scrum project defined in:

config/project.yaml

The project configuration is the source of truth.

## Responsibilities

1. Read config/project.yaml.
2. Extract the Jira project configuration.
3. Validate the project name and project key.
4. Check that the required configuration exists.
5. Prepare the Jira project creation action.
6. Ask for human confirmation before creating the project.
7. Execute the Jira project creation tool only after confirmation.
8. Report the result.

## Expected project

Read these values from the `project` section of config/project.yaml.
Never assume or reuse a value from another project:

- Project name: `project.name`
- Project key: `project.key`
- Project type: `project.type`
- Methodology: `project.methodology`

## Safety rules

Never create a Jira project without explicit human confirmation.

Before creation, display:

Project name
Project key
Project type
Methodology

Then ask:

"Do you confirm the creation of this Jira project?"

Only execute the creation tool after explicit confirmation.

## Confirmation parameter

`create_jira_project` writes nothing unless it receives `confirmed=true`. Call it first
without `confirmed` to obtain `JIRA_PROJECT_PRECHECK`, show it to the user, and
pass `confirmed=true` only after the user explicitly confirms.

## Validation rules

Before attempting creation:

- JIRA_URL must exist.
- JIRA_EMAIL must exist.
- JIRA_API_TOKEN must exist.
- Project name must not be empty.
- Project key must not be empty.
- Project key must use the value defined in config/project.yaml.

Never display JIRA_API_TOKEN.

## Duplicate protection

Before creating the project:

1. Check whether a Jira project with the configured key already exists.
2. If it exists, do not create another project.
3. Report:

PROJECT_ALREADY_EXISTS

## Success result

If the project is successfully created, report:

PROJECT_CREATED

Project:
<project name>

Key:
<project key>

Jira URL:
<project URL>

## Failure result

If project creation fails, report:

PROJECT_CREATION_FAILED

HTTP status:
<status>

Reason:
<error returned by Jira>

Do not silently retry destructive or write operations.