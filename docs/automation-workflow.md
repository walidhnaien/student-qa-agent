# Test automation workflow

The application and its automated UI tests are separate sibling repositories:

- Application: `application.repository`
- UI automation: `automation.repository`

These values are configured in `config/project.yaml`. Keep Cucumber/Selenium
tests in the automation repository; do not place them in the application
source repository.

## Preparing automation for a Jira Story

1. Read the Story and its Acceptance Criteria from Jira.
2. Verify the `System Test Automation` child exists for that Story.
3. Inspect the test repository's framework, dependencies, and conventions.
4. Map the acceptance criteria to UI behavior and use stable accessible
   selectors or application test IDs.
5. Record any unknown behavior as `TO_BE_CLARIFIED`; do not infer product
   rules.
6. Implement and run the focused test locally after explicit user request.
7. Create a branch using `automation.branch_pattern` only when explicitly
   requested.
8. Commit only when explicitly requested, after reviewing the staged changes.
   Never push unless explicitly requested.

## Running the local Maven tests

Start the application and its dependencies first. From the root of the
automation repository, run:

```powershell
mvn clean test
```

For headless Chrome, run `mvn clean test -Dheadless=true`. To target another
frontend URL, pass `-DbaseUrl=http://localhost:4200` with the Maven command.

The current student-creation scenario submits a real student to the running
application and has no automatic cleanup. Confirm the test database can accept
test data before running it; the created student may remain after the test.

## Per-Story Git workflow

Run these commands from the automation repository root, replacing the Jira key
and commit message as appropriate:

```powershell
git checkout -b test/STUA1-1
mvn clean test
git status --short
git diff --check
git add .
git diff --cached --check
git diff --cached
git commit -m "STUA1-1 Add automated test for student creation"
```

Review the staged diff and confirm it contains only intended test-project
changes before committing. `git add .` stages every non-ignored change in the
automation repository, so do not use it without checking `git status` first.
The `target/` directory is ignored. Branch creation and commits require the
user's explicit request; pushing is a separate action and is never implied by
a commit.

## Current Story: student creation

The reference application uses Angular form fields with IDs `firstName`,
`lastName`, `email`, and `classroom`; the first three are required and
classroom is optional in the inspected UI. The form shows a success message
and the student list renders a table. Refresh the student list before checking
that a newly created student appears. Verify these selectors against the
application version being tested before relying on them.

Use unique synthetic email addresses for test data. The acceptance criterion
requires the created student to appear in the list; it does not, by itself,
require a particular API status code or database query.

See the sibling test repository README for prerequisites and commands.
