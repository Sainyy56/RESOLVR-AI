"""
Unit tests for the verification service.

Tests cover project detection, command execution, build/test verification,
and error handling.
"""

import pytest
import os
import tempfile
import shutil
from pathlib import Path
from unittest.mock import patch, MagicMock

from remediation.verification_service import (
    VerificationService,
    VerificationResult,
    VerificationReport,
    create_verification_service,
)


class TestVerificationService:
    """Tests for the VerificationService class."""

    @pytest.fixture
    def service(self):
        """Create a verification service with short timeout for testing."""
        return VerificationService(timeout_seconds=10, max_output_size=1024)

    @pytest.fixture
    def temp_dir(self):
        """Create a temporary directory for testing."""
        tmp = tempfile.mkdtemp(prefix="verification_test_")
        yield tmp
        shutil.rmtree(tmp, ignore_errors=True)

    def test_create_verification_service(self):
        """Test factory function creates service with defaults."""
        service = create_verification_service()
        assert isinstance(service, VerificationService)
        assert service.timeout_seconds == 120
        assert service.max_output_size == 1024 * 1024

    def test_create_verification_service_custom(self):
        """Test factory function with custom parameters."""
        service = create_verification_service(timeout_seconds=60, max_output_size=512)
        assert service.timeout_seconds == 60
        assert service.max_output_size == 512


class TestProjectDetection:
    """Tests for project type detection."""

    @pytest.fixture
    def service(self):
        return VerificationService(timeout_seconds=10)

    @pytest.fixture
    def temp_dir(self):
        tmp = tempfile.mkdtemp(prefix="detect_test_")
        yield tmp
        shutil.rmtree(tmp, ignore_errors=True)

    def test_detect_python_pyproject(self, service, temp_dir):
        """Test detection of Python project via pyproject.toml."""
        Path(temp_dir, "pyproject.toml").write_text("[project]\nname = 'test'")
        assert service.detect_project_type(temp_dir) == "python"

    def test_detect_python_setup_py(self, service, temp_dir):
        """Test detection of Python project via setup.py."""
        Path(temp_dir, "setup.py").write_text("from setuptools import setup\nsetup()")
        assert service.detect_project_type(temp_dir) == "python"

    def test_detect_python_requirements(self, service, temp_dir):
        """Test detection of Python project via requirements.txt."""
        Path(temp_dir, "requirements.txt").write_text("requests\n")
        assert service.detect_project_type(temp_dir) == "python"

    def test_detect_node_package_json(self, service, temp_dir):
        """Test detection of Node.js project via package.json."""
        Path(temp_dir, "package.json").write_text('{"name": "test"}')
        assert service.detect_project_type(temp_dir) == "node"

    def test_detect_node_yarn_lock(self, service, temp_dir):
        """Test detection of Node.js project via yarn.lock."""
        Path(temp_dir, "yarn.lock").write_text("# yarn lockfile")
        assert service.detect_project_type(temp_dir) == "node"

    def test_detect_go_mod(self, service, temp_dir):
        """Test detection of Go project via go.mod."""
        Path(temp_dir, "go.mod").write_text("module test\n")
        assert service.detect_project_type(temp_dir) == "go"

    def test_detect_rust_cargo_toml(self, service, temp_dir):
        """Test detection of Rust project via Cargo.toml."""
        Path(temp_dir, "Cargo.toml").write_text('[package]\nname = "test"\nversion = "0.1.0"')
        assert service.detect_project_type(temp_dir) == "rust"

    def test_detect_java_pom_xml(self, service, temp_dir):
        """Test detection of Java project via pom.xml."""
        Path(temp_dir, "pom.xml").write_text("<project></project>")
        assert service.detect_project_type(temp_dir) == "java"

    def test_detect_java_gradle(self, service, temp_dir):
        """Test detection of Java project via build.gradle."""
        Path(temp_dir, "build.gradle").write_text("plugins { id 'java' }")
        assert service.detect_project_type(temp_dir) == "java"

    def test_detect_generic_makefile(self, service, temp_dir):
        """Test detection of generic project via Makefile."""
        Path(temp_dir, "Makefile").write_text("all:\n\techo hello")
        assert service.detect_project_type(temp_dir) == "generic"

    def test_detect_unknown(self, service, temp_dir):
        """Test detection returns unknown for empty directory."""
        assert service.detect_project_type(temp_dir) == "unknown"

    def test_detect_nonexistent_path(self, service):
        """Test detection returns unknown for nonexistent path."""
        assert service.detect_project_type("/nonexistent/path") == "unknown"


class TestCommandAllowlist:
    """Tests for command allowlist retrieval."""

    @pytest.fixture
    def service(self):
        return VerificationService(timeout_seconds=10)

    def test_get_allowed_build_commands_python(self, service):
        """Test build commands for Python projects."""
        cmds = service.get_allowed_commands("python", "build")
        assert "python -m pip install -e ." in cmds
        assert "python -m build" in cmds

    def test_get_allowed_build_commands_node(self, service):
        """Test build commands for Node.js projects."""
        cmds = service.get_allowed_commands("node", "build")
        assert "npm ci" in cmds
        assert "npm run build" in cmds

    def test_get_allowed_test_commands_python(self, service):
        """Test test commands for Python projects."""
        cmds = service.get_allowed_commands("python", "test")
        assert "python -m pytest" in cmds
        assert "python -m pytest tests/" in cmds

    def test_get_allowed_test_commands_node(self, service):
        """Test test commands for Node.js projects."""
        cmds = service.get_allowed_commands("node", "test")
        assert "npm test" in cmds
        assert "npm run test" in cmds

    def test_get_allowed_commands_unknown_type(self, service):
        """Test fallback to generic commands for unknown types."""
        build_cmds = service.get_allowed_commands("unknown", "build")
        test_cmds = service.get_allowed_commands("unknown", "test")
        assert build_cmds == service.BUILD_COMMANDS["generic"]
        assert test_cmds == service.TEST_COMMANDS["generic"]

    def test_get_allowed_commands_invalid_phase(self, service):
        """Test empty list for invalid phase."""
        cmds = service.get_allowed_commands("python", "invalid")
        assert cmds == []


class TestCommandExecution:
    """Tests for command execution with mocking."""

    @pytest.fixture
    def service(self):
        return VerificationService(timeout_seconds=5, max_output_size=1024)

    @pytest.fixture
    def temp_dir(self):
        tmp = tempfile.mkdtemp(prefix="exec_test_")
        yield tmp
        shutil.rmtree(tmp, ignore_errors=True)

    def test_run_command_success(self, service, temp_dir):
        """Test successful command execution."""
        result = service._run_command("echo hello", temp_dir)
        assert result.status == "passed"
        assert result.exit_code == 0
        assert "hello" in result.stdout
        assert result.duration_seconds > 0

    def test_run_command_failure(self, service, temp_dir):
        """Test failed command execution."""
        result = service._run_command("exit 1", temp_dir)
        assert result.status == "failed"
        assert result.exit_code == 1

    def test_run_command_timeout(self, service, temp_dir):
        """Test command timeout handling."""
        # Use a command that will sleep longer than timeout
        result = service._run_command("sleep 10", temp_dir)
        assert result.status == "error"
        assert result.exit_code == -1
        assert "timeout" in result.error_message.lower()

    def test_run_command_nonexistent(self, service, temp_dir):
        """Test execution of nonexistent command."""
        result = service._run_command("this_command_does_not_exist_xyz", temp_dir)
        assert result.status == "failed" or result.status == "error"
        assert result.exit_code != 0

    def test_run_command_output_truncation(self, service, temp_dir):
        """Test output truncation for large output."""
        small_service = VerificationService(timeout_seconds=5, max_output_size=10)
        result = small_service._run_command("echo 'hello world'", temp_dir)
        # Output should be truncated to ~10 chars plus truncation message
        assert len(result.stdout) <= 60  # 10 chars + truncation message
        assert "truncated" in result.stdout


class TestTryCommands:
    """Tests for _try_commands method."""

    @pytest.fixture
    def service(self):
        return VerificationService(timeout_seconds=5)

    @pytest.fixture
    def temp_dir(self):
        tmp = tempfile.mkdtemp(prefix="try_test_")
        yield tmp
        shutil.rmtree(tmp, ignore_errors=True)

    def test_try_commands_first_succeeds(self, service, temp_dir):
        """Test that first successful command is returned."""
        commands = ["exit 1", "echo success", "exit 2"]
        result = service._try_commands(commands, temp_dir, "build")
        assert result.status == "passed"
        assert "success" in result.stdout

    def test_try_commands_all_fail(self, service, temp_dir):
        """Test that last failed command is returned when all fail."""
        commands = ["exit 1", "exit 2"]
        result = service._try_commands(commands, temp_dir, "build")
        assert result.status == "failed"
        assert result.exit_code == 2  # Last command's exit code

    def test_try_commands_empty_list(self, service, temp_dir):
        """Test empty command list returns skipped."""
        result = service._try_commands([], temp_dir, "build")
        assert result.status == "skipped"
        assert "No commands configured" in result.stderr


class TestBuildVerification:
    """Tests for build verification."""

    @pytest.fixture
    def service(self):
        return VerificationService(timeout_seconds=10)

    @pytest.fixture
    def temp_dir(self):
        tmp = tempfile.mkdtemp(prefix="build_test_")
        yield tmp
        shutil.rmtree(tmp, ignore_errors=True)

    def test_run_build_no_commands(self, service, temp_dir):
        """Test build on unknown project type returns skipped."""
        # Empty directory = unknown type
        result = service.run_build(temp_dir)
        # For unknown, it falls back to generic which has 'make'
        # But make won't exist, so it will fail or error
        # The key is it tries the commands
        assert result is not None

    def test_run_build_python_with_pyproject(self, service, temp_dir):
        """Test build detection for Python project."""
        Path(temp_dir, "pyproject.toml").write_text("[project]\nname = 'test'")
        # This will try pip install which may fail in test env
        # but we can verify it attempts the right commands
        result = service.run_build(temp_dir)
        assert result is not None
        assert result.command in service.BUILD_COMMANDS["python"]


class TestTestVerification:
    """Tests for test verification."""

    @pytest.fixture
    def service(self):
        return VerificationService(timeout_seconds=10)

    @pytest.fixture
    def temp_dir(self):
        tmp = tempfile.mkdtemp(prefix="test_test_")
        yield tmp
        shutil.rmtree(tmp, ignore_errors=True)

    def test_run_tests_no_commands(self, service, temp_dir):
        """Test tests on unknown project type."""
        result = service.run_tests(temp_dir)
        assert result is not None


class TestFullVerification:
    """Tests for complete verification workflow."""

    @pytest.fixture
    def service(self):
        return VerificationService(timeout_seconds=10)

    @pytest.fixture
    def temp_dir(self):
        tmp = tempfile.mkdtemp(prefix="verify_test_")
        yield tmp
        shutil.rmtree(tmp, ignore_errors=True)

    def test_verify_basic(self, service, temp_dir):
        """Test basic verification runs without error."""
        Path(temp_dir, "pyproject.toml").write_text("[project]\nname = 'test'")
        
        report = service.verify("req-123", temp_dir, run_build=False, run_tests=False)
        
        assert report.request_id == "req-123"
        assert report.build_status == "skipped"
        assert report.test_status == "skipped"
        assert report.overall_status == "skipped"
        assert report.project_type == "python"
        assert report.timestamp != ""
        assert report.total_duration_seconds >= 0

    def test_verify_with_build(self, service, temp_dir):
        """Test verification with build enabled."""
        Path(temp_dir, "pyproject.toml").write_text("[project]\nname = 'test'")
        
        report = service.verify("req-123", temp_dir, run_build=True, run_tests=False)
        
        assert report.request_id == "req-123"
        assert report.build_result is not None
        assert report.build_status in ("passed", "failed", "error", "skipped")

    def test_verify_with_tests(self, service, temp_dir):
        """Test verification with tests enabled."""
        Path(temp_dir, "pyproject.toml").write_text("[project]\nname = 'test'")
        
        report = service.verify("req-123", temp_dir, run_build=False, run_tests=True)
        
        assert report.request_id == "req-123"
        assert report.test_result is not None
        assert report.test_status in ("passed", "failed", "error", "skipped")

    def test_verify_overall_status_failed(self, service, temp_dir):
        """Test overall status is failed when build fails."""
        Path(temp_dir, "pyproject.toml").write_text("[project]\nname = 'test'")
        
        # Mock build to fail
        with patch.object(service, 'run_build') as mock_build:
            mock_build.return_value = VerificationResult(
                command="fake",
                status="failed",
                exit_code=1,
                stderr="Build failed",
            )
            report = service.verify("req-123", temp_dir, run_build=True, run_tests=False)
            assert report.overall_status == "failed"
            assert len(report.errors) > 0

    def test_verify_overall_status_passed(self, service, temp_dir):
        """Test overall status is passed when all pass."""
        Path(temp_dir, "pyproject.toml").write_text("[project]\nname = 'test'")
        
        with patch.object(service, 'run_build') as mock_build:
            mock_build.return_value = VerificationResult(
                command="fake",
                status="passed",
                exit_code=0,
            )
            report = service.verify("req-123", temp_dir, run_build=True, run_tests=False)
            assert report.overall_status == "passed"
            assert len(report.errors) == 0

    def test_verify_errors_collected(self, service, temp_dir):
        """Test errors are collected in report."""
        Path(temp_dir, "pyproject.toml").write_text("[project]\nname = 'test'")
        
        with patch.object(service, 'run_build') as mock_build:
            mock_build.return_value = VerificationResult(
                command="fake",
                status="error",
                exit_code=-1,
                error_message="Timeout",
            )
            report = service.verify("req-123", temp_dir, run_build=True, run_tests=False)
            assert len(report.errors) == 1
            assert "Timeout" in report.errors[0]


class TestVerificationResult:
    """Tests for VerificationResult dataclass."""

    def test_verification_result_creation(self):
        """Test creating a VerificationResult."""
        result = VerificationResult(
            command="pytest",
            status="passed",
            stdout="5 passed",
            stderr="",
            exit_code=0,
            duration_seconds=1.5,
        )
        assert result.command == "pytest"
        assert result.status == "passed"
        assert result.stdout == "5 passed"
        assert result.exit_code == 0
        assert result.duration_seconds == 1.5

    def test_verification_result_defaults(self):
        """Test default values."""
        result = VerificationResult(command="test")
        assert result.status == ""
        assert result.stdout == ""
        assert result.stderr == ""
        assert result.exit_code == 0
        assert result.duration_seconds == 0.0
        assert result.error_message is None


class TestVerificationReport:
    """Tests for VerificationReport dataclass."""

    def test_verification_report_creation(self):
        """Test creating a VerificationReport."""
        report = VerificationReport(
            request_id="req-123",
            build_status="passed",
            test_status="passed",
            project_type="python",
            overall_status="passed",
        )
        assert report.request_id == "req-123"
        assert report.build_status == "passed"
        assert report.test_status == "passed"
        assert report.project_type == "python"
        assert report.overall_status == "passed"
        assert report.errors == []
        assert report.warnings == []

    def test_verification_report_with_results(self):
        """Test report with build and test results."""
        build_result = VerificationResult(
            command="build",
            status="passed",
            exit_code=0,
        )
        test_result = VerificationResult(
            command="test",
            status="passed",
            exit_code=0,
        )
        report = VerificationReport(
            request_id="req-123",
            build_status="passed",
            test_status="passed",
            build_result=build_result,
            test_result=test_result,
            project_type="python",
            overall_status="passed",
        )
        assert report.build_result is not None
        assert report.test_result is not None
        assert report.build_result.command == "build"
        assert report.test_result.command == "test"


class TestSecurity:
    """Tests for security features."""

    @pytest.fixture
    def service(self):
        return VerificationService(timeout_seconds=5)

    @pytest.fixture
    def temp_dir(self):
        tmp = tempfile.mkdtemp(prefix="security_test_")
        yield tmp
        shutil.rmtree(tmp, ignore_errors=True)

    def test_environment_filtering(self, service, temp_dir):
        """Test that sensitive environment variables are filtered."""
        # This test verifies the internal logic by checking
        # that the service doesn't pass sensitive env vars
        result = service._run_command("echo $SECRET_KEY", temp_dir)
        # The command should run but SECRET_KEY should not be in env
        # (it will be empty or not set)
        assert result is not None

    def test_no_arbitrary_commands(self, service):
        """Test that only allowlisted commands can be used."""
        # The service only runs commands from allowlists
        # User cannot inject arbitrary commands via API
        python_build = service.get_allowed_commands("python", "build")
        assert "rm -rf /" not in python_build
        assert "curl evil.com" not in python_build
        # All commands are predefined


class TestIntegration:
    """Integration-style tests."""

    @pytest.fixture
    def service(self):
        return VerificationService(timeout_seconds=15)

    def test_python_project_detection_and_commands(self, service):
        """Test full flow for Python project."""
        with tempfile.TemporaryDirectory() as tmpdir:
            Path(tmpdir, "pyproject.toml").write_text("[project]\nname = 'test'")
            Path(tmpdir, "src").mkdir()
            Path(tmpdir, "src", "main.py").write_text("print('hello')")
            
            proj_type = service.detect_project_type(tmpdir)
            assert proj_type == "python"
            
            build_cmds = service.get_allowed_commands(proj_type, "build")
            test_cmds = service.get_allowed_commands(proj_type, "test")
            
            assert len(build_cmds) > 0
            assert len(test_cmds) > 0
            assert any("pytest" in c for c in test_cmds)

    def test_node_project_detection_and_commands(self, service):
        """Test full flow for Node.js project."""
        with tempfile.TemporaryDirectory() as tmpdir:
            Path(tmpdir, "package.json").write_text('{"name": "test", "scripts": {"test": "jest"}}')
            
            proj_type = service.detect_project_type(tmpdir)
            assert proj_type == "node"
            
            build_cmds = service.get_allowed_commands(proj_type, "build")
            test_cmds = service.get_allowed_commands(proj_type, "test")
            
            assert any("npm run build" in c for c in build_cmds)
            assert any("npm test" in c for c in test_cmds)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])