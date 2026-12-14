# Copyright (C) 2026 NV Access Limited, Abdel
# This file is covered by the GNU General Public License.
# See the file COPYING for more details.

"""Unit test suite for syncAddonTool package."""

import tempfile
import tomllib
import unittest
from pathlib import Path
from typing import Any

# Import functions from their exact module location within syncAddonTool
from syncAddonTool.buildVarsSync import extractBuildvarsMetadata, mergeBuildvarsFile
from syncAddonTool.engine import runSynchronization, setupAddonMergeIgnore
from syncAddonTool.pyproject import (
	fixTomlIndentation,
	formatAuthorList,
	mergeDependencyLists,
	mergePyprojectToml,
)

FIXTURES_DIR: Path = Path(__file__).parent / "fixtures"


def load_tests(
	loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None,
) -> unittest.TestSuite:
	"""Protocol function to override default unittest test loading order.

	Enforces test execution in source code definition order using class dict insertion order.
	"""
	orderIndex: dict[str, int] = {
		name: i for i, name in enumerate(TestSyncAddonTool.__dict__)
	}
	loader.sortTestMethodsUsing = (
		lambda a, b: orderIndex.get(a, 999) - orderIndex.get(b, 999)
	)
	return loader.loadTestsFromTestCase(TestSyncAddonTool)


class TestSyncAddonTool(unittest.TestCase):
	"""Test cases for checking synchronization logic and file merges."""

	def testMergeBuildvarsPreservesQuoteStyleFromFixture(self) -> None:
		"""Ensure mergeBuildvarsFile preserves single or double quote style based on the template fixture."""
		with tempfile.TemporaryDirectory() as tempDir:
			projBvPath: Path = Path(tempDir) / "buildVars.py"
			tplBvPath: Path = Path(tempDir) / "template_buildVars.py"

			# 1. Load legacy and template buildVars fixtures
			legacyFixture: Path = FIXTURES_DIR / "legacyBuildVars.py"
			projBvPath.write_text(legacyFixture.read_text(encoding="utf-8"), encoding="utf-8")

			templateFixture: Path = FIXTURES_DIR / "templateBuildVars.py"
			tplBvPath.write_text(templateFixture.read_text(encoding="utf-8"), encoding="utf-8")

			# 2. Extract metadata and merge template into project file
			metadata: dict
			globalVars: dict
			metadata, globalVars = extractBuildvarsMetadata(projBvPath)
			status: str = mergeBuildvarsFile(
				projBvPath, tplBvPath, metadata, globalVars, dryRun=False,
			)

			self.assertEqual(status, "merged & structured (AST verified)")

			content: str = projBvPath.read_text(encoding="utf-8")

			# 3. Verify quote style preservation based on templateBuildVars.py
			self.assertIn('addon_name="myAddon"', content)
			self.assertIn('addon_summary=_("My Test Addon")', content)

	def testSetupAddonMergeIgnore(self) -> None:
		"""Verify bootstrapping of .addonmergeignore from template to add-on directory.

		Tests creation when missing, preservation when existing, and behavior in dry-run mode.
		"""
		tempDirObj: tempfile.TemporaryDirectory[str] = tempfile.TemporaryDirectory()
		self.addCleanup(tempDirObj.cleanup)
		tempPath: Path = Path(tempDirObj.name)

		addonDir: Path = tempPath / "myAddon"
		templateDir: Path = tempPath / "template"
		addonDir.mkdir(parents=True, exist_ok=True)
		templateDir.mkdir(parents=True, exist_ok=True)

		# Create template .addonmergeignore
		templateIgnore: Path = templateDir / ".addonmergeignore"
		templateIgnore.write_text("*.tmp\nbuild/\n", encoding="utf-8")

		addonIgnore: Path = addonDir / ".addonmergeignore"

		# Case 1: Dry run should NOT copy the file
		setupAddonMergeIgnore(tempDir=templateDir, addonDir=addonDir, dryRun=True)
		self.assertFalse(addonIgnore.exists())

		# Case 2: Standard execution should copy (bootstrap) the missing file
		setupAddonMergeIgnore(tempDir=templateDir, addonDir=addonDir, dryRun=False)
		self.assertTrue(addonIgnore.exists())
		self.assertEqual(addonIgnore.read_text(encoding="utf-8"), "*.tmp\nbuild/\n")

		# Case 3: Existing file should NOT be overwritten by template
		addonIgnore.write_text("customRule/\n", encoding="utf-8")
		setupAddonMergeIgnore(tempDir=templateDir, addonDir=addonDir, dryRun=False)
		self.assertEqual(addonIgnore.read_text(encoding="utf-8"), "customRule/\n")

	def testAddonMergeIgnore(self) -> None:
		"""Verify that files specified in .addonmergeignore are excluded during synchronization.

		Ensures that existing files listed in the ignore file retain their original content
		and are not overwritten by template files.
		"""
		tempDirObj: tempfile.TemporaryDirectory[str] = tempfile.TemporaryDirectory()
		self.addCleanup(tempDirObj.cleanup)
		tempPath: Path = Path(tempDirObj.name)

		# 1. Setup project directories
		addonDir: Path = tempPath / "myAddon"
		templateDir: Path = tempPath / "template"
		addonDir.mkdir(parents=True, exist_ok=True)
		templateDir.mkdir(parents=True, exist_ok=True)

		# 2. Populate template and addon files
		normalFileTemplate: Path = templateDir / "normalFile.txt"
		normalFileTemplate.write_text("Template content", encoding="utf-8")

		ignoredFileTemplate: Path = templateDir / "ignoredFile.txt"
		ignoredFileTemplate.write_text("Template ignored content", encoding="utf-8")

		ignoredFileAddon: Path = addonDir / "ignoredFile.txt"
		ignoredFileAddon.write_text("Original addon content", encoding="utf-8")

		# 3. Create .addonmergeignore file in the addon directory
		ignoreFile: Path = addonDir / ".addonmergeignore"
		ignoreFile.write_text("ignoredFile.txt\n", encoding="utf-8")

		# 4. Execute synchronization with correct arguments
		runSynchronization(
			tempDir=templateDir,
			addonDir=addonDir,
			dryRun=False,
		)

		# 5. Assertions
		normalFileAddon: Path = addonDir / "normalFile.txt"
		self.assertTrue(normalFileAddon.exists())
		self.assertEqual(normalFileAddon.read_text(encoding="utf-8"), "Template content")

		# The ignored file must preserve its original content
		self.assertEqual(
			ignoredFileAddon.read_text(encoding="utf-8"),
			"Original addon content",
		)

	def testMergeBuildvarsAutoImportsOs(self) -> None:
		"""Ensure 'import os' is automatically added if merged buildVars uses the os module."""
		with tempfile.TemporaryDirectory() as tempDir:
			projBvPath: Path = Path(tempDir) / "buildVars.py"
			tplBvPath: Path = Path(tempDir) / "template_buildVars.py"

			# Legacy buildVars using os module without import in template
			projBvPath.write_text(
				'import os\n'
				'pythonSources = [os.path.join("addon", "*.py")]\n',
				encoding="utf-8",
			)

			tplBvPath.write_text(
				'pythonSources: list[str] = []\n',
				encoding="utf-8",
			)

			metadata: dict
			globalVars: dict
			metadata, globalVars = extractBuildvarsMetadata(projBvPath)
			mergeBuildvarsFile(projBvPath, tplBvPath, metadata, globalVars, dryRun=False)

			content: str = projBvPath.read_text(encoding="utf-8")
			self.assertTrue(content.startswith("import os\n"))

	def testMergeBuildvarsAutoImportsGlob(self) -> None:
		"""Ensure 'from glob import glob' is automatically added if merged buildVars uses the glob module."""
		with tempfile.TemporaryDirectory() as tempDir:
			projBvPath: Path = Path(tempDir) / "buildVars.py"
			tplBvPath: Path = Path(tempDir) / "template_buildVars.py"

			# Legacy buildVars using glob function without import in template
			projBvPath.write_text(
				'pythonSources = glob("*.py")\n',
				encoding="utf-8",
			)

			tplBvPath.write_text(
				'pythonSources: list[str] = []\n',
				encoding="utf-8",
			)

			metadata: dict
			globalVars: dict
			metadata, globalVars = extractBuildvarsMetadata(projBvPath)
			mergeBuildvarsFile(projBvPath, tplBvPath, metadata, globalVars, dryRun=False)

			content: str = projBvPath.read_text(encoding="utf-8")
			self.assertIn("from glob import glob", content)

	def testFixTomlIndentation(self) -> None:
		"""Ensure 4-space indentations are converted to tabs across TOML blocks."""
		inputToml: str = (
			'name = "myAddon"\n'
			"maintainers = [\n"
			'    {name = "John Doe", email = "john@example.com"},\n'
			"]\n"
			"otherSection = {\n"
			'    key = "value"\n'
			"}\n"
		)
		expectedOutput: str = (
			'name = "myAddon"\n'
			"maintainers = [\n"
			'\t{name = "John Doe", email = "john@example.com"},\n'
			"]\n"
			"otherSection = {\n"
			'\tkey = "value"\n'
			"}\n"
		)

		result: str = fixTomlIndentation(inputToml)
		self.assertEqual(result, expectedOutput)

	def testFormatAuthorList(self) -> None:
		"""Ensure raw author string parsing produces a formatted tomlkit array."""
		rawAuthors: str = "John Doe <john@example.com>, Jane Smith"
		authorsArray: list = formatAuthorList(rawAuthors)

		self.assertEqual(len(authorsArray), 2)
		self.assertEqual(authorsArray[0]["name"], "John Doe")
		self.assertEqual(authorsArray[0]["email"], "john@example.com")
		self.assertEqual(authorsArray[1]["name"], "Jane Smith")
		# Verify that the email key is omitted when empty (PEP 621 / uv compliance)
		self.assertNotIn("email", authorsArray[1])

	def testMergeDependencyLists(self) -> None:
		"""Ensure dependency lists merge updates existing package versions while preserving custom ones."""
		projDeps: list[str] = ["ty>=1.3.0", "requests>=2.28.0", "ruff==0.1.0"]
		tplDeps: list[str] = ["ty>=1.4.0", "ruff==0.2.0", "pytest"]

		merged: list[str] = mergeDependencyLists(projDeps, tplDeps)

		# Check that versions from template override project versions
		self.assertIn("ty>=1.4.0", merged)
		self.assertNotIn("ty>=1.3.0", merged)
		self.assertIn("ruff==0.2.0", merged)

		# Check that custom dependency is preserved
		self.assertIn("requests>=2.28.0", merged)

		# Check that new template dependency is added
		self.assertIn("pytest", merged)

	def testMergeDependencyListsReplacesPyright(self) -> None:
		"""Ensure pyright, including its extras, is replaced by the template's ty."""
		projDeps: list[str] = ["pyright[nodejs]==1.1.407", "ruff==0.1.0"]
		tplDeps: list[str] = ["ty==1.4.0", "ruff==0.2.0"]

		merged: list[str] = mergeDependencyLists(projDeps, tplDeps)

		self.assertIn("ty==1.4.0", merged)
		self.assertFalse(any(dep.startswith("pyright") for dep in merged), merged)

	def testMergePyprojectTomlDropsPyrightTable(self) -> None:
		"""Ensure the user's pyright configuration is removed and the template's ty configuration added."""
		with tempfile.TemporaryDirectory() as tempDir:
			projToml: Path = Path(tempDir) / "pyproject.toml"
			tplToml: Path = Path(tempDir) / "template_pyproject.toml"

			projToml.write_text(
				'[project]\n'
				'name = "myAddon"\n'
				'[tool.pyright]\n'
				'typeCheckingMode = "strict"\n',
				encoding="utf-8",
			)

			tplToml.write_text(
				'[project]\n'
				'name = "addonTemplate"\n'
				'[tool.ty.rules]\n'
				'missing-type-argument = "error"\n',
				encoding="utf-8",
			)

			mergePyprojectToml(projToml, tplToml, metadataDict={}, dryRun=False)

			toolTable: dict[str, Any] = tomllib.loads(projToml.read_text(encoding="utf-8"))["tool"]
			self.assertIn("ty", toolTable)
			self.assertNotIn("pyright", toolTable)

	def testMergePyprojectTomlIntelligent(self) -> None:
		"""Ensure pyproject.toml is intelligently merged without duplicating dependencies."""
		with tempfile.TemporaryDirectory() as tempDir:
			projToml: Path = Path(tempDir) / "pyproject.toml"
			tplToml: Path = Path(tempDir) / "template_pyproject.toml"

			projToml.write_text(
				'[project]\n'
				'name = "myAddon"\n'
				'dependencies = ["requests>=2.0.0", "ty>=1.3.0"]\n',
				encoding="utf-8",
			)

			tplToml.write_text(
				'[project]\n'
				'name = "addonTemplate"\n'
				'dependencies = ["ty>=1.4.0", "ruff"]\n'
				'[dependency-groups]\n'
				'dev = ["pytest"]\n',
				encoding="utf-8",
			)

			status: str = mergePyprojectToml(
				projToml, tplToml, metadataDict={}, dryRun=False,
			)
			self.assertEqual(status, "merged intelligently (tomlkit)")

			content: str = projToml.read_text(encoding="utf-8")
			self.assertIn('name = "myAddon"', content)
			self.assertIn('requests>=2.0.0', content)

	def testMergePyprojectTomlPreservesHigherUserVersions(self) -> None:
		"""Ensure user dependencies with higher versions than template are preserved during merge."""
		with tempfile.TemporaryDirectory() as tempDir:
			projToml: Path = Path(tempDir) / "pyproject.toml"
			tplToml: Path = Path(tempDir) / "template_pyproject.toml"

			userFixture: Path = FIXTURES_DIR / "userPyproject.toml"
			projToml.write_text(userFixture.read_text(encoding="utf-8"), encoding="utf-8")

			templateFixture: Path = FIXTURES_DIR / "templatePyproject.toml"
			tplToml.write_text(templateFixture.read_text(encoding="utf-8"), encoding="utf-8")

			status: str = mergePyprojectToml(
				projToml, tplToml, metadataDict={}, dryRun=False,
			)
			self.assertEqual(status, "merged intelligently (tomlkit)")

			content: str = projToml.read_text(encoding="utf-8")

			# Verify that higher user version 1.4.1 is retained over template version 1.4.0
			self.assertIn(
				"1.4.1",
				content,
				"Higher user version 1.4.1 was not preserved in pyproject.toml",
			)
			self.assertNotIn(
				"1.4.0",
				content,
				"Lower template version 1.4.0 should have been overridden",
			)

	def testMergePyprojectTomlPreservesHigherTemplateVersions(self) -> None:
		"""Ensure template dependencies with higher versions than user are adopted during merge."""
		with tempfile.TemporaryDirectory() as tempDir:
			projToml: Path = Path(tempDir) / "pyproject.toml"
			tplToml: Path = Path(tempDir) / "template_pyproject.toml"

			userFixture: Path = FIXTURES_DIR / "userPyproject.toml"
			projToml.write_text(userFixture.read_text(encoding="utf-8"), encoding="utf-8")

			templateFixture: Path = FIXTURES_DIR / "templatePyproject.toml"
			tplToml.write_text(templateFixture.read_text(encoding="utf-8"), encoding="utf-8")

			status: str = mergePyprojectToml(
				projToml, tplToml, metadataDict={}, dryRun=False,
			)
			self.assertEqual(status, "merged intelligently (tomlkit)")

			content: str = projToml.read_text(encoding="utf-8")

			# Verify that higher template version 0.2.0 (ruff) overrides lower user version 0.1.0
			self.assertIn(
				"0.2.0",
				content,
				"Higher template version 0.2.0 was not adopted in pyproject.toml",
			)
			self.assertNotIn(
				"0.1.0",
				content,
				"Lower user version 0.1.0 should have been overridden",
			)


if __name__ == "__main__":
	unittest.main()
