import os
import shutil
import sqlite3
import tempfile
import unittest


class BackupRestoreTest(unittest.TestCase):
    def test_sqlite_backup_restore(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "db.sqlite3")
            con = sqlite3.connect(src)
            con.execute("create table t (id integer primary key, v text)")
            con.execute("insert into t values (1, 'a')")
            con.commit()
            con.close()

            backup = os.path.join(d, "authelia-db.sqlite")
            src_con = sqlite3.connect(src)
            dst_con = sqlite3.connect(backup)
            src_con.backup(dst_con)
            dst_con.close()
            src_con.close()

            restored = os.path.join(d, "restored.sqlite3")
            shutil.copyfile(backup, restored)
            con = sqlite3.connect(restored)
            rows = con.execute("select v from t").fetchall()
            con.close()
            self.assertEqual(rows, [("a",)])


if __name__ == "__main__":
    unittest.main()
