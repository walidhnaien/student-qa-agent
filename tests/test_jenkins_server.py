import os
import unittest
import xml.etree.ElementTree as ET
from contextlib import ExitStack
from unittest.mock import Mock, patch

import requests

import MCP.jenkins_server as jenkins_server


class JenkinsServerTests(unittest.TestCase):
    SOURCE_JOB_XML = """<flow-definition>
  <properties />
  <definition class="org.jenkinsci.plugins.workflow.cps.CpsFlowDefinition">
    <script>pipeline {
    agent any
    options {
        skipDefaultCheckout(true)
        timestamps()
    }
    environment {
        SYSTEM_REPOSITORY =
            'https://github.com/walidhnaien/student-management-system.git'
        TEST_REPOSITORY =
            'https://github.com/walidhnaien/student-management-Test.git'
        SYSTEM_BRANCH = 'master'
        TEST_BRANCH = 'master'
        FRONTEND_URL = 'http://localhost:4200'
        API_URL = 'http://localhost:8080/api/students'
    }
    tools {
        jdk 'jdk-17'
        maven 'M3'
    }
    stages {
        stage('Checkout Application') {
            steps {
                dir('student-management-system') {
                    checkout([
                        branches: [[name: "*/${SYSTEM_BRANCH}"]],
                        userRemoteConfigs: [[url: "${SYSTEM_REPOSITORY}"]]
                    ])
                }
            }
        }
        stage('Check Deployment') {
            steps {
                echo 'Checking deployment'
            }
        }
        stage('Checkout Tests') {
            steps {
                dir('student-management-Test') {
                    checkout([
                        branches: [[name: "*/${TEST_BRANCH}"]],
                        userRemoteConfigs: [[url: "${TEST_REPOSITORY}"]]
                    ])
                }
            }
        }
        stage('System Testing') {
            steps {
                dir('student-management-Test') {
                    bat 'mvn clean test'
                }
            }
        }
    }
    post {
        always {
            junit 'student-management-Test/target/surefire-reports/*.xml'
            archiveArtifacts 'student-management-Test/target/**/*'
            echo 'Notify and report final status'
        }
    }
}</script>
    <sandbox>true</sandbox>
  </definition>
</flow-definition>"""

    def setUp(self):
        self.config_patcher = patch.object(
            jenkins_server,
            "get_jenkins_config",
            return_value=("http://localhost:8084", "student-ci-test"),
        )
        self.config_patcher.start()
        self.addCleanup(self.config_patcher.stop)

    @staticmethod
    def branch_job_settings():
        return {
            "base_url": "http://localhost:8084",
            "job_name": "student-ci-test",
            "project_key": "STUA1",
            "application_repository": "student-management-system",
            "automation_repository": "student-management-tests",
            "github_owner": "walidhnaien",
            "allowed_jobs": ["student-ci-test"],
            "branch_parameter": None,
            "n8n_webhook_credential_id": "n8n-webhook-basic-auth",
        }

    def existing_branch_job_config(self):
        settings = self.branch_job_settings()
        config_xml = jenkins_server.transform_branch_pipeline(
            self.SOURCE_JOB_XML,
            settings,
            "STUA1-1",
            "test/STUA1-1",
            "student-ci-test-test-STUA1-1",
        )
        root = ET.fromstring(config_xml)
        script_node = root.find("./definition/script")
        script = script_node.text.replace(
            'userRemoteConfigs: [[url: "${SYSTEM_REPOSITORY}"]]',
            'userRemoteConfigs: [[\n'
            '                            url: "${SYSTEM_REPOSITORY}"\n'
            '                        ]]',
        ).replace(
            'userRemoteConfigs: [[url: "${TEST_REPOSITORY}"]]',
            'userRemoteConfigs: [[\n'
            '                            url: "${TEST_REPOSITORY}"\n'
            '                        ]]',
        )
        script = script.replace(
            "bat 'mvn clean test'",
            """bat '''
                        java -version
                        mvn -version
                        mvn -B clean test ^
                          -Dheadless=true ^
                          -DbaseUrl=%FRONTEND_URL%
                    '''""",
        )
        script = script.replace(
            "junit 'student-management-tests/target/surefire-reports/*.xml'",
            """junit(
                    allowEmptyResults: true,
                    testResults:
                        'student-management-tests/target/surefire-reports/*.xml'
                )""",
        )
        script = script.replace(
            "pipeline {",
            """pipeline {
    triggers {
        pollSCM('H/5 * * * *')
        cron('H/10 * * * *')
        upstream('student-ci-test')
    }""",
            1,
        )
        script_node.text = script

        properties = root.find("./properties")
        trigger_property = ET.SubElement(
            properties,
            "org.jenkinsci.plugins.workflow.job.properties."
            "PipelineTriggersJobProperty",
        )
        triggers = ET.SubElement(trigger_property, "triggers")
        for trigger_name in (
            "hudson.triggers.SCMTrigger",
            "hudson.triggers.TimerTrigger",
            "hudson.triggers.ReverseBuildTrigger",
            "com.cloudbees.jenkins.GitHubPushTrigger",
        ):
            trigger = ET.SubElement(triggers, trigger_name)
            ET.SubElement(trigger, "spec").text = "H/5 * * * *"
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)

    def confirmed_update_mocks(self, current_config=None, updated_config=None):
        settings = self.branch_job_settings()
        current_config = current_config or self.existing_branch_job_config()
        updated_config = updated_config or (
            jenkins_server.transform_existing_branch_job_config(
                current_config,
                settings,
                "STUA1-1",
                "test/STUA1-1",
                "student-ci-test-test-STUA1-1",
            )
        )
        return (
            patch.object(
                jenkins_server,
                "get_jenkins_settings",
                return_value=settings,
            ),
            patch.object(
                jenkins_server,
                "get_jenkins_identity",
                return_value="student-qa-admin",
            ),
            patch.object(
                jenkins_server,
                "get_job_metadata",
                side_effect=[
                    {"name": "student-ci-test", "buildable": True},
                    {
                        "name": "student-ci-test-test-STUA1-1",
                        "buildable": True,
                    },
                    {
                        "name": "student-ci-test-test-STUA1-1",
                        "buildable": True,
                    },
                ],
            ),
            patch.object(
                jenkins_server,
                "get_job_config_xml",
                side_effect=[current_config, updated_config],
            ),
            patch.object(
                jenkins_server,
                "update_branch_jenkins_job_config",
            ),
        )

    def safe_branch_trigger_config(self):
        settings = self.branch_job_settings()
        return jenkins_server.transform_existing_branch_job_config(
            self.existing_branch_job_config(),
            settings,
            "STUA1-1",
            "test/STUA1-1",
            "student-ci-test-test-STUA1-1",
        )

    def branch_trigger_job_metadata(self):
        return {
            "name": "student-ci-test-test-STUA1-1",
            "buildable": True,
            "property": [
                {
                    "parameterDefinitions": [
                        {
                            "name": "BRANCH_NAME",
                            "type": "StringParameterDefinition",
                        }
                    ]
                }
            ],
        }

    def branch_trigger_patches(self, config_xml=None):
        return (
            patch.object(
                jenkins_server,
                "get_jenkins_settings",
                return_value=self.branch_job_settings(),
            ),
            patch.object(
                jenkins_server,
                "get_jenkins_identity",
                return_value="student-qa-admin",
            ),
            patch.object(
                jenkins_server,
                "get_job_metadata",
                return_value=self.branch_trigger_job_metadata(),
            ),
            patch.object(
                jenkins_server,
                "get_job_config_xml",
                return_value=config_xml or self.safe_branch_trigger_config(),
            ),
        )

    def test_job_path_encodes_each_folder_segment(self):
        self.assertEqual(
            jenkins_server.encode_job_path("folder name/student-ci-test"),
            "folder%20name/student-ci-test",
        )

    def test_job_path_rejects_empty_and_traversal_segments(self):
        for job_path in ("folder//job", "../job", "job/.."):
            with self.subTest(job_path=job_path):
                with self.assertRaises(
                    jenkins_server.JenkinsIntegrationError
                ):
                    jenkins_server.encode_job_path(job_path)

    def test_connection_tool_uses_get_and_does_not_return_credentials(self):
        response = Mock(status_code=200)
        response.json.return_value = {"mode": "NORMAL"}

        with patch.dict(
            os.environ,
            {"JENKINS_USER": ""},
        ), patch.object(
            jenkins_server,
            "TOKEN_FILE",
            Mock(is_file=Mock(return_value=False)),
        ), patch.object(
            jenkins_server.requests, "get", return_value=response
        ) as get_request:
            result = jenkins_server.test_jenkins_connection()

        self.assertIn("JENKINS_CONNECTION_SUCCESS", result)
        self.assertIn("Access: anonymous", result)
        self.assertNotIn("token", result.lower())
        self.assertEqual(
            get_request.call_args.args[0],
            "http://localhost:8084/api/json",
        )
        self.assertEqual(get_request.call_args.kwargs["timeout"], 15)
        self.assertFalse(get_request.call_args.kwargs["allow_redirects"])

    def test_job_tool_encodes_nested_job_name(self):
        with patch.object(
            jenkins_server,
            "get_jenkins_config",
            return_value=("http://localhost:8084", "folder name/student-ci-test"),
        ), patch.object(
            jenkins_server,
            "get_json",
            return_value={
                "name": "student-ci-test",
                "color": "blue",
                "buildable": True,
                "_class": "org.jenkinsci.plugins.workflow.job.WorkflowJob",
                "property": [
                    {
                        "parameterDefinitions": [
                            {"name": "BRANCH_NAME", "type": "StringParameterDefinition"}
                        ]
                    }
                ],
                "lastBuild": {"number": 7},
            },
        ) as get_json:
            result = jenkins_server.get_jenkins_job()

        self.assertIn("JENKINS_JOB_FOUND", result)
        self.assertIn("Job type: Pipeline", result)
        self.assertIn("Parameterized: yes", result)
        self.assertIn("Branch parameter: BRANCH_NAME", result)
        self.assertIn("folder%20name/student-ci-test", get_json.call_args.args[0])

    def test_branch_job_inputs_generate_only_expected_name(self):
        normalized, job_name = jenkins_server.validate_branch_job_inputs(
            "STUA1-1",
            "test/STUA1-1",
        )

        self.assertEqual(normalized, "test-STUA1-1")
        self.assertEqual(job_name, "student-ci-test-test-STUA1-1")

    def test_branch_job_inputs_reject_invalid_or_mismatched_values(self):
        cases = (
            ("stua1-1", "test/STUA1-1"),
            ("STUA1-1", "test/STUA1-2"),
            ("STUA1-1", "test/../STUA1-1"),
            ("STUA1-1", "master"),
        )
        for jira_key, branch in cases:
            with self.subTest(jira_key=jira_key, branch=branch):
                with self.assertRaises(
                    jenkins_server.JenkinsIntegrationError
                ):
                    jenkins_server.validate_branch_job_inputs(
                        jira_key,
                        branch,
                    )

    def test_branch_job_inputs_require_configured_jira_project(self):
        with self.assertRaisesRegex(
            jenkins_server.JenkinsIntegrationError,
            "configured project",
        ):
            jenkins_server.validate_branch_job_inputs(
                "OTHER-1",
                "test/OTHER-1",
                "STUA1",
            )

    def test_github_branch_lookup_uses_only_configured_repository(self):
        response = Mock(status_code=200)
        response.json.return_value = {"commit": {"sha": "a" * 40}}
        with patch.object(
            jenkins_server.requests,
            "get",
            return_value=response,
        ) as get_request:
            sha = jenkins_server.get_github_branch_commit(
                self.branch_job_settings(),
                "test/STUA1-1",
            )

        self.assertEqual(sha, "a" * 40)
        self.assertEqual(
            get_request.call_args.args[0],
            "https://api.github.com/repos/walidhnaien/"
            "student-management-tests/branches/test%2FSTUA1-1",
        )
        self.assertFalse(get_request.call_args.kwargs["allow_redirects"])

    def test_branch_pipeline_transform_preserves_workflow_and_restricts_sources(self):
        settings = self.branch_job_settings()
        transformed = jenkins_server.transform_branch_pipeline(
            self.SOURCE_JOB_XML,
            settings,
            "STUA1-1",
            "test/STUA1-1",
            "student-ci-test-test-STUA1-1",
        ).decode("utf-8")

        self.assertIn(
            "https://github.com/walidhnaien/student-management-system.git",
            transformed,
        )
        self.assertIn("SYSTEM_BRANCH = 'master'", transformed)
        self.assertIn(
            "https://github.com/walidhnaien/student-management-tests.git",
            transformed,
        )
        self.assertIn("*/${env.VALIDATED_BRANCH_NAME}", transformed)
        self.assertIn("defaultValue: 'test/STUA1-1'", transformed)
        self.assertIn("def expectedJob = 'student-ci-test-test-STUA1-1'", transformed)
        self.assertIn("def expectedBranch = 'test/STUA1-1'", transformed)
        self.assertIn("student-management-tests/target/surefire-reports", transformed)
        self.assertNotIn("student-management-Test", transformed)
        self.assertNotIn("TEST_BRANCH", transformed)

    def test_n8n_webhook_transform_uses_jenkins_basic_auth_credential(self):
        source_xml = self.SOURCE_JOB_XML.replace(
            "        API_URL = 'http://localhost:8080/api/students'\n",
            "        API_URL = 'http://localhost:8080/api/students'\n"
            "        N8N_WEBHOOK =\n"
            "            'http://localhost:5678/webhook/jenkins-qa'\n",
        ).replace(
            "            echo 'Notify and report final status'",
            """            withEnv([]) {
                powershell '''
                    $payload = @{ status = "SUCCESS" } | ConvertTo-Json
                    Invoke-RestMethod `
                        -Uri $env:N8N_WEBHOOK `
                        -Method POST `
                        -ContentType "application/json" `
                        -Body $payload `
                        -TimeoutSec 10
                '''
            }""",
        )
        settings = self.branch_job_settings()
        generated = jenkins_server.transform_branch_pipeline(
            source_xml,
            settings,
            "STUA1-1",
            "test/STUA1-1",
            "student-ci-test-test-STUA1-1",
        )
        generated_script = ET.fromstring(generated).findtext(
            "./definition/script"
        )

        self.assertTrue(
            jenkins_server.has_authenticated_n8n_webhook(
                generated_script,
                "n8n-webhook-basic-auth",
            )
        )
        self.assertIn(
            "credentialsId: 'n8n-webhook-basic-auth'",
            generated_script,
        )
        self.assertIn(
            '-Headers @{ Authorization = "Basic $authHeader" }',
            generated_script,
        )
        self.assertNotIn("N8N_PASSWORD: ", generated_script)

    def test_n8n_webhook_auth_transform_is_idempotent_and_fails_closed(self):
        script = """pipeline {
    environment {
        N8N_WEBHOOK = 'http://localhost:5678/webhook/jenkins-qa'
    }
    steps {
        powershell '''
            Invoke-RestMethod `
                -Uri $env:N8N_WEBHOOK `
                -Method POST `
                -ContentType "application/json" `
                -Body $payload `
                -TimeoutSec 10
        '''
    }
}"""
        credential_id = "n8n-webhook-basic-auth"
        configured = jenkins_server.configure_n8n_webhook_auth(
            script,
            credential_id,
        )

        self.assertEqual(
            jenkins_server.configure_n8n_webhook_auth(
                configured,
                credential_id,
            ),
            configured,
        )
        self.assertTrue(
            jenkins_server.has_authenticated_n8n_webhook(
                configured,
                credential_id,
            )
        )
        self.assertFalse(
            jenkins_server.has_authenticated_n8n_webhook(
                script,
                credential_id,
            )
        )
        with self.assertRaises(jenkins_server.JenkinsIntegrationError):
            jenkins_server.configure_n8n_webhook_auth(
                script.replace("-Method POST `", "-Method POST `\n"
                "                Invoke-RestMethod `"),
                credential_id,
            )

    def test_existing_job_update_secures_legacy_n8n_notification(self):
        root = ET.fromstring(self.existing_branch_job_config())
        script_node = root.find("./definition/script")
        script_node.text = script_node.text.replace(
            "        API_URL = 'http://localhost:8080/api/students'",
            "        API_URL = 'http://localhost:8080/api/students'\n"
            "        N8N_WEBHOOK =\n"
            "            'http://localhost:5678/webhook/jenkins-qa'",
        ).replace(
            "        echo 'Notify and report final status'",
            """        withEnv([]) {
            powershell '''
                $payload = @{ status = "SUCCESS" } | ConvertTo-Json
                Invoke-RestMethod `
                    -Uri $env:N8N_WEBHOOK `
                    -Method POST `
                    -ContentType "application/json" `
                    -Body $payload `
                    -TimeoutSec 10
            '''
        }""",
        )
        current = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        settings = self.branch_job_settings()

        updated = jenkins_server.transform_existing_branch_job_config(
            current,
            settings,
            "STUA1-1",
            "test/STUA1-1",
            "student-ci-test-test-STUA1-1",
        )
        updated_root = ET.fromstring(updated)
        updated_script = updated_root.findtext("./definition/script")

        self.assertTrue(
            jenkins_server.verify_branch_job_update_config(
                updated,
                "student-ci-test-test-STUA1-1",
                "STUA1-1",
                "test/STUA1-1",
                settings,
            )
        )
        self.assertTrue(
            jenkins_server.has_authenticated_n8n_webhook(
                updated_script,
                settings["n8n_webhook_credential_id"],
            )
        )
        self.assertNotIn("password: '", updated_script)

    def test_branch_job_update_precheck_does_not_write(self):
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value=self.branch_job_settings(),
        ), patch.object(
            jenkins_server,
            "update_branch_jenkins_job_config",
        ) as update_config, patch.object(
            jenkins_server.requests,
            "post",
        ) as post_request:
            result = jenkins_server.update_branch_test_job(
                "STUA1-1",
                "test/STUA1-1",
                confirmed=False,
            )

        self.assertIn("JENKINS_JOB_UPDATE_PRECHECK", result)
        self.assertIn("Write performed: NO", result)
        update_config.assert_not_called()
        post_request.assert_not_called()

    def test_confirmed_branch_job_update_succeeds_and_verifies_live_config(self):
        with ExitStack() as stack:
            patches = [
                stack.enter_context(patcher)
                for patcher in self.confirmed_update_mocks()
            ]
            result = jenkins_server.update_branch_test_job(
                "STUA1-1",
                "test/STUA1-1",
                confirmed=True,
            )

        self.assertIn("JENKINS_BRANCH_JOB_UPDATE_RESULT", result)
        self.assertIn("Effective principal: student-qa-admin", result)
        self.assertIn(
            "Modified job: student-ci-test-test-STUA1-1",
            result,
        )
        self.assertIn("Source job unchanged: YES", result)
        self.assertIn("Maven command: mvn -B clean test", result)
        self.assertIn("Empty reports allowed: NO", result)
        self.assertIn("Build triggered: NO", result)
        patches[4].assert_called_once()
        self.assertEqual(
            patches[4].call_args.args[1],
            "student-ci-test-test-STUA1-1",
        )

    def test_branch_job_update_rejects_mismatched_jira_and_branch(self):
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value=self.branch_job_settings(),
        ), patch.object(
            jenkins_server,
            "update_branch_jenkins_job_config",
        ) as update_config:
            result = jenkins_server.update_branch_test_job(
                "STUA1-1",
                "test/STUA1-2",
                confirmed=True,
            )

        self.assertIn("Test branch must match", result)
        update_config.assert_not_called()

    def test_existing_job_transform_removes_all_automatic_triggers(self):
        settings = self.branch_job_settings()
        current = self.existing_branch_job_config()
        transformed = jenkins_server.transform_existing_branch_job_config(
            current,
            settings,
            "STUA1-1",
            "test/STUA1-1",
            "student-ci-test-test-STUA1-1",
        )
        root = ET.fromstring(transformed)
        script = root.findtext("./definition/script")

        self.assertFalse(
            jenkins_server.has_automatic_job_triggers(root, script)
        )
        self.assertNotIn("pollSCM", script)
        self.assertNotIn("cron(", script)
        self.assertNotIn("upstream(", script)

    def test_existing_job_transform_preserves_repositories_branches_and_validation(self):
        settings = self.branch_job_settings()
        transformed = jenkins_server.transform_existing_branch_job_config(
            self.existing_branch_job_config(),
            settings,
            "STUA1-1",
            "test/STUA1-1",
            "student-ci-test-test-STUA1-1",
        )

        self.assertTrue(
            jenkins_server.verify_branch_job_update_config(
                transformed,
                "student-ci-test-test-STUA1-1",
                "STUA1-1",
                "test/STUA1-1",
                settings,
            )
        )
        text = transformed.decode("utf-8")
        self.assertIn(
            "https://github.com/walidhnaien/"
            "student-management-system.git",
            text,
        )
        self.assertIn(
            "https://github.com/walidhnaien/"
            "student-management-tests.git",
            text,
        )
        self.assertIn("SYSTEM_BRANCH = 'master'", text)
        self.assertIn("defaultValue", text)
        self.assertIn("test/STUA1-1", text)
        self.assertIn("def expectedBranch = 'test/STUA1-1'", text)

    def test_exact_live_checkout_format_is_eligible_for_repair(self):
        settings = self.branch_job_settings()
        current_config = self.existing_branch_job_config()

        self.assertTrue(
            jenkins_server.verify_branch_job_config(
                current_config,
                "student-ci-test-test-STUA1-1",
                "STUA1-1",
                "test/STUA1-1",
                settings,
            )
        )
        updated_config = jenkins_server.transform_existing_branch_job_config(
            current_config,
            settings,
            "STUA1-1",
            "test/STUA1-1",
            "student-ci-test-test-STUA1-1",
        )
        self.assertTrue(
            jenkins_server.verify_branch_job_update_config(
                updated_config,
                "student-ci-test-test-STUA1-1",
                "STUA1-1",
                "test/STUA1-1",
                settings,
            )
        )
        updated_script = ET.fromstring(updated_config).findtext(
            "./definition/script"
        )
        self.assertNotIn("pollSCM", updated_script)
        self.assertIn("allowEmptyResults: false", updated_script)
        self.assertIn("mvn -B clean test", updated_script)

    def test_flexible_checkout_validation_still_rejects_wrong_repository(self):
        settings = self.branch_job_settings()
        current = self.existing_branch_job_config()
        root = ET.fromstring(current)
        script_node = root.find("./definition/script")
        script_node.text = script_node.text.replace(
            '"${TEST_REPOSITORY}"',
            '"https://example.invalid/untrusted.git"',
        )

        self.assertFalse(
            jenkins_server.verify_branch_job_config(
                ET.tostring(root),
                "student-ci-test-test-STUA1-1",
                "STUA1-1",
                "test/STUA1-1",
                settings,
            )
        )

    def test_existing_job_transform_runs_maven_in_automation_directory(self):
        transformed = jenkins_server.transform_existing_branch_job_config(
            self.existing_branch_job_config(),
            self.branch_job_settings(),
            "STUA1-1",
            "test/STUA1-1",
            "student-ci-test-test-STUA1-1",
        ).decode("utf-8")

        self.assertRegex(
            transformed,
            r"dir\('student-management-tests'\)\s*\{\s*"
            r"bat 'mvn -B clean test'",
        )
        self.assertNotIn("mvn -version", transformed)
        self.assertNotIn("returnStatus:", transformed)

    def test_existing_job_transform_requires_and_publishes_surefire_reports(self):
        transformed = jenkins_server.transform_existing_branch_job_config(
            self.existing_branch_job_config(),
            self.branch_job_settings(),
            "STUA1-1",
            "test/STUA1-1",
            "student-ci-test-test-STUA1-1",
        ).decode("utf-8")

        self.assertIn("allowEmptyResults: false", transformed)
        self.assertIn(
            "student-management-tests/target/surefire-reports/*.xml",
            transformed,
        )
        self.assertIn("junit(", transformed)

    def test_existing_job_transform_rejects_unsafe_branch_or_repository(self):
        settings = self.branch_job_settings()
        root = ET.fromstring(self.existing_branch_job_config())
        script_node = root.find("./definition/script")
        script_node.text = script_node.text.replace(
            "def expectedBranch = 'test/STUA1-1'",
            "def expectedBranch = 'master'",
        )
        with self.assertRaises(
            jenkins_server.JenkinsIntegrationError
        ):
            jenkins_server.transform_existing_branch_job_config(
                ET.tostring(root),
                settings,
                "STUA1-1",
                "test/STUA1-1",
                "student-ci-test-test-STUA1-1",
            )

    def test_branch_job_update_validates_then_posts_only_target_job_config(self):
        settings = self.branch_job_settings()
        config_xml = self.existing_branch_job_config()
        crumb_response = Mock(status_code=404)
        post_response = Mock(status_code=200)
        with patch.object(
            jenkins_server,
            "get_jenkins_auth",
            return_value=("qa-user", "secret-token"),
        ), patch.object(
            jenkins_server,
            "jenkins_get",
            return_value=crumb_response,
        ), patch.object(
            jenkins_server.requests,
            "post",
            return_value=post_response,
        ) as post_request:
            jenkins_server.update_branch_jenkins_job_config(
                settings,
                "student-ci-test-test-STUA1-1",
                config_xml,
            )

        self.assertEqual(
            post_request.call_args.args[0],
            "http://localhost:8084/"
            "job/student-ci-test-test-STUA1-1/config.xml",
        )
        self.assertEqual(
            post_request.call_args.kwargs["auth"],
            ("qa-user", "secret-token"),
        )
        self.assertNotIn(
            "secret-token",
            str(post_request.call_args.kwargs.get("headers")),
        )
        self.assertFalse(post_request.call_args.kwargs["allow_redirects"])

    def test_branch_job_update_helper_rejects_arbitrary_and_source_jobs(self):
        settings = self.branch_job_settings()
        for job_name in ("student-ci-test", "unrelated-job"):
            with self.subTest(job_name=job_name), patch.object(
                jenkins_server.requests,
                "post",
            ) as post_request:
                with self.assertRaises(
                    jenkins_server.JenkinsIntegrationError
                ):
                    jenkins_server.update_branch_jenkins_job_config(
                        settings,
                        job_name,
                        b"<flow-definition />",
                    )
                post_request.assert_not_called()

    def test_branch_job_update_rejects_missing_target(self):
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value=self.branch_job_settings(),
        ), patch.object(
            jenkins_server,
            "get_jenkins_identity",
            return_value="student-qa-admin",
        ), patch.object(
            jenkins_server,
            "get_job_metadata",
            side_effect=[
                {"name": "student-ci-test"},
                None,
            ],
        ), patch.object(
            jenkins_server,
            "update_branch_jenkins_job_config",
        ) as update_config:
            result = jenkins_server.update_branch_test_job(
                "STUA1-1",
                "test/STUA1-1",
                confirmed=True,
            )

        self.assertIn("HTTP status: 404", result)
        update_config.assert_not_called()

    def test_branch_job_update_rejects_unbuildable_target(self):
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value=self.branch_job_settings(),
        ), patch.object(
            jenkins_server,
            "get_jenkins_identity",
            return_value="student-qa-admin",
        ), patch.object(
            jenkins_server,
            "get_job_metadata",
            side_effect=[
                {"name": "student-ci-test", "buildable": True},
                {
                    "name": "student-ci-test-test-STUA1-1",
                    "buildable": False,
                },
            ],
        ), patch.object(
            jenkins_server,
            "update_branch_jenkins_job_config",
        ) as update_config:
            result = jenkins_server.update_branch_test_job(
                "STUA1-1",
                "test/STUA1-1",
                confirmed=True,
            )

        self.assertIn("not buildable", result)
        update_config.assert_not_called()

    def test_branch_job_update_rejects_anonymous_identity(self):
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value=self.branch_job_settings(),
        ), patch.object(
            jenkins_server,
            "get_jenkins_identity",
            side_effect=jenkins_server.JenkinsIntegrationError(
                "Jenkins authentication is required for job updates."
            ),
        ), patch.object(
            jenkins_server,
            "update_branch_jenkins_job_config",
        ) as update_config:
            result = jenkins_server.update_branch_test_job(
                "STUA1-1",
                "test/STUA1-1",
                confirmed=True,
            )

        self.assertIn("authentication is required", result)
        update_config.assert_not_called()

    def test_identity_helper_rejects_anonymous_jenkins_whoami(self):
        response = Mock(status_code=200)
        response.json.return_value = {
            "authenticated": True,
            "anonymous": True,
            "name": "anonymous",
        }
        with patch.object(
            jenkins_server,
            "jenkins_get",
            return_value=response,
        ):
            with self.assertRaisesRegex(
                jenkins_server.JenkinsIntegrationError,
                "authentication is required",
            ):
                jenkins_server.get_jenkins_identity(
                    self.branch_job_settings()
                )

    def test_identity_helper_accepts_authenticated_nonanonymous_principal(self):
        response = Mock(status_code=200)
        response.json.return_value = {
            "authenticated": True,
            "anonymous": False,
            "name": "student-qa-admin",
        }
        with patch.object(
            jenkins_server,
            "jenkins_get",
            return_value=response,
        ):
            principal = jenkins_server.get_jenkins_identity(
                self.branch_job_settings()
            )

        self.assertEqual(principal, "student-qa-admin")

    def test_identity_helper_never_returns_or_logs_credentials(self):
        response = Mock(status_code=200)
        response.json.return_value = {
            "authenticated": True,
            "anonymous": False,
            "name": "student-qa-admin",
        }
        with patch.object(
            jenkins_server,
            "get_jenkins_auth",
            return_value=("qa-user", "secret-api-token"),
        ), patch.object(
            jenkins_server.requests,
            "get",
            return_value=response,
        ) as get_request:
            principal = jenkins_server.get_jenkins_identity(
                self.branch_job_settings()
            )

        self.assertEqual(principal, "student-qa-admin")
        self.assertNotIn("secret-api-token", principal)
        self.assertEqual(
            get_request.call_args.kwargs["auth"],
            ("qa-user", "secret-api-token"),
        )

    def test_branch_job_update_http_failure_does_not_expose_response(self):
        settings = self.branch_job_settings()
        crumb_response = Mock(status_code=404)
        failure_response = Mock(
            status_code=500,
            text="secret-token sensitive body",
        )
        with patch.object(
            jenkins_server,
            "get_jenkins_auth",
            return_value=("qa-user", "secret-token"),
        ), patch.object(
            jenkins_server,
            "jenkins_get",
            return_value=crumb_response,
        ), patch.object(
            jenkins_server.requests,
            "post",
            return_value=failure_response,
        ):
            with self.assertRaises(
                jenkins_server.JenkinsIntegrationError
            ) as error:
                jenkins_server.update_branch_jenkins_job_config(
                    settings,
                    "student-ci-test-test-STUA1-1",
                    b"<flow-definition />",
                )

        self.assertEqual(error.exception.status_code, 500)
        self.assertNotIn("secret-token", str(error.exception))
        self.assertNotIn("sensitive body", str(error.exception))

    def test_branch_job_update_post_exception_does_not_expose_credentials(self):
        settings = self.branch_job_settings()
        with patch.object(
            jenkins_server,
            "get_jenkins_auth",
            return_value=("qa-user", "secret-token"),
        ), patch.object(
            jenkins_server,
            "jenkins_get",
            return_value=Mock(status_code=404),
        ), patch.object(
            jenkins_server.requests,
            "post",
            side_effect=requests.ConnectionError(
                "secret-token must not be exposed"
            ),
        ):
            with self.assertRaises(
                jenkins_server.JenkinsIntegrationError
            ) as error:
                jenkins_server.update_branch_jenkins_job_config(
                    settings,
                    "student-ci-test-test-STUA1-1",
                    b"<flow-definition />",
                )

        self.assertNotIn("secret-token", str(error.exception))

    def test_branch_job_update_fails_when_post_write_verification_fails(self):
        settings = self.branch_job_settings()
        config_xml = self.existing_branch_job_config()
        with ExitStack() as stack:
            patches = [
                stack.enter_context(patcher)
                for patcher in self.confirmed_update_mocks(
                    current_config=config_xml,
                    updated_config=b"<invalid",
                )
            ]
            result = jenkins_server.update_branch_test_job(
                "STUA1-1",
                "test/STUA1-1",
                confirmed=True,
            )

        self.assertIn("live configuration verification failed", result)
        patches[4].assert_called_once()

    def test_branch_job_update_does_not_call_any_build_endpoint(self):
        settings = self.branch_job_settings()
        with patch.object(
            jenkins_server,
            "get_jenkins_auth",
            return_value=None,
        ), patch.object(
            jenkins_server,
            "jenkins_get",
            return_value=Mock(status_code=404),
        ), patch.object(
            jenkins_server.requests,
            "post",
            return_value=Mock(status_code=200),
        ) as post_request:
            jenkins_server.update_branch_jenkins_job_config(
                settings,
                "student-ci-test-test-STUA1-1",
                b"<flow-definition />",
            )

        self.assertEqual(post_request.call_count, 1)
        self.assertTrue(
            post_request.call_args.args[0].endswith("/config.xml")
        )
        self.assertNotIn("/build", post_request.call_args.args[0])

    def test_branch_job_tool_returns_precheck_without_posting(self):
        settings = self.branch_job_settings()
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value=settings,
        ), patch.object(
            jenkins_server,
            "get_github_branch_commit",
            return_value="a" * 40,
        ), patch.object(
            jenkins_server,
            "get_job_metadata",
            return_value=None,
        ), patch.object(
            jenkins_server,
            "get_job_config_xml",
            return_value=self.SOURCE_JOB_XML,
        ), patch.object(
            jenkins_server.requests,
            "post",
        ) as post_request:
            result = jenkins_server.create_branch_test_job(
                "STUA1-1",
                "test/STUA1-1",
            )

        self.assertIn("JENKINS_JOB_CREATION_PRECHECK", result)
        self.assertIn("Generated Jenkins job: student-ci-test-test-STUA1-1", result)
        self.assertIn("Branch exists remotely: YES", result)
        self.assertIn("Creation allowed: YES after explicit confirmation", result)
        post_request.assert_not_called()

    def test_branch_job_tool_rejects_missing_github_branch(self):
        settings = self.branch_job_settings()
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value=settings,
        ), patch.object(
            jenkins_server,
            "get_github_branch_commit",
            return_value=None,
        ), patch.object(
            jenkins_server,
            "get_job_metadata",
            return_value=None,
        ), patch.object(
            jenkins_server,
            "get_job_config_xml",
            return_value=self.SOURCE_JOB_XML,
        ), patch.object(
            jenkins_server,
            "create_jenkins_job",
        ) as create_job:
            result = jenkins_server.create_branch_test_job(
                "STUA1-1",
                "test/STUA1-1",
                confirmed=True,
            )

        self.assertIn("Automation branch does not exist", result)
        create_job.assert_not_called()

    def test_branch_job_tool_never_overwrites_existing_job(self):
        settings = self.branch_job_settings()
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value=settings,
        ), patch.object(
            jenkins_server,
            "get_github_branch_commit",
            return_value="a" * 40,
        ), patch.object(
            jenkins_server,
            "get_job_metadata",
            return_value={"name": "student-ci-test-test-STUA1-1"},
        ), patch.object(
            jenkins_server,
            "get_job_config_xml",
            return_value=self.SOURCE_JOB_XML,
        ), patch.object(
            jenkins_server,
            "create_jenkins_job",
        ) as create_job:
            result = jenkins_server.create_branch_test_job(
                "STUA1-1",
                "test/STUA1-1",
                confirmed=True,
            )

        self.assertIn("already exists", result)
        create_job.assert_not_called()

    def test_create_job_posts_only_to_local_create_item_with_crumb(self):
        settings = self.branch_job_settings()
        crumb_response = Mock(status_code=200)
        crumb_response.json.return_value = {
            "crumbRequestField": "Jenkins-Crumb",
            "crumb": "mock-crumb",
        }
        create_response = Mock(status_code=200)
        with patch.object(
            jenkins_server,
            "jenkins_get",
            return_value=crumb_response,
        ) as get_request, patch.object(
            jenkins_server.requests,
            "post",
            return_value=create_response,
        ) as post_request:
            jenkins_server.create_jenkins_job(
                settings,
                "student-ci-test-test-STUA1-1",
                b"<flow-definition />",
            )

        get_request.assert_called_once_with(
            settings,
            "/crumbIssuer/api/json",
        )
        self.assertEqual(
            post_request.call_args.args[0],
            "http://localhost:8084/createItem",
        )
        self.assertEqual(
            post_request.call_args.kwargs["params"],
            {"name": "student-ci-test-test-STUA1-1"},
        )
        self.assertEqual(
            post_request.call_args.kwargs["headers"]["Jenkins-Crumb"],
            "mock-crumb",
        )
        self.assertFalse(post_request.call_args.kwargs["allow_redirects"])

    def test_create_job_refuses_non_localhost_before_http_write(self):
        settings = self.branch_job_settings()
        settings["base_url"] = "http://jenkins.example.com"
        with patch.object(jenkins_server.requests, "post") as post_request:
            with self.assertRaisesRegex(
                jenkins_server.JenkinsIntegrationError,
                "trusted localhost",
            ):
                jenkins_server.create_jenkins_job(
                    settings,
                    "student-ci-test-test-STUA1-1",
                    b"<flow-definition />",
                )

        post_request.assert_not_called()

    def test_branch_job_tool_creates_only_generated_job_after_confirmation(self):
        settings = self.branch_job_settings()
        generated_xml = jenkins_server.transform_branch_pipeline(
            self.SOURCE_JOB_XML,
            settings,
            "STUA1-1",
            "test/STUA1-1",
            "student-ci-test-test-STUA1-1",
        )
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value=settings,
        ), patch.object(
            jenkins_server,
            "get_github_branch_commit",
            return_value="a" * 40,
        ), patch.object(
            jenkins_server,
            "get_job_metadata",
            side_effect=[
                None,
                {
                    "name": "student-ci-test-test-STUA1-1",
                    "buildable": True,
                },
            ],
        ), patch.object(
            jenkins_server,
            "get_job_config_xml",
            side_effect=[self.SOURCE_JOB_XML, generated_xml],
        ), patch.object(
            jenkins_server,
            "create_jenkins_job",
        ) as create_job, patch.object(
            jenkins_server,
            "trigger_jenkins_job",
        ) as trigger_job:
            result = jenkins_server.create_branch_test_job(
                "STUA1-1",
                "test/STUA1-1",
                confirmed=True,
            )

        self.assertIn("JENKINS_BRANCH_TEST_JOB_CREATED", result)
        self.assertIn("Build triggered: NO", result)
        create_job.assert_called_once_with(
            settings,
            "student-ci-test-test-STUA1-1",
            generated_xml,
        )
        trigger_job.assert_not_called()

    def test_build_trigger_requires_confirmation_without_requests(self):
        with patch.object(jenkins_server, "get_json") as get_json, patch.object(
            jenkins_server, "post_build"
        ) as post_build:
            result = jenkins_server.trigger_jenkins_job("student-ci-test")

        self.assertIn("Explicit human confirmation is required", result)
        get_json.assert_not_called()
        post_build.assert_not_called()

    def test_post_build_uses_post_without_following_redirects(self):
        response = Mock(status_code=201)
        with patch.dict(
            os.environ,
            {"JENKINS_USER": ""},
        ), patch.object(
            jenkins_server,
            "TOKEN_FILE",
            Mock(is_file=Mock(return_value=False)),
        ), patch.object(
            jenkins_server.requests,
            "post",
            return_value=response,
        ) as post_request:
            result = jenkins_server.post_build(
                "/job/student-ci-test/build",
                parameters={"BRANCH_NAME": "test/STUA1-1"},
            )

        self.assertIs(result, response)
        self.assertEqual(
            post_request.call_args.args[0],
            "http://localhost:8084/job/student-ci-test/build",
        )
        self.assertEqual(
            post_request.call_args.kwargs["data"],
            {"BRANCH_NAME": "test/STUA1-1"},
        )
        self.assertFalse(post_request.call_args.kwargs["allow_redirects"])

    def test_post_build_reports_http_failure_without_response_body(self):
        response = Mock(status_code=403, text="sensitive response content")
        with patch.dict(
            os.environ,
            {"JENKINS_USER": ""},
        ), patch.object(
            jenkins_server,
            "TOKEN_FILE",
            Mock(is_file=Mock(return_value=False)),
        ), patch.object(
            jenkins_server.requests,
            "post",
            return_value=response,
        ):
            with self.assertRaises(
                jenkins_server.JenkinsIntegrationError
            ) as error:
                jenkins_server.post_build("/job/student-ci-test/build")

        self.assertEqual(error.exception.status_code, 403)
        self.assertNotIn("sensitive response content", str(error.exception))

    def test_build_trigger_rejects_jobs_not_explicitly_allowed(self):
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value={
                "base_url": "http://localhost:8084",
                "job_name": "student-ci-test",
                "allowed_jobs": ["student-ci-test"],
                "branch_parameter": None,
            },
        ), patch.object(jenkins_server, "get_json") as get_json, patch.object(
            jenkins_server, "post_build"
        ) as post_build:
            result = jenkins_server.trigger_jenkins_job(
                "unlisted-job",
                confirmed=True,
            )

        self.assertIn("not configured as allowed", result)
        get_json.assert_not_called()
        post_build.assert_not_called()

    def test_branch_build_precheck_validates_without_calling_build_endpoint(self):
        with ExitStack() as stack:
            for patcher in self.branch_trigger_patches():
                stack.enter_context(patcher)
            post_build = stack.enter_context(
                patch.object(jenkins_server, "post_build")
            )
            result = jenkins_server.trigger_jenkins_job(
                "student-ci-test-test-STUA1-1",
                confirmed=False,
            )

        self.assertIn("JENKINS_BUILD_PRECHECK", result)
        self.assertIn("BRANCH_NAME: test/STUA1-1", result)
        self.assertIn("Explicit human confirmation required: YES", result)
        post_build.assert_not_called()

    def test_branch_build_requires_confirmation_before_build_endpoint(self):
        with ExitStack() as stack:
            for patcher in self.branch_trigger_patches():
                stack.enter_context(patcher)
            post_build = stack.enter_context(
                patch.object(jenkins_server, "post_build")
            )
            result = jenkins_server.trigger_jenkins_job(
                "student-ci-test-test-STUA1-1",
                confirmed=False,
            )

        self.assertIn("Build triggered: NO", result)
        post_build.assert_not_called()

    def test_confirmed_branch_build_derives_parameter_from_job(self):
        response = Mock(
            headers={"Location": "http://localhost:8084/queue/item/52/"}
        )
        with ExitStack() as stack:
            for patcher in self.branch_trigger_patches():
                stack.enter_context(patcher)
            post_build = stack.enter_context(
                patch.object(
                    jenkins_server,
                    "post_build",
                    return_value=response,
                )
            )
            result = jenkins_server.trigger_jenkins_job(
                "student-ci-test-test-STUA1-1",
                confirmed=True,
            )

        self.assertIn("JENKINS_BUILD_QUEUED", result)
        self.assertIn("Branch: test/STUA1-1", result)
        post_build.assert_called_once_with(
            "/job/student-ci-test-test-STUA1-1/buildWithParameters",
            parameters={"BRANCH_NAME": "test/STUA1-1"},
        )

    def test_branch_build_rejects_caller_supplied_branch_mismatch(self):
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value=self.branch_job_settings(),
        ), patch.object(
            jenkins_server,
            "get_jenkins_identity",
        ) as identity, patch.object(
            jenkins_server,
            "post_build",
        ) as post_build:
            result = jenkins_server.trigger_jenkins_job(
                "student-ci-test-test-STUA1-1",
                branch="master",
                confirmed=True,
            )

        self.assertIn("does not match the target job identity", result)
        identity.assert_not_called()
        post_build.assert_not_called()

    def test_branch_build_rejects_arbitrary_and_malformed_job_names(self):
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value=self.branch_job_settings(),
        ), patch.object(
            jenkins_server,
            "get_job_metadata",
        ) as get_job, patch.object(
            jenkins_server,
            "post_build",
        ) as post_build:
            arbitrary = jenkins_server.trigger_jenkins_job(
                "unrestricted-job",
                confirmed=True,
            )
            malformed = jenkins_server.trigger_jenkins_job(
                "student-ci-test-test-STUA1-X",
                confirmed=True,
            )

        self.assertIn("not configured as allowed", arbitrary)
        self.assertIn("not a valid Student QA branch-specific job", malformed)
        get_job.assert_not_called()
        post_build.assert_not_called()

    def test_branch_build_rejects_jira_key_outside_configured_project(self):
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value=self.branch_job_settings(),
        ), patch.object(
            jenkins_server,
            "get_jenkins_identity",
        ) as identity, patch.object(
            jenkins_server,
            "post_build",
        ) as post_build:
            result = jenkins_server.trigger_jenkins_job(
                "student-ci-test-test-OTHER-1",
                confirmed=True,
            )

        self.assertIn("does not belong to the configured project", result)
        identity.assert_not_called()
        post_build.assert_not_called()

    def test_branch_build_rejects_anonymous_identity(self):
        patches = list(self.branch_trigger_patches())
        patches[1] = patch.object(
            jenkins_server,
            "get_jenkins_identity",
            side_effect=jenkins_server.JenkinsIntegrationError(
                "Jenkins authentication is required for job updates."
            ),
        )
        with ExitStack() as stack:
            for patcher in patches:
                stack.enter_context(patcher)
            post_build = stack.enter_context(
                patch.object(jenkins_server, "post_build")
            )
            result = jenkins_server.trigger_jenkins_job(
                "student-ci-test-test-STUA1-1",
                confirmed=True,
            )

        self.assertIn("authentication is required", result)
        post_build.assert_not_called()

    def test_branch_build_rejects_missing_or_unbuildable_target(self):
        for target in (
            None,
            {"name": "student-ci-test-test-STUA1-1", "buildable": False},
        ):
            with self.subTest(target=target), patch.object(
                jenkins_server,
                "get_jenkins_settings",
                return_value=self.branch_job_settings(),
            ), patch.object(
                jenkins_server,
                "get_jenkins_identity",
                return_value="student-qa-admin",
            ), patch.object(
                jenkins_server,
                "get_job_metadata",
                return_value=target,
            ), patch.object(
                jenkins_server,
                "post_build",
            ) as post_build:
                result = jenkins_server.trigger_jenkins_job(
                    "student-ci-test-test-STUA1-1",
                    confirmed=True,
                )

            self.assertTrue(
                "HTTP status: 404" in result or "not buildable" in result
            )
            post_build.assert_not_called()

    def test_branch_build_rejects_live_branch_parameter_mismatch(self):
        config = self.safe_branch_trigger_config()
        root = ET.fromstring(config)
        parameter = root.find(
            ".//hudson.model.StringParameterDefinition/defaultValue"
        )
        parameter.text = "test/STUA1-2"
        invalid_config = ET.tostring(root)
        with ExitStack() as stack:
            for patcher in self.branch_trigger_patches(invalid_config):
                stack.enter_context(patcher)
            post_build = stack.enter_context(
                patch.object(jenkins_server, "post_build")
            )
            result = jenkins_server.trigger_jenkins_job(
                "student-ci-test-test-STUA1-1",
                confirmed=True,
            )

        self.assertIn("does not satisfy branch-trigger safety checks", result)
        post_build.assert_not_called()

    def test_branch_build_rejects_automation_master_fallback(self):
        config = self.safe_branch_trigger_config()
        root = ET.fromstring(config)
        script_node = root.find("./definition/script")
        script_node.text = script_node.text.replace(
            'branches: [[name: "*/${env.VALIDATED_BRANCH_NAME}"]]',
            'branches: [[name: "*/master"]]',
        )
        invalid_config = ET.tostring(root)
        with ExitStack() as stack:
            for patcher in self.branch_trigger_patches(invalid_config):
                stack.enter_context(patcher)
            post_build = stack.enter_context(
                patch.object(jenkins_server, "post_build")
            )
            result = jenkins_server.trigger_jenkins_job(
                "student-ci-test-test-STUA1-1",
                confirmed=True,
            )

        self.assertIn("does not satisfy branch-trigger safety checks", result)
        post_build.assert_not_called()

    def test_branch_build_rejects_wrong_repository(self):
        config = self.safe_branch_trigger_config()
        root = ET.fromstring(config)
        script_node = root.find("./definition/script")
        script_node.text = script_node.text.replace(
            "https://github.com/walidhnaien/student-management-tests.git",
            "https://example.invalid/untrusted.git",
        )
        invalid_config = ET.tostring(root)
        with ExitStack() as stack:
            for patcher in self.branch_trigger_patches(invalid_config):
                stack.enter_context(patcher)
            post_build = stack.enter_context(
                patch.object(jenkins_server, "post_build")
            )
            result = jenkins_server.trigger_jenkins_job(
                "student-ci-test-test-STUA1-1",
                confirmed=True,
            )

        self.assertIn("does not satisfy branch-trigger safety checks", result)
        post_build.assert_not_called()

    def test_branch_build_rejects_each_automatic_trigger_type(self):
        base_config = self.safe_branch_trigger_config()
        trigger_blocks = (
            "pollSCM('H/5 * * * *')",
            "cron('H/5 * * * *')",
            "upstream('student-ci-test')",
            "githubPush()",
        )
        for trigger_block in trigger_blocks:
            with self.subTest(trigger=trigger_block):
                root = ET.fromstring(base_config)
                script_node = root.find("./definition/script")
                script_node.text = script_node.text.replace(
                    "pipeline {",
                    f"pipeline {{\n    triggers {{ {trigger_block} }}",
                    1,
                )
                invalid_config = ET.tostring(root)
                with ExitStack() as stack:
                    for patcher in self.branch_trigger_patches(invalid_config):
                        stack.enter_context(patcher)
                    post_build = stack.enter_context(
                        patch.object(jenkins_server, "post_build")
                    )
                    result = jenkins_server.trigger_jenkins_job(
                        "student-ci-test-test-STUA1-1",
                        confirmed=True,
                    )

                self.assertIn(
                    "does not satisfy branch-trigger safety checks",
                    result,
                )
                post_build.assert_not_called()

    def test_branch_build_rejects_missing_maven_command(self):
        config = self.safe_branch_trigger_config()
        root = ET.fromstring(config)
        script_node = root.find("./definition/script")
        script_node.text = script_node.text.replace(
            "bat 'mvn -B clean test'",
            "bat 'mvn -version'",
        )
        invalid_config = ET.tostring(root)
        with ExitStack() as stack:
            for patcher in self.branch_trigger_patches(invalid_config):
                stack.enter_context(patcher)
            post_build = stack.enter_context(
                patch.object(jenkins_server, "post_build")
            )
            result = jenkins_server.trigger_jenkins_job(
                "student-ci-test-test-STUA1-1",
                confirmed=True,
            )

        self.assertIn("does not satisfy branch-trigger safety checks", result)
        post_build.assert_not_called()

    def test_branch_build_rejects_empty_junit_reports(self):
        config = self.safe_branch_trigger_config()
        root = ET.fromstring(config)
        script_node = root.find("./definition/script")
        script_node.text = script_node.text.replace(
            "allowEmptyResults: false",
            "allowEmptyResults: true",
        )
        invalid_config = ET.tostring(root)
        with ExitStack() as stack:
            for patcher in self.branch_trigger_patches(invalid_config):
                stack.enter_context(patcher)
            post_build = stack.enter_context(
                patch.object(jenkins_server, "post_build")
            )
            result = jenkins_server.trigger_jenkins_job(
                "student-ci-test-test-STUA1-1",
                confirmed=True,
            )

        self.assertIn("does not satisfy branch-trigger safety checks", result)
        post_build.assert_not_called()

    def test_build_trigger_rejects_branch_when_job_has_no_branch_parameter(self):
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value={
                "base_url": "http://localhost:8084",
                "job_name": "student-ci-test",
                "allowed_jobs": ["student-ci-test"],
                "branch_parameter": None,
            },
        ), patch.object(
            jenkins_server,
            "get_json",
            return_value={
                "name": "student-ci-test",
                "buildable": True,
                "property": [],
            },
        ), patch.object(jenkins_server, "post_build") as post_build:
            result = jenkins_server.trigger_jenkins_job(
                "student-ci-test",
                branch="test/STUA1-1",
                confirmed=True,
            )

        self.assertIn("no supported branch parameter", result)
        post_build.assert_not_called()

    def test_build_trigger_uses_detected_branch_parameter_and_queue_location(self):
        response = Mock(
            headers={"Location": "http://localhost:8084/queue/item/42/"}
        )
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value={
                "base_url": "http://localhost:8084",
                "job_name": "student-ci-test",
                "allowed_jobs": ["student-ci-test"],
                "branch_parameter": None,
            },
        ), patch.object(
            jenkins_server,
            "get_json",
            return_value={
                "name": "student-ci-test",
                "buildable": True,
                "property": [
                    {
                        "parameterDefinitions": [
                            {"name": "BRANCH_NAME", "type": "StringParameterDefinition"}
                        ]
                    }
                ],
            },
        ), patch.object(
            jenkins_server,
            "post_build",
            return_value=response,
        ) as post_build:
            result = jenkins_server.trigger_jenkins_job(
                "student-ci-test",
                branch="test/STUA1-1",
                confirmed=True,
            )

        self.assertIn("JENKINS_BUILD_QUEUED", result)
        self.assertIn("Queue item: 42", result)
        self.assertIn("Branch: test/STUA1-1", result)
        self.assertEqual(
            post_build.call_args.args[0],
            "/job/student-ci-test/buildWithParameters",
        )
        self.assertEqual(
            post_build.call_args.kwargs["parameters"],
            {"BRANCH_NAME": "test/STUA1-1"},
        )

    def test_build_trigger_uses_configured_alternate_branch_parameter(self):
        response = Mock(headers={"Location": "/queue/item/43/"})
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value={
                "base_url": "http://localhost:8084",
                "job_name": "student-ci-test",
                "allowed_jobs": ["student-ci-test"],
                "branch_parameter": "GIT_REF",
            },
        ), patch.object(
            jenkins_server,
            "get_json",
            return_value={
                "name": "student-ci-test",
                "buildable": True,
                "property": [
                    {
                        "parameterDefinitions": [
                            {"name": "GIT_REF", "type": "StringParameterDefinition"}
                        ]
                    }
                ],
            },
        ), patch.object(
            jenkins_server,
            "post_build",
            return_value=response,
        ) as post_build:
            result = jenkins_server.trigger_jenkins_job(
                "student-ci-test",
                branch="release/1",
                confirmed=True,
            )

        self.assertIn("Queue item: 43", result)
        self.assertEqual(
            post_build.call_args.kwargs["parameters"],
            {"GIT_REF": "release/1"},
        )

    def test_build_trigger_uses_plain_build_for_unparameterized_job(self):
        response = Mock(headers={})
        with patch.object(
            jenkins_server,
            "get_jenkins_settings",
            return_value={
                "base_url": "http://localhost:8084",
                "job_name": "student-ci-test",
                "allowed_jobs": ["student-ci-test"],
                "branch_parameter": None,
            },
        ), patch.object(
            jenkins_server,
            "get_json",
            return_value={
                "name": "student-ci-test",
                "buildable": True,
                "property": [],
            },
        ), patch.object(
            jenkins_server,
            "post_build",
            return_value=response,
        ) as post_build:
            result = jenkins_server.trigger_jenkins_job(
                "student-ci-test",
                confirmed=True,
            )

        self.assertIn("JENKINS_BUILD_QUEUED", result)
        self.assertIn("Queue item: unavailable", result)
        self.assertEqual(
            post_build.call_args.args[0],
            "/job/student-ci-test/build",
        )

    def test_last_build_reports_empty_job(self):
        with patch.object(
            jenkins_server,
            "get_json",
            return_value={"name": "student-ci-test", "lastBuild": None},
        ):
            result = jenkins_server.get_jenkins_last_build()

        self.assertIn("JENKINS_BUILD_NOT_FOUND", result)

    def test_build_status_reports_in_progress(self):
        with patch.object(
            jenkins_server,
            "get_json",
            return_value={
                "building": True,
                "result": None,
                "timestamp": 123,
                "duration": 0,
            },
        ):
            result = jenkins_server.get_jenkins_build_status(7)

        self.assertIn("Status: IN_PROGRESS", result)
        self.assertIn("Build: 7", result)

    def test_invalid_build_number_does_not_make_request(self):
        with patch.object(jenkins_server, "get_json") as get_json:
            result = jenkins_server.get_jenkins_build_status(0)

        self.assertIn("positive integer", result)
        get_json.assert_not_called()

    def test_authentication_rejects_unreadable_token_file(self):
        with patch.dict(
            os.environ,
            {"JENKINS_USER": "test-user"},
        ), patch.object(
            jenkins_server,
            "TOKEN_FILE",
            Mock(is_file=Mock(return_value=True), read_text=Mock(side_effect=OSError("hidden-secret"))),
        ):
            with self.assertRaisesRegex(
                jenkins_server.JenkinsIntegrationError,
                "token file could not be read",
            ):
                jenkins_server.get_jenkins_auth("http://localhost:8084")

    def test_authentication_reads_token_from_private_file(self):
        token_file = Mock(
            is_file=Mock(return_value=True),
            read_text=Mock(return_value="file-token\n"),
        )
        with patch.dict(os.environ, {"JENKINS_USER": "test-user"}), patch.object(
            jenkins_server,
            "TOKEN_FILE",
            token_file,
        ):
            auth = jenkins_server.get_jenkins_auth(
                "http://localhost:8084"
            )

        self.assertEqual(auth, ("test-user", "file-token"))
        token_file.read_text.assert_called_once_with(encoding="utf-8")

    def test_connection_reports_effective_anonymous_identity(self):
        token_file = Mock(
            is_file=Mock(return_value=True),
            read_text=Mock(return_value="private-token"),
        )
        with patch.dict(os.environ, {"JENKINS_USER": "test-user"}), patch.object(
            jenkins_server,
            "TOKEN_FILE",
            token_file,
        ), patch.object(
            jenkins_server,
            "get_json",
            side_effect=[
                {"mode": "NORMAL"},
                {"name": "anonymous", "authenticated": True},
            ],
        ):
            result = jenkins_server.test_jenkins_connection()

        self.assertIn("Access: anonymous (credentials not applied by Jenkins)", result)
        self.assertNotIn("private-token", result)

    def test_credentials_are_refused_for_remote_http(self):
        with patch.dict(
            os.environ,
            {"JENKINS_USER": "test-user"},
        ), patch.object(
            jenkins_server,
            "TOKEN_FILE",
            Mock(is_file=Mock(return_value=True)),
        ):
            with self.assertRaisesRegex(
                jenkins_server.JenkinsIntegrationError,
                "require HTTPS",
            ):
                jenkins_server.get_jenkins_auth("http://jenkins.example.com")

    def test_network_error_does_not_expose_exception_text(self):
        with patch.dict(
            os.environ,
            {"JENKINS_USER": ""},
        ), patch.object(
            jenkins_server,
            "TOKEN_FILE",
            Mock(is_file=Mock(return_value=False)),
        ), patch.object(
            jenkins_server.requests,
            "get",
            side_effect=requests.ConnectionError("secret-token-in-error"),
        ):
            result = jenkins_server.test_jenkins_connection()

        self.assertIn("Reason: ConnectionError", result)
        self.assertNotIn("secret-token-in-error", result)


if __name__ == "__main__":
    unittest.main()
