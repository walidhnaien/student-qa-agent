import os
import requests
from dotenv import load_dotenv

load_dotenv()

jira_url = os.getenv("JIRA_URL")
jira_email = os.getenv("JIRA_EMAIL")
jira_token = os.getenv("JIRA_API_TOKEN")

if not all([jira_url, jira_email, jira_token]):
    raise RuntimeError("Missing Jira configuration in .env")

url = f"{jira_url}/rest/api/3/myself"

response = requests.get(
    url,
    auth=(jira_email, jira_token),
    headers={
        "Accept": "application/json"
    },
    timeout=30
)

print("URL:", url)
print("EMAIL:", jira_email)
print("TOKEN loaded:", bool(jira_token))
print("TOKEN length:", len(jira_token) if jira_token else 0)
print("STATUS:", response.status_code)
print("HEADERS:", response.headers)

if response.status_code == 200:
    user = response.json()

    print("JIRA CONNECTION SUCCESS")
    print(f"User: {user.get('displayName')}")
    print(f"Account ID: {user.get('accountId')}")
else:
    print("JIRA CONNECTION FAILED")
    print(f"HTTP Status: {response.status_code}")
    print(response.text)