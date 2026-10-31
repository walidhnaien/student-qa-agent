import os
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


# ==================================================
# READ-ONLY TOOL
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


# ==================================================
# PROJECT CREATION IMPLEMENTATION
# ==================================================

def _create_jira_project() -> str:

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
def create_jira_project() -> str:
    """
    Create the Jira Scrum project defined in
    config/project.yaml.

    The project is not created if its key already exists.
    """

    try:
        return _create_jira_project()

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
    clarifications: str = ""
) -> str:
    """
    Create one Jira Story.

    The Story content must come from requirements analysis.
    The tool checks for duplicates before creation.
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
        payload = {
            "fields": {
                "project": {
                    "key": project_key
                },
                "summary": f"{story_id} - {summary}",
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
                f"Summary: {story_id} - {summary}"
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
    summary: str
) -> str:
    """
    Update the summary of an existing Jira Story.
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
    summary: str
) -> str:
    """
    Create one Jira subtask under an existing parent Story.

    The tool checks that the parent exists and prevents
    duplicate subtasks with the same summary.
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
                    "id": "10035"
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