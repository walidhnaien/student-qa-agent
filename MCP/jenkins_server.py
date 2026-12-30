import os
import re
import textwrap
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse

import requests
import yaml
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = PROJECT_ROOT / ".env"
CONFIG_FILE = PROJECT_ROOT / "config" / "project.yaml"
TOKEN_FILE = Path.home() / ".jenkinsToken"
REQUEST_TIMEOUT_SECONDS = 15
GITHUB_API_URL = "https://api.github.com"
JIRA_KEY_PATTERN = re.compile(r"[A-Z][A-Z0-9]+-\d+")
TEST_BRANCH_PATTERN = re.compile(r"test/([A-Z][A-Z0-9]+-\d+)")
TRUSTED_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
DEFAULT_N8N_WEBHOOK_CREDENTIAL_ID = "n8n-webhook-basic-auth"

load_dotenv(dotenv_path=ENV_FILE, override=False)

mcp = MCPServer(
    "student-qa-jenkins",
    description="Controlled Jenkins tools for the Student QA Agent",
    version="1.0.0",
)


class JenkinsIntegrationError(Exception):
    def __init__(self, message, status_code=None, reason=None):
        super().__init__(message)
        self.status_code = status_code
        self.reason = reason


def get_jenkins_settings():
    if not CONFIG_FILE.exists():
        raise JenkinsIntegrationError(
            "Project configuration file is missing."
        )

    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as file:
            config = yaml.safe_load(file)
    except (OSError, yaml.YAMLError):
        raise JenkinsIntegrationError(
            "Project configuration could not be read."
        ) from None

    jenkins = config.get("jenkins") if isinstance(config, dict) else None
    application = config.get("application") if isinstance(config, dict) else None
    automation = config.get("automation") if isinstance(config, dict) else None
    project = config.get("project") if isinstance(config, dict) else None
    if not isinstance(jenkins, dict):
        raise JenkinsIntegrationError(
            "Missing Jenkins configuration in config/project.yaml."
        )
    if not isinstance(application, dict) or not isinstance(automation, dict):
        raise JenkinsIntegrationError(
            "Missing application or automation repository configuration."
        )
    if not isinstance(project, dict) or not isinstance(project.get("key"), str):
        raise JenkinsIntegrationError(
            "Missing project key in config/project.yaml."
        )

    base_url = jenkins.get("url")
    job_name = jenkins.get("job")
    if not isinstance(base_url, str) or not base_url.strip():
        raise JenkinsIntegrationError(
            "Jenkins URL is missing from config/project.yaml."
        )
    if not isinstance(job_name, str) or not job_name.strip():
        raise JenkinsIntegrationError(
            "Jenkins job name is missing from config/project.yaml."
        )
    job_name = job_name.strip()
    application_repository = application.get("repository")
    automation_repository = automation.get("repository")
    github_owner = automation.get("github_owner")
    if application_repository != "student-management-system":
        raise JenkinsIntegrationError(
            "Application repository must be student-management-system."
        )
    if automation_repository != "student-management-tests":
        raise JenkinsIntegrationError(
            "Automation repository must be student-management-tests."
        )
    if (
        not isinstance(github_owner, str)
        or not re.fullmatch(r"[A-Za-z0-9-]+", github_owner)
    ):
        raise JenkinsIntegrationError(
            "Automation GitHub owner is missing or invalid."
        )

    allowed_jobs = jenkins.get("allowed_jobs", [])
    if not isinstance(allowed_jobs, list) or any(
        not isinstance(job, str) or not job.strip()
        for job in allowed_jobs
    ):
        raise JenkinsIntegrationError(
            "Jenkins allowed_jobs must be a list of non-empty job names."
        )

    branch_parameter = jenkins.get("branch_parameter")
    if branch_parameter is not None and (
        not isinstance(branch_parameter, str)
        or not branch_parameter.strip()
    ):
        raise JenkinsIntegrationError(
            "Jenkins branch_parameter must be a non-empty parameter name."
        )

    webhook_credential_id = jenkins.get("n8n_webhook_credential_id")
    if (
        not isinstance(webhook_credential_id, str)
        or not re.fullmatch(r"[A-Za-z0-9_.-]+", webhook_credential_id.strip())
    ):
        raise JenkinsIntegrationError(
            "Jenkins n8n_webhook_credential_id must be a valid credential ID."
        )

    parsed_url = urlparse(base_url.strip())
    if (
        parsed_url.scheme not in ("http", "https")
        or not parsed_url.netloc
        or parsed_url.username is not None
        or parsed_url.password is not None
        or parsed_url.query
        or parsed_url.fragment
    ):
        raise JenkinsIntegrationError(
            "Jenkins URL must be an absolute HTTP or HTTPS URL without "
            "embedded credentials, query, or fragment."
        )

    return {
        "base_url": parsed_url.geturl().rstrip("/"),
        "job_name": job_name,
        "project_key": project["key"],
        "application_repository": application_repository,
        "automation_repository": automation_repository,
        "github_owner": github_owner,
        "allowed_jobs": [job_name]
        + [job.strip() for job in allowed_jobs],
        "branch_parameter": (
            branch_parameter.strip()
            if isinstance(branch_parameter, str)
            else None
        ),
        "n8n_webhook_credential_id": webhook_credential_id.strip(),
    }


def get_jenkins_config():
    settings = get_jenkins_settings()
    return settings["base_url"], settings["job_name"]


def get_jenkins_auth(base_url):
    username = os.getenv("JENKINS_USER")
    token_file_exists = TOKEN_FILE.is_file()
    if not username and not token_file_exists:
        return None
    if not username:
        raise JenkinsIntegrationError(
            "Jenkins username is missing; set JENKINS_USER."
        )

    parsed_url = urlparse(base_url)
    if (
        parsed_url.scheme != "https"
        and parsed_url.hostname not in TRUSTED_LOCAL_HOSTS
    ):
        raise JenkinsIntegrationError(
            "Jenkins credentials require HTTPS except for localhost."
        )

    try:
        api_token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        raise JenkinsIntegrationError(
            "Jenkins token file could not be read."
        ) from None
    if not api_token:
        raise JenkinsIntegrationError(
            "Jenkins token file is empty."
        )

    return username, api_token


def request_proxies(base_url):
    if urlparse(base_url).hostname in TRUSTED_LOCAL_HOSTS:
        return {"http": None, "https": None}
    return None


def encode_job_path(job_name):
    segments = job_name.split("/")
    if any(
        not segment.strip() or segment in (".", "..")
        for segment in segments
    ):
        raise JenkinsIntegrationError(
            "Jenkins job path contains an invalid segment."
        )
    return "/".join(quote(segment, safe="") for segment in segments)


def get_json(path, params=None):
    base_url, _ = get_jenkins_config()
    auth = get_jenkins_auth(base_url)

    try:
        response = requests.get(
            f"{base_url}{path}",
            auth=auth,
            headers={"Accept": "application/json"},
            params=params,
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
            proxies=request_proxies(base_url),
        )
    except requests.RequestException as exc:
        raise JenkinsIntegrationError(
            "Jenkins request failed.",
            reason=type(exc).__name__,
        ) from None

    if response.status_code != 200:
        raise JenkinsIntegrationError(
            "Jenkins returned an unsuccessful response.",
            status_code=response.status_code,
        )

    try:
        data = response.json()
    except ValueError:
        raise JenkinsIntegrationError(
            "Jenkins returned invalid JSON."
        ) from None

    if not isinstance(data, dict):
        raise JenkinsIntegrationError(
            "Jenkins returned an unexpected response."
        )
    return data


def post_build(path, parameters=None):
    base_url, _ = get_jenkins_config()
    auth = get_jenkins_auth(base_url)

    try:
        response = requests.post(
            f"{base_url}{path}",
            auth=auth,
            headers={"Accept": "application/json"},
            data=parameters or {},
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
            proxies=request_proxies(base_url),
        )
    except requests.RequestException as exc:
        raise JenkinsIntegrationError(
            "Jenkins build request failed.",
            reason=type(exc).__name__,
        ) from None

    if response.status_code not in (201, 202):
        raise JenkinsIntegrationError(
            "Jenkins did not accept the build request.",
            status_code=response.status_code,
        )
    return response


def get_parameter_definitions(job):
    definitions = []
    for collection_name in ("property", "actions"):
        collection = job.get(collection_name)
        if not isinstance(collection, list):
            continue
        for item in collection:
            if not isinstance(item, dict):
                continue
            parameters = item.get("parameterDefinitions")
            if isinstance(parameters, list):
                definitions.extend(
                    parameter
                    for parameter in parameters
                    if isinstance(parameter, dict)
                    and isinstance(parameter.get("name"), str)
                )
    return definitions


def get_branch_parameter_name(definitions, configured_name=None):
    names = {definition["name"] for definition in definitions}
    if configured_name in names:
        return configured_name
    for name in names:
        if name.upper() == "BRANCH_NAME":
            return name
    return None


def get_queue_item(base_url, location):
    if not isinstance(location, str) or not location.strip():
        return None

    parsed_base = urlparse(base_url)
    parsed_location = urlparse(
        urljoin(base_url, location.strip())
    )
    if (
        parsed_location.scheme != parsed_base.scheme
        or parsed_location.netloc != parsed_base.netloc
    ):
        return None

    match = re.fullmatch(r"/queue/item/(\d+)/?", parsed_location.path)
    return match.group(1) if match else None


def validate_branch_job_inputs(jira_key, test_branch, project_key=None):
    if not isinstance(jira_key, str) or not JIRA_KEY_PATTERN.fullmatch(jira_key):
        raise JenkinsIntegrationError("Jira key format is invalid.")
    if project_key and not jira_key.startswith(f"{project_key}-"):
        raise JenkinsIntegrationError(
            "Jira key does not belong to the configured project."
        )
    if not isinstance(test_branch, str):
        raise JenkinsIntegrationError("Test branch must be a string.")

    match = TEST_BRANCH_PATTERN.fullmatch(test_branch)
    if not match or match.group(1) != jira_key:
        raise JenkinsIntegrationError(
            "Test branch must match test/{jira_key}."
        )

    normalized_branch = test_branch.replace("/", "-")
    return normalized_branch, f"student-ci-test-{normalized_branch}"


def get_github_branch_commit(settings, branch):
    owner = settings["github_owner"]
    repository = settings["automation_repository"]
    url = (
        f"{GITHUB_API_URL}/repos/{quote(owner, safe='')}/"
        f"{quote(repository, safe='')}/branches/"
        f"{quote(branch, safe='')}"
    )
    try:
        response = requests.get(
            url,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
    except requests.RequestException as exc:
        raise JenkinsIntegrationError(
            "GitHub branch verification failed.",
            reason=type(exc).__name__,
        ) from None

    if response.status_code == 404:
        return None
    if response.status_code != 200:
        raise JenkinsIntegrationError(
            "GitHub branch verification returned an unsuccessful response.",
            status_code=response.status_code,
        )
    try:
        data = response.json()
    except ValueError:
        raise JenkinsIntegrationError(
            "GitHub returned invalid branch metadata."
        ) from None

    commit = data.get("commit") if isinstance(data, dict) else None
    sha = commit.get("sha") if isinstance(commit, dict) else None
    if not isinstance(sha, str) or not re.fullmatch(
        r"[0-9a-fA-F]{40,64}",
        sha,
    ):
        raise JenkinsIntegrationError(
            "GitHub branch metadata did not include a valid commit."
        )
    return sha


def jenkins_get(settings, path, params=None):
    try:
        response = requests.get(
            f"{settings['base_url']}{path}",
            auth=get_jenkins_auth(settings["base_url"]),
            headers={"Accept": "application/json"},
            params=params,
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
            proxies=request_proxies(settings["base_url"]),
        )
    except requests.RequestException as exc:
        raise JenkinsIntegrationError(
            "Jenkins request failed.",
            reason=type(exc).__name__,
        ) from None
    return response


def get_job_metadata(settings, job_name):
    response = jenkins_get(
        settings,
        f"/job/{encode_job_path(job_name)}/api/json",
        params={
            "tree": (
                "name,buildable,"
                "property[parameterDefinitions[name,type]],"
                "actions[parameterDefinitions[name,type]]"
            )
        },
    )
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        raise JenkinsIntegrationError(
            "Jenkins job lookup returned an unsuccessful response.",
            status_code=response.status_code,
        )
    try:
        data = response.json()
    except ValueError:
        raise JenkinsIntegrationError(
            "Jenkins returned invalid job metadata."
        ) from None
    if not isinstance(data, dict) or data.get("name") != job_name:
        raise JenkinsIntegrationError(
            "Jenkins returned metadata for an unexpected job."
        )
    return data


def get_branch_job_identity(job_name, project_key):
    match = re.fullmatch(
        r"student-ci-test-test-([A-Z][A-Z0-9]+-\d+)",
        job_name,
    )
    if not match:
        raise JenkinsIntegrationError(
            "Target job is not a valid Student QA branch-specific job."
        )
    jira_key = match.group(1)
    test_branch = f"test/{jira_key}"
    _, generated_job = validate_branch_job_inputs(
        jira_key,
        test_branch,
        project_key,
    )
    if generated_job != job_name:
        raise JenkinsIntegrationError(
            "Jenkins job, Jira key, and branch do not match."
        )
    return jira_key, test_branch


def validate_branch_job_for_trigger(settings, job_name, branch):
    jira_key, expected_branch = get_branch_job_identity(
        job_name,
        settings["project_key"],
    )
    if branch and branch != expected_branch:
        raise JenkinsIntegrationError(
            "Caller-supplied branch does not match the target job identity."
        )

    principal = get_jenkins_identity(settings)
    job = get_job_metadata(settings, job_name)
    if job is None:
        raise JenkinsIntegrationError(
            "Target branch-specific Jenkins job does not exist.",
            status_code=404,
        )
    if job.get("buildable") is not True:
        raise JenkinsIntegrationError(
            "Target branch-specific Jenkins job is not buildable."
        )

    definitions = get_parameter_definitions(job)
    branch_parameters = [
        definition
        for definition in definitions
        if definition.get("name") == "BRANCH_NAME"
    ]
    if (
        len(branch_parameters) != 1
        or branch_parameters[0].get("type")
        not in ("StringParameterDefinition", "hudson.model.StringParameterDefinition")
    ):
        raise JenkinsIntegrationError(
            "Target job must expose exactly one BRANCH_NAME string parameter."
        )

    config_xml = get_job_config_xml(settings, job_name)
    if not verify_branch_job_update_config(
        config_xml,
        job_name,
        jira_key,
        expected_branch,
        settings,
    ):
        raise JenkinsIntegrationError(
            "Target job configuration does not satisfy branch-trigger safety checks."
        )

    return principal, expected_branch


def get_job_config_xml(settings, job_name):
    response = jenkins_get(
        settings,
        f"/job/{encode_job_path(job_name)}/config.xml",
    )
    if response.status_code != 200:
        raise JenkinsIntegrationError(
            "Jenkins job configuration could not be read.",
            status_code=response.status_code,
        )
    return response.content


def get_script_setting(script, name):
    matches = re.findall(
        rf"(?m)^\s*{re.escape(name)}\s*=\s*(?:\n\s*)?'([^']*)'\s*$",
        script,
    )
    if len(matches) != 1:
        raise JenkinsIntegrationError(
            f"Pipeline must define exactly one {name} setting."
        )
    return matches[0]


def configure_n8n_webhook_auth(script, credential_id):
    has_webhook = "N8N_WEBHOOK" in script
    post_count = len(re.findall(r"\bInvoke-RestMethod\b", script, re.IGNORECASE))
    if not has_webhook and post_count == 0:
        return script
    if not has_webhook or post_count != 1:
        raise JenkinsIntegrationError(
            "Pipeline n8n notification must define one webhook and one POST."
        )
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", credential_id):
        raise JenkinsIntegrationError(
            "Jenkins n8n webhook credential ID is invalid."
        )

    is_configured = (
        "withCredentials([usernamePassword(" in script
        and f"credentialsId: '{credential_id}'" in script
        and '"$($env:N8N_USERNAME):$($env:N8N_PASSWORD)"' in script
        and "usernameVariable: 'N8N_USERNAME'" in script
        and "passwordVariable: 'N8N_PASSWORD'" in script
        and '-Headers @{ Authorization = "Basic $authHeader" }' in script
        and "[System.Convert]::ToBase64String($authBytes)" in script
    )
    if is_configured:
        return script
    if any(
        marker in script
        for marker in (
            "withCredentials(",
            "N8N_USERNAME",
            "N8N_PASSWORD",
            "$authHeader",
        )
    ):
        raise JenkinsIntegrationError(
            "Pipeline n8n notification has a partial authentication setup."
        )

    powershell_pattern = re.compile(
        r"(?ms)^(?P<indent>[ \t]*)powershell\s+'''"
        r"(?P<body>.*?)^(?P<closing_indent>[ \t]*)'''"
    )
    matching_steps = [
        match
        for match in powershell_pattern.finditer(script)
        if re.search(r"\bInvoke-RestMethod\b", match.group("body"), re.I)
    ]
    if len(matching_steps) != 1:
        raise JenkinsIntegrationError(
            "Pipeline n8n POST must be inside one PowerShell step."
        )

    step = matching_steps[0]
    body = step.group("body")
    invoke_pattern = re.compile(
        r"(?im)^(?P<indent>[ \t]*)Invoke-RestMethod\s+`[ \t]*$"
    )
    invoke = invoke_pattern.search(body)
    content_type_pattern = re.compile(
        r'(?im)^(?P<indent>[ \t]*)-ContentType\s+"application/json"\s+`[ \t]*$'
    )
    content_type = content_type_pattern.search(body)
    if invoke is None or content_type is None:
        raise JenkinsIntegrationError(
            "Pipeline n8n POST does not match the supported PowerShell format."
        )

    indent = invoke.group("indent")
    auth_setup = (
        f"{indent}$authBytes = [System.Text.Encoding]::UTF8.GetBytes(\n"
        f'{indent}    "$($env:N8N_USERNAME):$($env:N8N_PASSWORD)"\n'
        f"{indent})\n"
        f"{indent}$authHeader = "
        "[System.Convert]::ToBase64String($authBytes)\n"
    )
    body = body[:invoke.start()] + auth_setup + body[invoke.start():]
    content_type = content_type_pattern.search(body)
    body = (
        body[:content_type.start()]
        + content_type.group(0)
        + "\n"
        + content_type.group("indent")
        + '-Headers @{ Authorization = "Basic $authHeader" } `'
        + body[content_type.end():]
    )

    updated_step = (
        f"{step.group('indent')}powershell '''"
        f"{body}{step.group('closing_indent')}'''"
    )
    wrapper_indent = step.group("indent")
    wrapped_step = (
        f"{wrapper_indent}withCredentials([usernamePassword(\n"
        f"{wrapper_indent}    credentialsId: '{credential_id}',\n"
        f"{wrapper_indent}    usernameVariable: 'N8N_USERNAME',\n"
        f"{wrapper_indent}    passwordVariable: 'N8N_PASSWORD'\n"
        f"{wrapper_indent})]) {{\n"
        f"{textwrap.indent(updated_step, wrapper_indent + '    ')}\n"
        f"{wrapper_indent}}}"
    )
    return script[:step.start()] + wrapped_step + script[step.end():]


def has_authenticated_n8n_webhook(script, credential_id):
    if "N8N_WEBHOOK" not in script and not re.search(
        r"\bInvoke-RestMethod\b", script, re.IGNORECASE
    ):
        return True
    return (
        script.count("N8N_WEBHOOK") >= 1
        and len(re.findall(r"\bInvoke-RestMethod\b", script, re.IGNORECASE))
        == 1
        and "withCredentials([usernamePassword(" in script
        and f"credentialsId: '{credential_id}'" in script
        and '"$($env:N8N_USERNAME):$($env:N8N_PASSWORD)"' in script
        and "usernameVariable: 'N8N_USERNAME'" in script
        and "passwordVariable: 'N8N_PASSWORD'" in script
        and '-Headers @{ Authorization = "Basic $authHeader" }' in script
        and "[System.Convert]::ToBase64String($authBytes)" in script
    )


def transform_branch_pipeline(
    source_xml,
    settings,
    jira_key,
    test_branch,
    job_name,
):
    try:
        root = ET.fromstring(source_xml)
    except ET.ParseError:
        raise JenkinsIntegrationError(
            "Source Jenkins job configuration is invalid XML."
        ) from None

    definition = root.find("./definition")
    script_node = definition.find("./script") if definition is not None else None
    if (
        definition is None
        or definition.get("class")
        != "org.jenkinsci.plugins.workflow.cps.CpsFlowDefinition"
        or script_node is None
        or not script_node.text
    ):
        raise JenkinsIntegrationError(
            "Source job must use an inline Pipeline script."
        )

    script = script_node.text
    expected_application_url = (
        f"https://github.com/{settings['github_owner']}/"
        f"{settings['application_repository']}.git"
    )
    if (
        get_script_setting(script, "SYSTEM_REPOSITORY")
        != expected_application_url
        or get_script_setting(script, "SYSTEM_BRANCH") != "master"
    ):
        raise JenkinsIntegrationError(
            "Source Pipeline application repository or branch is unexpected."
        )
    get_script_setting(script, "TEST_REPOSITORY")
    get_script_setting(script, "TEST_BRANCH")

    test_repository_url = (
        f"https://github.com/{settings['github_owner']}/"
        f"{settings['automation_repository']}.git"
    )
    script, repo_replacements = re.subn(
        r"(?m)^(\s*TEST_REPOSITORY\s*=\s*(?:\n\s*)?)'[^']*'(\s*)$",
        lambda match: (
            f"{match.group(1)}'{test_repository_url}'{match.group(2)}"
        ),
        script,
    )
    script, branch_replacements = re.subn(
        r"(?m)^\s*TEST_BRANCH\s*=\s*'[^']*'\s*$\r?\n?",
        "",
        script,
    )
    script, workspace_replacements = re.subn(
        r"student-management-Test",
        settings["automation_repository"],
        script,
    )
    script, checkout_replacements = re.subn(
        r'\*/\$\{TEST_BRANCH\}',
        "*/${env.VALIDATED_BRANCH_NAME}",
        script,
    )
    if (
        repo_replacements != 1
        or branch_replacements != 1
        or workspace_replacements < 1
        or checkout_replacements != 1
    ):
        raise JenkinsIntegrationError(
            "Source Pipeline did not match the expected checkout layout."
        )

    parameter_block = f"""    parameters {{
        string(
            name: 'BRANCH_NAME',
            defaultValue: '{test_branch}',
            trim: true,
            description: 'Automation test branch'
        )
    }}

"""
    script, parameter_insertions = re.subn(
        r"(?m)^([ \t]*)tools\s*\{",
        lambda match: f"{parameter_block}{match.group(1)}tools {{",
        script,
        count=1,
    )
    validation_stage = f"""        stage('Validate Branch and Job') {{
            steps {{
                script {{
                    def expectedBranch = '{test_branch}'
                    def expectedJob = '{job_name}'
                    def branch = params.BRANCH_NAME?.trim()
                    if (branch != expectedBranch || env.JOB_NAME != expectedJob) {{
                        error('Job name and BRANCH_NAME do not match.')
                    }}
                    env.VALIDATED_BRANCH_NAME = branch
                }}
            }}
        }}

"""
    script, validation_insertions = re.subn(
        r"(?m)^([ \t]*stage\('Checkout Application'\))",
        validation_stage + r"\1",
        script,
        count=1,
    )
    if parameter_insertions != 1 or validation_insertions != 1:
        raise JenkinsIntegrationError(
            "Source Pipeline could not be safely extended."
        )
    if "student-management-Test" in script or "TEST_BRANCH" in script:
        raise JenkinsIntegrationError(
            "Obsolete test repository settings remain in the Pipeline."
        )

    script = configure_n8n_webhook_auth(
        script,
        settings.get(
            "n8n_webhook_credential_id",
            DEFAULT_N8N_WEBHOOK_CREDENTIAL_ID,
        ),
    )
    script_node.text = script
    properties = root.find("./properties")
    if properties is None:
        properties = ET.Element("properties")
        root.insert(0, properties)
    for property_node in list(
        properties.findall("./hudson.model.ParametersDefinitionProperty")
    ):
        definitions_node = property_node.find("./parameterDefinitions")
        if definitions_node is not None:
            for parameter_node in list(definitions_node):
                if parameter_node.findtext("./name") == "BRANCH_NAME":
                    definitions_node.remove(parameter_node)

    parameter_property = properties.find(
        "./hudson.model.ParametersDefinitionProperty"
    )
    if parameter_property is None:
        parameter_property = ET.SubElement(
            properties,
            "hudson.model.ParametersDefinitionProperty",
        )
        ET.SubElement(parameter_property, "parameterDefinitions")
    definitions_node = parameter_property.find("./parameterDefinitions")
    if definitions_node is None:
        definitions_node = ET.SubElement(
            parameter_property,
            "parameterDefinitions",
        )
    parameter = ET.SubElement(
        definitions_node,
        "hudson.model.StringParameterDefinition",
    )
    ET.SubElement(parameter, "name").text = "BRANCH_NAME"
    ET.SubElement(parameter, "description").text = (
        "Automation test branch for " + jira_key
    )
    ET.SubElement(parameter, "defaultValue").text = test_branch
    ET.SubElement(parameter, "trim").text = "true"
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def verify_branch_job_config(
    config_xml,
    job_name,
    jira_key,
    test_branch,
    settings,
):
    try:
        root = ET.fromstring(config_xml)
    except ET.ParseError:
        return False
    parameters = root.findall(
        ".//hudson.model.ParametersDefinitionProperty/"
        "parameterDefinitions/hudson.model.StringParameterDefinition"
    )
    matching = [
        item for item in parameters
        if item.findtext("./name") == "BRANCH_NAME"
    ]
    if len(matching) != 1:
        return False
    parameter = matching[0]
    if (
        parameter.findtext("./defaultValue") != test_branch
        or parameter.findtext("./trim") != "true"
    ):
        return False

    script = root.findtext("./definition/script") or ""
    expected_application_url = (
        f"https://github.com/{settings['github_owner']}/"
        f"{settings['application_repository']}.git"
    )
    expected_automation_url = (
        f"https://github.com/{settings['github_owner']}/"
        f"{settings['automation_repository']}.git"
    )
    application_branch = re.escape("*/${SYSTEM_BRANCH}")
    application_remote = re.escape("${SYSTEM_REPOSITORY}")
    automation_branch = re.escape(
        "*/${env.VALIDATED_BRANCH_NAME}"
    )
    automation_remote = re.escape("${TEST_REPOSITORY}")
    application_checkout_matches = re.findall(
        rf"branches\s*:\s*\[\[\s*name\s*:\s*\"{application_branch}\""
        rf"\s*\]\]\s*,\s*userRemoteConfigs\s*:\s*\[\[\s*url\s*:\s*"
        rf"\"{application_remote}\"\s*\]\]",
        script,
    )
    automation_checkout_matches = re.findall(
        rf"branches\s*:\s*\[\[\s*name\s*:\s*\"{automation_branch}\""
        rf"\s*\]\]\s*,\s*userRemoteConfigs\s*:\s*\[\[\s*url\s*:\s*"
        rf"\"{automation_remote}\"\s*\]\]",
        script,
    )
    strict_branch_guard = (
        "if (branch != expectedBranch || env.JOB_NAME != expectedJob)"
    )
    return all(
        (
            get_script_setting(script, "SYSTEM_REPOSITORY")
            == expected_application_url,
            get_script_setting(script, "SYSTEM_BRANCH") == "master",
            get_script_setting(script, "TEST_REPOSITORY")
            == expected_automation_url,
            len(application_checkout_matches) == 1,
            len(automation_checkout_matches) == 1,
            "TEST_BRANCH" not in script,
            f"def expectedBranch = '{test_branch}'" in script,
            f"def expectedJob = '{job_name}'" in script,
            script.count(strict_branch_guard) == 1,
            f"dir('{settings['automation_repository']}')" in script,
            settings["application_repository"] in script,
            jira_key in script,
        )
    )


def get_jenkins_identity(settings):
    response = jenkins_get(settings, "/whoAmI/api/json")
    if response.status_code != 200:
        raise JenkinsIntegrationError(
            "Jenkins authentication could not be verified.",
            status_code=response.status_code,
        )
    try:
        identity = response.json()
    except ValueError:
        raise JenkinsIntegrationError(
            "Jenkins returned invalid identity metadata."
        ) from None
    principal = identity.get("name") if isinstance(identity, dict) else None
    if (
        not isinstance(identity, dict)
        or identity.get("authenticated") is not True
        or identity.get("anonymous") is not False
        or not isinstance(principal, str)
        or not principal.strip()
        or principal.lower() == "anonymous"
    ):
        raise JenkinsIntegrationError(
            "Jenkins authentication is required for job updates."
        )
    return principal.strip()


def _find_matching_groovy_brace(script, opening_index):
    depth = 0
    quote = None
    triple_quote = False
    line_comment = False
    block_comment = False
    index = opening_index

    while index < len(script):
        character = script[index]
        following = script[index + 1] if index + 1 < len(script) else ""

        if line_comment:
            if character == "\n":
                line_comment = False
            index += 1
            continue
        if block_comment:
            if character == "*" and following == "/":
                block_comment = False
                index += 2
            else:
                index += 1
            continue
        if quote is not None:
            delimiter = quote * (3 if triple_quote else 1)
            if character == "\\":
                index += 2
                continue
            if script.startswith(delimiter, index):
                quote = None
                triple_quote = False
                index += len(delimiter)
            else:
                index += 1
            continue

        if character == "/" and following == "/":
            line_comment = True
            index += 2
            continue
        if character == "/" and following == "*":
            block_comment = True
            index += 2
            continue
        if character in ("'", '"'):
            quote = character
            triple_quote = script.startswith(character * 3, index)
            index += 3 if triple_quote else 1
            continue
        if character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    raise JenkinsIntegrationError(
        "Pipeline trigger block has unbalanced braces."
    )


def remove_pipeline_trigger_blocks(script):
    pattern = re.compile(r"(?m)^[ \t]*triggers[ \t]*\{")
    while True:
        match = pattern.search(script)
        if match is None:
            return script
        opening_index = script.find("{", match.start(), match.end())
        closing_index = _find_matching_groovy_brace(script, opening_index)
        start = match.start()
        end = closing_index + 1
        if end < len(script) and script[end] == "\r":
            end += 1
        if end < len(script) and script[end] == "\n":
            end += 1
        script = script[:start] + script[end:]


def remove_automatic_job_triggers(root):
    for parent in root.iter():
        for child in list(parent):
            tag = child.tag.rsplit("}", 1)[-1].lower()
            if tag == "triggers":
                for trigger in list(child):
                    child.remove(trigger)
            elif "trigger" in tag:
                parent.remove(child)


def has_automatic_job_triggers(root, script):
    for node in root.iter():
        tag = node.tag.rsplit("}", 1)[-1].lower()
        if tag == "triggers" and list(node):
            return True
        if "trigger" in tag and tag != "triggers":
            return True
    return bool(
        re.search(
            r"\b(?:triggers\s*\{|pipelineTriggers\s*\(|pollSCM\s*\(|"
            r"cron\s*\(|upstream\s*\(|githubPush\s*\(|gitlabPush\s*\(|"
            r"bitbucketPush\s*\(|genericTrigger\s*\()",
            script,
            re.IGNORECASE,
        )
    )


def replace_automation_test_command(script, repository):
    pattern = re.compile(
        rf"(?s)(dir\(['\"]{re.escape(repository)}['\"]\)\s*\{{\s*"
        r"bat\s+)(?P<quote>'''|\"\"\"|'|\").*?(?P=quote)"
    )
    if len(list(pattern.finditer(script))) != 1:
        raise JenkinsIntegrationError(
            "Pipeline must contain one Maven step in the automation directory."
        )
    script, replacements = pattern.subn(
        r"\1'mvn -B clean test'",
        script,
        count=1,
    )
    if replacements != 1:
        raise JenkinsIntegrationError(
            "Pipeline must contain one Maven step in the automation directory."
        )
    return script


def replace_junit_publication(script, repository):
    report_path = (
        f"{repository}/target/surefire-reports/*.xml"
    )
    pattern = re.compile(
        r"(?ms)^([ \t]*)junit(?:[ \t]*\([ \t]*.*?^[ \t]*\)|"
        r"[ \t]+(['\"]).*?\2)[ \t]*$"
    )
    if len(list(pattern.finditer(script))) != 1:
        raise JenkinsIntegrationError(
            "Pipeline must contain one JUnit publication step."
        )

    def replacement(match):
        indent = match.group(1)
        nested_indent = indent + "    "
        return (
            f"{indent}junit(\n"
            f"{nested_indent}allowEmptyResults: false,\n"
            f"{nested_indent}testResults: '{report_path}'\n"
            f"{indent})"
        )

    script, replacements = pattern.subn(
        replacement,
        script,
        count=1,
    )
    if replacements != 1:
        raise JenkinsIntegrationError(
            "Pipeline must contain one JUnit publication step."
        )
    return script


def transform_existing_branch_job_config(
    config_xml,
    settings,
    jira_key,
    test_branch,
    job_name,
):
    try:
        root = ET.fromstring(config_xml)
    except ET.ParseError:
        raise JenkinsIntegrationError(
            "Target Jenkins job configuration is invalid XML."
        ) from None

    if not verify_branch_job_config(
        config_xml,
        job_name,
        jira_key,
        test_branch,
        settings,
    ):
        raise JenkinsIntegrationError(
            "Target job does not have the expected Student QA branch configuration."
        )

    definition = root.find("./definition")
    script_node = definition.find("./script") if definition is not None else None
    if script_node is None or not script_node.text:
        raise JenkinsIntegrationError(
            "Target job must use an inline Pipeline script."
        )

    script = remove_pipeline_trigger_blocks(script_node.text)
    script = replace_automation_test_command(
        script,
        settings["automation_repository"],
    )
    script = replace_junit_publication(
        script,
        settings["automation_repository"],
    )
    script = configure_n8n_webhook_auth(
        script,
        settings.get(
            "n8n_webhook_credential_id",
            DEFAULT_N8N_WEBHOOK_CREDENTIAL_ID,
        ),
    )
    script_node.text = script
    remove_automatic_job_triggers(root)

    transformed = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    if not verify_branch_job_update_config(
        transformed,
        job_name,
        jira_key,
        test_branch,
        settings,
    ):
        raise JenkinsIntegrationError(
            "Transformed target job configuration failed validation."
        )
    return transformed


def verify_branch_job_update_config(
    config_xml,
    job_name,
    jira_key,
    test_branch,
    settings,
):
    if not verify_branch_job_config(
        config_xml,
        job_name,
        jira_key,
        test_branch,
        settings,
    ):
        return False
    try:
        root = ET.fromstring(config_xml)
    except ET.ParseError:
        return False

    script = root.findtext("./definition/script") or ""
    expected_report_path = (
        f"{settings['automation_repository']}/target/"
        "surefire-reports/*.xml"
    )
    command = re.compile(
        rf"dir\(['\"]{re.escape(settings['automation_repository'])}"
        r"['\"]\)\s*\{\s*bat\s+'mvn -B clean test'\s*\}",
        re.DOTALL,
    )
    junit = re.compile(
        rf"junit\s*\(\s*"
        rf"allowEmptyResults:\s*false\s*,\s*"
        rf"testResults:\s*'{re.escape(expected_report_path)}'\s*"
        r"\)",
        re.DOTALL,
    )
    return (
        not has_automatic_job_triggers(root, script)
        and bool(command.search(script))
        and bool(junit.search(script))
        and "returnStatus:" not in script
        and has_authenticated_n8n_webhook(
            script,
            settings.get(
                "n8n_webhook_credential_id",
                DEFAULT_N8N_WEBHOOK_CREDENTIAL_ID,
            ),
        )
    )


def require_local_jenkins_write(settings):
    parsed_url = urlparse(settings["base_url"])
    if (
        parsed_url.scheme != "http"
        or parsed_url.hostname not in TRUSTED_LOCAL_HOSTS
    ):
        raise JenkinsIntegrationError(
            "Job creation is restricted to trusted localhost over HTTP."
        )


def create_jenkins_job(settings, job_name, config_xml):
    require_local_jenkins_write(settings)
    auth = get_jenkins_auth(settings["base_url"])
    headers = {"Content-Type": "application/xml"}

    crumb_response = jenkins_get(settings, "/crumbIssuer/api/json")
    if crumb_response.status_code == 200:
        try:
            crumb_data = crumb_response.json()
        except ValueError:
            raise JenkinsIntegrationError(
                "Jenkins returned invalid CSRF crumb metadata."
            ) from None
        crumb_field = crumb_data.get("crumbRequestField")
        crumb = crumb_data.get("crumb")
        if not isinstance(crumb_field, str) or not isinstance(crumb, str):
            raise JenkinsIntegrationError(
                "Jenkins CSRF crumb metadata is incomplete."
            )
        headers[crumb_field] = crumb
    elif crumb_response.status_code != 404:
        raise JenkinsIntegrationError(
            "Jenkins CSRF crumb lookup failed.",
            status_code=crumb_response.status_code,
        )

    try:
        response = requests.post(
            f"{settings['base_url']}/createItem",
            params={"name": job_name},
            auth=auth,
            headers=headers,
            data=config_xml,
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
            proxies=request_proxies(settings["base_url"]),
        )
    except requests.RequestException as exc:
        raise JenkinsIntegrationError(
            "Jenkins job creation request failed.",
            reason=type(exc).__name__,
        ) from None
    if response.status_code not in (200, 201):
        raise JenkinsIntegrationError(
            "Jenkins did not accept the job creation request.",
            status_code=response.status_code,
        )


def update_branch_jenkins_job_config(settings, job_name, config_xml):
    expected_pattern = re.compile(
        r"student-ci-test-test-[A-Z][A-Z0-9]+-\d+"
    )
    if (
        job_name == "student-ci-test"
        or not expected_pattern.fullmatch(job_name)
    ):
        raise JenkinsIntegrationError(
            "Only generated Student QA branch jobs can be updated."
        )
    require_local_jenkins_write(settings)
    auth = get_jenkins_auth(settings["base_url"])
    headers = {"Content-Type": "application/xml"}

    crumb_response = jenkins_get(settings, "/crumbIssuer/api/json")
    if crumb_response.status_code == 200:
        try:
            crumb_data = crumb_response.json()
        except ValueError:
            raise JenkinsIntegrationError(
                "Jenkins returned invalid CSRF crumb metadata."
            ) from None
        crumb_field = crumb_data.get("crumbRequestField")
        crumb = crumb_data.get("crumb")
        if not isinstance(crumb_field, str) or not isinstance(crumb, str):
            raise JenkinsIntegrationError(
                "Jenkins CSRF crumb metadata is incomplete."
            )
        headers[crumb_field] = crumb
    elif crumb_response.status_code != 404:
        raise JenkinsIntegrationError(
            "Jenkins CSRF crumb lookup failed.",
            status_code=crumb_response.status_code,
        )

    encoded_job = encode_job_path(job_name)
    try:
        response = requests.post(
            f"{settings['base_url']}/job/{encoded_job}/config.xml",
            auth=auth,
            headers=headers,
            data=config_xml,
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
            proxies=request_proxies(settings["base_url"]),
        )
    except requests.RequestException as exc:
        raise JenkinsIntegrationError(
            "Jenkins job configuration update failed.",
            reason=type(exc).__name__,
        ) from None
    if response.status_code != 200:
        raise JenkinsIntegrationError(
            "Jenkins did not accept the job configuration update.",
            status_code=response.status_code,
        )


def format_failure(operation, exc):
    lines = [f"{operation}_FAILED"]
    if isinstance(exc, JenkinsIntegrationError) and exc.status_code is not None:
        lines.append(f"HTTP status: {exc.status_code}")
        if exc.status_code == 401:
            lines.append("Reason: Authentication required or credentials rejected.")
        elif exc.status_code == 403:
            lines.append("Reason: Access denied.")
        elif exc.status_code == 404:
            lines.append("Reason: Jenkins job or build was not found.")
        elif 300 <= exc.status_code < 400:
            lines.append("Reason: Jenkins redirected the request.")
    elif isinstance(exc, JenkinsIntegrationError) and exc.reason:
        lines.append(f"Reason: {exc.reason}")
    elif isinstance(exc, JenkinsIntegrationError):
        lines.append(f"Reason: {exc}")
    else:
        lines.append(f"Reason: {type(exc).__name__}")
    return "\n".join(lines)


def format_build_status(build):
    if build.get("building") is True:
        return "IN_PROGRESS"
    return build.get("result") or "UNKNOWN"


@mcp.tool()
def test_jenkins_connection() -> str:
    """Check Jenkins connectivity using a read-only API request."""
    try:
        base_url, _ = get_jenkins_config()
        data = get_json("/api/json", params={"tree": "mode"})
        auth = get_jenkins_auth(base_url)
        if auth:
            identity = get_json("/whoAmI/api/json")
            principal = identity.get("name")
            if principal == "anonymous":
                access = "anonymous (credentials not applied by Jenkins)"
            elif identity.get("authenticated") is True and isinstance(
                principal, str
            ):
                access = f"authenticated as {principal}"
            else:
                access = "unknown"
        else:
            access = "anonymous"
        return (
            "JENKINS_CONNECTION_SUCCESS\n"
            f"Access: {access}\n"
            f"Mode: {data.get('mode', 'unknown')}"
        )
    except Exception as exc:
        return format_failure("JENKINS_CONNECTION", exc)


@mcp.tool()
def get_jenkins_job() -> str:
    """Get read-only metadata for the configured Jenkins job."""
    try:
        base_url, job_name = get_jenkins_config()
        encoded_job = encode_job_path(job_name)
        data = get_json(
            f"/job/{encoded_job}/api/json",
            params={
                "tree": (
                    "name,url,color,buildable,_class,"
                    "property[parameterDefinitions[name,type]],"
                    "actions[parameterDefinitions[name,type]],"
                    "lastBuild[number,url]"
                )
            },
        )
        last_build = data.get("lastBuild") or {}
        definitions = get_parameter_definitions(data)
        parameter_names = sorted(
            {definition["name"] for definition in definitions}
        )
        branch_parameter = get_branch_parameter_name(definitions)
        job_class = data.get("_class", "")
        job_type = (
            "Pipeline"
            if job_class.endswith("WorkflowJob")
            else "Freestyle"
            if job_class.endswith("FreeStyleProject")
            else job_class or "unknown"
        )
        lines = [
            "JENKINS_JOB_FOUND",
            f"Name: {data.get('name', job_name)}",
            f"URL: {base_url}/job/{encoded_job}/",
            f"Job type: {job_type}",
            f"Parameterized: {'yes' if parameter_names else 'no'}",
            "Parameters: "
            f"{', '.join(parameter_names) if parameter_names else 'none'}",
            f"Branch parameter: {branch_parameter or 'none'}",
            f"Color: {data.get('color', 'unknown')}",
            f"Buildable: {data.get('buildable', 'unknown')}",
            f"Last build: {last_build.get('number', 'none')}",
        ]
        return "\n".join(lines)
    except Exception as exc:
        return format_failure("JENKINS_JOB_LOOKUP", exc)


@mcp.tool()
def create_branch_test_job(
    jira_key: str,
    test_branch: str,
    confirmed: bool = False,
) -> str:
    """Create only a validated Student QA branch-specific Pipeline job."""
    try:
        settings = get_jenkins_settings()
        normalized_branch, generated_job = validate_branch_job_inputs(
            jira_key,
            test_branch,
            settings["project_key"],
        )
        if settings["job_name"] != "student-ci-test":
            raise JenkinsIntegrationError(
                "Configured source job must be student-ci-test."
            )
        require_local_jenkins_write(settings)

        latest_commit = get_github_branch_commit(settings, test_branch)
        target_job = get_job_metadata(settings, generated_job)
        source_xml = get_job_config_xml(settings, settings["job_name"])
        generated_config = transform_branch_pipeline(
            source_xml,
            settings,
            jira_key,
            test_branch,
            generated_job,
        )

        if confirmed is not True:
            lines = [
                "JENKINS_JOB_CREATION_PRECHECK",
                f"Jira key: {jira_key}",
                f"Test branch: {test_branch}",
                f"Normalized branch: {normalized_branch}",
                f"Generated Jenkins job: {generated_job}",
                "Application repository/branch: "
                f"{settings['application_repository']} / master",
                "Automation repository/branch: "
                f"{settings['automation_repository']} / {test_branch}",
                "Branch exists remotely: "
                f"{'YES' if latest_commit else 'NO'}",
                f"Latest remote commit: {latest_commit or 'unavailable'}",
                f"Target job already exists: {'YES' if target_job else 'NO'}",
                f"Source/template job: {settings['job_name']}",
                f"Jenkins URL: {settings['base_url']}",
                "Exact proposed operation: Create a new branch-specific "
                "Pipeline job from the source job configuration; do not "
                "modify the source job or trigger a build.",
            ]
            if target_job:
                lines.append(
                    "Creation allowed: NO (target job already exists)."
                )
            elif not latest_commit:
                lines.append(
                    "Creation allowed: NO (automation branch is not found)."
                )
            else:
                lines.append(
                    "Creation allowed: YES after explicit confirmation."
                )
            return "\n".join(lines)

        if latest_commit is None:
            raise JenkinsIntegrationError(
                "Automation branch does not exist in the configured repository."
            )
        if target_job is not None:
            raise JenkinsIntegrationError(
                "Target Jenkins job already exists; it will not be overwritten."
            )

        create_jenkins_job(settings, generated_job, generated_config)
        created_job = get_job_metadata(settings, generated_job)
        created_config = get_job_config_xml(settings, generated_job)
        if created_job is None or created_job.get("buildable") is not True:
            raise JenkinsIntegrationError(
                "New Jenkins job was created but is not buildable."
            )
        if not verify_branch_job_config(
            created_config,
            generated_job,
            jira_key,
            test_branch,
            settings,
        ) or not has_authenticated_n8n_webhook(
            ET.fromstring(created_config).findtext("./definition/script") or "",
            settings.get(
                "n8n_webhook_credential_id",
                DEFAULT_N8N_WEBHOOK_CREDENTIAL_ID,
            ),
        ):
            raise JenkinsIntegrationError(
                "New Jenkins job was created but configuration verification failed."
            )
        return (
            "JENKINS_BRANCH_TEST_JOB_CREATED\n"
            f"Job: {generated_job}\n"
            f"Branch: {test_branch}\n"
            f"Latest remote commit: {latest_commit}\n"
            "Configuration verification: SUCCESS\n"
            "Build triggered: NO"
        )
    except Exception as exc:
        return format_failure("JENKINS_BRANCH_JOB_CREATION", exc)


@mcp.tool()
def update_branch_test_job(
    jira_key: str,
    test_branch: str,
    confirmed: bool = False,
) -> str:
    """Correct an existing generated Student QA branch job after confirmation."""
    try:
        settings = get_jenkins_settings()
        _, generated_job = validate_branch_job_inputs(
            jira_key,
            test_branch,
            settings["project_key"],
        )
        if generated_job == "student-ci-test" or (
            settings["job_name"] != "student-ci-test"
        ):
            raise JenkinsIntegrationError(
                "The source job student-ci-test is protected."
            )
        if confirmed is not True:
            return (
                "JENKINS_JOB_UPDATE_PRECHECK\n"
                f"Jira key: {jira_key}\n"
                f"Branch: {test_branch}\n"
                f"Target job: {generated_job}\n"
                "Target scope: generated branch-specific Student QA job only\n"
                "Proposed changes: remove automatic triggers; enforce Maven "
                "test execution and required JUnit reports; bind Jenkins "
                "credential "
                f"{settings.get('n8n_webhook_credential_id', DEFAULT_N8N_WEBHOOK_CREDENTIAL_ID)} "
                "for the n8n Basic Auth notification\n"
                "Write performed: NO\n"
                "Explicit confirmation required: YES"
            )

        require_local_jenkins_write(settings)
        principal = get_jenkins_identity(settings)
        source_job = get_job_metadata(settings, "student-ci-test")
        if source_job is None or source_job.get("name") != "student-ci-test":
            raise JenkinsIntegrationError(
                "Source job student-ci-test does not exist."
            )

        target_job = get_job_metadata(settings, generated_job)
        if target_job is None:
            raise JenkinsIntegrationError(
                "Target branch-specific Jenkins job does not exist.",
                status_code=404,
            )
        if target_job.get("buildable") is not True:
            raise JenkinsIntegrationError(
                "Target branch-specific Jenkins job is not buildable."
            )

        current_config = get_job_config_xml(settings, generated_job)
        updated_config = transform_existing_branch_job_config(
            current_config,
            settings,
            jira_key,
            test_branch,
            generated_job,
        )
        if not verify_branch_job_update_config(
            updated_config,
            generated_job,
            jira_key,
            test_branch,
            settings,
        ):
            raise JenkinsIntegrationError(
                "Updated target configuration failed pre-write validation."
            )
        update_branch_jenkins_job_config(
            settings,
            generated_job,
            updated_config,
        )

        verified_job = get_job_metadata(settings, generated_job)
        verified_config = get_job_config_xml(settings, generated_job)
        if (
            verified_job is None
            or verified_job.get("buildable") is not True
            or not verify_branch_job_update_config(
                verified_config,
                generated_job,
                jira_key,
                test_branch,
                settings,
            )
        ):
            raise JenkinsIntegrationError(
                "Jenkins accepted the update but live configuration "
                "verification failed."
            )

        return (
            "JENKINS_BRANCH_JOB_UPDATE_RESULT\n"
            "Update status: SUCCESS\n"
            f"Effective principal: {principal}\n"
            f"Modified job: {generated_job}\n"
            "Source job unchanged: YES\n"
            "SCM polling removed: YES\n"
            "Automatic triggers remaining: none\n"
            f"BRANCH_NAME: {test_branch}\n"
            "Strict branch validation present: YES\n"
            f"Application repository: {settings['application_repository']}\n"
            "Application branch: master\n"
            f"Automation repository: {settings['automation_repository']}\n"
            f"Automation branch: {test_branch}\n"
            f"Maven working directory: <workspace>/"
            f"{settings['automation_repository']}\n"
            "Maven command: mvn -B clean test\n"
            "Maven failure propagation enabled: YES\n"
            f"JUnit report path: {settings['automation_repository']}/"
            "target/surefire-reports/*.xml\n"
            "Empty reports allowed: NO\n"
            "n8n webhook Basic Auth: Jenkins credential bound; secret not logged\n"
            "Build triggered: NO\n"
            "Ready for build precheck: YES"
        )
    except Exception as exc:
        return format_failure("JENKINS_BRANCH_JOB_UPDATE", exc)


@mcp.tool()
def trigger_jenkins_job(
    job_name: str,
    branch: str = "",
    confirmed: bool = False,
) -> str:
    """Queue an allowed Jenkins job after the caller obtains confirmation."""
    if not isinstance(job_name, str) or not job_name.strip():
        return (
            "JENKINS_BUILD_NOT_TRIGGERED\n"
            "Reason: A target job name is required."
        )
    job_name = job_name.strip()
    if not isinstance(branch, str):
        return (
            "JENKINS_BUILD_NOT_TRIGGERED\n"
            "Reason: Branch must be a string."
        )
    if branch and (
        branch != branch.strip()
        or len(branch) > 255
        or any(ord(character) < 32 or ord(character) == 127 for character in branch)
    ):
        return (
            "JENKINS_BUILD_NOT_TRIGGERED\n"
            "Reason: Branch must be a non-empty, single-line name of at most "
            "255 characters."
        )
    if (
        not job_name.startswith("student-ci-test-test-")
        and confirmed is not True
    ):
        return (
            "JENKINS_BUILD_NOT_TRIGGERED\n"
            "Reason: Explicit human confirmation is required."
        )

    try:
        settings = get_jenkins_settings()
        is_branch_job = job_name.startswith("student-ci-test-test-")
        if is_branch_job:
            principal, expected_branch = validate_branch_job_for_trigger(
                settings,
                job_name,
                branch,
            )
            precheck = (
                "JENKINS_BUILD_PRECHECK\n"
                f"Effective principal: {principal}\n"
                f"Target job: {job_name}\n"
                f"Jira key: {job_name[len('student-ci-test-test-'):]}\n"
                f"BRANCH_NAME: {expected_branch}\n"
                "Target exists: YES\n"
                "Target buildable: YES\n"
                "Automatic triggers: none\n"
                "Branch and pipeline configuration: validated\n"
            )
            if confirmed is not True:
                return (
                    precheck
                    + "Build triggered: NO\n"
                    "Explicit human confirmation required: YES"
                )

            encoded_job = encode_job_path(job_name)
            response = post_build(
                f"/job/{encoded_job}/buildWithParameters",
                parameters={"BRANCH_NAME": expected_branch},
            )
            queue_item = get_queue_item(
                settings["base_url"],
                response.headers.get("Location"),
            )
            return (
                "JENKINS_BUILD_QUEUED\n"
                f"Job: {job_name}\n"
                f"Branch: {expected_branch}\n"
                "Request: accepted\n"
                f"Queue item: {queue_item or 'unavailable'}"
            )

        if job_name not in settings["allowed_jobs"]:
            raise JenkinsIntegrationError(
                "Target Jenkins job is not configured as allowed."
            )
        encoded_job = encode_job_path(job_name)
        job = get_json(
            f"/job/{encoded_job}/api/json",
            params={
                "tree": (
                    "name,buildable,"
                    "property[parameterDefinitions[name,type]],"
                    "actions[parameterDefinitions[name,type]]"
                )
            },
        )
        if job.get("name") != job_name.rsplit("/", 1)[-1]:
            raise JenkinsIntegrationError(
                "Jenkins returned metadata for an unexpected job."
            )
        if job.get("buildable") is not True:
            raise JenkinsIntegrationError(
                "Target Jenkins job is not buildable."
            )

        definitions = get_parameter_definitions(job)
        branch_parameter = get_branch_parameter_name(
            definitions,
            settings["branch_parameter"],
        )
        if branch and branch_parameter is None:
            raise JenkinsIntegrationError(
                "Target Jenkins job has no supported branch parameter."
            )

        parameters = {branch_parameter: branch} if branch else {}
        build_endpoint = (
            "buildWithParameters"
            if definitions
            else "build"
        )
        response = post_build(
            f"/job/{encoded_job}/{build_endpoint}",
            parameters=parameters,
        )
        base_url = settings["base_url"]
        queue_item = get_queue_item(
            base_url,
            response.headers.get("Location"),
        )
        lines = [
            "JENKINS_BUILD_QUEUED",
            f"Job: {job_name}",
            "Request: accepted",
            f"Queue item: {queue_item or 'unavailable'}",
        ]
        if branch:
            lines.append(f"Branch: {branch}")
        if queue_item:
            lines.append(
                f"Queue URL: {base_url}/queue/item/{queue_item}/"
            )
        return "\n".join(lines)
    except Exception as exc:
        return format_failure("JENKINS_BUILD_TRIGGER", exc)


@mcp.tool()
def get_jenkins_last_build() -> str:
    """Get the latest build details for the configured Jenkins job."""
    try:
        base_url, job_name = get_jenkins_config()
        encoded_job = encode_job_path(job_name)
        job = get_json(
            f"/job/{encoded_job}/api/json",
            params={"tree": "name,lastBuild[number]"},
        )
        last_build = job.get("lastBuild")
        if not isinstance(last_build, dict) or not last_build.get("number"):
            return (
                "JENKINS_BUILD_NOT_FOUND\n"
                f"Job: {job.get('name', job_name)}\n"
                "Reason: No builds are recorded."
            )

        build = get_json(
            f"/job/{encoded_job}/lastBuild/api/json",
            params={
                "tree": "number,building,result,timestamp,duration,url"
            },
        )
        return (
            "JENKINS_LAST_BUILD\n"
            f"Job: {job.get('name', job_name)}\n"
            f"Build: {build.get('number', last_build['number'])}\n"
            f"Status: {format_build_status(build)}\n"
            f"Result: {build.get('result') or 'not completed'}\n"
            f"Timestamp: {build.get('timestamp', 'unknown')}\n"
            f"Duration (ms): {build.get('duration', 'unknown')}\n"
            f"URL: {base_url}/job/{encoded_job}/lastBuild/"
        )
    except Exception as exc:
        return format_failure("JENKINS_LAST_BUILD_LOOKUP", exc)


@mcp.tool()
def get_jenkins_build_status(build_number: int) -> str:
    """Get read-only status details for a positive Jenkins build number."""
    if type(build_number) is not int or build_number <= 0:
        return (
            "JENKINS_BUILD_STATUS_FAILED\n"
            "Reason: Build number must be a positive integer."
        )

    try:
        base_url, job_name = get_jenkins_config()
        encoded_job = encode_job_path(job_name)
        build = get_json(
            f"/job/{encoded_job}/{build_number}/api/json",
            params={
                "tree": "number,building,result,timestamp,duration,url"
            },
        )
        return (
            "JENKINS_BUILD_STATUS\n"
            f"Job: {job_name}\n"
            f"Build: {build.get('number', build_number)}\n"
            f"Status: {format_build_status(build)}\n"
            f"Result: {build.get('result') or 'not completed'}\n"
            f"Timestamp: {build.get('timestamp', 'unknown')}\n"
            f"Duration (ms): {build.get('duration', 'unknown')}\n"
            f"URL: {base_url}/job/{encoded_job}/{build_number}/"
        )
    except Exception as exc:
        return format_failure("JENKINS_BUILD_STATUS_LOOKUP", exc)


if __name__ == "__main__":
    mcp.run(transport="stdio")
