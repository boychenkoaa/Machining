import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import database


class DerivedI0MigrationTests(TestCase):
    def test_removes_obsolete_input_and_preserves_other_data(self):
        for strict in (True, False):
            with self.subTest(strict=strict), TemporaryDirectory() as temp:
                path = Path(temp) / "turning.db"
                schema = database.SCHEMA.replace(
                    "    m         REAL NOT NULL,",
                    "    m         REAL NOT NULL,\n    i0_deg    REAL NOT NULL,",
                )
                if not strict:
                    schema = schema.replace(") STRICT;", ");")
                with closing(sqlite3.connect(path)) as conn:
                    conn.executescript(schema + """
                        INSERT INTO materials VALUES (1, 'material', 600, 0.6, 50, 1, 1, 1);
                        INSERT INTO tool_materials VALUES (1, 'alloy');
                        INSERT INTO tools VALUES (1, 'tool', 'alloy', 45, 10, 0, 1, 0.1);
                        INSERT INTO regimes VALUES (1, 'regime', 1, 0.2, 100);
                        INSERT INTO combinations VALUES (1, 'combo', 'tool', 'material', 'regime');
                        INSERT INTO sweep_defaults VALUES (1, 'combo', 'i0_deg', 30, 60, 5);
                        INSERT INTO sweep_defaults VALUES (2, 'combo', 'phi_deg', 45, 90, 5);
                    """)
                with patch.object(database, "DB_PATH", path):
                    database.ensure_db()
                    database.ensure_db()
                with closing(sqlite3.connect(path)) as conn:
                    cols = {row[1] for row in conn.execute("PRAGMA table_info(materials)")}
                    self.assertNotIn("i0_deg", cols)
                    self.assertEqual(
                        conn.execute("SELECT * FROM materials").fetchall(),
                        [(1, 'material', 600, 0.6, 1, 1, 1)],
                    )
                    self.assertEqual(
                        conn.execute("SELECT * FROM sweep_defaults").fetchall(),
                        [(2, 'combo', 'phi_deg', 45, 90, 5)],
                    )
                    self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_new_database_has_no_stored_i0(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "turning.db"
            with patch.object(database, "DB_PATH", path):
                database.ensure_db()
            with closing(sqlite3.connect(path)) as conn:
                cols = {row[1] for row in conn.execute("PRAGMA table_info(materials)")}
                self.assertNotIn("i0_deg", cols)
                self.assertIn("sigma", cols)
