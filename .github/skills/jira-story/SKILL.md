---
name: jira-story
description: Create validated User Stories in Jira from requirements analysis.
---

# Jira Story Skill

## Objective

Create Jira User Stories in the project defined in:

config/project.yaml

User Stories must originate from the requirements specification.

Never invent a User Story.

## Source of truth

The requirements specification is the functional source of truth.

The requirement-analysis skill must be used to identify:

- Functional Requirement
- User Story ID
- User Story title
- Description
- Acceptance Criteria
- Clarification points

## Story format

Every Jira Story must contain:

### Summary

US-XX - <title>

### Description

Requirement:
EF-XX

User Story:

En tant que <acteur>
Je souhaite <fonctionnalité>
Afin de <valeur métier>

Acceptance Criteria:

Scenario: <scenario>

Given <condition>
When <action>
Then <expected result>

Clarifications:

<clarification points if applicable>

## Traceability

Every Story must reference its source requirement.

Example:

Requirement: EF-01

Story:
US-01

Never remove requirement IDs.

## Duplicate protection

Before creating a Story:

1. Search the target Jira project.
2. Check whether the User Story ID already exists.
3. If it exists, do not create another issue.
4. Report:

STORY_ALREADY_EXISTS

## Human-in-the-Loop

Creating Jira Stories is a write operation.

Before creating Stories:

1. Generate the proposed Stories.
2. Display the Stories to the user.
3. Display the number of Stories that will be created.
4. Ask for explicit confirmation.

Ask:

"Do you confirm the creation of these Jira Stories?"

Do not call the Jira Story creation tool with `confirmed=true` until the user
explicitly confirms.

## Confirmation parameter

`create_jira_story` writes nothing unless it receives `confirmed=true`. Call it first
without `confirmed` to obtain `JIRA_STORY_PRECHECK`, show it to the user, and
pass `confirmed=true` only after the user explicitly confirms.

## Creation rules

- Create only Stories supported by the specification.
- Do not invent missing requirements.
- Do not silently resolve ambiguities.
- Preserve US-XX identifiers.
- Preserve EF-XX traceability.
- Preserve Acceptance Criteria.
- Preserve TO_BE_CLARIFIED information.
- Do not create subtasks during this phase.

## Expected project

Use the project key defined at `project.key` in config/project.yaml.

## Expected backlog from current specification

The current specification contains:

US-01
US-02
US-03
US-04
US-05
US-06

EF-07 does not currently have a dedicated User Story.

Do not invent US-07.

## Success result

For each successfully created Story report:

STORY_CREATED

Story:
<US-ID>

Jira Key:
<issue-key>

Summary:
<summary>

At the end report:

STORIES_CREATED: <number>

## Failure

If creation fails report:

STORY_CREATION_FAILED

Story:
<US-ID>

Reason:
<error>

Do not silently retry a failed write operation.

## MCP Tool Input Rules

When calling create_jira_story:

- story_id contains only the Story identifier.
- Example: US-01

- summary contains only the Story title.
- Example: Créer un étudiant

Never include the Story ID inside the summary parameter.

Correct:

story_id: US-01
summary: Créer un étudiant

Incorrect:

story_id: US-01
summary: US-01 - Créer un étudiant

The MCP tool is responsible for constructing the final Jira summary:

US-01 - Créer un étudiant