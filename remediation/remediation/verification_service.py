"""
Verification service for accessibility remediation.

This module provides safe build and test execution for verifying
that applied patches don't break the project.
"""

import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, List, Dict, Any
import os
import shutil


@dataclass
class VerificationResult:
    """Result of a single verification command."""
    command: str
    status: str = ""
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
    duration_seconds: float = 0.0
    error_message: Optional[str] = None


@dataclass
class VerificationReport:
    """Complete verification report for a remediation request."""
    request_id: str
    build_status: str = "skipped"
    test_status: str = "skipped"
    build_result: Optional[VerificationResult] = None
    test_result: Optional[VerificationResult] = None
    project_type: str = "unknown"
    total_duration_seconds: float = 0.0
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    overall_status: str = "passed"
    timestamp: str = ""


class VerificationService:
    """
    Service for running build and test verification on remediated code.
    
    Uses a trusted allowlist of commands to prevent arbitrary command execution.
    All commands run in a controlled working directory with timeouts.
    """
    
    # Trusted command allowlist - only these commands can be executed
    BUILD_COMMANDS = {
        "python": ["python -m pip install -e .", "python -m build", "python setup.py build"],
        "node": ["npm ci", "npm run build", "yarn install", "yarn build"],
        "go": ["go build ./...", "go mod tidy"],
        "rust": ["cargo build", "cargo check"],
        "java": ["./mvnw compile", "./gradlew build"],
        "generic": ["make", "make build"],
    }
    
    TEST_COMMANDS = {
        "python": ["python -m pytest", "python -m pytest tests/", "python -m unittest discover"],
        "node": ["npm test", "npm run test", "yarn test"],
        "go": ["go test ./...", "go vet ./..."],
        "rust": ["cargo test", "cargo clippy"],
        "java": ["./mvnw test", "./gradlew test"],
        "generic": ["make test", "make check"],
    }
    
    PROJECT_DETECTORS = {
        "python": ["pyproject.toml", "setup.py", "requirements.txt", "Pipfile"],
        "node": ["package.json", "yarn.lock", "pnpm-lock.yaml"],
        "go": ["go.mod", "go.sum"],
        "rust": ["Cargo.toml", "Cargo.lock"],
        "java": ["pom.xml", "build.gradle", "build.gradle.kts", "mvnw", "gradlew"],
        "generic": ["Makefile", "makefile"],
    }
    
    def __init__(
        self,
        timeout_seconds: int = 120,
        max_output_size: int = 1024 * 1024,  # 1MB
    ):
        self.timeout_seconds = timeout_seconds
        self.max_output_size = max_output_size
    
    def detect_project_type(self, repo_path: str) -> str:
        """
        Detect the project type based on files in the repository.
        
        Args:
            repo_path: Path to the repository
            
        Returns:
            Project type string
        """
        path = Path(repo_path)
        if not path.exists():
            return "unknown"
        
        for proj_type, markers in self.PROJECT_DETECTORS.items():
            for marker in markers:
                if (path / marker).exists():
                    return proj_type
        
        return "unknown"
    
    def get_allowed_commands(self, project_type: str, phase: str) -> List[str]:
        """
        Get allowed commands for a project type and phase.
        
        Args:
            project_type: Type of project (python, node, go, etc.)
            phase: 'build' or 'test'
            
        Returns:
            List of allowed commands
        """
        if phase == "build":
            return self.BUILD_COMMANDS.get(project_type, self.BUILD_COMMANDS["generic"])
        elif phase == "test":
            return self.TEST_COMMANDS.get(project_type, self.TEST_COMMANDS["generic"])
        return []
    
    def _run_command(
        self,
        command: str,
        cwd: str,
        env: Optional[Dict[str, str]] = None,
    ) -> VerificationResult:
        """
        Run a single command safely with timeout and output capture.
        
        Args:
            command: Command to execute
            cwd: Working directory
            env: Optional environment variables
            
        Returns:
            VerificationResult with execution details
        """
        start_time = time.time()
        
        # Prepare environment - inherit from current but allow overrides
        exec_env = os.environ.copy()
        if env:
            exec_env.update(env)
        
        # Security: Ensure we're not exposing sensitive env vars
        safe_env = {k: v for k, v in exec_env.items() 
                   if not k.lower().startswith(('secret', 'key', 'token', 'password', 'api_'))}
        
        try:
            result = subprocess.run(
                command,
                shell=True,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
                env=safe_env,
            )
            
            duration = time.time() - start_time
            
            # Truncate output if too large
            stdout = result.stdout
            stderr = result.stderr
            
            if len(result.stdout) > self.max_output_size:
                stdout = result.stdout[:self.max_output_size]
                stdout += f"\n... (truncated, {len(result.stdout)} total chars)"
            if len(result.stderr) > self.max_output_size:
                stderr = result.stderr[:self.max_output_size]
                stderr += f"\n... (truncated, {len(result.stderr)} total chars)"
            
            status = "passed" if result.returncode == 0 else "failed"
            
            return VerificationResult(
                command=command,
                status=status,
                stdout=stdout,
                stderr=stderr,
                exit_code=result.returncode,
                duration_seconds=duration,
            )
            
        except subprocess.TimeoutExpired:
            duration = time.time() - start_time
            return VerificationResult(
                command=command,
                status="error",
                stdout="",
                stderr=f"Command timed out after {self.timeout_seconds} seconds",
                exit_code=-1,
                duration_seconds=duration,
                error_message=f"Timeout after {self.timeout_seconds}s",
            )
        except Exception as e:
            duration = time.time() - start_time
            return VerificationResult(
                command=command,
                status="error",
                stdout="",
                stderr=str(e),
                exit_code=-1,
                duration_seconds=duration,
                error_message=str(e),
            )
    
    def _try_commands(
        self,
        commands: List[str],
        cwd: str,
        phase: str,
    ) -> VerificationResult:
        """
        Try a list of commands until one succeeds or all fail.
        
        Args:
            commands: List of commands to try
            cwd: Working directory
            phase: 'build' or 'test'
            
        Returns:
            VerificationResult of the last attempted command
        """
        if not commands:
            return VerificationResult(
                command="",
                status="skipped",
                stdout="",
                stderr="No commands configured for this project type",
                exit_code=0,
                duration_seconds=0.0,
            )
        
        last_result = None
        for cmd in commands:
            result = self._run_command(cmd, cwd)
            last_result = result
            
            if result.status == "passed":
                return result
        
        return last_result or VerificationResult(
            command="",
            status="error",
            stdout="",
            stderr="No commands executed",
            exit_code=-1,
            duration_seconds=0.0,
            error_message="No commands available",
        )
    
    def run_build(self, repo_path: str) -> VerificationResult:
        """
        Run build verification for the repository.
        
        Args:
            repo_path: Path to the repository
            
        Returns:
            VerificationResult of the build
        """
        project_type = self.detect_project_type(repo_path)
        commands = self.get_allowed_commands(project_type, "build")
        return self._try_commands(commands, repo_path, "build")
    
    def run_tests(self, repo_path: str) -> VerificationResult:
        """
        Run test verification for the repository.
        
        Args:
            repo_path: Path to the repository
            
        Returns:
            VerificationResult of the tests
        """
        project_type = self.detect_project_type(repo_path)
        commands = self.get_allowed_commands(project_type, "test")
        return self._try_commands(commands, repo_path, "test")
    
    def verify(
        self,
        request_id: str,
        repo_path: str,
        run_build: bool = True,
        run_tests: bool = True,
    ) -> VerificationReport:
        """
        Run complete verification for a remediation request.
        
        Args:
            request_id: ID of the remediation request
            repo_path: Path to the repository
            run_build: Whether to run build verification
            run_tests: Whether to run test verification
            
        Returns:
            VerificationReport with complete results
        """
        import datetime
        
        start_time = time.time()
        project_type = self.detect_project_type(repo_path)
        errors = []
        warnings = []
        
        build_result = None
        test_result = None
        
        if run_build:
            build_result = self.run_build(repo_path)
            if build_result.status == "error":
                errors.append(f"Build error: {build_result.error_message or build_result.stderr}")
            elif build_result.status == "failed":
                errors.append(f"Build failed (exit code {build_result.exit_code})")
        
        if run_tests:
            test_result = self.run_tests(repo_path)
            if test_result.status == "error":
                errors.append(f"Test error: {test_result.error_message or test_result.stderr}")
            elif test_result.status == "failed":
                errors.append(f"Tests failed (exit code {test_result.exit_code})")
        
        total_duration = time.time() - start_time
        
        # Determine overall status
        if errors:
            overall_status = "failed"
        elif not run_build and not run_tests:
            overall_status = "skipped"
        elif build_result and build_result.status == "skipped" and test_result and test_result.status == "skipped":
            overall_status = "skipped"
        else:
            overall_status = "passed"
        
        # Determine individual statuses
        build_status = build_result.status if build_result else "skipped"
        test_status = test_result.status if test_result else "skipped"
        
        return VerificationReport(
            request_id=request_id,
            build_status=build_status,
            test_status=test_status,
            build_result=build_result,
            test_result=test_result,
            project_type=project_type,
            total_duration_seconds=total_duration,
            errors=errors,
            warnings=warnings,
            overall_status=overall_status,
            timestamp=datetime.datetime.now(datetime.UTC).isoformat(),
        )


def create_verification_service(
    timeout_seconds: int = 120,
    max_output_size: int = 1024 * 1024,
) -> VerificationService:
    """Factory function to create a VerificationService instance."""
    return VerificationService(
        timeout_seconds=timeout_seconds,
        max_output_size=max_output_size,
    )