---
name: jenkins
description: "Use for read-only Jenkins checks and explicitly confirmed branch-job creation or build triggering through the local Student QA MCP server."
---

# Jenkins Integration Skill

## Objective

Inspect Jenkins for the project configured in `config/project.yaml`.

## Tools

Use these local MCP tools:

- `test_jenkins_connection`
- `get_jenkins_job`
- `get_jenkins_last_build`
- `get_jenkins_build_status`
- `trigger_jenkins_job` (controlled write; only after the confirmation
  workflow below)
- `create_branch_test_job` (restricted to a new Student QA branch job; only
  after presenting its creation precheck and receiving explicit confirmation)

## Workflow

1. Read the configured Jenkins URL and job name from `config/project.yaml`.
2. Check connectivity when requested or when connection state is unknown.
3. Retrieve the configured job or build details needed to answer the request.
4. Report the returned status, including authentication, permission, missing-job,
   and no-build conditions.

## Build trigger confirmation workflow

Before any real build, gather and present all of the following in a
`JENKINS_BUILD_PRECHECK`:

- Jenkins URL
- Target job and target branch
- Whether the job is parameterized and the actual branch parameter, if any
- GitHub repository
- Whether the target branch exists remotely and its latest remote commit
- Previous Jenkins build
- Exact Jenkins operation proposed

If the target branch cannot be passed through a parameter supported by the live
job, do not claim the requested branch will be built and do not trigger it.
After presenting the complete precheck, stop and request explicit human
confirmation. Call `trigger_jenkins_job` only after that confirmation, passing
the exact job and, when supported, branch, with `confirmed=true`. Never infer
confirmation from the request to prepare a precheck.

## Branch-job creation confirmation workflow

`create_branch_test_job` is the only supported job-creation operation. It
accepts a Jira key and matching `test/{JIRA_KEY}` branch and derives the job
name; never supply an arbitrary job name or repository. It verifies the branch
exists in the configured automation repository, uses `student-ci-test` only as
an inline Pipeline template, and refuses to overwrite an existing target.

Call it first without confirmation to obtain
`JENKINS_JOB_CREATION_PRECHECK`. Review the target name, repositories,
branches, remote commit, source job, and exact operation with the user. Call
again with `confirmed=true` only after explicit human authorization. Creation
is restricted to trusted localhost while Jenkins uses HTTP. It creates a job
only; never trigger a build as part of this workflow. Never modify the source
job.

## Security and scope

- Connection, job, and build inspection tools are read-only and use HTTP GET.
- `trigger_jenkins_job` is the build-trigger write tool. Never trigger a build
  before the precheck and explicit confirmation above.
- `create_branch_test_job` can create only the generated Student QA branch
  job after its own precheck and explicit confirmation.
- Never modify an existing Jenkins job or the source job.
- Never ask the user to paste a token into chat.
- Use `JENKINS_USER` only as the username; the MCP reads its token from
  `Path.home() / ".jenkinsToken"`. Never request or print the token.
- Do not report, log, or echo credentials.
- Use Jenkins credentials only with HTTPS, except for a trusted localhost
  instance.
- Do not treat an unavailable connection or unknown build result as success.
