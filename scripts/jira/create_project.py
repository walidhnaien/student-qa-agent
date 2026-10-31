import os
import sys
import yaml
import requests
from pathlib import Path
from dotenv import load_dotenv


# --------------------------------------------------
# 1. Locate project root
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]

ENV_FILE = PROJECT_ROOT / ".env"
CONFIG_FILE = PROJECT_ROOT / "config" / "project.yaml"


# --------------------------------------------------
# 2. Load environment
# --------------------------------------------------

load_dotenv(dotenv_path=ENV_FILE, override=True)

jira_url = os.getenv("JIRA_URL")
jira_email = os.getenv("JIRA_EMAIL")
jira_token = os.getenv("JIRA_API_TOKEN")

if not all([jira_url, jira_email, jira_token]):
    print("PROJECT_CREATION_FAILED")
    print("Reason: Missing Jira credentials.")
    sys.exit(1)


# --------------------------------------------------
# 3. Load project configuration
# --------------------------------------------------

with open(CONFIG_FILE, "r", encoding="utf-8") as file:
    config = yaml.safe_load(file)

project = config["project"]

project_name = project["name"]
project_key = project["key"]
project_type = project["type"]
methodology = project["methodology"]


print("JIRA PROJECT CREATION")
print("---------------------")
print(f"Project name : {project_name}")
print(f"Project key  : {project_key}")
print(f"Project type : {project_type}")
print(f"Methodology  : {methodology}")


# --------------------------------------------------
# 4. Check whether project already exists
# --------------------------------------------------

check_url = f"{jira_url}/rest/api/3/project/{project_key}"

response = requests.get(
    check_url,
    auth=(jira_email, jira_token),
    headers={"Accept": "application/json"},
    timeout=30
)

if response.status_code == 200:
    print()
    print("PROJECT_ALREADY_EXISTS")
    print(f"Key: {project_key}")
    sys.exit(0)

if response.status_code not in (404,):
    print()
    print("PROJECT_CREATION_FAILED")
    print(f"HTTP status: {response.status_code}")
    print(f"Reason: {response.text}")
    sys.exit(1)


# --------------------------------------------------
# 5. Human confirmation
# --------------------------------------------------

print()
confirmation = input(
    "Do you confirm the creation of this Jira project? (yes/no): "
)

if confirmation.strip().lower() != "yes":
    print()
    print("PROJECT_CREATION_CANCELLED")
    sys.exit(0)


# --------------------------------------------------
# 6. Scrum project template
# --------------------------------------------------

if methodology.lower() != "scrum":
    print("PROJECT_CREATION_FAILED")
    print(f"Unsupported methodology: {methodology}")
    sys.exit(1)

project_template = (
    "com.pyxis.greenhopper.jira:"
    "gh-scrum-template"
)


# --------------------------------------------------
# 7. Prepare payload
# --------------------------------------------------

payload = {
    "key": project_key,
    "name": project_name,
    "projectTypeKey": project_type,
    "projectTemplateKey": project_template,
    "leadAccountId": None
}


# Get authenticated Jira user

myself_url = f"{jira_url}/rest/api/3/myself"

user_response = requests.get(
    myself_url,
    auth=(jira_email, jira_token),
    headers={"Accept": "application/json"},
    timeout=30
)

if user_response.status_code != 200:
    print("PROJECT_CREATION_FAILED")
    print("Unable to retrieve Jira user.")
    sys.exit(1)

payload["leadAccountId"] = user_response.json()["accountId"]


# --------------------------------------------------
# 8. Create Jira project
# --------------------------------------------------

create_url = f"{jira_url}/rest/api/3/project"

response = requests.post(
    create_url,
    auth=(jira_email, jira_token),
    headers={
        "Accept": "application/json",
        "Content-Type": "application/json"
    },
    json=payload,
    timeout=30
)


# --------------------------------------------------
# 9. Result
# --------------------------------------------------

if response.status_code == 201:

    data = response.json()

    print()
    print("PROJECT_CREATED")
    print(f"Project: {project_name}")
    print(f"Key: {data.get('key', project_key)}")
    print(
        f"Jira URL: "
        f"{jira_url}/browse/{data.get('key', project_key)}"
    )

else:

    print()
    print("PROJECT_CREATION_FAILED")
    print(f"HTTP status: {response.status_code}")
    print(f"Reason: {response.text}")

    sys.exit(1)