# Installation

## Prerequisites

- Python 3.10 or later
- Java 17
- Maven 3.9 or later
- Visual Studio Code with GitHub Copilot Chat
- Access to the Jira project configured in `config/project.yaml`

Chrome is required to run the Selenium UI tests in the automation repository.
Selenium Manager resolves the browser driver.

## Configure the agent

1. Create a local Python virtual environment and install the dependencies:

   ```powershell
   py -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. Copy `.env.example` to `.env` and set your Jira URL, account email, and API
   token. If Jenkins security is enabled, set `JENKINS_USER` in the local
   process environment and store the matching Jenkins API token in
   `%USERPROFILE%\.jenkinsToken`. Restrict access to that file to the account
   running the MCP server and administrators. Never put the Jenkins token in
   `.env`, `mcp.json`, project configuration, source code, or chat.
3. Copy `config/project.example.yaml` to `config/project.yaml` if setting up a
   different project. Keep `project.key` as the canonical Jira project key and
   set `automation.github_owner` to the GitHub account that owns the configured
   automation repository.
4. Open this repository as a workspace in VS Code. Review `.vscode/mcp.json`
   and update its Python executable path if it differs on your machine.
5. Reload the VS Code window so the Jira and Jenkins MCP servers are registered.

The Jenkins MCP server reads an optional Jenkins API token from
`Path.home() / ".jenkinsToken"` and uses `JENKINS_USER` as the username. It
only sends credentials to HTTPS endpoints or trusted localhost. The server
provides read-only connection, job, and build status checks, plus the
controlled `trigger_jenkins_job`, `create_branch_test_job`, and
`update_branch_test_job` operations.
Set `jenkins.n8n_webhook_credential_id` to a Jenkins Username/Password
credential ID matching the n8n webhook's Basic Auth credential. The secret
stays in Jenkins; the branch pipeline binds it only for the webhook request and
does not print it.
Before using the trigger,
present a `JENKINS_BUILD_PRECHECK` with the Jenkins URL, job, target branch,
parameterization, GitHub repository, remote branch existence and latest commit,
previous Jenkins build, and the exact operation proposed. Then stop and request
explicit human confirmation. Do not call the trigger before that confirmation.
The trigger accepts only the configured job or jobs explicitly listed under
`jenkins.allowed_jobs` in `config/project.yaml`, validates the job is buildable,
and forwards a branch only when its parameter exists in the live job metadata.
It detects `BRANCH_NAME` automatically; a different parameter name must be
explicitly configured as `jenkins.branch_parameter` and must also exist in the
live job metadata. Additional allowed job names must be explicitly listed in
`jenkins.allowed_jobs`. The trigger does not modify job configuration.

The `create_branch_test_job` tool is the only supported job-creation path. It
accepts a Jira key and matching `test/{JIRA_KEY}` branch, derives the Jenkins
job name, verifies the branch exists in the configured automation repository,
and creates a new job from the `student-ci-test` Pipeline template without
changing that source job. First call it without confirmation to review the
`JENKINS_JOB_CREATION_PRECHECK`; call it again with `confirmed=true` only
after explicit human authorization. It is restricted to trusted localhost
over HTTP, refuses to overwrite an existing job, and never starts a build.

## Use the agent without an IDE

Install GitHub Copilot CLI with `winget install GitHub.Copilot`, then run
`copilot --agent student-qa` from this folder. Copilot CLI reads its MCP
servers from `.mcp.json`, not from `.vscode/mcp.json`; update the absolute
paths in `.mcp.json` if Python or this repository is located elsewhere.

For a scripted workflow, run these commands in order:

```powershell
python workflow\run_agent.py analyser
python workflow\run_agent.py verifier
python workflow\run_agent.py creer
```

The Jira project must already exist. If it does not, create it first with
`python scripts\jira\create_project.py`. The `Jenkinsfile` runs the same steps
with a manual approval.

## Clone the sibling repositories

From the `GENAI` parent directory, clone the application and test repositories
separately. Their repository names are configured in `config/project.yaml`.
The test repository README describes its own setup and Maven commands.

Start the application and its dependencies using the application repository's
documented instructions before running UI automation.
