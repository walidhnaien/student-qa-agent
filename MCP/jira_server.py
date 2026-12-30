import os
import re
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer


# ==================================================
# MCP SERVER
# ==================================================

mcp = MCPServer(
    "student-qa-jira",
    description="Custom Jira tools for the Student QA Agent",
    version="1.0.0",
)


# ==================================================
# PATHS
# ==================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

ENV_FILE = PROJECT_ROOT / ".env"
CONFIG_FILE = PROJECT_ROOT / "config" / "project.yaml"

load_dotenv(dotenv_path=ENV_FILE, override=True)

# Every write tool returns a precheck ending with these lines, and writes
# nothing, unless it is called with confirmed=True.
CONFIRMATION_REQUIRED = (
    "Written to Jira: NO\n"
    "Explicit human confirmation required: YES"
)


# ==================================================
# HELPERS
# ==================================================

def get_jira_credentials():
    jira_url = os.getenv("JIRA_URL")
    jira_email = os.getenv("JIRA_EMAIL")
    jira_token = os.getenv("JIRA_API_TOKEN")

    if not all([jira_url, jira_email, jira_token]):
        raise RuntimeError(
            "Missing JIRA_URL, JIRA_EMAIL or JIRA_API_TOKEN"
        )

    return jira_url.rstrip("/"), jira_email, jira_token


def get_project_config():
    if not CONFIG_FILE.exists():
        raise FileNotFoundError(
            f"Project configuration not found: {CONFIG_FILE}"
        )

    with open(CONFIG_FILE, "r", encoding="utf-8") as file:
        config = yaml.safe_load(file)

    if not config or "project" not in config:
        raise RuntimeError(
            "Missing 'project' section in config/project.yaml"
        )

    project = config["project"]

    required_fields = [
        "name",
        "key",
        "type",
        "methodology",
    ]

    missing_fields = [
        field
        for field in required_fields
        if not project.get(field)
    ]

    if missing_fields:
        raise RuntimeError(
            "Missing project configuration fields: "
            + ", ".join(missing_fields)
        )

    return project


def get_subtask_type_id(jira_url, auth, project_key):
    """Return the ID of the subtask issue type of a Jira project."""

    response = requests.get(
        f"{jira_url}/rest/api/3/issue/createmeta/"
        f"{project_key}/issuetypes",
        auth=auth,
        headers={"Accept": "application/json"},
        timeout=30,
    )

    if response.status_code != 200:
        raise RuntimeError(
            "Subtask issue type lookup failed "
            f"(HTTP {response.status_code}): {response.text}"
        )

    subtask_types = [
        issue_type
        for issue_type in response.json().get("issueTypes", [])
        if issue_type.get("subtask") is True
    ]

    if not subtask_types:
        raise RuntimeError(
            f"No subtask issue type available in project {project_key}"
        )

    # A project may define several subtask types: prefer the standard one.
    standard_names = {"subtask", "sub-task", "sous-tâche"}

    for issue_type in subtask_types:
        if issue_type.get("name", "").lower() in standard_names:
            return issue_type["id"]

    if len(subtask_types) > 1:
        raise RuntimeError(
            "Several subtask issue types found and none is standard: "
            + ", ".join(str(t.get("name")) for t in subtask_types)
        )

    return subtask_types[0]["id"]


def adf_to_text(node):
    """Convert a Jira ADF document to plain text."""

    if not isinstance(node, dict):
        return ""

    node_type = node.get("type")

    if node_type == "text":
        return node.get("text", "")

    if node_type == "hardBreak":
        return "\n"

    text = "".join(
        adf_to_text(child) for child in node.get("content", [])
    )

    if node_type == "listItem":
        return f"- {text}"

    if node_type in ("paragraph", "heading", "codeBlock"):
        return f"{text}\n"

    return text


def discover_story_points_field(jira_url, auth, issue_key, fields):
    """Discover the UI-visible Story Points field without hardcoding an ID."""

    field_response = requests.get(
        f"{jira_url}/rest/api/3/field",
        auth=auth,
        headers={"Accept": "application/json"},
        timeout=30,
    )
    if field_response.status_code == 200:
        field_metadata = field_response.json()
        if not isinstance(field_metadata, list):
            field_metadata = []

        exact_candidates = [
            metadata
            for metadata in field_metadata
            if str(metadata.get("name", "")).strip().lower() == "story points"
        ]
        for metadata in exact_candidates:
            field_id = metadata.get("id")
            if field_id:
                return field_id, fields.get(field_id)

        estimate_candidates = [
            metadata
            for metadata in field_metadata
            if str(metadata.get("name", "")).strip().lower()
            == "story point estimate"
        ]
        for metadata in estimate_candidates:
            field_id = metadata.get("id")
            if field_id:
                return field_id, fields.get(field_id)

    for candidate_id, value in fields.items():
        normalized = candidate_id.lower()
        if "story" in normalized and "point" in normalized:
            return candidate_id, value

    edit_response = requests.get(
        f"{jira_url}/rest/api/3/issue/{issue_key}/editmeta",
        auth=auth,
        headers={"Accept": "application/json"},
        timeout=30,
    )
    if edit_response.status_code == 200:
        editable_fields = edit_response.json().get("fields", {})
        for candidate_id, metadata in editable_fields.items():
            name = str(metadata.get("name", "")).strip().lower()
            if name == "story points":
                return candidate_id, fields.get(candidate_id)
        for candidate_id, metadata in editable_fields.items():
            name = str(metadata.get("name", "")).strip().lower()
            if "story point" in name:
                return candidate_id, fields.get(candidate_id)

    return None, None


# ==================================================
# READ-ONLY TOOLS
# ==================================================

@mcp.tool()
def test_jira_connection() -> str:
    """Test Jira authentication without modifying Jira."""

    try:
        jira_url, jira_email, jira_token = (
            get_jira_credentials()
        )

        response = requests.get(
            f"{jira_url}/rest/api/3/myself",
            auth=(jira_email, jira_token),
            headers={"Accept": "application/json"},
            timeout=30,
        )

        if response.status_code == 200:
            user = response.json()

            return (
                "JIRA_CONNECTION_SUCCESS\n"
                f"User: {user.get('displayName')}\n"
                f"Account ID: {user.get('accountId')}"
            )

        return (
            "JIRA_CONNECTION_FAILED\n"
            f"HTTP status: {response.status_code}\n"
            f"Reason: {response.text}"
        )

    except Exception as e:
        return (
            "JIRA_CONNECTION_FAILED\n"
            f"Exception type: {type(e).__name__}\n"
            f"Reason: {str(e)}"
        )


@mcp.tool()
def get_jira_issue(issue_key: str) -> str:
    """
    Read a Jira issue: summary, type, status, parent, description
    (including Acceptance Criteria) and subtasks.
    Read-only operation.
    """

    try:
        issue_key = issue_key.strip()

        if not re.fullmatch(r"[A-Z][A-Z0-9_]+-\d+", issue_key):
            return (
                "ISSUE_LOOKUP_FAILED\n"
                f"Jira Key: {issue_key}\n"
                "Reason: Invalid Jira issue key."
            )

        jira_url, jira_email, jira_token = get_jira_credentials()

        response = requests.get(
            f"{jira_url}/rest/api/3/issue/{issue_key}",
            auth=(jira_email, jira_token),
            headers={"Accept": "application/json"},
            params={
                "fields":
                    "summary,issuetype,status,parent,"
                    "description,subtasks"
            },
            timeout=30,
        )

        if response.status_code != 200:
            return (
                "ISSUE_LOOKUP_FAILED\n"
                f"Jira Key: {issue_key}\n"
                f"HTTP status: {response.status_code}\n"
                f"Reason: {response.text}"
            )

        data = response.json()
        fields = data.get("fields", {})

        lines = [
            "ISSUE_FOUND",
            f"Jira Key: {data.get('key', issue_key)}",
            f"Type: {(fields.get('issuetype') or {}).get('name')}",
            f"Status: {(fields.get('status') or {}).get('name')}",
            f"Summary: {fields.get('summary')}",
        ]

        if fields.get("parent"):
            lines.append(f"Parent: {fields['parent'].get('key')}")

        description = adf_to_text(fields.get("description")).strip()
        lines += ["", "Description:", description or "(empty)"]

        lines += ["", "Subtasks:"]
        subtasks = fields.get("subtasks") or []

        for subtask in subtasks:
            subtask_fields = subtask.get("fields", {})
            lines.append(
                f"{subtask.get('key')} | "
                f"{subtask_fields.get('summary')} | "
                f"{(subtask_fields.get('status') or {}).get('name')}"
            )

        if not subtasks:
            lines.append("(none)")

        return "\n".join(lines)

    except Exception as e:
        return (
            "ISSUE_LOOKUP_FAILED\n"
            f"Jira Key: {issue_key}\n"
            f"Exception type: {type(e).__name__}\n"
            f"Reason: {str(e)}"
        )


@mcp.tool()
def search_jira_stories(jql: str = "", project_key: str = "") -> str:
    """
    Search Jira issues read-only. Use a JQL expression or project key.
    """

    try:
        jira_url, jira_email, jira_token = get_jira_credentials()
        clean_jql = jql.strip() or (
            f'project = "{project_key}" AND issuetype = Story'
            if project_key else ""
        )
        if not clean_jql:
            return "STORY_SEARCH_FAILED\nReason: Missing JQL or project key."

        response = requests.get(
            f"{jira_url}/rest/api/3/search/jql",
            auth=(jira_email, jira_token),
            headers={"Accept": "application/json"},
            params={
                "jql": clean_jql,
                "maxResults": 100,
                "fields":
                    "summary,issuetype,status,description,"
                    "parent,subtasks",
            },
            timeout=30,
        )
        if response.status_code != 200:
            return (
                "STORY_SEARCH_FAILED\n"
                f"HTTP status: {response.status_code}\n"
                f"Reason: {response.text}"
            )

        lines = ["STORIES_FOUND"]
        for issue in response.json().get("issues", []):
            fields = issue.get("fields", {})
            lines.append(
                f"{issue.get('key')} | "
                f"{(fields.get('issuetype') or {}).get('name')} | "
                f"{(fields.get('status') or {}).get('name')} | "
                f"{fields.get('summary')}"
            )
        if len(lines) == 1:
            lines.append("(none)")
        return "\n".join(lines)
    except Exception as e:
        return (
            "STORY_SEARCH_FAILED\n"
            f"Exception type: {type(e).__name__}\n"
            f"Reason: {str(e)}"
        )


@mcp.tool()
def get_story_points_field(issue_key: str) -> str:
    """
    Dynamically discover the Jira Story Points field for an issue.
    Read-only operation.
    """

    try:
        jira_url, jira_email, jira_token = get_jira_credentials()
        issue_response = requests.get(
            f"{jira_url}/rest/api/3/issue/{issue_key}",
            auth=(jira_email, jira_token),
            headers={"Accept": "application/json"},
            params={"fields": "*all"},
            timeout=30,
        )
        if issue_response.status_code != 200:
            return (
                "STORY_POINTS_FIELD_LOOKUP_FAILED\n"
                f"Jira Key: {issue_key}\n"
                f"HTTP status: {issue_response.status_code}\n"
                f"Reason: {issue_response.text}"
            )

        issue = issue_response.json()
        status = (
            (issue.get("fields", {}).get("status") or {}).get("name", "")
        )
        fields = issue.get("fields", {})

        field_id, current_value = discover_story_points_field(
            jira_url,
            (jira_email, jira_token),
            issue_key,
            fields,
        )
        if not field_id:
            return (
                "STORY_POINTS_FIELD_NOT_FOUND\n"
                f"Jira Key: {issue_key}\n"
                "Reason: No editable field named Story Points was found."
            )
        return (
            "STORY_POINTS_FIELD_FOUND\n"
            f"Jira Key: {issue_key}\n"
            f"Status: {status}\n"
            f"Field ID: {field_id}\n"
            f"Current Story Points: {current_value if current_value is not None else '(unset)'}"
        )
    except Exception as e:
        return (
            "STORY_POINTS_FIELD_LOOKUP_FAILED\n"
            f"Jira Key: {issue_key}\n"
            f"Exception type: {type(e).__name__}\n"
            f"Reason: {str(e)}"
        )


# ==================================================
# PROJECT CREATION IMPLEMENTATION
# ==================================================

def _create_jira_project(confirmed) -> str:

    jira_url, jira_email, jira_token = (
        get_jira_credentials()
    )

    project = get_project_config()

    project_name = project["name"]
    project_key = project["key"]
    project_type = project["type"]
    methodology = project["methodology"]

    # ----------------------------------------------
    # Validate methodology
    # ----------------------------------------------

    if methodology.lower() != "scrum":
        return (
            "PROJECT_CREATION_FAILED\n"
            f"Unsupported methodology: {methodology}"
        )

    # ----------------------------------------------
    # Check duplicate
    # ----------------------------------------------

    check_response = requests.get(
        f"{jira_url}/rest/api/3/project/{project_key}",
        auth=(jira_email, jira_token),
        headers={"Accept": "application/json"},
        timeout=30,
    )

    if check_response.status_code == 200:
        return (
            "PROJECT_ALREADY_EXISTS\n"
            f"Project: {project_name}\n"
            f"Key: {project_key}"
        )

    if check_response.status_code != 404:
        return (
            "PROJECT_CREATION_FAILED\n"
            f"Step: CHECK_EXISTING_PROJECT\n"
            f"HTTP status: {check_response.status_code}\n"
            f"Reason: {check_response.text}"
        )

    # ----------------------------------------------
    # Human confirmation
    # ----------------------------------------------

    if confirmed is not True:
        return (
            "JIRA_PROJECT_PRECHECK\n"
            f"Project: {project_name}\n"
            f"Key: {project_key}\n"
            f"Type: {project_type}\n"
            f"Methodology: {methodology}\n"
            f"{CONFIRMATION_REQUIRED}"
        )

    # ----------------------------------------------
    # Get current Jira user
    # ----------------------------------------------

    user_response = requests.get(
        f"{jira_url}/rest/api/3/myself",
        auth=(jira_email, jira_token),
        headers={"Accept": "application/json"},
        timeout=30,
    )

    if user_response.status_code != 200:
        return (
            "PROJECT_CREATION_FAILED\n"
            f"Step: GET_CURRENT_USER\n"
            f"HTTP status: {user_response.status_code}\n"
            f"Reason: {user_response.text}"
        )

    account_id = user_response.json()["accountId"]

    # ----------------------------------------------
    # Jira Scrum project
    # ----------------------------------------------

    payload = {
        "key": project_key,
        "name": project_name,
        "projectTypeKey": project_type,
        "projectTemplateKey":
            "com.pyxis.greenhopper.jira:gh-scrum-template",
        "leadAccountId": account_id,
    }

    # ----------------------------------------------
    # Create project
    # ----------------------------------------------

    create_response = requests.post(
        f"{jira_url}/rest/api/3/project",
        auth=(jira_email, jira_token),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=30,
    )

    if create_response.status_code == 201:
        data = create_response.json()

        created_key = data.get("key", project_key)

        return (
            "PROJECT_CREATED\n"
            f"Project: {project_name}\n"
            f"Key: {created_key}\n"
            f"Jira URL: {jira_url}/browse/{created_key}"
        )

    return (
        "PROJECT_CREATION_FAILED\n"
        f"Step: CREATE_PROJECT\n"
        f"HTTP status: {create_response.status_code}\n"
        f"Reason: {create_response.text}"
    )


# ==================================================
# WRITE TOOL
# ==================================================

@mcp.tool()
def create_jira_project(confirmed: bool = False) -> str:
    """
    Create the Jira Scrum project defined in
    config/project.yaml.

    The project is not created if its key already exists.
    Without confirmed=True, only a precheck is returned. Set
    confirmed=True only after explicit human confirmation.
    """

    try:
        return _create_jira_project(confirmed)

    except Exception as e:
        return (
            "PROJECT_CREATION_FAILED\n"
            f"Exception type: {type(e).__name__}\n"
            f"Reason: {str(e)}"
        )


@mcp.tool()
def create_jira_story(
    project_key: str,
    story_id: str,
    requirement_id: str,
    summary: str,
    description: str,
    acceptance_criteria: str,
    clarifications: str = "",
    confirmed: bool = False
) -> str:
    """
    Create one Jira Story.

    The Story content must come from requirements analysis.
    The tool checks for duplicates before creation.
    Without confirmed=True, only a precheck is returned. Set
    confirmed=True only after explicit human confirmation.
    """

    try:
        jira_url, jira_email, jira_token = get_jira_credentials()

        # ------------------------------------------
        # Basic validation
        # ------------------------------------------

        if not all([
            project_key,
            story_id,
            requirement_id,
            summary,
            description,
            acceptance_criteria
        ]):
            return (
                "STORY_CREATION_FAILED\n"
                f"Story: {story_id}\n"
                "Reason: Missing required Story information."
            )

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

        auth = (jira_email, jira_token)

        # ------------------------------------------
        # Duplicate protection
        # ------------------------------------------

        search_response = requests.get(
            f"{jira_url}/rest/api/3/search/jql",
            auth=auth,
            headers={"Accept": "application/json"},
            params={
                "jql":
                    f'project = "{project_key}" '
                    f'AND summary ~ "\\"{story_id}\\""',
                "maxResults": 10,
                "fields": "summary",
            },
            timeout=30,
            )

        if search_response.status_code != 200:
            return (
                "STORY_CREATION_FAILED\n"
                f"Story: {story_id}\n"
                "Step: CHECK_DUPLICATE\n"
                f"HTTP status: {search_response.status_code}\n"
                f"Reason: {search_response.text}"
            )

        issues = search_response.json().get("issues", [])

        for issue in issues:
            existing_summary = (
                issue.get("fields", {}).get("summary", "")
            )

            if story_id.lower() in existing_summary.lower():
                return (
                    "STORY_ALREADY_EXISTS\n"
                    f"Story: {story_id}\n"
                    f"Jira Key: {issue.get('key')}\n"
                    f"Summary: {existing_summary}"
                )

        # ------------------------------------------
        # Build Jira description using ADF
        # ------------------------------------------

        story_text = (
            f"Requirement: {requirement_id}\n\n"
            f"User Story:\n{description}\n\n"
            f"Acceptance Criteria:\n"
            f"{acceptance_criteria}"
        )

        if clarifications:
            story_text += (
                "\n\nClarifications:\n"
                f"{clarifications}"
            )

        adf_description = {
            "type": "doc",
            "version": 1,
            "content": [
                {
                    "type": "paragraph",
                    "content": [
                        {
                            "type": "text",
                            "text": story_text
                        }
                    ]
                }
            ]
        }

        # ------------------------------------------
        # Create Story
        # ------------------------------------------
        clean_summary = summary.strip()

        prefix = f"{story_id} - "

        if clean_summary.lower().startswith(prefix.lower()):
            clean_summary = clean_summary[len(prefix):].strip()

        final_summary = f"{story_id} - {clean_summary}"

        if confirmed is not True:
            return (
                "JIRA_STORY_PRECHECK\n"
                f"Project: {project_key}\n"
                f"Requirement: {requirement_id}\n"
                f"Summary: {final_summary}\n"
                f"{CONFIRMATION_REQUIRED}"
            )

        payload = {
            "fields": {
                "project": {
                    "key": project_key
                },
                "summary": final_summary,
                "description": adf_description,
                "issuetype": {
                    "name": "Story"
                }
            }
        }

        create_response = requests.post(
            f"{jira_url}/rest/api/3/issue",
            auth=auth,
            headers=headers,
            json=payload,
            timeout=30,
        )

        if create_response.status_code == 201:
            data = create_response.json()

            return (
                "STORY_CREATED\n"
                f"Story: {story_id}\n"
                f"Jira Key: {data.get('key')}\n"
                f"Summary: {final_summary}"
            )

        return (
            "STORY_CREATION_FAILED\n"
            f"Story: {story_id}\n"
            "Step: CREATE_STORY\n"
            f"HTTP status: {create_response.status_code}\n"
            f"Reason: {create_response.text}"
        )

    except Exception as e:
        return (
            "STORY_CREATION_FAILED\n"
            f"Story: {story_id}\n"
            f"Exception type: {type(e).__name__}\n"
            f"Reason: {str(e)}"
        )


@mcp.tool()
def update_jira_story(
    issue_key: str,
    story_id: str,
    summary: str,
    confirmed: bool = False
) -> str:
    """
    Update the summary of an existing Jira Story.

    Without confirmed=True, only a precheck is returned. Set
    confirmed=True only after explicit human confirmation.
    """

    try:
        jira_url, jira_email, jira_token = get_jira_credentials()

        if not all([issue_key, story_id, summary]):
            return (
                "STORY_UPDATE_FAILED\n"
                f"Jira Key: {issue_key}\n"
                "Reason: Missing required information."
            )

        # Normalize summary to avoid:
        # US-01 - US-01 - Créer un étudiant

        clean_summary = summary.strip()
        prefix = f"{story_id} - "

        if clean_summary.lower().startswith(prefix.lower()):
            clean_summary = clean_summary[len(prefix):].strip()

        final_summary = f"{story_id} - {clean_summary}"

        if confirmed is not True:
            return (
                "JIRA_STORY_UPDATE_PRECHECK\n"
                f"Jira Key: {issue_key}\n"
                f"New summary: {final_summary}\n"
                f"{CONFIRMATION_REQUIRED}"
            )

        payload = {
            "fields": {
                "summary": final_summary
            }
        }

        response = requests.put(
            f"{jira_url}/rest/api/3/issue/{issue_key}",
            auth=(jira_email, jira_token),
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=30,
        )

        if response.status_code == 204:
            return (
                "STORY_UPDATED\n"
                f"Jira Key: {issue_key}\n"
                f"Story: {story_id}\n"
                f"Summary: {final_summary}"
            )

        return (
            "STORY_UPDATE_FAILED\n"
            f"Jira Key: {issue_key}\n"
            "Step: UPDATE_STORY\n"
            f"HTTP status: {response.status_code}\n"
            f"Reason: {response.text}"
        )

    except Exception as e:
        return (
            "STORY_UPDATE_FAILED\n"
            f"Jira Key: {issue_key}\n"
            f"Exception type: {type(e).__name__}\n"
            f"Reason: {str(e)}"
        )


@mcp.tool()
def update_jira_story_points(
    issue_key: str,
    proposed_points: int,
    confirmed: bool = False
) -> str:
    """
    Update Story Points after dynamically discovering the Jira field.
    Writes only when confirmed=True and never updates completed issues.
    """

    try:
        if proposed_points not in (1, 2, 3, 5):
            return (
                "STORY_POINTS_UPDATE_FAILED\n"
                f"Jira Key: {issue_key}\n"
                f"Reason: Unauthorized Story Points value: {proposed_points}"
            )

        jira_url, jira_email, jira_token = get_jira_credentials()
        auth = (jira_email, jira_token)
        issue_response = requests.get(
            f"{jira_url}/rest/api/3/issue/{issue_key}",
            auth=auth,
            headers={"Accept": "application/json"},
            params={"fields": "*all"},
            timeout=30,
        )
        if issue_response.status_code != 200:
            return (
                "STORY_POINTS_UPDATE_FAILED\n"
                f"Jira Key: {issue_key}\n"
                f"HTTP status: {issue_response.status_code}\n"
                f"Reason: {issue_response.text}"
            )

        issue = issue_response.json()
        fields = issue.get("fields", {})
        status = (fields.get("status") or {}).get("name", "")
        completed_statuses = {
            "done",
            "closed",
            "resolved",
            "complete",
            "completed",
            "terminé",
            "termine",
        }
        if status.lower() in completed_statuses:
            return (
                "STORY_POINTS_UPDATE_PROTECTED\n"
                f"Jira Key: {issue_key}\n"
                f"Status: {status}\n"
                "Reason: Completed or historical stories cannot be recalibrated."
            )

        field_id, current_value = discover_story_points_field(
            jira_url,
            auth,
            issue_key,
            fields,
        )

        if not field_id:
            return (
                "STORY_POINTS_UPDATE_FAILED\n"
                f"Jira Key: {issue_key}\n"
                "Reason: Story Points field could not be discovered."
            )

        if confirmed is not True:
            return (
                "JIRA_STORY_POINTS_PRECHECK\n"
                f"Jira Key: {issue_key}\n"
                f"Status: {status}\n"
                f"Field ID: {field_id}\n"
                f"Current Story Points: "
                f"{current_value if current_value is not None else '(unset)'}\n"
                f"Proposed Story Points: {proposed_points}\n"
                f"{CONFIRMATION_REQUIRED}"
            )

        response = requests.put(
            f"{jira_url}/rest/api/3/issue/{issue_key}",
            auth=auth,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            json={"fields": {field_id: proposed_points}},
            timeout=30,
        )
        if response.status_code == 204:
            return (
                "STORY_POINTS_UPDATED\n"
                f"Jira Key: {issue_key}\n"
                f"Field ID: {field_id}\n"
                f"Story Points: {proposed_points}"
            )

        return (
            "STORY_POINTS_UPDATE_FAILED\n"
            f"Jira Key: {issue_key}\n"
            f"Step: UPDATE_STORY_POINTS\n"
            f"HTTP status: {response.status_code}\n"
            f"Reason: {response.text}"
        )
    except Exception as e:
        return (
            "STORY_POINTS_UPDATE_FAILED\n"
            f"Jira Key: {issue_key}\n"
            f"Exception type: {type(e).__name__}\n"
            f"Reason: {str(e)}"
        )



@mcp.tool()
def get_project_issue_types(project_key: str) -> str:
    """
    List the Jira issue types available for a project.
    Read-only operation.
    """

    try:
        jira_url, jira_email, jira_token = get_jira_credentials()

        response = requests.get(
            f"{jira_url}/rest/api/3/issue/createmeta/"
            f"{project_key}/issuetypes",
            auth=(jira_email, jira_token),
            headers={"Accept": "application/json"},
            timeout=30,
        )

        if response.status_code != 200:
            return (
                "ISSUE_TYPES_LOOKUP_FAILED\n"
                f"Project: {project_key}\n"
                f"HTTP status: {response.status_code}\n"
                f"Reason: {response.text}"
            )

        data = response.json()

        issue_types = data.get("issueTypes", [])

        lines = [
            "ISSUE_TYPES_FOUND",
            f"Project: {project_key}",
            ""
        ]

        for issue_type in issue_types:
            lines.append(
                f"ID: {issue_type.get('id')} | "
                f"Name: {issue_type.get('name')} | "
                f"Subtask: {issue_type.get('subtask')}"
            )

        return "\n".join(lines)

    except Exception as e:
        return (
            "ISSUE_TYPES_LOOKUP_FAILED\n"
            f"Project: {project_key}\n"
            f"Exception type: {type(e).__name__}\n"
            f"Reason: {str(e)}"
        )


@mcp.tool()
def create_jira_subtask(
    project_key: str,
    parent_issue_key: str,
    summary: str,
    confirmed: bool = False
) -> str:
    """
    Create one Jira subtask under an existing parent Story.

    The tool checks that the parent exists and prevents
    duplicate subtasks with the same summary.
    Without confirmed=True, only a precheck is returned. Set
    confirmed=True only after explicit human confirmation.
    """

    try:
        jira_url, jira_email, jira_token = get_jira_credentials()

        # ------------------------------------------
        # Basic validation
        # ------------------------------------------

        if not all([
            project_key,
            parent_issue_key,
            summary
        ]):
            return (
                "SUBTASK_CREATION_FAILED\n"
                f"Parent: {parent_issue_key}\n"
                f"Subtask: {summary}\n"
                "Reason: Missing required information."
            )

        clean_summary = summary.strip()

        auth = (jira_email, jira_token)

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

        # ------------------------------------------
        # Check parent Story
        # ------------------------------------------

        parent_response = requests.get(
            f"{jira_url}/rest/api/3/issue/{parent_issue_key}",
            auth=auth,
            headers={"Accept": "application/json"},
            params={
                "fields": "project,issuetype,subtasks"
            },
            timeout=30,
        )

        if parent_response.status_code != 200:
            return (
                "SUBTASK_CREATION_FAILED\n"
                f"Parent: {parent_issue_key}\n"
                f"Subtask: {clean_summary}\n"
                "Step: CHECK_PARENT\n"
                f"HTTP status: {parent_response.status_code}\n"
                f"Reason: {parent_response.text}"
            )

        parent_data = parent_response.json()
        parent_fields = parent_data.get("fields", {})

        # ------------------------------------------
        # Validate project
        # ------------------------------------------

        actual_project_key = (
            parent_fields
            .get("project", {})
            .get("key")
        )

        if actual_project_key != project_key:
            return (
                "SUBTASK_CREATION_FAILED\n"
                f"Parent: {parent_issue_key}\n"
                f"Subtask: {clean_summary}\n"
                "Reason: Parent Story does not belong "
                f"to project {project_key}."
            )

        # ------------------------------------------
        # Duplicate protection
        # ------------------------------------------

        existing_subtasks = parent_fields.get(
            "subtasks",
            []
        )

        for existing_subtask in existing_subtasks:

            existing_summary = (
                existing_subtask
                .get("fields", {})
                .get("summary", "")
                .strip()
            )

            if (
                existing_summary.lower()
                == clean_summary.lower()
            ):
                return (
                    "SUBTASK_ALREADY_EXISTS\n"
                    f"Parent: {parent_issue_key}\n"
                    f"Subtask: {clean_summary}\n"
                    f"Jira Key: "
                    f"{existing_subtask.get('key')}"
                )

        subtask_type_id = get_subtask_type_id(
            jira_url,
            auth,
            project_key,
        )

        if confirmed is not True:
            return (
                "JIRA_SUBTASK_PRECHECK\n"
                f"Parent: {parent_issue_key}\n"
                f"Subtask: {clean_summary}\n"
                f"{CONFIRMATION_REQUIRED}"
            )

        # ------------------------------------------
        # Create subtask
        # ------------------------------------------

        payload = {
            "fields": {
                "project": {
                    "key": project_key
                },
                "parent": {
                    "key": parent_issue_key
                },
                "summary": clean_summary,
                "issuetype": {
                    "id": subtask_type_id
                }
            }
        }

        create_response = requests.post(
            f"{jira_url}/rest/api/3/issue",
            auth=auth,
            headers=headers,
            json=payload,
            timeout=30,
        )

        if create_response.status_code == 201:

            data = create_response.json()

            return (
                "SUBTASK_CREATED\n"
                f"Parent: {parent_issue_key}\n"
                f"Subtask: {clean_summary}\n"
                f"Jira Key: {data.get('key')}"
            )

        return (
            "SUBTASK_CREATION_FAILED\n"
            f"Parent: {parent_issue_key}\n"
            f"Subtask: {clean_summary}\n"
            "Step: CREATE_SUBTASK\n"
            f"HTTP status: {create_response.status_code}\n"
            f"Reason: {create_response.text}"
        )

    except Exception as e:
        return (
            "SUBTASK_CREATION_FAILED\n"
            f"Parent: {parent_issue_key}\n"
            f"Subtask: {summary}\n"
            f"Exception type: {type(e).__name__}\n"
            f"Reason: {str(e)}"
        )



# ==================================================
# START MCP SERVER
# ==================================================

if __name__ == "__main__":
    mcp.run(transport="stdio")