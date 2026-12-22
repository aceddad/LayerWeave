import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from layerweave_math import cli


class LauncherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.base = self.home / "独立 笔记"
        with_env = patch.dict(os.environ, {"LAYERWEAVE_MATH_DB": ""})
        with_env.start()
        self.addCleanup(with_env.stop)
        data = patch.object(cli, "data_dir", return_value=self.base)
        data.start()
        self.addCleanup(data.stop)

    def test_web_default(self):
        with patch("layerweave_math.webapp.serve") as serve:
            cli.main([])
            serve.assert_called_once_with(
                self.base / "math.sqlite3", self.base / "sample.sqlite3", 8791, True
            )
            cli.main(["web", "--no-open", "--port", "9876"])
            serve.assert_called_with(
                self.base / "math.sqlite3", self.base / "sample.sqlite3", 9876, False
            )

    def test_path_and_overrides(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            cli.main(["path"])
        self.assertFalse(self.base.exists())
        self.assertEqual(Path(buf.getvalue().strip()), self.base / "math.sqlite3")
        location = self.home / "my.sqlite3"
        os.environ["LAYERWEAVE_MATH_DB"] = str(location)
        with patch("layerweave_math.webapp.serve") as serve:
            cli.main(["web"])
            serve.assert_called_once_with(location, None, 8791, True)
        with patch("layerweave_math.discovery.start") as start:
            cli.main(["mcp"])
            self.assertEqual(start.call_args.args[0].path, location)
            legacy = self.home / "old.db"
            cli.main(["--db", str(legacy)])
            self.assertEqual(start.call_args.args[0].path, legacy)
