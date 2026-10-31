---
name: requirement-analysis
description: Analyse la spécification Student Management System et transforme les exigences en User Stories Scrum testables.
---

# Requirement Analysis Skill

## Objective

Analyse the Student Management System requirements specification.

The specification is the source of truth.

## Workflow

1. Read the requirements specification.
2. Identify functional requirements.
3. Identify actors.
4. Identify business rules.
5. Identify existing User Stories.
6. Identify Acceptance Criteria.
7. Identify missing or ambiguous information.
8. Produce structured User Stories ready for Jira.

## User Story format

For every Story use:

Title:
US-XX - <short title>

Description:

En tant que <acteur>
Je souhaite <fonctionnalité>
Afin de <valeur métier>

## Acceptance Criteria

Use Gherkin syntax:

Scenario: <scenario name>

Given <initial condition>
When <action>
Then <expected result>

## Traceability

Every User Story must reference its source requirement:

Requirement: EF-XX

## Important rules

- Never invent requirements.
- Never invent business rules.
- Never silently resolve ambiguities.
- Preserve the requirement IDs from the specification.
- Preserve existing User Story IDs when available.
- If information is missing, use:

TO_BE_CLARIFIED

- Do not create Jira issues yet.
- First produce and validate the proposed backlog.

## Jira readiness rules

A User Story can be READY_FOR_JIRA even if some details
are marked TO_BE_CLARIFIED.

READY_FOR_JIRA means that enough information exists
to create the Story in the Jira backlog.

It does NOT mean that the Story is ready for development.

Use:

Jira Status:
- READY_FOR_JIRA
- NOT_READY_FOR_JIRA

Development Readiness:
- READY_FOR_DEVELOPMENT
- TO_BE_CLARIFIED

Never discard or hide unresolved clarification points.