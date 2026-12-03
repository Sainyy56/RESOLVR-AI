# AccessPath AI - Remediation Module

AI-powered accessibility remediation and verification service for the AccessPath AI platform.

## Overview

This module handles the **remediation and verification** phase of the accessibility workflow:

1. **Generate Fixes** - Create code changes for accessibility issues
2. **Approve/Reject** - Human review of proposed changes
3. **Apply Patches** - Safe isolated application of approved changes
4. **Verify** - Build and test execution to ensure no regressions
5. **Report** - Structured verification reports

## Architecture

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│  Investigator│────▶│  Remediate  │────▶│  Approve/   │────▶│   Apply     │────▶│  Verify     │
│  (findings)  │     │  (fixes)    │     │  Reject     │     │  (patches)  │     │ (build/test)│
└─────────────┘     └─────────────┘     └─────────────┘     └─────────────┘     └─────────────┘
                                                                        │
                                                                        ▼
                                                               ┌─────────────┐
                                                               │  Report     │
                                                               │ (status)    │
                                                               └─────────────┘
```

## Supported Issue Types

| Issue Type | Description | Fix Type |
|------------|-------------|----------|
| `button-name-missing` | Buttons without accessible names | `add-aria-label` |
| `input-label-missing` | Form inputs without labels | `add-aria-label` / `wrap-with-label` |
| `image-alt-missing` | Images without alt text | `add-alt-attribute` |
| `link-name-missing` | Links without accessible names | `add-accessible-name` |
| `form-input-empty` | Empty/unlabeled form inputs | `add-aria-label` |
| `heading-improper` | Incorrect heading hierarchy | `fix-heading-level` |
| `color-contrast` | Insufficient color contrast | `add-contrast-styles` |

## API Endpoints

### Remediation

#### `POST /remediate`
Generate code fixes for accessibility findings.

**Request:**
```json
{
  "findings": [
    {
      "finding_id": "f123-abc-456",
      "issue_type": "button-name-missing",
      "element": "#submit-btn",
      "html": "<button id=\"submit-btn\">Submit</button>",
      "root_cause": "Button has no accessible name",
      "context": { "parent_tag": "form" },
      "file_path": "/project/src/index.html",
      "line_number": 42
    }
  ],
  "repo_path": "/project",
  "target_branch": "fix-accessibility"
}
```

**Response:**
```json
{
  "request_id": "req-789",
  "changes": [
    {
      "finding_id": "f123-abc-456",
      "file_path": "/project/src/index.html",
      "original_code": "<button id=\"submit-btn\">Submit</button>",
      "modified_code": "<button id=\"submit-btn\" aria-label=\"Submit form\">Submit</button>",
      "diff": "--- a/src/index.html\n+++ b/src/index.html\n@@ -1 +1 @@\n-<button id=\"submit-btn\">Submit</button>\n+<button id=\"submit-btn\" aria-label=\"Submit form\">Submit</button>",
      "change_type": "add-aria-label",
      "explanation": "Added aria-label to make the button's purpose clear for screen readers"
    }
  ],
  "status": "pending",
  "requires_approval": true,
  "summary": "1 change proposed: add-aria-label"
}
```

### Approval

#### `POST /approve/{request_id}`
Approve a remediation request for application.

**Request:**
```json
{
  "reviewer": "developer@example.com",
  "feedback": "Looks good",
  "approved_changes": ["f123-abc-456"]  // optional, null = all
}
```

#### `POST /reject/{request_id}`
Reject a remediation request.

**Request:**
```json
{
  "reviewer": "developer@example.com",
  "feedback": "Wrong approach",
  "rejected_changes": ["f123-abc-456"],  // optional, null = all
  "feedback_category": "style",
  "requires_rework": true
}
```

#### `GET /status/{request_id}`
Get current status of a remediation request.

**Response:**
```json
{
  "request_id": "req-789",
  "status": "approved",
  "approval_status": "approved",
  "changes": [...],
  "approval_record": {...},
  "summary": "1 change proposed: add-aria-label"
}
```

#### `GET /pending`
List all remediation requests pending approval.

**Response:**
```json
["req-123", "req-456"]
```

### Patch Application

#### `POST /apply/{request_id}`
Apply approved remediation changes in a safe isolated environment.

**Request:**
```json
{
  "repo_path": "/project",
  "dry_run": false
}
```

**Response:**
```json
{
  "request_id": "req-789",
  "applied": true,
  "dry_run": false,
  "success": true,
  "summary": "Patch Summary:\n  Files affected: 1\n  Total changes: 1\n  Change types: add-aria-label\n\nFiles:\n  - /project/src/index.html: 1 change(s)",
  "results": [
    {
      "success": true,
      "file_path": "/tmp/remediation_isolated_xyz/index.html",
      "original_hash": "abc123...",
      "modified_hash": "def456...",
      "changes_applied": 1,
      "backup_path": "/tmp/remediation_backup_abc/index.html.backup",
      "error_message": null
    }
  ],
  "approval_record": {...}
}
```

**Safety Features:**
- **Isolation**: Changes applied in temporary directory, not production
- **Backups**: Original files backed up before modification
- **Rollback**: Automatic rollback on failure
- **Dry-run**: Preview changes without applying
- **Validation**: Only approved changes can be applied

### Verification

#### `POST /verify/{request_id}`
Run build and test verification on applied patches.

**Request:**
```json
{
  "repo_path": "/project",
  "run_build": true,
  "run_tests": true
}
```

**Response:**
```json
{
  "request_id": "req-789",
  "build_status": "passed",
  "test_status": "passed",
  "build_result": {
    "command": "python -m build",
    "status": "passed",
    "stdout": "Build successful",
    "stderr": "",
    "exit_code": 0,
    "duration_seconds": 2.5
  },
  "test_result": {
    "command": "python -m pytest",
    "status": "passed",
    "stdout": "15 passed",
    "stderr": "",
    "exit_code": 0,
    "duration_seconds": 3.2
  },
  "project_type": "python",
  "total_duration_seconds": 5.7,
  "errors": [],
  "warnings": [],
  "overall_status": "passed",
  "timestamp": "2024-01-15T10:30:00Z"
}
```

**Supported Project Types:**
- **Python**: `pyproject.toml`, `setup.py`, `requirements.txt` → `pip install`, `pytest`
- **Node.js**: `package.json` → `npm ci`, `npm run build`, `npm test`
- **Go**: `go.mod` → `go build`, `go test`
- **Rust**: `Cargo.toml` → `cargo build`, `cargo test`
- **Java**: `pom.xml`, `build.gradle` → `mvnw/gradlew`
- **Generic**: `Makefile` → `make`, `make test`

**Security:**
- Only allowlisted commands per project type
- No arbitrary command execution
- Environment variable filtering (secrets removed)
- Configurable timeouts (default 120s)
- Output truncation (default 1MB)

## Data Models

### AccessibilityFinding
Input from the AI Investigator identifying an accessibility issue.

### CodeChange
Proposed fix for a single finding with unified diff.

### RemediationRequest / RemediationResponse
Request/response for the `/remediate` endpoint.

### ApprovalRecord
Record of approval/rejection decision with metadata.

### ApplyRequest / ApplyResponse
Request/response for the `/apply` endpoint.

### VerifyRequest / VerificationReport
Request/response for the `/verify` endpoint.

## Installation

```bash
cd remediation
pip install -e .[dev]
```

## Running Tests

```bash
# All tests
pytest tests/ -v

# Specific test files
pytest tests/test_approval.py -v
pytest tests/test_verification.py -v
pytest tests/test_integration.py -v
```

## Test Coverage

| Test Suite | Tests | Coverage |
|------------|-------|----------|
| `test_models.py` | 20 | Data models & validation |
| `test_button_fixer.py` | 20 | Button accessibility fixes |
| `test_input_fixer.py` | 22 | Input label fixes |
| `test_diff_utils.py` | 8 | Diff generation |
| `test_patch_applier.py` | 11 | Patch application & rollback |
| `test_approval.py` | 27 | Approval workflow + apply/verify endpoints |
| `test_verification.py` | 45 | Verification engine |
| `test_integration.py` | 21 | End-to-end workflows |
| **Total** | **174** | **Complete pipeline** |

## Workflow Example

```bash
# 1. Generate fixes
curl -X POST http://localhost:8000/remediate \
  -H "Content-Type: application/json" \
  -d '{"findings": [...]}'

# 2. Review and approve
curl -X POST http://localhost:8000/approve/{request_id} \
  -H "Content-Type: application/json" \
  -d '{"reviewer": "dev@team.com"}'

# 3. Apply patches
curl -X POST http://localhost:8000/apply/{request_id} \
  -H "Content-Type: application/json" \
  -d '{"repo_path": "/my/project"}'

# 4. Verify
curl -X POST http://localhost:8000/verify/{request_id} \
  -H "Content-Type: application/json" \
  -d '{"repo_path": "/my/project"}'
```

## Safety & Limitations

### Safety Features
- ✅ No direct production modifications (isolated temp dirs)
- ✅ Automatic backups before changes
- ✅ Rollback on failure
- ✅ Human approval required before apply
- ✅ Command allowlist prevents arbitrary execution
- ✅ Path traversal protection
- ✅ Input validation (size limits, format checks)

### Known Limitations
- ⚠️ In-memory approval store (data lost on restart)
- ⚠️ Isolation mode uses temp dirs (not real git worktrees yet)
- ⚠️ Verification requires explicit `repo_path`
- ⚠️ No authentication/authorization built-in
- ⚠️ Single-process design (not horizontally scalable)

## Future Enhancements

- [ ] Persistent approval store (database)
- [ ] Real git worktree isolation
- [ ] Authentication & RBAC
- [ ] Webhook notifications
- [ ] Batch operations
- [ ] Metrics & observability
- [ ] Horizontal scaling support

## License

Part of AccessPath AI platform.