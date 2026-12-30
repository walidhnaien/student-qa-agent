import unittest
from unittest.mock import Mock, patch

import MCP.jira_server as jira

ISSUE_TYPES = {
    "issueTypes": [
        {"id": "1", "name": "Story", "subtask": False},
        {"id": "777", "name": "Subtask", "subtask": True},
    ]
}
PARENT = {"key": "ABC-1", "fields": {"project": {"key": "ABC"}, "subtasks": []}}


def reply(status, data):
    return Mock(status_code=status, text="", json=Mock(return_value=data))


def fake_get(url, **kwargs):
    if url.endswith("/issuetypes"):
        return reply(200, ISSUE_TYPES)
    if url.endswith("/search/jql"):
        return reply(200, {"issues": []})
    if url.endswith("/myself"):
        return reply(200, {"accountId": "a"})
    if "/issue/" in url:
        return reply(200, PARENT)
    return reply(404, {})


class JiraServerTests(unittest.TestCase):
    STORY = ("ABC", "US-01", "EF-01", "US-01 - Titre", "desc", "Given")

    def setUp(self):
        for target, value in (
            ("get_jira_credentials", Mock(return_value=("http://j", "e", "t"))),
        ):
            patcher = patch.object(jira, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.get = self.start(patch.object(jira.requests, "get", side_effect=fake_get))
        self.post = self.start(patch.object(
            jira.requests, "post", return_value=reply(201, {"key": "ABC-2"})))
        self.put = self.start(patch.object(
            jira.requests, "put", return_value=reply(204, {})))

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_nothing_is_written_without_confirmation(self):
        for result in (
            jira.create_jira_project(),
            jira.create_jira_story(*self.STORY),
            jira.update_jira_story("ABC-1", "US-01", "Titre"),
            jira.create_jira_subtask("ABC", "ABC-1", "Unit Test"),
            jira.create_jira_story(*self.STORY, confirmed="true"),
        ):
            self.assertIn("PRECHECK", result)
            self.assertIn("Written to Jira: NO", result)
        self.post.assert_not_called()
        self.put.assert_not_called()

    def test_confirmed_writes(self):
        self.assertIn("PROJECT_CREATED", jira.create_jira_project(confirmed=True))
        self.assertIn("STORY_UPDATED", jira.update_jira_story(
            "ABC-1", "US-01", "Titre", confirmed=True))

    def test_story_prefix_is_not_duplicated(self):
        result = jira.create_jira_story(*self.STORY, confirmed=True)
        self.assertIn("STORY_CREATED", result)
        self.assertEqual(
            self.post.call_args.kwargs["json"]["fields"]["summary"], "US-01 - Titre")

    def test_subtask_type_comes_from_the_project(self):
        result = jira.create_jira_subtask("ABC", "ABC-1", "Unit Test", confirmed=True)
        self.assertIn("SUBTASK_CREATED", result)
        self.assertEqual(
            self.post.call_args.kwargs["json"]["fields"]["issuetype"], {"id": "777"})

    def test_get_jira_issue_reads_description_and_subtasks(self):
        issue = {"key": "ABC-1", "fields": {
            "summary": "US-01 - Titre", "issuetype": {"name": "Story"},
            "status": {"name": "To Do"},
            "description": {"type": "doc", "content": [{
                "type": "paragraph",
                "content": [{"type": "text", "text": "Given A\nThen B"}]}]},
            "subtasks": [{"key": "ABC-2", "fields": {
                "summary": "Unit Test", "status": {"name": "Done"}}}]}}
        self.get.side_effect = None
        self.get.return_value = reply(200, issue)
        result = jira.get_jira_issue("ABC-1")
        self.assertIn("Given A\nThen B", result)
        self.assertIn("ABC-2 | Unit Test | Done", result)

    def test_get_jira_issue_rejects_invalid_key(self):
        self.assertIn("ISSUE_LOOKUP_FAILED", jira.get_jira_issue("../myself"))
        self.get.assert_not_called()

    def test_story_points_precheck_requires_confirmation(self):
        issue = {"key": "ABC-1", "fields": {
            "status": {"name": "To Do"},
            "story_points": 3,
        }}
        self.get.side_effect = None
        self.get.return_value = reply(200, issue)
        result = jira.update_jira_story_points("ABC-1", 5)
        self.assertIn("JIRA_STORY_POINTS_PRECHECK", result)
        self.assertIn("Written to Jira: NO", result)
        self.put.assert_not_called()

    def test_story_points_confirmed_update(self):
        issue = {"key": "ABC-1", "fields": {
            "status": {"name": "To Do"},
            "story_points": 3,
        }}
        self.get.side_effect = None
        self.get.return_value = reply(200, issue)
        result = jira.update_jira_story_points("ABC-1", 5, confirmed=True)
        self.assertIn("STORY_POINTS_UPDATED", result)
        self.assertEqual(
            self.put.call_args.kwargs["json"]["fields"]["story_points"],
            5,
        )

    def test_completed_story_points_are_protected(self):
        issue = {"key": "ABC-1", "fields": {
            "status": {"name": "Done"},
            "story_points": 3,
        }}
        self.get.side_effect = None
        self.get.return_value = reply(200, issue)
        result = jira.update_jira_story_points("ABC-1", 5, confirmed=True)
        self.assertIn("STORY_POINTS_UPDATE_PROTECTED", result)
        self.put.assert_not_called()

    def test_invalid_story_points_are_rejected(self):
        result = jira.update_jira_story_points("ABC-1", 8, confirmed=True)
        self.assertIn("STORY_POINTS_UPDATE_FAILED", result)
        self.put.assert_not_called()

    def test_failed_story_points_update_is_reported(self):
        issue = {"key": "ABC-1", "fields": {
            "status": {"name": "To Do"},
            "story_points": 3,
        }}
        self.get.side_effect = None
        self.get.return_value = reply(200, issue)
        self.put.return_value = reply(500, {})
        result = jira.update_jira_story_points("ABC-1", 5, confirmed=True)
        self.assertIn("STORY_POINTS_UPDATE_FAILED", result)
        self.assertNotIn("STORY_POINTS_UPDATED", result)

    def test_visible_story_points_field_is_preferred(self):
        field_metadata = [
            {"id": "customfield_10016", "name": "Story point estimate"},
            {"id": "customfield_10037", "name": "Story Points"},
        ]
        original_get = jira.requests.get
        try:
            jira.requests.get = Mock(side_effect=lambda url, **kwargs: (
                reply(200, field_metadata)
                if url.endswith("/rest/api/3/field")
                else reply(404, {})
            ))
            field_id, current_value = jira.discover_story_points_field(
                "http://j",
                ("e", "t"),
                "ABC-1",
                {
                    "customfield_10016": 1,
                    "customfield_10037": None,
                },
            )
            self.assertEqual(field_id, "customfield_10037")
            self.assertIsNone(current_value)
        finally:
            jira.requests.get = original_get


if __name__ == "__main__":
    unittest.main()
