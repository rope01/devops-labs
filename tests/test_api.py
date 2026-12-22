"""Run with python -m unittest discover -s tests -v from the project root."""
from contextlib import nullcontext
import os
import unittest
from unittest.mock import patch

import app


class ProjectsAPI(unittest.TestCase):
    def setUp(self):
        self.db = app.get_db()
        self.addCleanup(self.db.close)
        # Shadow the real table for this connection only, including after commit.
        with self.db.cursor() as cur:
            cur.execute("""
                CREATE TEMP TABLE projects (
                    id SERIAL PRIMARY KEY,
                    name TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    status TEXT NOT NULL
                )
            """)
        # Flask closes its connection after each request. Keep this test session
        # alive so POST and GET see the same temporary table.
        keep_open = patch.object(app, "closing", nullcontext)
        connect = patch.object(app, "get_db", return_value=self.db)
        for mock in (keep_open, connect):
            mock.start()
            self.addCleanup(mock.stop)
        self.client = app.app.test_client()
        self.url = "/api/projects"
        self.project = dict(name="Еще один TODO", reason="Закончилось лето", status="Архив")

    def test_empty_list(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), [])

    def test_save_and_list_newest_first(self):
        expected = []
        for name in ("Проект №1", "Дедлайн 'вчера'"):
            data = dict(self.project, name=name)
            response = self.client.post(self.url, json=data)
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.get_json(), {"status": "saved"})
            expected.insert(0, dict(data, id=len(expected) + 1))
        self.assertEqual(self.client.get(self.url).get_json(), expected)

    def test_invalid_projects_are_not_saved(self):
        for key in self.project:
            for missing in (True, False):
                with self.subTest(field=key, missing=missing):
                    data = self.project.copy()
                    if missing:
                        del data[key]
                    else:
                        data[key] = "   "
                    response = self.client.post(self.url, json=data)
                    self.assertEqual(response.status_code, 400)
                    self.assertIn("error", response.get_json())
        self.assertEqual(self.client.get(self.url).get_json(), [])

    def test_backend_header(self):
        with patch.dict(os.environ, INSTANCE_ID="backend-2"):
            self.assertEqual(self.client.get(self.url).headers["X-Backend"], "backend-2")
