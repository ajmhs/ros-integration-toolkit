import sqlite3
import tempfile
import unittest
from pathlib import Path

from idlp.idltypex import export_idl_type
from rosp.rosparser import ROSParser
from sqldb.sql3db import SQL3Util


class DatabaseCommentsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database_path = Path(directory.name) / 'types.db'

    def open_database(self):
        database = SQL3Util(self.database_path)
        self.addCleanup(database.database_close)
        return database

    def test_legacy_database_upgrade_preserves_records_and_persists(self):
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "CREATE TABLE datatypes (idkey TEXT PRIMARY KEY, typeName TEXT, "
                "typePath TEXT, typeKind TEXT, inherits TEXT, memberList TEXT, "
                "tags TEXT, flags TEXT, notes TEXT)"
            )
            connection.execute(
                "CREATE TABLE typemembers (idkey TEXT PRIMARY KEY, memberName TEXT, "
                "typeName TEXT, typePath TEXT, attributes TEXT, idkeyRef TEXT, "
                "valdefs TEXT, tags TEXT, flags TEXT, notes TEXT)"
            )
            connection.execute(
                "INSERT INTO datatypes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ('type-id', 'Example', 'example_msgs', 'msg', '',
                 '["member-id"]', '["legacy"]', '', 'source notes'),
            )
            connection.execute(
                "INSERT INTO typemembers VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ('member-id', 'value', 'long', '', '', '2', '',
                 '["legacy"]', '', 'member notes'),
            )
            original_types = connection.execute("SELECT * FROM datatypes").fetchall()
            original_members = connection.execute("SELECT * FROM typemembers").fetchall()

        database = self.open_database()
        self.assertEqual(database.datatypes_readall(), original_types)
        migrated_members = database.cursor.execute("SELECT * FROM typemembers").fetchall()
        self.assertEqual([row[:-1] for row in migrated_members], original_members)
        self.assertEqual(migrated_members[0][-1], '')
        records = database.get_record_tree_by_typename_or_idkey('', '', 'type-id')
        self.assertEqual(len(records[0][1][0]), 10)
        self.assertIn('long value;', '\n'.join(export_idl_type(records)))
        self.assertEqual(database.typemembers_readall()[0][-1], '')
        database.database_close()

        reopened = self.open_database()
        self.assertEqual(reopened.typemembers_readall()[0][-1], '')
        reopened.create_tables()
        self.assertEqual(reopened.datatypes_readall(), original_types)
        ROSParser(reopened).extract(
            'int32 added # new comment\n',
            Path.cwd() / 'example_msgs/msg/Added.msg', [], reopened,
        )
        self.assertIn('new comment', [row[-1] for row in reopened.typemembers_readall()])

    def test_current_database_preserves_comments_on_reopen_and_export(self):
        database = self.open_database()
        database.create_tables()
        ROSParser(database).extract(
            'int32 value # field comment\n',
            Path.cwd() / 'example_msgs/msg/Example.msg', [], database,
        )
        database.database_commit()
        database.database_close()

        reopened = self.open_database()
        records = reopened.get_record_tree_by_typename_or_idkey([], 'example_msgs/Example')
        output = '\n'.join(export_idl_type(records))
        self.assertIn('// field comment', output)
        self.assertIn('int32 value;', output)


if __name__ == '__main__':
    unittest.main()
