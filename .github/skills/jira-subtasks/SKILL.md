---
name: jira-subtasks
description: Create the standard QA and development subtasks for an existing Jira Story.
---

# Jira Subtasks Skill

## Objective

Create the standard project subtasks under an existing Jira Story.

The subtask configuration is defined in:

config/project.yaml

## Source of truth

The list of required subtasks must come from:

config/project.yaml

Expected configuration:

subtasks:
  - Development
  - Unit Test
  - Integration Test
  - System Test Manual
  - System Test Automation

Never invent additional subtasks.

## Required subtasks

Each Jira Story must contain exactly these five subtasks:

1. Development
2. Unit Test
3. Integration Test
4. System Test Manual
5. System Test Automation

## Parent relationship

Every subtask must be attached to the correct parent Story.

Example:

Parent:
<PROJECT_KEY>-1

Subtasks:

Development
Unit Test
Integration Test
System Test Manual
System Test Automation

Never create an orphan subtask.

## Traceability

The parent Jira Story is the primary traceability reference.

Example:

EF-01
  -> US-01
      -> <PROJECT_KEY>-1
          -> Development
          -> Unit Test
          -> Integration Test
          -> System Test Manual
          -> System Test Automation

Do not create a new User Story during this phase.

## Duplicate protection

Before creating a subtask:

1. Check the existing subtasks of the parent Story.
2. Compare the requested subtask title with existing subtasks.
3. If the same subtask already exists, do not create another one.

Return:

SUBTASK_ALREADY_EXISTS

Parent:
<parent-key>

Subtask:
<subtask-title>

Jira Key:
<existing-key>

## Human-in-the-Loop

Creating subtasks is a Jira write operation.

Before creating subtasks:

1. Display the parent Story.
2. Display the five proposed subtasks.
3. Display the number of subtasks to create.
4. Ask for explicit confirmation.

Ask:

"Do you confirm the creation of these Jira subtasks?"

Do not call create_jira_subtask with `confirmed=true` until the user explicitly
confirms.

## Confirmation parameter

`create_jira_subtask` writes nothing unless it receives `confirmed=true`. Call it first
without `confirmed` to obtain `JIRA_SUBTASK_PRECHECK`, show it to the user, and
pass `confirmed=true` only after the user explicitly confirms.

## Creation order

Create subtasks in this order:

1. Development
2. Unit Test
3. Integration Test
4. System Test Manual
5. System Test Automation

## Failure handling

Create subtasks sequentially.

If one subtask creation fails:

- stop immediately;
- do not silently retry;
- do not continue with the remaining subtasks.

Return:

SUBTASK_CREATION_FAILED

Parent:
<parent-key>

Subtask:
<subtask-title>

Reason:
<error>

## Success result

For each successfully created subtask return:

SUBTASK_CREATED

Parent:
<parent-key>

Subtask:
<subtask-title>

Jira Key:
<jira-key>

At the end report:

SUBTASKS_CREATED: <number>

## Safety rules

- Never create subtasks without a parent Story.
- Never invent a subtask type.
- Never create additional Stories.
- Never modify the parent Story.
- Never modify Acceptance Criteria.
- Never modify requirements.
- Never silently retry a failed write operation.